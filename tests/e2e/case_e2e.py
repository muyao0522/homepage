# -*- coding: utf-8 -*-
"""任意带金标案例的端到端测试：真实数据 → Agent A → Agent B → PostgreSQL → 回读校验。

链路：
    1. 数据契约：features 通过 feature.schema.json
    2. Agent A：逐帧取 RiskSnapshot（HTTP 8787，或 --offline 走进程内 RiskService）
               → 通过 risk.schema.json；证据可回溯；与 risk_labels 比对 P/R/F1
    3. Agent B：逐帧生成结局 + 策略（HTTP 8000，或 --offline 走 run_agent_b）
               → 与 outcome_labels 的最终结局比对
    4. 数据层报告：prediction_strategy.schema.json（恰好两条策略 + 反例 + FactGuard）
    5. PostgreSQL：写入 opportunities/events/snapshots/predictions/strategies 并回读比对
    6. 冻结基线：tests/e2e/baseline_<case>.json 逐项比对

运行（前置：PostgreSQL；HTTP 模式还需要 Agent A/B）：
    $env:PGPASSWORD="postgres"
    数据库\.venv\Scripts\python.exe tests\e2e\case_e2e.py --case case_09
    数据库\.venv\Scripts\python.exe tests\e2e\case_e2e.py --case case_09 --offline
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
TRAIN_ROOT = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
DELIVERY = ROOT / "数据库" / "ai-sales-agent-codex-team-delivery"
OUT_ROOT = ROOT / "runs" / "e2e"
BASELINE_DIR = Path(__file__).resolve().parent

# 路径顺序：Agent A（src）→ 我们的 Agent B（agent_b）→ 交付包（database 包）→ 本地版本化存储
sys.path.insert(0, str(DELIVERY))
sys.path.insert(0, str(ROOT / "数据库"))
sys.path.insert(0, str(ROOT / "agentB" / "agentb" / "src"))
sys.path.insert(0, str(ROOT / "agentA"))

import jsonschema  # noqa: E402
import psycopg  # noqa: E402

from agent_b.outcome_agent import validate_risk_snapshot  # noqa: E402
from agent_b.strategy_agent import (  # noqa: E402
    generate_prediction_strategy_report,
    validate_prediction_strategy_report,
)
from database.analysis_storage import save_event  # noqa: E402
import versioned_storage  # noqa: E402

CATEGORIES = ("budget", "decision_chain", "competition", "timeline", "relationship")
AGENT_A_URL = "http://127.0.0.1:8787"
AGENT_B_URL = "http://127.0.0.1:8000"
MIGRATIONS = ROOT / "数据库" / "migrations"
# C 方案：直接写开发库，只追加、带版本，不再单独建测试库
TARGET_DB = os.getenv("E2E_DB", "sales_agent_dev")

PG = {
    "host": os.getenv("PGHOST", "127.0.0.1"),
    "port": int(os.getenv("PGPORT", "5432")),
    "user": os.getenv("PGUSER", "postgres"),
    "password": os.getenv("PGPASSWORD", "postgres"),
    "connect_timeout": 5,
}


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def http_json(method: str, url: str, payload: dict | None = None, timeout: int = 90) -> Any:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def prf(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3)}


def ensure_database() -> None:
    """准备目标库：库不存在才建；建表与迁移幂等；**不删除任何数据**。"""
    admin = dict(PG, dbname="postgres", autocommit=True)
    with psycopg.connect(**admin) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (TARGET_DB,)
        ).fetchone()
        if not exists:
            connection.execute(f'CREATE DATABASE "{TARGET_DB}"')

    with psycopg.connect(**dict(PG, dbname=TARGET_DB)) as connection:
        for script in sorted((DELIVERY / "database").glob("00*.sql")):
            connection.execute(script.read_text(encoding="utf-8"))
        for migration in sorted(MIGRATIONS.glob("*.sql")):
            connection.execute(migration.read_text(encoding="utf-8"))


def db_connection():
    return psycopg.connect(**dict(PG, dbname=TARGET_DB))


class CaseE2E:
    def __init__(self, case_id: str, offline: bool) -> None:
        self.case_id = case_id
        self.offline = offline
        self.data = TRAIN_ROOT / case_id
        self.out_dir = OUT_ROOT / case_id
        self.baseline_path = BASELINE_DIR / f"baseline_{case_id}.json"
        if not self.data.is_dir():
            raise SystemExit(f"找不到案例目录：{self.data}")

        self.features = load_jsonl(self.data / "features.jsonl")
        self.risk_labels = {int(row["seq"]): row["risks"] for row in load_jsonl(self.data / "risk_labels.jsonl")}
        self.outcome_labels = {int(row["seq"]): row for row in load_jsonl(self.data / "outcome_labels.jsonl")}
        self.gold_outcome = self.outcome_labels[max(self.outcome_labels)]["final_outcome"]
        self.schemas = {
            name: json.loads((DELIVERY / "schema" / name).read_text(encoding="utf-8"))
            for name in ("feature.schema.json", "risk.schema.json")
        }
        self.results: dict[str, Any] = {"case_id": case_id, "offline": offline, "phases": {}}
        self.snapshots: dict[int, dict] = {}
        self.outcomes: dict[int, dict] = {}
        self.reports: dict[int, dict] = {}
        self._service = None
        # 每次运行写一个独立版本号，只追加不覆盖
        self.judge_version = os.getenv("E2E_VERSION") or f"e2e_{time.strftime('%Y%m%dT%H%M%S')}"

    # -- Agent A ---------------------------------------------------------
    def _agent_a(self):
        if not self.offline:
            return None
        if self._service is None:
            from src.service import RiskService

            self._service = RiskService([self.data.parent])
        return self._service

    def snapshot(self, seq: int) -> dict:
        service = self._agent_a()
        if service is not None:
            return service.snapshot(self.case_id, seq)
        return http_json("GET", f"{AGENT_A_URL}/api/cases/{self.case_id}/snapshots?seq={seq}")

    # -- Agent B ---------------------------------------------------------
    def run_agent_b(self, snapshot: dict) -> dict:
        if self.offline:
            from agent_b.integration import run_agent_b

            return run_agent_b(snapshot, outcome_mode="rule")
        body = http_json(
            "POST",
            f"{AGENT_B_URL}/api/agent-b/generate",
            {"snapshot": snapshot, "options": {"use_llm": False, "outcome_mode": "rule"}},
        )
        if body.get("ok") is not True:
            raise RuntimeError(f"Agent B 返回异常：{body}")
        return body["data"]

    # -- 阶段 1：数据契约 -------------------------------------------------
    def phase_features(self) -> None:
        started = time.perf_counter()
        schema = self.schemas["feature.schema.json"]
        errors = []
        for row in self.features:
            try:
                jsonschema.validate(row, schema)
            except jsonschema.ValidationError as exc:
                errors.append(f"seq {row.get('seq')}: {exc.message}")
        self.results["phases"]["features"] = {
            "total": len(self.features),
            "valid": len(self.features) - len(errors),
            "errors": errors[:5],
            "ms": round((time.perf_counter() - started) * 1000, 1),
        }
        assert not errors, f"features 契约校验失败：{errors[:3]}"

    # -- 阶段 2：Agent A 风险快照 + 金标比对 -------------------------------
    def phase_agent_a(self) -> None:
        started = time.perf_counter()
        per_cat = {cat: {"tp": 0, "fp": 0, "fn": 0} for cat in CATEGORIES}
        level_hit = level_total = 0
        evidence_refs = 0
        bad_evidence = []
        snapshot_ms = []
        corpus = "".join(
            str(change.get("evidence") or "") for row in self.features for change in row.get("changes", [])
        )

        for row in self.features:
            seq = int(row["seq"])
            tick = time.perf_counter()
            snapshot = self.snapshot(seq)
            snapshot_ms.append((time.perf_counter() - tick) * 1000)
            self.snapshots[seq] = snapshot

            validate_risk_snapshot(snapshot, allow_gold=False)
            assert snapshot["case_id"] == self.case_id and int(snapshot["seq"]) == seq

            gold = self.risk_labels[seq]
            for cat in CATEGORIES:
                predicted = snapshot["risks"][cat]["status"] == "present"
                actual = (gold.get(cat) or {}).get("status") == "present"
                if predicted and actual:
                    per_cat[cat]["tp"] += 1
                elif predicted:
                    per_cat[cat]["fp"] += 1
                elif actual:
                    per_cat[cat]["fn"] += 1
                if predicted and actual:
                    level_total += 1
                    level_hit += int(snapshot["risks"][cat]["level"] == (gold.get(cat) or {}).get("level"))
                for ref in snapshot["risks"][cat].get("evidence", []):
                    evidence_refs += 1
                    if int(ref["seq"]) > seq:
                        bad_evidence.append(f"{cat}/seq{seq}: 证据指向未来 seq {ref['seq']}")
                    elif str(ref.get("quote") or "") not in corpus:
                        bad_evidence.append(f"{cat}/seq{seq}: 引文不在原文中")

        metrics = {cat: prf(**per_cat[cat]) for cat in CATEGORIES}
        active = [cat for cat, m in metrics.items() if m["tp"] + m["fp"] + m["fn"] > 0]
        macro_all = round(sum(item["f1"] for item in metrics.values()) / len(CATEGORIES), 3)
        macro_active = round(sum(metrics[cat]["f1"] for cat in active) / len(active), 3) if active else None
        self.results["phases"]["agent_a"] = {
            "frames": len(self.features),
            "schema_ok": len(self.features),
            "per_class": metrics,
            "macro_f1": macro_all,
            "macro_f1_active": macro_active,
            "active_categories": active,
            "level_accuracy": round(level_hit / level_total, 3) if level_total else None,
            "level_total": level_total,
            "level_hit": level_hit,
            "evidence_refs": evidence_refs,
            "bad_evidence": bad_evidence[:5],
            "latency_ms_avg": round(sum(snapshot_ms) / len(snapshot_ms), 1),
            "ms": round((time.perf_counter() - started) * 1000, 1),
        }
        assert not bad_evidence, f"证据校验失败：{bad_evidence[:3]}"

    # -- 阶段 3：Agent B 结局 --------------------------------------------
    def phase_agent_b(self) -> None:
        started = time.perf_counter()
        hit = 0
        failures = []
        latencies = []
        for row in self.features:
            seq = int(row["seq"])
            tick = time.perf_counter()
            result = self.run_agent_b(self.snapshots[seq])
            latencies.append((time.perf_counter() - tick) * 1000)
            outcome = result.get("outcome") or {}
            self.outcomes[seq] = outcome
            if outcome.get("pred_outcome") not in {"赢单", "丢单", "停滞", "暂停", "延期"}:
                failures.append(f"seq {seq}: 结局非法 {outcome.get('pred_outcome')}")
            if not (0 <= float(outcome.get("prob_win", -1)) <= 1):
                failures.append(f"seq {seq}: prob_win 越界")
            if result.get("validation", {}).get("outcome_ok") is False:
                failures.append(f"seq {seq}: outcome 未通过")
            hit += int(outcome.get("pred_outcome") == self.gold_outcome)

        distribution: dict[str, int] = {}
        for outcome in self.outcomes.values():
            label = outcome.get("pred_outcome")
            distribution[label] = distribution.get(label, 0) + 1

        self.results["phases"]["agent_b"] = {
            "frames": len(self.features),
            "gold_outcome": self.gold_outcome,
            "matched": hit,
            "accuracy": round(hit / len(self.features), 3),
            "pred_distribution": distribution,
            "failures": failures[:5],
            "latency_ms_avg": round(sum(latencies) / len(latencies), 1),
            "ms": round((time.perf_counter() - started) * 1000, 1),
        }
        assert not failures, f"Agent B 输出异常：{failures[:3]}"

    # -- 阶段 4：数据层报告（prediction_strategy） ------------------------
    def phase_report(self) -> None:
        started = time.perf_counter()
        failures = []
        sources: dict[str, int] = {}
        for row in self.features:
            seq = int(row["seq"])
            try:
                report = generate_prediction_strategy_report(self.snapshots[seq])
                validate_prediction_strategy_report(report)
                self.reports[seq] = report
                sources[report["strategy_source"]] = sources.get(report["strategy_source"], 0) + 1
            except Exception as exc:  # noqa: BLE001
                failures.append(f"seq {seq}: {type(exc).__name__}: {exc}")
        self.results["phases"]["report"] = {
            "frames": len(self.features),
            "valid": len(self.features) - len(failures),
            "strategy_source": sources,
            "failures": failures[:5],
            "ms": round((time.perf_counter() - started) * 1000, 1),
        }
        assert not failures, f"数据层报告校验失败：{failures[:3]}"

    # -- 阶段 5：PostgreSQL 落库 + 回读（只追加，带版本） ------------------
    def phase_database(self) -> None:
        started = time.perf_counter()
        ensure_database()
        events = {int(row["seq"]): row for row in self.features}
        with db_connection() as connection:
            connection.execute(
                """
                INSERT INTO public.opportunities (case_id, display_name, customer)
                VALUES (%s, %s, %s) ON CONFLICT (case_id) DO NOTHING
                """,
                (self.case_id, self.case_id, ""),
            )
            for row in self.features:
                save_event(connection, row)
            for seq, event in events.items():
                versioned_storage.save_analysis(
                    connection, event, self.snapshots[seq], self.reports[seq], self.judge_version
                )

        mismatch = []
        with db_connection() as connection:
            # 只断言「本次版本」写入的行数；库里其它版本/案例一律不动
            version_counts = {
                "risk_snapshots": connection.execute(
                    "SELECT count(*) FROM public.risk_snapshots WHERE case_id = %s AND judge_version = %s",
                    (self.case_id, self.judge_version),
                ).fetchone()[0],
                "outcome_predictions": connection.execute(
                    """
                    SELECT count(*) FROM public.outcome_predictions
                    WHERE snapshot_id IN (
                        SELECT snapshot_id FROM public.risk_snapshots
                        WHERE case_id = %s AND judge_version = %s
                    )
                    """,
                    (self.case_id, self.judge_version),
                ).fetchone()[0],
                "strategy_reports": connection.execute(
                    """
                    SELECT count(*) FROM public.strategy_reports
                    WHERE prediction_id IN (
                        SELECT prediction_id FROM public.outcome_predictions
                        WHERE snapshot_id IN (
                            SELECT snapshot_id FROM public.risk_snapshots
                            WHERE case_id = %s AND judge_version = %s
                        )
                    )
                    """,
                    (self.case_id, self.judge_version),
                ).fetchone()[0],
            }
            total_counts = {
                table: connection.execute(f"SELECT count(*) FROM public.{table}").fetchone()[0]
                for table in ("opportunities", "opportunity_events", "risk_snapshots", "outcome_predictions", "strategy_reports")
            }
            cases_in_db = [
                row[0] for row in connection.execute(
                    "SELECT case_id FROM public.opportunities ORDER BY case_id"
                ).fetchall()
            ]
            versions_in_case = versioned_storage.version_counts(connection, self.case_id)
            for seq in events:
                latest = versioned_storage.load_analysis(
                    connection, self.case_id, seq, self.judge_version
                )
                if latest is None:
                    mismatch.append(f"seq {seq}: 回读为空")
                    continue
                if latest["snapshot"] != self.snapshots[seq]:
                    mismatch.append(f"seq {seq}: 快照回读不一致")
                if latest["report"] != self.reports[seq]:
                    mismatch.append(f"seq {seq}: 报告回读不一致")

        self.results["phases"]["database"] = {
            "database": TARGET_DB,
            "judge_version": self.judge_version,
            "version_counts": version_counts,
            "total_counts": total_counts,
            "cases_in_db": cases_in_db,
            "versions_in_case": versions_in_case,
            "roundtrip_ok": len(events) - len(mismatch),
            "roundtrip_total": len(events),
            "mismatch": mismatch[:5],
            "ms": round((time.perf_counter() - started) * 1000, 1),
        }
        assert not mismatch, f"数据库回读不一致：{mismatch[:3]}"
        assert version_counts["risk_snapshots"] == len(events)
        assert version_counts["outcome_predictions"] == len(events)
        assert version_counts["strategy_reports"] == len(events)

    # -- 阶段 6：与冻结基线比对 ------------------------------------------
    def baseline_payload(self) -> dict:
        a = self.results["phases"]["agent_a"]
        b = self.results["phases"]["agent_b"]
        return {
            "frames": a["frames"],
            "per_class": {cat: {k: a["per_class"][cat][k] for k in ("tp", "fp", "fn")} for cat in CATEGORIES},
            "level_hit": a["level_hit"],
            "level_total": a["level_total"],
            "evidence_refs": a["evidence_refs"],
            "outcome_matched": b["matched"],
            "gold_outcome": b["gold_outcome"],
        }

    def phase_baseline(self) -> None:
        payload = self.baseline_payload()
        if not self.baseline_path.is_file():
            self.baseline_path.write_text(
                json.dumps({"case_id": self.case_id, "metrics": payload}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self.results["phases"]["baseline"] = {"created": True, "path": str(self.baseline_path)}
            return

        expected = json.loads(self.baseline_path.read_text(encoding="utf-8"))["metrics"]
        diff = {key: {"expected": expected.get(key), "actual": payload.get(key)}
                for key in payload if expected.get(key) != payload.get(key)}
        self.results["phases"]["baseline"] = {"created": False, "diff": diff, "matched": not diff}
        assert not diff, f"结果与冻结基线不一致：{diff}"

    # -- 汇总 -------------------------------------------------------------
    def run(self) -> dict:
        self.phase_features()
        self.phase_agent_a()
        self.phase_agent_b()
        self.phase_report()
        self.phase_database()
        self.phase_baseline()
        self.results["status"] = "PASS"
        self.results["generated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        return self.results

    def render_markdown(self) -> str:
        r = self.results
        a = r["phases"]["agent_a"]
        b = r["phases"]["agent_b"]
        d = r["phases"]["database"]
        rows = "\n".join(
            f"| {cat} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} | {m['tp']}/{m['fp']}/{m['fn']} |"
            for cat, m in a["per_class"].items()
        )
        return f"""# {self.case_id} 端到端测试报告

- 用例：`{self.case_id}`（{len(self.features)} 条拜访，来自官方训练集）
- 模式：{"进程内（--offline）" if r["offline"] else "HTTP 真实服务"}
- 时间：{r.get("generated_at")}
- 结论：**{r.get("status")}**

## 1. 数据契约
- features：{r["phases"]["features"]["valid"]}/{r["phases"]["features"]["total"]} 通过 `feature.schema.json`

## 2. Agent A 风险快照
- 快照：{a["frames"]}/{a["frames"]} 通过 `risk.schema.json`，平均 {a["latency_ms_avg"]} ms/帧
- 证据引用：{a["evidence_refs"]} 条，越界/不可回溯 0 条
- macro-F1（五类）：**{a["macro_f1"]}**；有金标阳性类别（{", ".join(a["active_categories"])}）：**{a["macro_f1_active"]}**
- 等级一致率：{a["level_accuracy"]}（{a["level_hit"]}/{a["level_total"]}）

| 类别 | P | R | F1 | tp/fp/fn |
| --- | ---: | ---: | ---: | --- |
{rows}

## 3. Agent B 结局
- 金标结局：{b["gold_outcome"]}，逐帧一致：{b["matched"]}/{b["frames"]}（{b["accuracy"]}）
- 预测分布：{json.dumps(b["pred_distribution"], ensure_ascii=False)}
- 平均 {b["latency_ms_avg"]} ms/帧

## 4. 数据层报告
- {r["phases"]["report"]["valid"]}/{r["phases"]["report"]["frames"]} 通过 `prediction_strategy.schema.json`
- 策略来源：{json.dumps(r["phases"]["report"]["strategy_source"], ensure_ascii=False)}

## 5. PostgreSQL 落库与回读（只追加，带版本）
- 目标库：`{d["database"]}`，本次版本：`{d["judge_version"]}`
- 本版本行数：{json.dumps(d["version_counts"], ensure_ascii=False)}
- 本案例各版本：{json.dumps(d["versions_in_case"], ensure_ascii=False)}
- 库内总计：{json.dumps(d["total_counts"], ensure_ascii=False)}（案例：{", ".join(d["cases_in_db"])}）
- 回读一致：{d["roundtrip_ok"]}/{d["roundtrip_total"]}

## 6. 冻结基线
- {("首次运行，已写入 " + r["phases"]["baseline"].get("path", "")) if r["phases"]["baseline"].get("created") else ("与基线一致" if r["phases"]["baseline"].get("matched") else json.dumps(r["phases"]["baseline"].get("diff"), ensure_ascii=False))}
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="case_01", help="训练集案例编号，如 case_01 / case_09")
    parser.add_argument("--offline", action="store_true", help="不依赖 Agent A/B 服务，进程内执行")
    parser.add_argument("--json", action="store_true", help="只打印 JSON")
    args = parser.parse_args()

    case = CaseE2E(args.case, offline=args.offline)
    try:
        result = case.run()
    except AssertionError as exc:
        result = dict(case.results, status="FAIL", error=str(exc))
        case.out_dir.mkdir(parents=True, exist_ok=True)
        (case.out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        print(f"\n❌ FAIL: {exc}")
        return 1

    case.out_dir.mkdir(parents=True, exist_ok=True)
    (case.out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    report = case.render_markdown()
    (case.out_dir / "report.md").write_text(report, encoding="utf-8")

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(report)
        print(f"报告：{case.out_dir / 'report.md'}")
        print(f"明细：{case.out_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

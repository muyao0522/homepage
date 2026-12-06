#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_agent_a_full.py
====================
Agent A 全量测试脚本：训练集 + 学生测试集。

生产判定链路：
    candidates_for_case()   # hybrid：decision/budget/timeline 常判 + competition/relationship 候选
    judge_case()            # risk_core 判定 + schema 解析 + 并发
    carry_forward()         # 非候选帧状态结转

每个 seq 输出 RiskSnapshot JSONL；训练集计算官方 present 口径 P/R/F1
和三分类准确率，测试集无金标，只做 schema / seq / context 校验。

用法：
    cd agentA
    python3 src/risk_core/test_agent_a_full.py --mock
    python3 src/risk_core/test_agent_a_full.py
    python3 src/risk_core/test_agent_a_full.py --split test
    python3 src/risk_core/test_agent_a_full.py --only case_06
    python3 src/risk_core/test_agent_a_full.py --reuse
    python3 src/risk_core/test_agent_a_full.py --cache-stats
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]          # agentA/
REPO = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.common.schema_check import SchemaError, validate  # noqa: E402
from src.risk_core import agent_judge as aj  # noqa: E402

CATS = aj.CATEGORIES
PKG = REPO / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2"
SPLITS = {"train": PKG / "01_训练集", "test": PKG / "02_学生测试集"}
SCHEMA_PATH = ROOT / "schemas" / "risk_snapshot.schema.json"
DEFAULT_WORKDIR = REPO / "test_runs_agent_a_full"
VALID_STATUS = {"present", "uncertain", "absent"}
VALID_LEVEL = {"low", "medium", "high", "critical"}


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def load_env_file(path: Path) -> None:
    """读取 .env；已存在的环境变量优先。"""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def read_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def discover(split: str, only: set[str]) -> list[tuple[str, Path]]:
    cases = []
    for features in sorted(SPLITS[split].glob("case_*/features.jsonl")):
        case_dir = features.parent
        if only and case_dir.name not in only:
            continue
        cases.append((split, case_dir))
    return cases


def load_gold(case_dir: Path) -> dict[tuple[str, int, str], str]:
    path = case_dir / "risk_labels.jsonl"
    if not path.is_file():
        return {}
    gold = {}
    for row in read_jsonl(path):
        case_id = str(row["case_id"])
        for category in CATS:
            gold[(case_id, int(row["seq"]), category)] = row["risks"][category]["status"]
    return gold


def evaluate(snapshots: list[dict], gold: dict[tuple[str, int, str], str]) -> dict[str, Any]:
    """官方 present 口径 P/R/F1 + 三分类准确率。"""
    if not gold:
        return {}
    by_key = {
        (str(s["case_id"]), int(s["seq"]), category): s["risks"][category]["status"]
        for s in snapshots
        for category in CATS
    }
    per: dict[str, Any] = {}
    f1s: list[float] = []
    accs: list[float] = []

    for category in CATS:
        tp = fp = fn = correct = total = 0
        for key, truth in gold.items():
            if key[2] != category:
                continue
            total += 1
            pred = by_key.get(key, "absent")
            if truth == "present" and pred == "present":
                tp += 1
            elif truth != "present" and pred == "present":
                fp += 1
            elif truth == "present" and pred != "present":
                fn += 1
            if pred == truth:
                correct += 1

        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        acc = correct / total if total else 0.0
        per[category] = {
            "P": round(precision, 3), "R": round(recall, 3),
            "F1": round(f1, 3), "acc": round(acc, 3),
            "tp": tp, "fp": fp, "fn": fn,
            "correct": correct, "total": total,
        }
        f1s.append(f1)
        accs.append(acc)

    per["macro_F1"] = round(sum(f1s) / len(CATS), 3)
    per["3class_acc"] = round(sum(accs) / len(CATS), 3)
    per["rows"] = sum(per[category]["total"] for category in CATS) // len(CATS)
    return per


def validate_snapshots(
    snapshots: list[dict],
    features: list[dict],
    schema: dict,
) -> list[str]:
    errors: list[str] = []
    if len(snapshots) != len(features):
        errors.append(f"snapshot 数 {len(snapshots)} != features {len(features)}")
    if [int(s["seq"]) for s in snapshots] != [int(r["seq"]) for r in features]:
        errors.append("seq 序列与 features 不一致")

    by_seq = {int(r["seq"]): r for r in features}
    for snapshot in snapshots:
        seq = int(snapshot["seq"])
        try:
            validate(snapshot, schema)
        except SchemaError as exc:
            errors.append(f"seq {seq}: schema 校验失败：{exc}")

        risks = snapshot.get("risks") or {}
        if set(risks) != set(CATS):
            errors.append(f"seq {seq}: risks 键不完整")
            continue

        stage = (snapshot.get("context") or {}).get("stage")
        if stage != by_seq[seq].get("stage_after"):
            errors.append(f"seq {seq}: context.stage 不一致")

        for category in CATS:
            risk = risks[category]
            if risk.get("status") not in VALID_STATUS:
                errors.append(f"seq {seq} {category}: status 非法")
            if risk.get("level") not in VALID_LEVEL:
                errors.append(f"seq {seq} {category}: level 非法")

        if len(errors) > 20:
            errors.append("……错误过多，已截断")
            break
    return errors


def write_snapshots(path: Path, snapshots: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for snapshot in snapshots:
            handle.write(json.dumps(snapshot, ensure_ascii=False) + "\n")


def run_case(split: str, case_dir: Path, workdir: Path, offline: bool) -> dict[str, Any]:
    case_id = case_dir.name
    out_path = workdir / split / case_id / "risk_predictions.jsonl"
    started = time.monotonic()

    candidates = aj.candidates_for_case(case_dir)
    result = aj.judge_case(case_dir, candidates, dry_run=offline)
    snapshots = result["snapshots"]
    write_snapshots(out_path, snapshots)

    features = read_jsonl(case_dir / "features.jsonl")
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return {
        "split": split,
        "case_id": case_id,
        "seqs": len(features),
        "calls": result.get("calls", 0),
        "elapsed": round(time.monotonic() - started, 2),
        "errors": validate_snapshots(snapshots, features, schema),
        "metrics": evaluate(snapshots, load_gold(case_dir)),
        "output": str(out_path),
    }


def run_reuse(split: str, case_dir: Path, workdir: Path) -> dict[str, Any]:
    case_id = case_dir.name
    out_path = workdir / split / case_id / "risk_predictions.jsonl"
    snapshots = read_jsonl(out_path)
    features = read_jsonl(case_dir / "features.jsonl")
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return {
        "split": split,
        "case_id": case_id,
        "seqs": len(snapshots),
        "calls": 0,
        "elapsed": 0,
        "errors": validate_snapshots(snapshots, features, schema),
        "metrics": evaluate(snapshots, load_gold(case_dir)),
        "output": str(out_path),
    }


def aggregate_metrics(results: list[dict[str, Any]], split: str) -> dict[str, Any]:
    """按 tp/fp/fn/correct/total 跨 case 汇总，不能按 (seq, category) 覆盖。"""
    counts = {
        category: {"tp": 0, "fp": 0, "fn": 0, "correct": 0, "total": 0}
        for category in CATS
    }
    for result in results:
        metrics = result.get("metrics") or {}
        if result["split"] != split or not metrics:
            continue
        for category in CATS:
            value = metrics[category]
            for key in ("tp", "fp", "fn", "correct", "total"):
                counts[category][key] += int(value.get(key, 0))

    per: dict[str, Any] = {}
    f1s: list[float] = []
    accs: list[float] = []
    for category in CATS:
        value = counts[category]
        tp, fp, fn = value["tp"], value["fp"], value["fn"]
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        acc = value["correct"] / value["total"] if value["total"] else 0.0
        per[category] = {
            "P": round(precision, 3), "R": round(recall, 3),
            "F1": round(f1, 3), "acc": round(acc, 3),
            "tp": tp, "fp": fp, "fn": fn,
            "correct": value["correct"], "total": value["total"],
        }
        f1s.append(f1)
        accs.append(acc)
    per["macro_F1"] = round(sum(f1s) / len(CATS), 3)
    per["3class_acc"] = round(sum(accs) / len(CATS), 3)
    per["rows"] = sum(counts[category]["total"] for category in CATS) // len(CATS)
    return per


def main() -> int:
    parser = argparse.ArgumentParser(description="Agent A 全量测试并提取 RiskSnapshot。")
    parser.add_argument("--split", choices=("train", "test", "all"), default="all")
    parser.add_argument("--workdir", type=Path, default=DEFAULT_WORKDIR)
    parser.add_argument("--only", help="逗号分隔的 case 名，例如 case_06,case_08")
    parser.add_argument(
        "--output",
        type=Path,
        help="可选：合并输出的 RiskSnapshot JSONL 路径；传目录时写到该目录下的 risk_predictions.jsonl",
    )
    parser.add_argument("--mock", action="store_true", help="不调用 API，走 judge_case 的 dry_run")
    parser.add_argument("--reuse", action="store_true", help="复用已有 risk_predictions.jsonl")
    parser.add_argument("--cache-stats", action="store_true", help="打印 DeepSeek 缓存命中")
    parser.add_argument("--candidate-mode", choices=("hybrid", "full", "router"),
                        help="覆盖 JUDGE_CANDIDATE_MODE（默认 hybrid）")
    parser.add_argument("--concurrency", type=int,
                        help="覆盖 JUDGE_CONCURRENCY（默认 5；1 为串行）")
    args = parser.parse_args()

    if args.candidate_mode:
        os.environ["JUDGE_CANDIDATE_MODE"] = args.candidate_mode
    if args.concurrency is not None:
        os.environ["JUDGE_CONCURRENCY"] = str(max(1, args.concurrency))
    if args.cache_stats:
        os.environ["CACHE_STATS"] = "1"
    if not args.mock:
        load_env_file(REPO / ".env")
        load_env_file(ROOT / ".env")

    only = {x.strip() for x in (args.only or "").split(",") if x.strip()}
    splits = ("train", "test") if args.split == "all" else (args.split,)
    cases = [case for split in splits for case in discover(split, only)]
    if not cases:
        log("没有找到可测试的 case")
        return 2

    log(f"数据集：{PKG}")
    log(f"split：{args.split}；case 数：{len(cases)}；模式："
        f"{'mock' if args.mock else '真实 API'}；候选：{aj.candidate_mode()}；"
        f"并发：{os.getenv('JUDGE_CONCURRENCY', '5')}")

    results: list[dict[str, Any]] = []
    for index, (split, case_dir) in enumerate(cases, 1):
        case_id = case_dir.name
        out_path = args.workdir / split / case_id / "risk_predictions.jsonl"
        log(f"[{index}/{len(cases)}] {split}/{case_id}")

        try:
            if args.reuse:
                if not out_path.is_file():
                    raise FileNotFoundError(f"没有可复用的结果：{out_path}")
                result = run_reuse(split, case_dir, args.workdir)
                log("    复用已有结果")
            else:
                result = run_case(split, case_dir, args.workdir, args.mock)
        except Exception as exc:  # noqa: BLE001
            log(f"    失败：{type(exc).__name__}: {exc}")
            result = {
                "split": split, "case_id": case_id, "seqs": 0,
                "calls": 0, "elapsed": 0,
                "errors": [f"{type(exc).__name__}: {exc}"],
                "metrics": {}, "output": str(out_path),
            }

        status = "PASS" if not result["errors"] else "FAIL"
        log(f"    {status}，{result['seqs']} seqs，{result['calls']} 次调用，"
            f"{result['elapsed']}s")
        if result["metrics"]:
            metrics = result["metrics"]
            log(f"    macro_F1={metrics['macro_F1']}  3class_acc={metrics['3class_acc']}")
            for category in CATS:
                value = metrics[category]
                log(f"    {category:16s} P={value['P']:.3f} R={value['R']:.3f} "
                    f"F1={value['F1']:.3f} acc={value['acc']:.3f}")
        for error in result["errors"][:5]:
            log(f"    ✗ {error}")
        results.append(result)

    train_metrics = aggregate_metrics(results, "train")
    args.workdir.mkdir(parents=True, exist_ok=True)

    combined_output = None
    if args.output:
        combined_output = (
            args.output
            if args.output.suffix.lower() == ".jsonl"
            else args.output / "risk_predictions.jsonl"
        )
        combined_output.parent.mkdir(parents=True, exist_ok=True)
        written = 0
        with combined_output.open("w", encoding="utf-8") as target:
            for result in results:
                case_output = Path(result["output"])
                if not case_output.is_file():
                    continue
                text = case_output.read_text(encoding="utf-8")
                target.write(text)
                written += sum(1 for line in text.splitlines() if line.strip())
        log(f"合并写出：{combined_output}（{written} 条）")
    summary = {
        "split": args.split,
        "mock": args.mock,
        "candidate_mode": aj.candidate_mode(),
        "concurrency": int(os.getenv("JUDGE_CONCURRENCY", "5")),
        "calibrate": os.getenv("JUDGE_CALIBRATE", "0") == "1",
        "cases": results,
        "passed": sum(1 for r in results if not r["errors"]),
        "failed": sum(1 for r in results if r["errors"]),
        "train_metrics": train_metrics,
        "combined_output": str(combined_output) if combined_output else None,
    }
    summary_path = args.workdir / "summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n===== 汇总 =====")
    print(f"{'split':<8}{'case':<12}{'seqs':>6}{'calls':>8}{'macroF1':>10}{'3class':>8}  结果")
    for result in results:
        metrics = result["metrics"]
        print(f"{result['split']:<8}{result['case_id']:<12}{result['seqs']:>6}"
              f"{result['calls']:>8}{metrics.get('macro_F1', 0):>10}"
              f"{metrics.get('3class_acc', 0):>8}  "
              f"{'PASS' if not result['errors'] else 'FAIL'}")
    if train_metrics:
        print(f"\n训练集汇总：macro_F1={train_metrics['macro_F1']}  "
              f"3class_acc={train_metrics['3class_acc']}  rows={train_metrics['rows']}")
    print(f"\n通过：{summary['passed']}/{len(results)}")
    print(f"汇总：{summary_path}")
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

# -*- coding: utf-8 -*-
"""统一评测基座：风险准确率、等级、早期识别、结局准确率。

用法：
    python benchmarks/benchmark.py            # 用 runs/v9_case_*.jsonl 的既有输出
    python benchmarks/benchmark.py --run      # 重新跑 Agent A（慢，需 Key）
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agentA"))
sys.path.insert(0, str(ROOT / "agentB" / "agentb" / "src"))

DATA = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
RUNS = ROOT / "runs"
CATS = ["budget", "decision_chain", "competition", "timeline", "relationship"]
STAGE_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def load_gold(case: str):
    risks = {}
    for line in (DATA / case / "risk_labels.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        risks[int(row["seq"])] = row["risks"]
    outcome = json.loads(
        (DATA / case / "outcome_labels.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )["final_outcome"]
    return risks, outcome


def load_features(case: str):
    rows = {}
    for line in (DATA / case / "features.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        rows[int(row["seq"])] = row
    return rows


def frame_text(row: dict) -> str:
    return json.dumps(row, ensure_ascii=False)


def gold_level(risks: dict) -> str:
    return next((item["level"] for item in risks.values() if item["status"] != "absent"), "low")


def pred_level(risks: dict) -> str:
    return next((item["level"] for item in risks.values() if item["status"] != "absent"), "low")


def load_snapshots(case: str, run: bool, source_dir: Path):
    if run:
        from src.risk_core.agent_judge import candidates_for_case, judge_case

        case_dir = DATA / case
        result = judge_case(case_dir, candidates_for_case(case_dir))
        return {int(s["seq"]): s for s in result["snapshots"]}
    path = source_dir / f"{case}.jsonl"
    return {
        int(row["seq"]): row
        for row in (
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true", help="重新跑 Agent A")
    parser.add_argument("--dir", default=str(RUNS / "current"), help="离线快照目录")
    parser.add_argument("--json", default="", help="把结果写入 JSON")
    args = parser.parse_args()
    source_dir = Path(args.dir)

    if args.run:
        cfg = json.loads((ROOT / "runtime" / "model_config.json").read_text(encoding="utf-8"))
        os.environ.setdefault("DEEPSEEK_API_KEY", cfg.get("apiKey", ""))
        os.environ.setdefault("DEEPSEEK_BASE_URL", cfg.get("baseUrl", "https://api.deepseek.com"))
        os.environ.setdefault("DEEPSEEK_MODEL", cfg.get("model", "deepseek-chat"))
    os.environ.setdefault("OUTCOME_MODE", "rule")

    from agent_b.outcome import predict_outcome

    cases = sorted(path.name for path in DATA.glob("case_*"))
    tp = fp = fn = 0
    per_class = {cat: {"tp": 0, "fp": 0, "fn": 0} for cat in CATS}
    level_hit = level_total = 0
    outcome_hit = outcome_total = 0
    onset_lags = defaultdict(list)
    premature = defaultdict(lambda: {"early_present": 0, "early_frames": 0})
    evidence_frames = evidence_ok = 0
    early_uncertain = early_absent = 0
    case_rows = []

    for case in cases:
        gold, gold_outcome = load_gold(case)
        features = load_features(case)
        snaps = load_snapshots(case, args.run, source_dir)
        # 证据可能引用更早的帧，按 seq 累积原文
        corpus = {}
        buffer = ""
        for seq in sorted(features):
            buffer += " " + frame_text(features[seq])
            corpus[seq] = buffer
        case_tp = case_fp = case_fn = 0
        case_out_hit = 0
        case_level_hit = 0

        for seq, gold_risks in gold.items():
            snap = snaps.get(seq)
            if snap is None:
                continue
            text = corpus[seq]
            for cat in CATS:
                g = gold_risks[cat]["status"] == "present"
                p = snap["risks"][cat]["status"] == "present"
                if p and g:
                    tp += 1
                    case_tp += 1
                    per_class[cat]["tp"] += 1
                elif p:
                    fp += 1
                    case_fp += 1
                    per_class[cat]["fp"] += 1
                elif g:
                    fn += 1
                    case_fn += 1
                    per_class[cat]["fn"] += 1

                if p:
                    quote = (snap["risks"][cat].get("evidence") or [{}])[0].get("quote", "")
                    evidence_frames += 1
                    if quote and quote in text:
                        evidence_ok += 1

            level_hit += pred_level(snap["risks"]) == gold_level(gold_risks)
            level_total += 1
            case_level_hit += pred_level(snap["risks"]) == gold_level(gold_risks)

            prediction = predict_outcome(snap)["pred_outcome"]
            outcome_total += 1
            if prediction == gold_outcome:
                outcome_hit += 1
                case_out_hit += 1

        # 早期识别：起点延迟 + 金标起点前的早报
        for cat in CATS:
            gold_seq = next(
                (seq for seq in sorted(gold) if gold[seq][cat]["status"] == "present"), None
            )
            pred_seq = next(
                (
                    seq
                    for seq in sorted(snaps)
                    if snaps[seq]["risks"][cat]["status"] == "present"
                ),
                None,
            )
            if gold_seq is not None and pred_seq is not None:
                onset_lags[cat].append(pred_seq - gold_seq)
            if gold_seq is not None:
                early = [seq for seq in sorted(gold) if seq < gold_seq]
                hits = [
                    seq
                    for seq in early
                    if snaps.get(seq, {}).get("risks", {}).get(cat, {}).get("status") == "present"
                ]
                premature[cat]["early_present"] += len(hits)
                premature[cat]["early_frames"] += len(early)
                if early:
                    early_absent += sum(
                        1
                        for seq in early
                        if snaps.get(seq, {}).get("risks", {}).get(cat, {}).get("status")
                        == "uncertain"
                    )

        case_rows.append(
            {
                "case": case,
                "risk_tp": case_tp,
                "risk_fp": case_fp,
                "risk_fn": case_fn,
                "level_acc": round(case_level_hit / len(gold), 3),
                "outcome_acc": round(case_out_hit / len(gold), 3),
            }
        )

    def prf(tp_, fp_, fn_):
        p = tp_ / (tp_ + fp_) if tp_ + fp_ else 0
        r = tp_ / (tp_ + fn_) if tp_ + fn_ else 0
        f = 2 * p * r / (p + r) if p + r else 0
        return round(p, 3), round(r, 3), round(f, 3)

    print("=== 风险（present-only）===")
    f1s = []
    supported = []
    for cat in CATS:
        item = per_class[cat]
        p, r, f = prf(item["tp"], item["fp"], item["fn"])
        f1s.append(f)
        support = item["tp"] + item["fn"]
        if support:
            supported.append(f)
        print(f"{cat:15s} P={p:.3f} R={r:.3f} F1={f:.3f}  TP={item['tp']} FP={item['fp']} FN={item['fn']}")
    print(f"macro(五类)={sum(f1s)/5:.3f}   macro(有支持类)={sum(supported)/len(supported):.3f}")

    print("\n=== 等级 / 结局 ===")
    print(f"等级帧级准确率: {level_hit/level_total:.3f}")
    print(f"结局准确率: {outcome_hit/outcome_total:.3f}")

    print("\n=== 早期识别 ===")
    for cat in CATS:
        lags = onset_lags[cat]
        prem = premature[cat]
        rate = prem["early_present"] / prem["early_frames"] if prem["early_frames"] else 0
        median = sorted(lags)[len(lags) // 2] if lags else None
        print(
            f"{cat:15s} 起点延迟中位数={median} 早报={prem['early_present']}/{prem['early_frames']}"
            f" ({rate:.1%})"
        )
    print(f"证据支撑率: {evidence_ok/evidence_frames:.3f} ({evidence_ok}/{evidence_frames})")

    print("\n=== 分案例 ===")
    for row in case_rows:
        print(
            f"{row['case']}: risk TP/FP/FN={row['risk_tp']}/{row['risk_fp']}/{row['risk_fn']}"
            f" 等级={row['level_acc']} 结局={row['outcome_acc']}"
        )

    if args.json:
        Path(args.json).write_text(
            json.dumps(
                {
                    "per_class": per_class,
                    "level_acc": round(level_hit / level_total, 3),
                    "outcome_acc": round(outcome_hit / outcome_total, 3),
                    "cases": case_rows,
                    "onset_lags": {k: v for k, v in onset_lags.items()},
                    "premature": {k: dict(v) for k, v in premature.items()},
                    "evidence_support": round(evidence_ok / evidence_frames, 3),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""用金标 risk_labels.jsonl 作为 Agent A 输出，全量测 Agent B 结局预测。

  agentB\\agentb\\.venv\\Scripts\\python.exe agentA\\tools\\eval_agentb_gold_full.py
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agentB" / "agentb" / "src"))

from agent_b.outcome import predict_outcome  # noqa: E402

DATA = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
CATS = ["budget", "decision_chain", "competition", "timeline", "relationship"]
OUTCOMES = ["赢单", "丢单", "停滞", "暂停", "延期"]


def load_case(case_dir: Path):
    feats = [json.loads(l) for l in (case_dir / "features.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    risks = [json.loads(l) for l in (case_dir / "risk_labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    outs = [json.loads(l) for l in (case_dir / "outcome_labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    return feats, risks, outs


def build_snapshot(frame: dict, label: dict) -> dict:
    risks = {}
    for cat in CATS:
        item = label["risks"][cat]
        risks[cat] = {
            "status": item["status"],
            "level": item["level"],
            "claim": "（金标）",
            "evidence": item.get("evidence") or [],
            "gaps": item.get("gaps") or [],
        }
    return {
        "case_id": frame["case_id"],
        "seq": frame["seq"],
        "context": {"stage": frame.get("stage_after"), "cadence": frame.get("cadence", {})},
        "risks": risks,
    }


def macro_f1(pairs: list[tuple[str, str]]) -> float:
    f1s = []
    for cls in OUTCOMES:
        tp = sum(1 for t, p in pairs if t == cls and p == cls)
        fp = sum(1 for t, p in pairs if t != cls and p == cls)
        fn = sum(1 for t, p in pairs if t == cls and p != cls)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1s.append(2 * prec * rec / (prec + rec) if prec + rec else 0.0)
    return sum(f1s) / len(f1s)


def main() -> None:
    os.environ["OUTCOME_MODE"] = "rule"
    pairs: list[tuple[str, str]] = []
    per_case = []
    confusion = Counter()

    for case_dir in sorted(DATA.glob("case_*")):
        feats, risks, outs = load_case(case_dir)
        gold = outs[0]["final_outcome"]
        preds = []
        for frame, label in zip(feats, risks):
            snap = build_snapshot(frame, label)
            pred = predict_outcome(snap)["pred_outcome"]
            preds.append(pred)
            pairs.append((gold, pred))
            confusion[(gold, pred)] += 1
        hit = sum(1 for p in preds if p == gold)
        first_hit = next((i + 1 for i, p in enumerate(preds) if p == gold), None)
        per_case.append({
            "case": case_dir.name, "gold": gold, "frames": len(preds),
            "accuracy": hit / len(preds), "first_hit_seq": first_hit,
            "pred_dist": dict(Counter(preds)),
        })

    acc = sum(1 for t, p in pairs if t == p) / len(pairs)
    print(f"样本：{len(pairs)} 帧（6 案）")
    print(f"总体准确率: {acc:.3f}  macro F1: {macro_f1(pairs):.3f}\n")
    print(f"{'案例':8s}{'金标':5s}{'帧':>4s}{'准确率':>8s}{'首次命中':>9s}  预测分布")
    for r in per_case:
        print(f"{r['case']:8s}{r['gold']:5s}{r['frames']:>4d}{r['accuracy']:>8.3f}"
              f"{str(r['first_hit_seq']):>9s}  {r['pred_dist']}")

    # 末帧准确率 + 分段准确率 + 结论切换次数
    last_ok = 0
    for case_dir in sorted(DATA.glob("case_*")):
        feats, risks, outs = load_case(case_dir)
        gold = outs[0]["final_outcome"]
        snap = build_snapshot(feats[-1], risks[-1])
        last_ok += int(predict_outcome(snap)["pred_outcome"] == gold)
    print(f"\n末帧 6 案准确率: {last_ok}/6")

    print("\n分段准确率（每案按 1/4 切）：")
    for q in range(4):
        sub = []
        for case_dir in sorted(DATA.glob("case_*")):
            feats, risks, outs = load_case(case_dir)
            gold = outs[0]["final_outcome"]
            n = len(feats)
            lo, hi = q * n // 4, (q + 1) * n // 4
            for frame, label in zip(feats[lo:hi], risks[lo:hi]):
                sub.append((gold, predict_outcome(build_snapshot(frame, label))["pred_outcome"]))
        print(f"  第 {q+1}/4 段: {sum(1 for t, p in sub if t == p) / len(sub):.3f}（{len(sub)} 帧）")


    print("\n混淆矩阵（行=金标，列=预测）：")
    header = "".join(f"{c:>6s}" for c in OUTCOMES)
    print(f"{'':8s}{header}")
    for g in OUTCOMES:
        row = "".join(f"{confusion[(g, p)]:>6d}" for p in OUTCOMES)
        print(f"{g:8s}{row}")

    out = ROOT / "runs" / "agentb_gold_full.json"
    out.write_text(json.dumps({"accuracy": acc, "macro_f1": macro_f1(pairs),
                               "per_case": per_case,
                               "confusion": {f"{g}->{p}": n for (g, p), n in confusion.items()}},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n明细 -> {out}")


if __name__ == "__main__":
    main()

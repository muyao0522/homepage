# -*- coding: utf-8 -*-
"""归因：结局准确率下降，是 status 错了还是 level 没区分度？

四种组合（354 帧）：
  G+G 金标 status + 金标 level
  G+M 金标 status + level 全 medium
  P+G 预测 status + 金标 level
  P+M 预测 status + level 全 medium
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agentA" / "kernel"))
sys.path.insert(0, str(ROOT / "agentB" / "agentb" / "src"))
import risk_judge  # noqa: E402
from agent_b.outcome import predict_outcome  # noqa: E402

DATA = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
CATS = ["budget", "decision_chain", "competition", "timeline", "relationship"]
os.environ["OUTCOME_MODE"] = "rule"


def load_case(case_dir: Path):
    feats = [json.loads(l) for l in (case_dir / "features.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    labels = [json.loads(l) for l in (case_dir / "risk_labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    gold_out = json.loads((case_dir / "outcome_labels.jsonl").read_text(encoding="utf-8").splitlines()[0])["final_outcome"]
    pred = {int(s["seq"]): s for s in risk_judge.judge_file(case_dir)}
    return feats, labels, gold_out, pred


def make_snapshot(frame, gold_risks, pred_risks, status_src: str, level_src: str):
    risks = {}
    for cat in CATS:
        st = (gold_risks[cat]["status"] if status_src == "G" else pred_risks[cat]["status"])
        lv = (gold_risks[cat]["level"] if level_src == "G" else "medium")
        if st == "absent":
            lv = "low"
        src = gold_risks[cat] if status_src == "G" else pred_risks[cat]
        risks[cat] = {
            "status": st, "level": lv, "claim": "",
            "evidence": src.get("evidence") or [], "gaps": src.get("gaps") or [],
        }
    return {
        "case_id": frame["case_id"], "seq": frame["seq"],
        "context": {"stage": frame.get("stage_after"), "cadence": frame.get("cadence", {})},
        "risks": risks,
    }


def main() -> None:
    combos = [("GG", "G", "G"), ("GM", "G", "M"), ("PG", "P", "G"), ("PM", "P", "M")]
    acc = {c[0]: 0 for c in combos}
    total = 0
    for case_dir in sorted(DATA.glob("case_*")):
        feats, labels, gold_out, pred = load_case(case_dir)
        for frame, lab in zip(feats, labels):
            seq = int(frame["seq"])
            if seq not in pred:
                continue
            total += 1
            for key, s_src, l_src in combos:
                snap = make_snapshot(frame, lab["risks"], pred[seq]["risks"], s_src, l_src)
                r = predict_outcome(snap)
                acc[key] += int(r["pred_outcome"] == gold_out)
    print(f"样本：{total} 帧")
    for key, label in (("GG", "金标 status + 金标 level"), ("GM", "金标 status + level 全 medium"),
                       ("PG", "预测 status + 金标 level"), ("PM", "预测 status + level 全 medium")):
        print(f"  {label:32s} {acc[key]:>4d}/{total} = {acc[key] / total:.3f}")


if __name__ == "__main__":
    main()


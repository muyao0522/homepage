# -*- coding: utf-8 -*-
"""诊断：把金标风险直接喂给打分器，看上游误差占多少。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agentB" / "agentb" / "src"))
from agent_b.outcome import predict_outcome  # noqa: E402

DATA = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
os.environ["OUTCOME_MODE"] = "rule"

for case_dir in sorted(DATA.glob("case_*")):
    feats = [json.loads(l) for l in (case_dir / "features.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    labels = [json.loads(l) for l in (case_dir / "risk_labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    gold_out = json.loads((case_dir / "outcome_labels.jsonl").read_text(encoding="utf-8").splitlines()[0])["final_outcome"]
    row = labels[-1]
    ctx_row = feats[-1]
    risks = {}
    for cat, item in row["risks"].items():
        risks[cat] = {
            "status": item["status"],
            "level": item["level"],
            "claim": "（金标）",
            "evidence": item.get("evidence") or [],
            "gaps": item.get("gaps") or [],
        }
    snap = {
        "case_id": row["case_id"], "seq": row["seq"],
        "context": {"stage": ctx_row.get("stage_after"), "cadence": ctx_row.get("cadence", {})},
        "risks": risks,
    }
    r = predict_outcome(snap)
    print(f"{snap['case_id']} seq{snap['seq']:>3} 金标={gold_out} 规则={r['pred_outcome']} "
          f"prob={r['prob_win']} scores={r['score_breakdown']}")

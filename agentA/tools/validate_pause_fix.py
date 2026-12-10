# -*- coding: utf-8 -*-
"""验证“暂停”修复：stall 证据 → 等级 high/critical + B 的 pause 加分。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agentA"))
sys.path.insert(0, str(ROOT / "agentB" / "agentb" / "src"))

from src.risk_core.level_rule import apply_frame_levels  # noqa: E402
from agent_b.outcome import predict_outcome  # noqa: E402

DATA = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
RUNS = ROOT / "runs"


def main() -> None:
    os.environ["OUTCOME_MODE"] = "rule"
    total = hit = 0
    for case_dir in sorted(DATA.glob("case_*")):
        case = case_dir.name
        snaps = [json.loads(l) for l in (RUNS / f"v9_{case}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        gold_out = json.loads((case_dir / "outcome_labels.jsonl").read_text(encoding="utf-8").splitlines()[0])["final_outcome"]
        apply_frame_levels(snaps, len(snaps))
        h = 0
        for snap in snaps:
            h += predict_outcome(snap)["pred_outcome"] == gold_out
        total += len(snaps)
        hit += h
        print(f"{case}: {gold_out}  acc={h/len(snaps):.3f}")
    print(f"\n总准确率: {hit}/{total} = {hit/total:.3f}")


if __name__ == "__main__":
    main()

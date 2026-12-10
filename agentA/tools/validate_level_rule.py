# -*- coding: utf-8 -*-
"""离线验证 onset-aware 等级规则：套在 comp_* 输出上，测等级准确率与 End-to-end。"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agentA"))
sys.path.insert(0, str(ROOT / "agentB" / "agentb" / "src"))

from src.risk_core.level_rule import apply_frame_levels  # noqa: E402
from agent_b.outcome import predict_outcome  # noqa: E402

DATA = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
RUNS = ROOT / "runs"
CATS = ["budget", "decision_chain", "competition", "timeline", "relationship"]
ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def gold_frame_level(risks):
    return next((v["level"] for v in risks.values() if v["status"] != "absent"), "low")


def main() -> None:
    os.environ["OUTCOME_MODE"] = "rule"
    ok = model_ok = total = e2e = e2e_total = 0
    conf = Counter()
    for case_dir in sorted(DATA.glob("case_*")):
        case = case_dir.name
        gold = {int(r["seq"]): r["risks"] for r in (json.loads(l) for l in (case_dir / "risk_labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())}
        snaps = [json.loads(l) for l in (RUNS / f"comp_{case}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        out = json.loads((case_dir / "outcome_labels.jsonl").read_text(encoding="utf-8").splitlines()[0])["final_outcome"]
        # 模型原始等级（帧内最高）
        for snap in snaps:
            levels = [v["level"] for v in snap["risks"].values() if v["status"] != "absent"]
            ml = max(levels, key=lambda x: ORDER.get(x, 0)) if levels else "low"
            g = gold_frame_level(gold[int(snap["seq"])])
            total += 1
            model_ok += ml == g
        apply_frame_levels(snaps, len(snaps))
        for snap in snaps:
            g = gold_frame_level(gold[int(snap["seq"])])
            level = next((v["level"] for v in snap["risks"].values() if v["status"] != "absent"), "low")
            ok += level == g
            conf[(g, level)] += 1
        hit = sum(1 for snap in snaps if predict_outcome(snap)["pred_outcome"] == out)
        e2e += hit
        e2e_total += len(snaps)
        print(f"{case}: 等级命中 {sum(1 for s in snaps if next((v['level'] for v in s['risks'].values() if v['status'] != 'absent'), 'low') == gold_frame_level(gold[int(s['seq'])]))}/{len(snaps)}  结局 {hit}/{len(snaps)}")

    print(f"\n帧级等级准确率：规则={ok/total:.3f}  模型={model_ok/total:.3f}")
    print("\n规则 vs 金标：")
    for g in ("low", "medium", "high", "critical"):
        print(f"  {g:9s}" + "".join(f"{conf[(g, p)]:>7d}" for p in ("low", "medium", "high", "critical")))
    print(f"\nEnd-to-end（规则等级）= {e2e/e2e_total:.3f}")


if __name__ == "__main__":
    main()

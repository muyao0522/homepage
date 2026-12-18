# -*- coding: utf-8 -*-
"""判定层 CLI：hybrid 候选 → 逐帧 Agent → schema JSONL → 可选评测。

    cd agentA
    python -m src.run_judge_agent --case "..\\测试数据\\...\\case_09" --dry-run
    python -m src.run_judge_agent --case ... --eval          # 有金标时算 P/R/F1
    python -m src.run_judge_agent --case ... --candidate-mode full   # 五类全判
    python -m src.run_judge_agent --case ... --candidate-mode router # 严格候选
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.judge.agent_judge import CATEGORIES, candidates_for_case, judge_case  # noqa: E402

CN = {"budget": "预算", "decision_chain": "决策链", "competition": "竞争",
      "timeline": "时间进度", "relationship": "客户关系"}


def load_gold(case_dir: Path) -> Dict[int, Dict[str, Any]]:
    p = case_dir / "risk_labels.jsonl"
    if not p.exists():
        return {}
    return {int(r["seq"]): r["risks"]
            for r in (json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip())}


def evaluate(snapshots: List[Dict[str, Any]], gold: Dict[int, Dict[str, Any]]) -> Dict[str, Any]:
    per = {c: {"tp": 0, "fp": 0, "fn": 0} for c in CATEGORIES}
    for snap in snapshots:
        g = gold.get(int(snap["seq"]), {})
        for cat in CATEGORIES:
            p = snap["risks"][cat]["status"] == "present"
            r = (g.get(cat) or {}).get("status") == "present"
            if p and r:
                per[cat]["tp"] += 1
            elif p:
                per[cat]["fp"] += 1
            elif r:
                per[cat]["fn"] += 1
    out = {}
    for cat, v in per.items():
        tp, fp, fn = v["tp"], v["fp"], v["fn"]
        pp = tp / (tp + fp) if tp + fp else 0.0
        rr = tp / (tp + fn) if tp + fn else 0.0
        out[cat] = {"P": round(pp, 3), "R": round(rr, 3),
                    "F1": round(2 * pp * rr / (pp + rr), 3) if pp + rr else 0.0,
                    "tp": tp, "fp": fp, "fn": fn}
    out["macro_F1"] = round(sum(v["F1"] for k, v in out.items() if k in CATEGORIES) / len(CATEGORIES), 3)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--eval", action="store_true")
    ap.add_argument("--no-classify", action="store_true", help="不启用分类候选，五类全判（对照）")
    ap.add_argument("--candidate-mode", choices=("hybrid", "full", "router"),
                    help="hybrid=核心两类+候选（默认）；full=五类全判；router=严格候选")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    case_dir = Path(args.case)
    if args.candidate_mode:
        os.environ["JUDGE_CANDIDATE_MODE"] = args.candidate_mode
    if args.no_classify:
        from src.memory.loader import load_case

        frames, _ = load_case(case_dir)
        cands = {f.seq: set(CATEGORIES) for f in frames}
    else:
        cands = candidates_for_case(case_dir)

    active = sum(len(v) for v in cands.values())
    print(f"候选：{active} 个类别·帧（{sum(1 for v in cands.values() if v)} 帧有候选）")

    res = judge_case(case_dir, cands, dry_run=args.dry_run, verbose=args.verbose)
    snaps = res["snapshots"]
    print(f"判定完成：{len(snaps)} 帧，模型调用 {res['calls']} 次，模型 {res['model']}")

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as fh:
            for snap in snaps:
                fh.write(json.dumps(snap, ensure_ascii=False) + "\n")
        print(f"写出 {out}")

    if args.eval:
        gold = load_gold(case_dir)
        if not gold:
            print("该案例没有 risk_labels.jsonl，跳过评测")
            return
        m = evaluate(snaps, gold)
        print(f"{'类别':14s}{'P':>7s}{'R':>7s}{'F1':>7s}{'tp/fp/fn':>14s}")
        for cat in CATEGORIES:
            v = m[cat]
            print(f"{CN[cat]:14s}{v['P']:>7.3f}{v['R']:>7.3f}{v['F1']:>7.3f}{v['tp']:>7d}/{v['fp']:>3d}/{v['fn']:>3d}")
        print(f"{'macro_F1':14s}{'':>7s}{'':>7s}{m['macro_F1']:>7.3f}")


if __name__ == "__main__":
    main()

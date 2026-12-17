# -*- coding: utf-8 -*-
"""端到端 v1：读数据 → 记忆 → 判定内核 → 校验 → 提交文件。

用法：
    python "agent A/src/run_judge.py" --split 01_训练集 --eval
    python "agent A/src/run_judge.py" --split 02_学生测试集 --submission runs/v1/submission.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agents.rule_judge_adapter import CATEGORIES, PKG, check_fingerprint  # noqa: E402
from src.pipeline import PipelineV1, write_snapshots  # noqa: E402


def prf(tp: int, fp: int, fn: int) -> Dict[str, float]:
    p = 0.0 if tp + fp == 0 else tp / (tp + fp)
    r = 0.0 if tp + fn == 0 else tp / (tp + fn)
    f = 0.0 if p + r == 0 else 2 * p * r / (p + r)
    return {"P": round(p, 3), "R": round(r, 3), "F1": round(f, 3), "tp": tp, "fp": fp, "fn": fn}


def load_gold(case_dir: Path) -> Dict[int, Dict[str, Any]]:
    p = case_dir / "risk_labels.jsonl"
    if not p.exists():
        return {}
    return {int(r["seq"]): r["risks"]
            for r in (json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip())}


def eval_cases(pairs: List[tuple]) -> Dict[str, Any]:
    per_cat = {c: {"tp": 0, "fp": 0, "fn": 0} for c in CATEGORIES}
    level_hit = level_total = 0
    for _, snaps, gold in pairs:
        for snap in snaps:
            gold_risks = gold.get(int(snap["seq"]), {})
            for cat in CATEGORIES:
                pred_present = snap["risks"][cat]["status"] == "present"
                real_present = (gold_risks.get(cat) or {}).get("status") == "present"
                if pred_present and real_present:
                    per_cat[cat]["tp"] += 1
                elif pred_present:
                    per_cat[cat]["fp"] += 1
                elif real_present:
                    per_cat[cat]["fn"] += 1
                if pred_present and real_present:
                    level_total += 1
                    level_hit += int(snap["risks"][cat]["level"] == (gold_risks.get(cat) or {}).get("level"))
    metrics = {cat: prf(**v) for cat, v in per_cat.items()}
    return {
        "per_class": metrics,
        "macro_F1": round(sum(m["F1"] for m in metrics.values()) / len(metrics), 3),
        "level_accuracy": round(level_hit / level_total, 3) if level_total else None,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="01_训练集", choices=["01_训练集", "02_学生测试集"])
    ap.add_argument("--submission", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--eval", action="store_true")
    args = ap.parse_args()

    fp = check_fingerprint()
    print(f"判定内核 {fp['spec_version']}｜冻结表一致：{fp.get('consistent')}")

    pipe = PipelineV1()
    split_dir = PKG / args.split
    results = pipe.run_split(split_dir)

    total_snaps, total_errs, total_issues = [], 0, []
    for res in results:
        total_snaps.extend(res.snapshots)
        total_errs += len(res.validation_errors)
        total_issues.extend(res.issues)
        print(f"  {res.case_id}: {len(res.frames)} 帧 / {sum(len(f.changes) for f in res.frames)} 变化项 / "
              f"风险记录 {res.risk_rows} / 校验错误 {len(res.validation_errors)} / 数据问题 {len(res.issues)}")

    stats = pipe.store.stats()
    print(f"\n记忆：{stats['cases']} 案例 / {stats['frames']} 帧 / {stats['changes']} 变化项 / {stats['risks']} 条风险记录")
    print(f"校验错误合计：{total_errs}；数据问题：{len(total_issues)}")

    if args.out:
        print(f"快照 -> {write_snapshots(total_snaps, args.out)}")
    if args.submission:
        print(f"提交文件 -> {write_snapshots(total_snaps, args.submission)}（{len(total_snaps)} 行）")

    if args.eval:
        pairs = [(r.case_id, r.snapshots, load_gold(split_dir / r.case_id)) for r in results]
        res = eval_cases(pairs)
        print("\n=== 官方口径（present 为准） ===")
        print(f"{'类别':16s}{'P':>7s}{'R':>7s}{'F1':>7s}{'tp/fp/fn':>14s}")
        for cat in CATEGORIES:
            m = res["per_class"][cat]
            print(f"{cat:16s}{m['P']:>7.3f}{m['R']:>7.3f}{m['F1']:>7.3f}"
                  f"{m['tp']:>7d}/{m['fp']:>3d}/{m['fn']:>3d}")
        print(f"{'macro_F1':16s}{'':>7s}{'':>7s}{res['macro_F1']:>7.3f}")
        print(f"level 一致率（占位，不计分）：{res['level_accuracy']}")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""Agent A 三方对比：新版 A vs kernel vs 全判 present。

输入：runs/new_a_case_*.jsonl（新版 A 输出）+ risk_labels.jsonl（金标）
指标：官方 present 口径的逐类 P/R/F1 与 macro（全量汇总 + 分案）。

  python agentA/tools/compare_agent_a_baselines.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agentA" / "kernel"))

import risk_judge  # noqa: E402

DATA = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
RUNS = ROOT / "runs"
CATS = ["budget", "decision_chain", "competition", "timeline", "relationship"]


def load_gold(case_dir: Path) -> dict:
    return {int(r["seq"]): r["risks"] for r in (json.loads(l) for l in (case_dir / "risk_labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())}


def load_new(case: str) -> dict | None:
    p = RUNS / f"new_a_{case}.jsonl"
    if not p.exists():
        return None
    return {int(r["seq"]): r["risks"] for r in (json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip())}


def metrics(gold: dict, pred: dict) -> dict:
    out = {}
    total = 0.0
    for c in CATS:
        tp = fp = fn = 0
        for s, g in gold.items():
            p_item = (pred.get(s) or {}).get(c) or {}
            p = p_item.get("status") == "present"
            t = g[c]["status"] == "present"
            if p and t:
                tp += 1
            elif p:
                fp += 1
            elif t:
                fn += 1
        P = tp / (tp + fp) if tp + fp else 0.0
        R = tp / (tp + fn) if tp + fn else 0.0
        f = 2 * P * R / (P + R) if P + R else 0.0
        out[c] = {"P": P, "R": R, "F1": f, "tp": tp, "fp": fp, "fn": fn}
        total += f
    out["macro"] = total / len(CATS)
    return out


def all_present(gold: dict) -> dict:
    return {s: {c: {"status": "present"} for c in CATS} for s in gold}


def main() -> None:
    cases = sorted(d.name for d in DATA.glob("case_*"))
    sources = {"新A": {}, "kernel": {}, "全判present": {}}
    per_case = []

    for case in cases:
        case_dir = DATA / case
        gold = load_gold(case_dir)
        new = load_new(case)
        preds = {
            "新A": new,
            "kernel": {int(s["seq"]): s["risks"] for s in risk_judge.judge_file(case_dir)},
            "全判present": all_present(gold),
        }
        row = {"case": case, "frames": len(gold)}
        for name, pred in preds.items():
            if pred is None:
                row[name] = None
                continue
            m = metrics(gold, pred)
            row[name] = m
            for c in CATS:
                src = sources[name].setdefault(c, {"tp": 0, "fp": 0, "fn": 0})
                src["tp"] += m[c]["tp"]
                src["fp"] += m[c]["fp"]
                src["fn"] += m[c]["fn"]
        per_case.append(row)

    print("=" * 78)
    print("分案 macro F1")
    print("=" * 78)
    print(f"{'案例':8s}{'帧':>4s}{'新A':>9s}{'kernel':>9s}{'全判present':>12s}")
    for r in per_case:
        def fmt(x):
            return "—" if x is None else f"{x['macro']:.3f}"
        print(f"{r['case']:8s}{r['frames']:>4d}{fmt(r['新A']):>9s}{fmt(r['kernel']):>9s}{fmt(r['全判present']):>12s}")

    print("\n" + "=" * 78)
    print("全量汇总（354 帧）")
    print("=" * 78)
    print(f"{'类别':16s}{'新A F1':>9s}{'kernel F1':>11s}{'全判present':>13s}")
    for c in CATS:
        vals = []
        for name in ("新A", "kernel", "全判present"):
            s = sources[name][c]
            P = s["tp"] / (s["tp"] + s["fp"]) if s["tp"] + s["fp"] else 0
            R = s["tp"] / (s["tp"] + s["fn"]) if s["tp"] + s["fn"] else 0
            vals.append(2 * P * R / (P + R) if P + R else 0)
        print(f"{c:16s}{vals[0]:>9.3f}{vals[1]:>11.3f}{vals[2]:>13.3f}")

    def macro_of(name):
        fs = []
        for c in CATS:
            s = sources[name][c]
            P = s["tp"] / (s["tp"] + s["fp"]) if s["tp"] + s["fp"] else 0
            R = s["tp"] / (s["tp"] + s["fn"]) if s["tp"] + s["fn"] else 0
            fs.append(2 * P * R / (P + R) if P + R else 0)
        return sum(fs) / len(fs)

    print(f"\n{'macro':16s}{macro_of('新A'):>9.3f}{macro_of('kernel'):>11.3f}{macro_of('全判present'):>13.3f}")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""模块五讨论用：比较几种「快照等级」估计策略与金标的一致率。

    python -m tools.level_probe
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "kernel"))

from risk_judge import load_frozen  # noqa: E402
from sale_paths import TRAIN as PKG  # noqa: E402

CATS = ["budget", "decision_chain", "competition", "timeline", "relationship"]
RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def load():
    rows, gold = {}, {}
    for d in sorted(PKG.glob("case_*")):
        for l in (d / "features.jsonl").read_text(encoding="utf-8").splitlines():
            if l.strip():
                r = json.loads(l)
                rows[(r["case_id"], r["seq"])] = r
        for l in (d / "risk_labels.jsonl").read_text(encoding="utf-8").splitlines():
            if l.strip():
                r = json.loads(l)
                gold[(r["case_id"], r["seq"])] = r["risks"]
    return rows, gold


def score(pairs):
    exact = sum(1 for p, g in pairs if p == g)
    near = sum(1 for p, g in pairs if abs(RANK[p] - RANK[g]) <= 1)
    return round(exact / len(pairs), 3), round(near / len(pairs), 3)


def main() -> None:
    rows, gold = load()
    frozen = load_frozen()

    # 截至当前帧已发生的 onset 数
    def onsets_upto(case_id: str, seq: int) -> int:
        n = 0
        for cat, item in (frozen.get(case_id) or {}).items():
            on = item.get("onset_seq")
            if on is not None and on <= seq:
                n += 1
        return n

    strategies = {}
    for name, mapping in {
        "S1 占位(present→medium)": {0: "medium", 1: "medium", 2: "medium", 3: "medium", 4: "medium", 5: "medium"},
        "S2 onset数 0/1/2/3+ → low/medium/high/critical": {0: "low", 1: "medium", 2: "high", 3: "critical", 4: "critical", 5: "critical"},
        "S3 onset数 0/1/2/3+ → low/low/medium/high": {0: "low", 1: "low", 2: "medium", 3: "high", 4: "high", 5: "high"},
        "S4 onset数 0/1/2/3+ → low/medium/medium/high": {0: "low", 1: "medium", 2: "medium", 3: "high", 4: "high", 5: "high"},
    }.items():
        pairs = []
        for key, g in gold.items():
            case_id, seq = key
            lvl = mapping[min(onsets_upto(case_id, seq), 5)]
            for cat in CATS:
                g_status = g[cat]["status"]
                pairs.append(("low" if g_status == "absent" else lvl, g[cat]["level"]))
        strategies[name] = score(pairs)

    # 参考：恒为 medium（非 absent），与恒为 critical
    for name, const in {"S0 恒 medium": "medium", "S9 恒 critical": "critical"}.items():
        pairs = [("low" if g[c]["status"] == "absent" else const, g[c]["level"])
                 for g in gold.values() for c in CATS]
        strategies[name] = score(pairs)

    print(f"{'策略':46s}{'完全一致':>10s}{'相邻档内':>10s}")
    for name, (exact, near) in strategies.items():
        print(f"{name:46s}{exact:>10.3f}{near:>10.3f}")

    # 金标等级分布（去重到快照级）
    snap = Counter()
    for g in gold.values():
        levels = {v["level"] for v in g.values() if v["status"] != "absent"}
        for lv in levels:
            snap[lv] += 1
    print("\n快照级等级分布（非 absent）：", dict(snap))


if __name__ == "__main__":
    main()

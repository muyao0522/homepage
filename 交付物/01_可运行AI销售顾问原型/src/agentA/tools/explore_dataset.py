# -*- coding: utf-8 -*-
"""学生包数据体检：结构、标签分布、字段频次。

用途：在写风险诊断规则之前，先看清"标签长什么样"。
    python -m tools.explore_dataset
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sale_paths import PKG  # noqa: E402
CATS = ["budget", "decision_chain", "competition", "timeline", "relationship"]
LEVELS = ["low", "medium", "high", "critical"]
STATUSES = ["present", "uncertain", "absent"]


def read_jsonl(path: Path):
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def main() -> None:
    print("=" * 78)
    print("学生包结构")
    print("=" * 78)
    for split in ("01_训练集", "02_学生测试集"):
        root = PKG / split
        for case in sorted(root.glob("case_*")):
            files = {p.name: p.stat().st_size for p in case.glob("*")}
            feats = read_jsonl(case / "features.jsonl")
            print(f"{split}/{case.name:8s} seq={len(feats):3d}  files={files}")

    print()
    print("=" * 78)
    print("训练集标签分布（按 case_id × seq 计数）")
    print("=" * 78)
    status_cnt = defaultdict(Counter)
    level_cnt = defaultdict(Counter)
    co_cnt = Counter()
    seq_total = 0
    for case in sorted((PKG / "01_训练集").glob("case_*")):
        rows = read_jsonl(case / "risk_labels.jsonl")
        seq_total += len(rows)
        per_case = Counter()
        for row in rows:
            present = 0
            for c in CATS:
                r = row["risks"][c]
                status_cnt[c][r["status"]] += 1
                level_cnt[c][r["level"]] += 1
                if r["status"] == "present":
                    present += 1
                    per_case[c] += 1
            co_cnt[present] += 1
        print(f"{case.name}: {len(rows)} seq, present 次数={dict(per_case)}")

    print(f"\n总 seq 数 = {seq_total}")
    print("\nstatus 分布：")
    for c in CATS:
        total = sum(status_cnt[c].values())
        parts = ", ".join(f"{s}={status_cnt[c][s]}({status_cnt[c][s]/total:.0%})" for s in STATUSES)
        print(f"  {c:16s} {parts}")
    print("\nlevel 分布（含 absent 的等级）：")
    for c in CATS:
        total = sum(level_cnt[c].values())
        parts = ", ".join(f"{lv}={level_cnt[c][lv]}({level_cnt[c][lv]/total:.0%})" for lv in LEVELS)
        print(f"  {c:16s} {parts}")

    print("\n每个 seq 同时 present 的风险数分布：")
    for k in sorted(co_cnt):
        print(f"  {k} 类 present: {co_cnt[k]} seq ({co_cnt[k]/seq_total:.0%})")

    print()
    print("=" * 78)
    print("样本：case_01 第 1 条 risk_label")
    print("=" * 78)
    sample = read_jsonl(PKG / "01_训练集" / "case_01" / "risk_labels.jsonl")[0]
    print(json.dumps(sample, ensure_ascii=False, indent=2)[:2500])

    print()
    print("=" * 78)
    print("样本：case_01 第 1 条 outcome_label")
    print("=" * 78)
    oc = read_jsonl(PKG / "01_训练集" / "case_01" / "outcome_labels.jsonl")[0]
    print(json.dumps(oc, ensure_ascii=False, indent=2))

    print()
    print("=" * 78)
    print("changes[].field 频次（训练集）")
    print("=" * 78)
    fields = Counter()
    labels = Counter()
    for case in sorted((PKG / "01_训练集").glob("case_*")):
        for row in read_jsonl(case / "features.jsonl"):
            for ch in row.get("changes", []):
                fields[ch.get("field")] += 1
                labels[ch.get("label")] += 1
    for f, n in fields.most_common(40):
        print(f"  {n:4d}  {f}")
    print("\nlabel 频次（前 25）：")
    for f, n in labels.most_common(25):
        print(f"  {n:4d}  {f}")


if __name__ == "__main__":
    main()

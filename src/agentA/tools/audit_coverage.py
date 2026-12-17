# -*- coding: utf-8 -*-
"""数据元素全覆盖审计：记忆结构必须能装下原始数据里的每一种形态。

    python -m tools.audit_coverage
"""
from __future__ import annotations

import collections
import glob
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sale_paths import PKG  # noqa: E402


def vtype(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "str"
    if isinstance(v, list):
        return "list"
    if isinstance(v, dict):
        return "dict"
    return type(v).__name__


def main() -> None:
    frames = []
    for split in ("01_训练集", "02_学生测试集"):
        for f in glob.glob(str(PKG / split / "case_*" / "features.jsonl")):
            frames += [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]

    print(f"帧总数 {len(frames)}")
    print("\n=== 帧级字段 ===")
    key_types = collections.defaultdict(collections.Counter)
    for r in frames:
        for k, v in r.items():
            key_types[k][vtype(v)] += 1
    for k, c in key_types.items():
        print(f"  {k:16s} {dict(c)}")

    print("\n=== 阶段取值 ===")
    print(" ", dict(collections.Counter(r["stage_after"] for r in frames)))
    print("  stage_changed:", dict(collections.Counter(r["stage_changed"] for r in frames)))
    print("  阶段是否变化过的帧:", sum(1 for r in frames if r["stage_before"] != r["stage_after"]))

    print("\n=== cadence ===")
    for k in ("days_since_last_change", "days_since_first", "changes_count"):
        vals = [r["cadence"][k] for r in frames]
        print(f"  {k:24s} min={min(vals)} max={max(vals)}")

    print("\n=== 变化项 ===")
    changes = [c for r in frames for c in r.get("changes", [])]
    print(f"  总数 {len(changes)}")
    for k in ("field", "label", "old", "new", "evidence"):
        c = collections.Counter(vtype(ch.get(k)) for ch in changes)
        print(f"  {k:10s} {dict(c)}")
    print("  缺少 evidence 的变化项:", sum(1 for ch in changes if not ch.get("evidence")))
    print("  field 为空:", sum(1 for ch in changes if not ch.get("field")))
    print("  field 没有 '.' 的:", sum(1 for ch in changes if "." not in (ch.get("field") or "")))

    print("\n=== 分组（field 第一段） ===")
    groups = collections.Counter((ch.get("field") or "").split(".")[0] for ch in changes)
    for g, n in groups.most_common():
        print(f"  {n:4d}  {g}")

    print("\n=== 变化后取值的长度/形态 ===")
    strs = [ch["new"] for ch in changes if isinstance(ch.get("new"), str)]
    lists = [ch["new"] for ch in changes if isinstance(ch.get("new"), list)]
    dicts = [ch["new"] for ch in changes if isinstance(ch.get("new"), dict)]
    print(f"  str {len(strs)} 条，最长 {max((len(x) for x in strs), default=0)} 字")
    print(f"  list {len(lists)} 条，最长 {max((len(x) for x in lists), default=0)} 项")
    print(f"  dict {len(dicts)} 条，最大 {max((len(x) for x in dicts), default=0)} 键")
    if dicts:
        print("  字典样例:", json.dumps(dicts[0], ensure_ascii=False)[:120])

    print("\n=== new_facts ===")
    print("  空:", sum(1 for r in frames if not r["new_facts"]), "/", len(frames))
    print("  条数分布:", dict(collections.Counter(len(r["new_facts"]) for r in frames)))

    print("\n=== 同帧共用原话 ===")
    dup = 0
    for r in frames:
        qs = [c.get("evidence") for c in r.get("changes", []) if c.get("evidence")]
        if len(qs) != len(set(qs)):
            dup += 1
    print(f"  含重复原话的帧: {dup}")

    print("\n=== 空变化帧 ===")
    print("  数量:", sum(1 for r in frames if not r.get("changes")))


if __name__ == "__main__":
    main()

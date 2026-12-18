# -*- coding: utf-8 -*-
"""检查：能否按"项目"划分案例，以及每个案例的身份指纹。

    python -m tools.explore_cases
"""
from __future__ import annotations

import collections
import glob
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sale_paths import PKG  # noqa: E402

PAT_PERSON = re.compile(r"[\u4e00-\u9fa5]{1,3}工")
PAT_ORG = re.compile(r"[\u4e00-\u9fa5A-Za-z]{2,10}(?:部|中心|集团|公司|研究院|事业部|工厂|学院)")
PAT_PROD = re.compile(r"[A-Za-z][A-Za-z0-9\-]{1,8}|[\u4e00-\u9fa5]{2,8}(?:平台|系统|助手|方案|中台|库)")


def rows_of(path: Path):
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def texts(rows):
    out = []
    for r in rows:
        for c in r.get("changes", []):
            out.append(str(c.get("new")))
            out.append(c.get("evidence") or "")
        out += [str(x) for x in r.get("new_facts", [])]
    return " ".join(out)


def main() -> None:
    for split in ("01_训练集", "02_学生测试集"):
        print("=" * 78)
        print(split)
        print("=" * 78)
        cases = {}
        for f in sorted((PKG / split).glob("case_*/features.jsonl")):
            rows = rows_of(f)
            cases[rows[0]["case_id"]] = rows

        # 1) 划分覆盖度
        total = sum(len(v) for v in cases.values())
        print(f"案例数 {len(cases)}，帧数 {total}，每个案例都有 case_id：是")

        # 2) 身份指纹
        people_by_case = {}
        for cid, rows in cases.items():
            t = texts(rows)
            people = collections.Counter(PAT_PERSON.findall(t))
            orgs = collections.Counter(PAT_ORG.findall(t))
            prods = collections.Counter(PAT_PROD.findall(t))
            dates = [r["date"] for r in rows]
            stages = sorted({r["stage_after"] for r in rows})
            people_by_case[cid] = set(people)
            print(f"\n{cid}: {len(rows)} 帧，{dates[0]} ~ {dates[-1]}")
            print(f"  阶段: {stages}")
            print(f"  人:   {dict(people.most_common(6))}")
            print(f"  组织: {dict(orgs.most_common(5))}")
            print(f"  产品: {dict(prods.most_common(6))}")

        # 3) 跨案例共享的人名
        print("\n--- 跨案例共享的人名（会不会导致定位歧义） ---")
        names = collections.defaultdict(list)
        for cid, ps in people_by_case.items():
            for p in ps:
                names[p].append(cid)
        shared = {p: cs for p, cs in names.items() if len(cs) > 1}
        if shared:
            for p, cs in sorted(shared.items(), key=lambda x: -len(x[1])):
                print(f"  {p}: {cs}")
        else:
            print("  无")


if __name__ == "__main__":
    main()

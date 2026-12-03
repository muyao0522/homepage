#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""预算类「为什么判不出」的原始数据审计。

把 6 个训练 case 里所有 budget.* 变化逐条列出，并标注：
- 该 seq 的金标预算状态（present / uncertain / absent）
- 盲设计检测器的三道关卡各自过没过：字段范围 / 议题句守卫 / 风险措辞
- 最终有没有触发

用法：
    python kernel/audit_budget.py            # 控制台
    python kernel/audit_budget.py --csv      # 另存 CSV
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

AGENT_A = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
if str(AGENT_A) not in sys.path:
    sys.path.insert(0, str(AGENT_A))

from sale_paths import TRAIN  # noqa: E402

OUT = HERE / "rules_eval"

# ---- 与 blind 版完全相同的判据（对照用）----
BUDGET_PHRASES = ["没有额度", "无额度", "未批", "还没批", "未上会", "上不了会", "跨年", "明年",
                  "冻结", "砍掉", "缩减", "没定", "待批", "在走流程", "不确定", "说不清", "没落实"]
AGENDA = ["确认", "了解", "核实", "明确", "梳理", "准备", "安排", "沟通", "汇报", "跟进", "讨论",
          "给出", "核对", "对齐", "测算", "评估"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", action="store_true")
    args = ap.parse_args()

    cases = sorted(p.name for p in TRAIN.iterdir() if (p / "features.jsonl").is_file())
    rows_out = []

    for case in cases:
        feats = [json.loads(l) for l in (TRAIN / case / "features.jsonl").read_text(encoding="utf-8-sig").splitlines() if l.strip()]
        gold = {int(json.loads(l)["seq"]): json.loads(l)["risks"]
                for l in (TRAIN / case / "risk_labels.jsonl").read_text(encoding="utf-8-sig").splitlines() if l.strip()}
        for row in feats:
            seq = int(row["seq"])
            for ch in row.get("changes", []):
                field = ch.get("field") or ""
                if not field.startswith("budget"):
                    continue
                ev = (ch.get("evidence") or "").strip()
                gstat = gold[seq]["budget"]["status"]
                agenda_hit = [w for w in AGENDA if w in ev[:14]]
                phrase_hit = [w for w in BUDGET_PHRASES if w in ev]
                in_scope = True
                fired = in_scope and not agenda_hit and bool(phrase_hit)
                if fired:
                    reason = "✅ 触发"
                elif phrase_hit and agenda_hit:
                    reason = f"被议题守卫拦截（{agenda_hit}）"
                elif not phrase_hit:
                    reason = "风险措辞 0 命中"
                else:
                    reason = "其他"
                rows_out.append({
                    "case": case, "seq": seq, "field": field,
                    "evidence": ev,
                    "同seq的new_facts": " | ".join(row.get("new_facts", [])),
                    "gold_budget": gstat,
                    "议题词": ",".join(agenda_hit),
                    "命中的风险措辞": ",".join(phrase_hit),
                    "触发": "是" if fired else "否",
                    "未触发原因": reason,
                })

    # ---- 控制台 ----
    print(f"6 个 case 共 {len(rows_out)} 处 budget.* 变化\n")
    for case in cases:
        sub = [r for r in rows_out if r["case"] == case]
        print(f"--- {case}（{len(sub)} 处）")
        for r in sub:
            print(f"  seq{r['seq']:<3d} {r['field']:24s} 金标={r['gold_budget']:9s} 触发={r['触发']}  {r['未触发原因']}")
            print(f"        「{r['evidence']}」")
        print()

    # ---- 汇总 ----
    def cnt(pred):
        return sum(1 for r in rows_out if pred(r))

    print("=" * 92)
    print("汇总")
    print("=" * 92)
    print(f"  总条数                {len(rows_out)}")
    print(f"  风险措辞有命中        {cnt(lambda r: r['命中的风险措辞'])}")
    print(f"  被议题守卫拦截        {cnt(lambda r: '拦截' in r['未触发原因'])}")
    print(f"  措辞 0 命中           {cnt(lambda r: r['未触发原因'] == '风险措辞 0 命中')}")
    print(f"  实际触发              {cnt(lambda r: r['触发'] == '是')}")
    print()
    print("  金标预算状态分布：" + ", ".join(
        f"{k}={cnt(lambda r, k=k: r['gold_budget'] == k)}" for k in ("present", "uncertain", "absent")))

    # ---- 关键对照：同一句话在不同 case 的金标 ----
    print()
    print("=" * 92)
    print("关键对照：seq28「给出初步价格区间与成本对比分析」在 6 个 case 里的金标")
    print("=" * 92)
    for case in cases:
        hit = [r for r in rows_out if r["case"] == case and r["seq"] == 28 and "价格区间" in r["evidence"]]
        if hit:
            print(f"  {case}: 金标={hit[0]['gold_budget']:9s}  原文=「{hit[0]['evidence']}」")
    print("\n  同一句话、同一个 seq、金标不一致 → 任何只看文本的判据都无法同时判对。")

    # ---- 唯一两条金标 present 的起点 ----
    print()
    print("=" * 92)
    print("金标把预算判成 present 的全部位置")
    print("=" * 92)
    for case in cases:
        seqs = sorted({r["seq"] for r in rows_out if r["case"] == case and r["gold_budget"] == "present"})
        if seqs:
            print(f"  {case}: seq {seqs[0]} ~ {seqs[-1]}（共 {len(seqs)} 帧）")
    print("\n  两条起点都落在 seq28 —— 也就是那句『给出初步价格区间』所在的帧。")

    if args.csv:
        OUT.mkdir(parents=True, exist_ok=True)
        path = OUT / "budget_audit.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows_out[0]))
            w.writeheader()
            w.writerows(rows_out)
        print(f"\nCSV：{path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

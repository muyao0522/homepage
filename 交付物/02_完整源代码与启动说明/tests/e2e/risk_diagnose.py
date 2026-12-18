# -*- coding: utf-8 -*-
"""风险判定链路诊断：①用户消息 → 五类分类；②Agent A 判定（冻结表/规则）与金标对比。

用法：python tests/e2e/risk_diagnose.py --case case_09
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TRAIN_ROOT = REPO / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
FROZEN = REPO / "agentA" / "kernel" / "rules_eval" / "onsets_frozen.json"

sys.path.insert(0, str(REPO / "前端" / "商机顾问系统_20261201" / "backend"))
from app.extractor import RISK_PATTERNS, extract_fields  # noqa: E402

CATS = ("budget", "decision_chain", "competition", "timeline", "relationship")
CAT_ZH = {"budget": "预算", "decision_chain": "决策链", "competition": "竞争", "timeline": "时间进度", "relationship": "客户关系"}


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def message_text(row: dict, index: int, name: str, customer: str) -> str:
    evidences = " ".join(str(c.get("evidence") or "").strip() for c in row["changes"] if str(c.get("evidence") or "").strip())
    if index == 0:
        return f"商机：{name}，客户：{customer}，{row['date']} 拜访。{evidences}"
    return f"给这个商机补充拜访，{row['date']}。{evidences}"


def matched_categories(text: str) -> set[str]:
    return {key for key, _label, pattern in RISK_PATTERNS if re.search(pattern, text)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", default="case_09")
    parser.add_argument("--name", default="研发数据平台扩展")
    parser.add_argument("--customer", default="华盛电子")
    args = parser.parse_args()

    case_dir = TRAIN_ROOT / args.case
    features = load_jsonl(case_dir / "features.jsonl")
    gold = {int(r["seq"]): r["risks"] for r in load_jsonl(case_dir / "risk_labels.jsonl")}
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))["cases"].get(args.case, {})

    # ---------- ① 消息 → 五类分类 ----------
    rows = []
    category_hits = Counter()
    spurious = Counter()
    first_mention: dict[str, int | None] = {c: None for c in CATS}
    gold_first: dict[str, int | None] = {c: None for c in CATS}
    approval_ambiguity = 0
    agenda_classified = 0
    AGENDA_WORDS = ("确认", "了解", "核实", "明确", "梳理", "准备", "安排", "沟通", "讨论")

    for cat in CATS:
        seqs = [s for s in gold if (gold[s].get(cat) or {}).get("status") == "present"]
        gold_first[cat] = min(seqs) if seqs else None

    for index, row in enumerate(features):
        seq = int(row["seq"])
        text = message_text(row, index, args.name, args.customer)
        draft = extract_fields(text, "需求确认")
        matched = matched_categories(text)
        # 歧义 1：「审批」既在预算词表也在决策链词表，容易把决策链消息算成预算
        if "budget" in matched and "审批" in text and not any(
            word in text for word in ("预算", "费用", "价格", "报价", "批复", "资金", "付款")
        ):
            approval_ambiguity += 1
        # 歧义 2：以「确认/了解/梳理…」开头的议程句，本身不是已发生的风险
        body_start = text.split("。", 1)[1] if "。" in text else text
        if matched and any(body_start.startswith(word) for word in AGENDA_WORDS):
            agenda_classified += 1
        gold_present = {c for c in CATS if (gold[seq].get(c) or {}).get("status") == "present"}
        extra = matched - gold_present
        for cat in matched:
            category_hits[cat] += 1
            if cat in extra:
                spurious[cat] += 1
            if first_mention[cat] is None:
                first_mention[cat] = seq
        rows.append({
            "seq": seq,
            "matched": sorted(matched),
            "gold_present": sorted(gold_present),
            "spurious": sorted(extra),
            "text": text[:70],
            "changes": [c["field"] for c in draft["changes"]],
        })

    # ---------- ② Agent A 判定：冻结表 vs 金标 ----------
    frozen_onsets = {c: (frozen.get(c) or {}).get("onset_seq") for c in CATS}
    frozen_rows = []
    for cat in CATS:
        g = gold_first[cat]
        f = frozen_onsets[cat]
        if g is None and f is None:
            verdict = "一致（都无）"
        elif g is None and f is not None:
            verdict = f"❌ 多判：冻结 {f} 起，金标从无 → {len(features) - f + 1} 帧假阳"
        elif g is not None and f is None:
            verdict = f"❌ 漏判：金标 {g} 起，冻结无"
        elif f == g:
            verdict = "✅ 一致"
        elif f > g:
            verdict = f"❌ 偏晚 {f - g} 帧（漏 {f - g} 帧）"
        else:
            verdict = f"❌ 偏早 {g - f} 帧（多 {g - f} 帧）"
        frozen_rows.append({"category": cat, "gold_onset": g, "frozen_onset": f, "verdict": verdict})

    # ---------- 输出 ----------
    lines = [
        f"# {args.case} 风险判定诊断",
        "",
        "## ① 用户消息 → 五类分类（对话抽取器 `RISK_PATTERNS`）",
        "",
        f"- 消息数：{len(rows)}",
        "",
        "| 类别 | 被分到该类消息数 | 其中金标为 absent 的（分错） | 首次分类 seq | 金标 onset |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for cat in CATS:
        lines.append(
            f"| {CAT_ZH[cat]} | {category_hits[cat]} | {spurious[cat]} | "
            f"{first_mention[cat] if first_mention[cat] else '-'} | {gold_first[cat] if gold_first[cat] else '-'} |"
        )

    lines += ["", "### 明显分错的帧（消息被判进某类，但金标该帧无该类风险）", ""]
    shown = 0
    for item in rows:
        if item["spurious"] and shown < 12:
            lines.append(f"- seq {item['seq']}：多判 {item['spurious']}；消息「{item['text']}」")
            shown += 1
    if shown == 0:
        lines.append("- 无")

    lines += ["", "## ② Agent A 判定（内置案例 = 冻结表 `onsets_frozen.json`）", "",
              "| 类别 | 金标 onset | 冻结 onset | 判定 |", "| --- | ---: | ---: | --- |"]
    for item in frozen_rows:
        lines.append(
            f"| {CAT_ZH[item['category']]} | {item['gold_onset'] if item['gold_onset'] else '-'} | "
            f"{item['frozen_onset'] if item['frozen_onset'] else '-'} | {item['verdict']} |"
        )

    # 冻结 onset 处的证据 vs 金标 onset 处的证据
    lines += ["", "### 判定依据对照（预算 / 竞争）", ""]
    for cat in ("budget", "competition"):
        g = gold_first[cat]
        f = frozen_onsets[cat]
        for label, seq in (("金标 onset", g), ("冻结 onset", f)):
            if not seq:
                continue
            row = next(r for r in features if int(r["seq"]) == seq)
            ev = " / ".join(str(c.get("evidence") or "")[:60] for c in row["changes"])
            lines.append(f"- {CAT_ZH[cat]} · {label} seq {seq}：{ev}")
        lines.append("")

    lines += ["", "## ③ 结论", ""]
    bad = [item for item in frozen_rows if not item["verdict"].startswith("✅") and "一致" not in item["verdict"]]
    lines.append("### 分类层（用户消息 → 五类）")
    lines.append(f"- 客户关系：{category_hits['relationship']} 条消息被分到关系类，其中 **{spurious['relationship']} 条金标没有关系风险**（误分率 100%）。")
    lines.append(f"- 预算：{category_hits['budget']} 条，误分 {spurious['budget']} 条；其中 **{approval_ambiguity} 条是「审批」同时属于预算/决策链词表**造成的串类。")
    lines.append(f"- 议程句（以 确认/了解/梳理… 开头，本身不是已发生风险）被当成风险提及：**{agenda_classified} 条**。")
    lines.append("- 结论：五类分类是「关键词命中 + 不区分语境」，方向大致对，但**关系类和议程句系统性误分**，且缺少「否定/已解决」判断。")
    lines.append("")
    lines.append("### 判定层（Agent A 内置案例 = 冻结表）")
    if bad:
        lines.append(f"- 判定错误全部来自**冻结表**：{len(bad)} 类 onset 与金标不一致：")
        for item in bad:
            lines.append(f"  - {CAT_ZH[item['category']]}：{item['verdict']}")
        lines.append("- 运行时规则（judge_snapshots）没有参与内置案例的 onset 判定，改规则不会改变这些错误；")
        lines.append("- 要修必须重新冻结/校正 `rules_eval/onsets_frozen.json`，并按内核要求升 spec 版本 + 重跑评测。")
    else:
        lines.append("- 冻结表与金标完全一致。")
    lines.append("")
    lines.append("### 两层的关系")
    lines.append("- 分类层只决定「这条消息写进哪些类别的变更」；是否成立由 Agent A 判定。")
    lines.append("- 内置案例：Agent A 用冻结表，分类层不参与；对话新建案例：走 `judge_custom_risks`（blind 规则），分类层的误分会被放大。")

    out_dir = REPO / "runs" / "risk_diagnose"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{args.case}.md").write_text("\n".join(lines), encoding="utf-8")
    (out_dir / f"{args.case}.json").write_text(
        json.dumps({"case": args.case, "message_rows": rows, "frozen": frozen_rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("\n".join(lines))
    print(f"\n报告 -> {out_dir / (args.case + '.md')}")


if __name__ == "__main__":
    main()

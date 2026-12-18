# -*- coding: utf-8 -*-
"""把对话回放（chat replay）的结果与训练集金标逐帧对照，找出测试的问题。

用法：python chat_replay_vs_gold.py --case case_09
"""
from __future__ import annotations

import argparse
import json
import urllib.request
from collections import Counter
from pathlib import Path

REPO = Path(r"C:\Users\Muyao\Desktop\sale_agent")
TRAIN_ROOT = REPO / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
CHAT = "http://127.0.0.1:8788"
CATS = ("budget", "decision_chain", "competition", "timeline", "relationship")
CAT_ZH = {"budget": "预算", "decision_chain": "决策链", "competition": "竞争", "timeline": "时间进度", "relationship": "客户关系"}
STATUSES = ("present", "uncertain", "absent")
LEVELS = ("low", "medium", "high", "critical")

parser = argparse.ArgumentParser(description="对话回放结果 vs 金标")
parser.add_argument("--case", default="case_01", help="训练集案例编号")
parser.add_argument("--chat-case", default="", help="对话商机编号；默认取 runs/chat_replay_<case>/trace.json")
args = parser.parse_args()

CASE_NAME = args.case
GOLD = TRAIN_ROOT / CASE_NAME
OUT = REPO / "runs" / f"chat_replay_{CASE_NAME}"
CASE = args.chat_case
if not CASE and (OUT / "trace.json").is_file():
    CASE = json.loads((OUT / "trace.json").read_text(encoding="utf-8"))["summary"]["caseId"]
if not CASE:
    raise SystemExit(f"请传 --chat-case，或先运行 node tests/e2e/chat_replay.js {CASE_NAME}")


def get(path):
    with urllib.request.urlopen(CHAT + path, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def load_jsonl(name):
    return [json.loads(line) for line in (GOLD / name).read_text(encoding="utf-8").splitlines() if line.strip()]


gold_risks = {int(row["seq"]): row["risks"] for row in load_jsonl("risk_labels.jsonl")}
gold_outcomes = {int(row["seq"]): row for row in load_jsonl("outcome_labels.jsonl")}

chat_snaps = {int(item["seq"]): item for item in get(f"/api/chat/cases/{CASE}/snapshots")["snapshots"]}
chat_outcomes = {int(item["seq"]): item for item in get(f"/api/chat/cases/{CASE}/outcomes")["outcomes"]}

seqs = sorted(gold_risks)

report = {"case": CASE, "frames": len(seqs), "risk": {}, "outcome": {}, "onset": {}}

# ---------------- 风险：二分类（present）+ 三分类 + 等级 ----------------
for cat in CATS:
    tp = fp = fn = tn = 0
    exact_status = 0
    level_hit = level_total = 0
    confusion = Counter()
    pred_present_seqs, gold_present_seqs = [], []
    level_pred = Counter()
    level_gold = Counter()

    for seq in seqs:
        pred = chat_snaps[seq]["risks"][cat]
        gold = (gold_risks[seq].get(cat) or {})
        p_status, g_status = pred["status"], gold.get("status", "absent")
        confusion[(g_status, p_status)] += 1
        exact_status += int(p_status == g_status)

        p_present = p_status == "present"
        g_present = g_status == "present"
        if p_present and g_present:
            tp += 1
        elif p_present:
            fp += 1
        elif g_present:
            fn += 1
        else:
            tn += 1
        if p_present:
            pred_present_seqs.append(seq)
        if g_present:
            gold_present_seqs.append(seq)
        if p_present and g_present:
            level_total += 1
            level_hit += int(pred["level"] == gold.get("level"))
        level_pred[pred["level"]] += 1
        if g_present:
            level_gold[gold.get("level")] += 1

    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    report["risk"][cat] = {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3),
        "exact_status": exact_status, "exact_status_rate": round(exact_status / len(seqs), 3),
        "confusion": {f"{g}->{p}": n for (g, p), n in sorted(confusion.items())},
        "level_hit": level_hit, "level_total": level_total,
        "pred_levels": dict(level_pred), "gold_levels": dict(level_gold),
        "pred_present_count": len(pred_present_seqs), "gold_present_count": len(gold_present_seqs),
    }
    report["onset"][cat] = {
        "gold_first": min(gold_present_seqs) if gold_present_seqs else None,
        "pred_first": min(pred_present_seqs) if pred_present_seqs else None,
        "gold_label_onset": next(
            ((gold_risks[s].get(cat) or {}).get("onset_seq") for s in seqs
             if (gold_risks[s].get(cat) or {}).get("onset_seq")), None
        ),
    }

present_cats = [c for c in CATS if report["risk"][c]["tp"] + report["risk"][c]["fn"] > 0]
report["risk_summary"] = {
    "macro_f1_present": round(sum(report["risk"][c]["f1"] for c in CATS) / len(CATS), 3),
    "macro_f1_supported": round(sum(report["risk"][c]["f1"] for c in present_cats) / len(present_cats), 3) if present_cats else None,
    "supported_categories": present_cats,
    "exact_status_avg": round(sum(report["risk"][c]["exact_status_rate"] for c in CATS) / len(CATS), 3),
}

# ---------------- 结局 ----------------
gold_counter = Counter(row["final_outcome"] for row in gold_outcomes.values())
matched = sum(int(chat_outcomes[s]["pred_outcome"] == gold_outcomes[s]["final_outcome"]) for s in seqs)
report["outcome"] = {
    "gold_distribution": dict(gold_counter),
    "pred_distribution": dict(Counter(chat_outcomes[s]["pred_outcome"] for s in seqs)),
    "matched": matched,
    "accuracy": round(matched / len(seqs), 3),
    "prob_win_range": [min(chat_outcomes[s]["prob_win"] for s in seqs), max(chat_outcomes[s]["prob_win"] for s in seqs)],
}

# ---------------- 逐帧差异样例 ----------------
examples = []
for seq in seqs:
    diffs = []
    for cat in CATS:
        pred = chat_snaps[seq]["risks"][cat]
        gold = (gold_risks[seq].get(cat) or {})
        if pred["status"] != gold.get("status"):
            diffs.append(f"{cat}: {gold.get('status')} -> {pred['status']}")
    if diffs:
        examples.append({"seq": seq, "diffs": diffs[:5]})
report["first_diff_examples"] = examples[:5]

# ---------------- 输出 ----------------
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "gold_compare.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

lines = [
    f"# {CASE_NAME} 对话回放 vs 金标",
    "",
    f"- 商机：`{CASE}`，帧数 {len(seqs)}",
    f"- 风险 macro-F1（present 二分类，五类平均）：**{report['risk_summary']['macro_f1_present']}**"
    f"；有金标阳性的类别（{', '.join(present_cats)}）：**{report['risk_summary']['macro_f1_supported']}**",
    f"- 状态三分类完全一致率（五类平均）：{report['risk_summary']['exact_status_avg']}",
    f"- 结局：金标 {report['outcome']['gold_distribution']}，预测 {report['outcome']['pred_distribution']}，"
    f"一致 {matched}/{len(seqs)}（{report['outcome']['accuracy']}）",
    "",
    "| 类别 | gold present | 预测 present | TP/FP/FN/TN | P | R | F1 | 状态一致率 | 等级命中 |",
    "| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- |",
]
for cat in CATS:
    r = report["risk"][cat]
    lines.append(
        f"| {CAT_ZH[cat]} | {r['gold_present_count']} | {r['pred_present_count']} | "
        f"{r['tp']}/{r['fp']}/{r['fn']}/{r['tn']} | {r['precision']:.3f} | {r['recall']:.3f} | "
        f"{r['f1']:.3f} | {r['exact_status_rate']:.3f} | {r['level_hit']}/{r['level_total']} |"
    )

lines += ["", "## 状态混淆（金标 -> 预测）", ""]
for cat in CATS:
    r = report["risk"][cat]
    lines.append(f"- **{CAT_ZH[cat]}**：{json.dumps(r['confusion'], ensure_ascii=False)}；等级分布 预测 {r['pred_levels']} / 金标 {r['gold_levels']}")

lines += ["", "## 风险起点（onset）", ""]
for cat in CATS:
    o = report["onset"][cat]
    lines.append(f"- **{CAT_ZH[cat]}**：金标首次 present seq={o['gold_first']}，预测首次 present seq={o['pred_first']}")

lines += ["", "## 结局", ""]
lines.append(
    f"- 金标全部为 `{list(gold_counter)[0]}`，预测分布 `{report['outcome']['pred_distribution']}`，"
    f"一致 {matched}/{len(seqs)}；prob_win 区间 {report['outcome']['prob_win_range']}"
)
lines += ["", "## 前 5 帧差异", ""]
for item in examples[:5]:
    lines.append(f"- seq {item['seq']}：{'；'.join(item['diffs'])}")

(OUT / "gold_compare.md").write_text("\n".join(lines), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2)[:4000])
print("\n报告 ->", OUT / "gold_compare.md")

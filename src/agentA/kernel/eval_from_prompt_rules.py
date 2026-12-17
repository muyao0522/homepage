#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用训练集金标评测「从 prompt 抽取的规则集」到底判得对不对。

做法：
1. 加载 kernel/risk_rules.from_prompt.json（RuleEngine 直接加载）；
2. 逐 seq 累加语料（严格只用截至当前 seq 的 changes[].evidence，不偷看未来）；
3. 对每个快照，按类别判定：该类任一启用规则命中且有证据 -> present，否则 absent；
4. 与 01_训练集/<case>/risk_labels.jsonl 的 status 比对，按类算 P/R/F1；
5. 同时输出符合官方 schema 的 risk_predictions.jsonl，可用官方 evaluate.py 复核。

用法：
    python kernel/eval_from_prompt_rules.py
    python kernel/eval_from_prompt_rules.py --out-dir kernel/rules_eval
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.rules.rule_engine import RuleEngine  # noqa: E402
from sale_paths import TRAIN as DATASET  # noqa: E402

RULESET = HERE / "risk_rules.from_prompt.json"
CATEGORIES = ["budget", "decision_chain", "competition", "timeline", "relationship"]
# docs/02 §1.5 的字段前缀表（文档原有，不是从标签倒推）
FIELD_PREFIX = {
    "budget": ["budget"],
    "decision_chain": ["decision"],
    "competition": ["competition"],
    "timeline": ["timeline"],
}


def prf(tp: int, fp: int, fn: int) -> Tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def load_case(case: str) -> Tuple[List[dict], List[dict]]:
    feats = [json.loads(l) for l in (DATASET / case / "features.jsonl").read_text(encoding="utf-8-sig").splitlines() if l.strip()]
    gold = [json.loads(l) for l in (DATASET / case / "risk_labels.jsonl").read_text(encoding="utf-8-sig").splitlines() if l.strip()]
    return feats, gold


def active_rules(engine: RuleEngine) -> List[dict]:
    """只保留真正能触发的规则：disabled（约束/拦截型）和空条件规则一律剔除。"""
    return [
        r for r in engine.rules
        if not r.get("disabled") and r.get("when_all")
    ]


def seq_of(record_id: str) -> int:
    return int(record_id.rsplit("#", 1)[1])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(HERE / "rules_eval"))
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    engine = RuleEngine(RULESET)
    rules = active_rules(engine)

    cases = sorted(p.name for p in DATASET.iterdir() if (p / "risk_labels.jsonl").is_file())

    # ---- 统计容器 ----
    cat_stat = {c: {"tp": 0, "fp": 0, "fn": 0} for c in CATEGORIES}
    base_always = {c: {"tp": 0, "fp": 0, "fn": 0} for c in CATEGORIES}
    base_field = {c: {"tp": 0, "fp": 0, "fn": 0} for c in CATEGORIES}
    oracle = {c: {"tp": 0, "fp": 0, "fn": 0} for c in CATEGORIES}
    rule_first: Dict[str, Dict[str, Any]] = {}   # rule_id -> {case: (seq, gold_status_of_its_type)}
    rule_flips = Counter()
    predictions: List[dict] = []
    per_case = []

    for case in cases:
        feats, gold = load_case(case)
        gold_by_seq = {int(g["seq"]): g["risks"] for g in gold}

        corpus: List[Tuple[str, str]] = []
        seen_fields: set = set()
        flipped_seq: Dict[str, int] = {}

        for row in feats:
            seq = int(row["seq"])
            for ch in row.get("changes", []):
                if ch.get("evidence"):
                    corpus.append((f"{case}#{seq}", ch["evidence"]))
                if ch.get("field"):
                    seen_fields.add(ch["field"])

            fired = [f for f in engine.evaluate(corpus) if f.rule in rules]
            truth = gold_by_seq.get(seq, {})

            risks: Dict[str, Any] = {}
            for cat in CATEGORIES:
                hit = next((f for f in fired if f.rule["risk_type"] == cat), None)
                hit_all_cats = [f for f in fired if f.rule["risk_type"] == cat]
                present = hit is not None
                ev = []
                if present:
                    m = hit.evidence[0] if hit.evidence else None
                    if m is not None:
                        ev = [{"seq": seq_of(m.record_id), "quote": m.sentence}]
                gold_present = truth.get(cat, {}).get("status") == "present"

                # 主指标
                t = cat_stat[cat]
                if present and gold_present:
                    t["tp"] += 1
                elif present and not gold_present:
                    t["fp"] += 1
                elif gold_present and not present:
                    t["fn"] += 1
                # 基线1：全判 present
                b = base_always[cat]
                if gold_present: b["tp"] += 1
                else: b["fp"] += 1
                # 基线2：字段前缀
                pre = FIELD_PREFIX.get(cat, [])
                field_pred = any(any(s.startswith(x) for x in pre) for s in seen_fields) if pre else False
                bf = base_field[cat]
                if field_pred and gold_present: bf["tp"] += 1
                elif field_pred and not gold_present: bf["fp"] += 1
                elif gold_present and not field_pred: bf["fn"] += 1
                # 记录回退（present -> 非 present）
                if not present and cat in flipped_seq:
                    rule_flips[cat] += 1
                if present:
                    flipped_seq.setdefault(cat, seq)

                for fr in hit_all_cats:
                    rid = fr.rule["rule_id"]
                    rule_first.setdefault(rid, {})
                    if case not in rule_first[rid]:
                        rule_first[rid][case] = (seq, truth.get(cat, {}).get("status"),
                                                 [c for c in CATEGORIES if truth.get(c, {}).get("status") == "present"])

                risks[cat] = {
                    "status": "present" if present else "absent",
                    "level": "medium" if present else "low",
                    "claim": (hit.rule["explanation"] if present else "未命中任何判据"),
                    "evidence": ev,
                    "gaps": [g.get("question", "") for g in (hit.rule.get("gaps", []) if present else [])],
                }

            predictions.append({
                "case_id": case,
                "seq": seq,
                "context": {"stage": row.get("stage_after"), "cadence": row.get("cadence", {})},
                "risks": risks,
            })

        # 该 case 的 onset 对比（用于报告）
        for cat in CATEGORIES:
            g_on = next((int(g["seq"]) for g in gold if g["risks"][cat]["status"] == "present"), None)
            p_on = next((p["seq"] for p in predictions if p["case_id"] == case and p["risks"][cat]["status"] == "present"), None)
            per_case.append((case, cat, g_on, p_on))

    # ---- 输出 ----
    pred_path = out_dir / "risk_predictions.jsonl"
    with pred_path.open("w", encoding="utf-8") as fh:
        for row in predictions:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"规则集：{RULESET.name}  版本={engine.version}  启用规则={len(rules)}")
    print(f"样本：{len(cases)} 个 case / {len(predictions)} 个快照\n")

    print("== 1) 按类别：抽取规则的实测 P/R/F1 ==")
    macro = []
    for cat in CATEGORIES:
        p, r, f = prf(**cat_stat[cat])
        macro.append(f)
        t = cat_stat[cat]
        print(f"  {cat:15s} P={p:.3f} R={r:.3f} F1={f:.3f}   tp={t['tp']:3d} fp={t['fp']:3d} fn={t['fn']:3d}")
    print(f"  {'macro F1':15s} {sum(macro)/len(macro):.3f}")

    print("\n== 2) 基线对比（macro F1）==")
    for name, st in (("抽取规则", cat_stat), ("全判 present", base_always), ("字段前缀(docs §1.5)", base_field)):
        ms = [prf(**st[c])[2] for c in CATEGORIES]
        print(f"  {name:22s} {sum(ms)/len(ms):.3f}   " + " ".join(f"{c[:4]}={prf(**st[c])[2]:.2f}" for c in CATEGORIES))

    print("\n== 3) 每条规则首次触发的 seq vs 金标 onset（g=金标, p=预测）==")
    for r in rules:
        rid = r["rule_id"]
        got = rule_first.get(rid, {})
        if not got:
            print(f"  {rid:14s} {str(r['risk_type']):15s} 从未触发")
            continue
        parts = []
        for case, (seq, gstat, present_cats) in got.items():
            g_on = next((g_on for (c, cat, g_on, p_on) in per_case if c == case and cat == r["risk_type"]), None)
            mark = "✓" if g_on == seq else ("早" if g_on is not None and seq < g_on else ("晚" if g_on else "✗"))
            parts.append(f"{case[-2:]}:g{g_on}/p{seq}{mark}")
        print(f"  {rid:14s} {str(r['risk_type']):15s} " + " ".join(parts))

    print("\n== 4) 类型归属错位检查（规则触发时，它判的类在金标里是不是 present）==")
    for r in rules:
        rid = r["rule_id"]
        got = rule_first.get(rid, {})
        if not got:
            continue
        agree = sum(1 for _, (s, g, _) in got.items() if g == "present")
        total = len(got)
        if agree < total:
            print(f"  {rid:14s} 类型一致 {agree}/{total}  "
                  + " | ".join(f"{c}: 金标={g} 实为{[x[:4] for x in pc]}" for c, (s, g, pc) in got.items() if g != "present"))

    flips = sum(rule_flips.values())
    print(f"\n== 5) 状态回退（present -> 非 present）次数：{flips} ==")
    if flips:
        print("  原因：unless 条件后来成立（如出现书面批复），可见金标『只开不关』的形状规则集自己无法保持")

    print(f"\n预测文件：{pred_path}")
    print(f"官方复核：python 北科大_商机风险诊断_学生包_V3_6+2/evaluate.py --answers 北科大_商机风险诊断_学生包_V3_6+2/01_训练集 --risk {pred_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

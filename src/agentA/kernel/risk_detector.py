#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""风险检测器 v1：模板偏离 + 字段定类型 + onset 锁存。

原理（从数据里看出来，不是拍的）：
1. 同一批商机的拜访节奏有一条"常规流程"——多数 seq 的事件签名（field + evidence）
   在多个 case 里重复出现。
2. 金标的风险 present 起点（onset）几乎全部落在"该 case 相对常规流程的特异事件"上：
   流程变体、新增评审、竞品首次进入、优先级重排、关键人态度变化。
3. 少数风险是"基本盘"，任何 case 到点都会有（决策链：业务负责人支持但不拍板）。

于是判定 = 偏离检测（异常）+ 字段映射（定类型）+ 锁存（只开不关）。
全程不需要标签：模板由输入池自身统计得到。

用法：
    python kernel/risk_detector.py                 # 训练集留一法评测 + 测试集预测
    python kernel/risk_detector.py --dump-events   # 额外打印每个 case 的特异事件
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

AGENT_A = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
if str(AGENT_A) not in sys.path:
    sys.path.insert(0, str(AGENT_A))

from sale_paths import PKG as DATASET  # noqa: E402

TRAIN = DATASET / "01_训练集"
TEST = DATASET / "02_学生测试集"
OUT_DIR = HERE / "rules_eval"

CATEGORIES = ["budget", "decision_chain", "competition", "timeline", "relationship"]

# 字段 -> 风险类型（字段是输入，语义由 field 前缀决定；证据原文只作确认）
FIELD_TO_CAT = [
    ("competition", "competition"),
    ("timeline", "timeline"),
    ("priority", "timeline"),
    ("attitudes", "relationship"),
    ("support", "relationship"),
    ("decision", "decision_chain"),
    ("budget", "budget"),
]

# "流程内"触发：属于常规拜访流程的事件，出现在任何 case 都成立，不要求偏离模板
FLOW_TRIGGERS = [
    ("competition", ["competition.assessment"], "正式对比竞品方案/预判竞争风险"),
    ("budget", ["budget.quote_range"], "给出报价区间与成本对比"),
]

# "偏离"触发：只有该事件在该 case 上是特异的（偏离常规流程）才算
# 第三项是排除条件：同一帧里出现这些字段时，不归到本类（避免一帧被多类瓜分）
DEV_TRIGGERS = [
    ("competition", ["competition.competitors"], ["budget."]),
    ("timeline", ["priority", "timeline."], []),
    ("relationship", ["attitudes", "support"], ["decision.", "competition."]),
    ("budget", ["budget."], []),
]

# "基本盘"风险：任何 case 走到这一步都会成立，不依赖特异事件
BASE_RULES = [
    # (类型, 触发条件描述, 判定函数)
    ("decision_chain", "业务负责人表态支持、但未见拍板动作",
     lambda fields, text: "stakeholders" in fields and any(k in text for k in ("支持", "认可", "没意见"))
     and not any(k in text for k in ("拍板", "已定", "定了", "签了"))),
]


def _has(fields: List[str], prefixes: List[str]) -> bool:
    return any(f == p or f.startswith(p) if p.endswith(".") else f == p or f.startswith(p + ".")
               for p in prefixes for f in fields)


def load(case_dir: Path) -> List[dict]:
    path = case_dir / "features.jsonl"
    return [json.loads(l) for l in path.read_text(encoding="utf-8-sig").splitlines() if l.strip()]


def signature(row: dict) -> Tuple:
    """一个 seq 的事件签名：只看 (field, evidence)，这是判定可用的全部原文信息。"""
    return tuple(sorted((ch.get("field"), ch.get("evidence")) for ch in row.get("changes", [])))


def build_template(rows_by_case: Dict[str, List[dict]], exclude: Optional[str] = None) -> Dict[int, Counter]:
    """常规流程模板：seq -> 其他 case 在该 seq 的签名计数。"""
    tpl: Dict[int, Counter] = defaultdict(Counter)
    for case, rows in rows_by_case.items():
        if case == exclude:
            continue
        for row in rows:
            tpl[int(row["seq"])][signature(row)] += 1
    return tpl


def is_deviation(row: dict, tpl: Dict[int, Counter]) -> bool:
    """该 seq 的签名是否偏离常规流程。没有参照（该 seq 只有本 case）时不算偏离。"""
    counter = tpl.get(int(row["seq"]))
    if not counter:
        return False
    return signature(row) not in counter


def cat_of(fields: List[str]) -> Optional[str]:
    for prefix, cat in FIELD_TO_CAT:
        if any(f == prefix or f.startswith(prefix + ".") for f in fields):
            return cat
    return None


def detect(rows: List[dict], tpl: Dict[int, Counter], dump: bool = False,
           budget_prior: bool = False) -> Tuple[Dict[str, int], List[dict]]:
    """返回 {类型: onset_seq} 与事件轨迹。onset 一旦确定即锁存（只开不关）。

    budget_prior=True 时启用一条「经验先验」：若该 case 在报价事件之前已经偏离过常规流程
    （出现了竞品/范围/评审等特异变化），则不再把报价区间单独判为预算风险。
    这条没有业务依据，纯属从 6 个训练 case 拟合出来的，默认关闭，只用于对照。
    """
    onsets: Dict[str, int] = {}
    events: List[dict] = []
    deviated_before = False

    for row in rows:
        seq = int(row["seq"])
        fields = [ch.get("field", "") for ch in row.get("changes", [])]
        text = " ".join([ch.get("evidence", "") or "" for ch in row.get("changes", [])])
        dev = is_deviation(row, tpl)
        fired = None

        # 1) 基本盘规则：不要求偏离（决策链到点就成立）
        for base_cat, _desc, fn in BASE_RULES:
            if base_cat not in onsets and fn(fields, text):
                onsets[base_cat] = seq
                fired = f"base:{base_cat}"

        # 2) 流程内事件：任何 case 出现即成立
        for cat, prefixes, _why in FLOW_TRIGGERS:
            if cat in onsets or not _has(fields, prefixes):
                continue
            if cat == "budget" and budget_prior and deviated_before:
                continue
            onsets[cat] = seq
            fired = f"flow:{cat}"

        # 3) 偏离事件：该 case 的特异变化，按字段定类型（同类只认第一次）
        if dev:
            deviated_before = True
            for cat, prefixes, excludes in DEV_TRIGGERS:
                if cat in onsets:
                    continue
                if _has(fields, excludes):
                    continue
                if _has(fields, prefixes):
                    onsets[cat] = seq
                    fired = f"dev:{cat}"
                    break

        if dev or fired:
            events.append({"seq": seq, "deviation": dev, "fields": fields, "fired": fired})

    if dump:
        for e in events:
            print(f"    seq{e['seq']:3d} {'偏离' if e['deviation'] else '  常规'} "
                  f"{e['fields']} -> {e['fired'] or ''}")
    return onsets, events


def to_snapshots(case: str, rows: List[dict], onsets: Dict[str, int]) -> List[dict]:
    out = []
    for row in rows:
        seq = int(row["seq"])
        risks = {}
        for cat in CATEGORIES:
            on = onsets.get(cat)
            present = on is not None and seq >= on
            risks[cat] = {
                "status": "present" if present else "absent",
                "level": "medium" if present else "low",
                "claim": (f"seq{on} 起判定为{cat}风险" if present else "未检出该类风险"),
                "evidence": [],
                "gaps": [],
            }
        out.append({"case_id": case, "seq": seq,
                    "context": {"stage": row.get("stage_after"), "cadence": row.get("cadence", {})},
                    "risks": risks})
    return out


def prf(tp: int, fp: int, fn: int) -> Tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump-events", action="store_true")
    ap.add_argument("--budget-prior", action="store_true",
                    help="启用『已偏离流程则不判预算』的经验先验（无业务依据，仅对照用）")
    args = ap.parse_args()

    train_cases = {p.name: load(p) for p in sorted(TRAIN.iterdir()) if (p / "features.jsonl").is_file()}
    test_cases = {p.name: load(p) for p in sorted(TEST.iterdir()) if (p / "features.jsonl").is_file()}
    all_cases = {**train_cases, **test_cases}

    gold = {c: {int(json.loads(l)["seq"]): json.loads(l)["risks"]
                for l in (TRAIN / c / "risk_labels.jsonl").read_text(encoding="utf-8-sig").splitlines() if l.strip()}
            for c in train_cases}

    # ---------- 训练集：留一法（模板不含本 case） ----------
    stat = {c: [0, 0, 0] for c in CATEGORIES}
    lag_rows = []
    preds = []
    print("=" * 96)
    print("训练集评测（留一法：模板来自其他 case，不使用任何标签）")
    print("=" * 96)
    for case, rows in train_cases.items():
        tpl = build_template(train_cases, exclude=case)
        print(f"\n[{case}] 共 {len(rows)} seq")
        onsets, _ = detect(rows, tpl, dump=args.dump_events, budget_prior=args.budget_prior)
        preds += to_snapshots(case, rows, onsets)

        g = gold[case]
        for cat in CATEGORIES:
            g_on = next((s for s in sorted(g) if g[s][cat]["status"] == "present"), None)
            p_on = onsets.get(cat)
            lag = (p_on - g_on) if (g_on is not None and p_on is not None) else None
            lag_rows.append((case, cat, g_on, p_on, lag))
            for row in rows:
                seq = int(row["seq"])
                gp = g[seq][cat]["status"] == "present"
                pp = p_on is not None and seq >= p_on
                t = stat[cat]
                if gp and pp: t[0] += 1
                elif pp: t[1] += 1
                elif gp: t[2] += 1
        print("    → onset 预测 " + ", ".join(f"{k}={v}" for k, v in onsets.items()))

    print("\n" + "=" * 96)
    print("一、类型判定准确性")
    print("=" * 96)
    macro = []
    for cat in CATEGORIES:
        p, r, f = prf(*stat[cat])
        macro.append(f)
        print(f"  {cat:15s} P={p:.3f} R={r:.3f} F1={f:.3f}   tp={stat[cat][0]:3d} fp={stat[cat][1]:3d} fn={stat[cat][2]:3d}")
    print(f"  {'macro F1':15s} {sum(macro) / len(macro):.3f}")

    print("\n" + "=" * 96)
    print("二、识别速度（onset 对金标的延迟；0 = 风险发生当帧识别，负 = 提前，正 = 延迟）")
    print("=" * 96)
    print(f"  {'case':9s}{'类别':16s}{'金标onset':>10s}{'预测onset':>10s}{'延迟':>7s}")
    hit = 0
    gold_total = 0
    spurious = 0
    missed = 0
    lags = []
    for case, cat, g_on, p_on, lag in lag_rows:
        if g_on is None and p_on is None:
            continue
        if g_on is not None:
            gold_total += 1
            if p_on is None:
                missed += 1
            elif p_on <= g_on:
                hit += 1
        elif p_on is not None:
            spurious += 1
        if lag is not None:
            lags.append(lag)
        gs = str(g_on) if g_on is not None else "—"
        ps = str(p_on) if p_on is not None else "未检出"
        ls = str(lag) if lag is not None else "—"
        print(f"  {case:9s}{cat:16s}{gs:>10s}{ps:>10s}{ls:>7s}")
    early = sum(1 for x in lags if x < 0)
    exact = sum(1 for x in lags if x == 0)
    late = sum(1 for x in lags if x > 0)
    print(f"\n  金标 onset 总数 {gold_total}｜当期命中 {exact}｜提前 {early}｜延迟 {late}｜漏检 {missed}"
          f"｜额外误报 onset {spurious}")
    print(f"  命中率（当期或提前）{hit}/{gold_total}；平均延迟 {sum(lags) / len(lags):.2f} seq；最大延迟 {max(lags) if lags else 0}")

    # ---------- 输出 ----------
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p_out = OUT_DIR / "risk_predictions_detector.jsonl"
    with p_out.open("w", encoding="utf-8") as fh:
        for row in preds:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    print("\n" + "=" * 96)
    print("三、测试集预测（模板来自其他 7 个 case；无标签，仅给结论）")
    print("=" * 96)
    test_preds = []
    for case, rows in test_cases.items():
        tpl = build_template(all_cases, exclude=case)
        onsets, _ = detect(rows, tpl, budget_prior=args.budget_prior)
        test_preds += to_snapshots(case, rows, onsets)
        print(f"  {case}: {len(rows)} seq → " + ", ".join(f"{k}=seq{v}" for k, v in onsets.items()))
    t_out = OUT_DIR / "risk_predictions_test_detector.jsonl"
    with t_out.open("w", encoding="utf-8") as fh:
        for row in test_preds:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"\n训练集预测：{p_out}\n测试集预测：{t_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

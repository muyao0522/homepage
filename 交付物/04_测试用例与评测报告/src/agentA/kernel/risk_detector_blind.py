#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""风险检测器 v2「盲设计版」——设计阶段不使用任何标签。

# 信息来源声明（只看这些）
1. docs/02_输入输出规范.md §1.2–§1.5：字段定义、五类口径、field 前缀与五类的对应表
2. P6「五类业务风险」表：每类的『先问什么 / 有风险的样子 / 不能算』
   （经 rules/risk_rules.seed.json 与 docs 落地，二者均先于本次评测存在）
3. docs/02 §1.4 第 4 条：技术类（verification/integration/solution/acceptance）不是业务风险
4. docs/02 §6：证据是累计池；「同一 case 后期风险消失」几乎不发生 → 采用锁存（只开不关）
5. features.jsonl 的原文（输入，可看）：用于识别『议题句』（确认/了解/核实… = 待办而非事实）

# 明确不使用
risk_labels.jsonl（任何 case）、risk_labels 派生的 onset 位置、任何按标签调参的行为。

# 预登记期望
在 6 个训练 case 上，macro F1 预期落在 0.40–0.65。低于这个区间说明判据太空，
高于这个区间说明我不自觉地用了标签信息。

# 设计约束
- 不做「模板偏离检测」（那是从上一次看标签后反推出来的，属于作弊）
- 不做任何 case 级的特判
- 规则一旦写定即封存：先算 rules 的 sha256，再跑评测，跑完不改

用法：
    python kernel/risk_detector_blind.py
"""
from __future__ import annotations

import hashlib
import json
import sys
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

# ---- 来源 1：docs/02 §1.5 field 前缀 → 五类（文档原表；verification/integration/solution/
#      acceptance/requirements/exclusions 被 §1.4 与 §1.5 明确排除在外）----
FIELD_SCOPE = {
    "budget": ["budget"],
    "decision_chain": ["decision"],
    "competition": ["competition"],
    "timeline": ["timeline"],
    "relationship": ["attitudes", "support"],
}

# ---- 来源 2：P6『有风险的样子』原话里抽取的风险状态词 ----
RISK_PHRASE = {
    "budget": ["没有额度", "无额度", "未批", "还没批", "未上会", "上不了会", "跨年", "明年", "冻结",
               "砍掉", "缩减", "没定", "待批", "在走流程", "不确定", "说不清", "没落实"],
    "decision_chain": ["只见", "只接触", "只跟", "未排期", "没排期", "还没排", "回避", "不见",
                       "不参与", "加了一道", "新增", "没见到", "没见过", "走不了", "要上会"],
    "competition": ["竞品", "竞争对手", "友商", "另一家", "POC", "试用", "比选", "比价",
                    "自研", "自建", "试点"],
    "timeline": ["后移", "推迟", "延期", "取消", "变大", "扩大", "来不及", "赶不上",
                 "前置", "未完成", "拖了", "加急"],
    "relationship": ["调岗", "离职", "换人", "不落地", "变慢", "拖延", "联系不上",
                     "态度", "不配合", "冷淡"],
}

# ---- 来源 5：议题句（把「待办」误当成「事实」是 §1.5 明确警告的假阳性来源）----
AGENDA = ["确认", "了解", "核实", "明确", "梳理", "准备", "安排", "沟通", "汇报", "跟进", "讨论"]

# ---- 来源 2 补充：P6『不能算』列的正面用法 ----
# 决策链：业务负责人表态支持但没有拍板证据 → 本身就是决策链风险（P6 明确「不能把业务负责人支持当成决策已定」）
SUPPORT_WORDS = ["支持", "认可", "没意见", "同意"]
AUTHORITY_WORDS = ["拍板", "已定", "定了", "签了", "批准了", "决策了"]


def rules_fingerprint() -> str:
    """把规则集算成 sha256，用于封存（跑评测前先打印，事后不可改）。"""
    blob = json.dumps({
        "FIELD_SCOPE": FIELD_SCOPE, "RISK_PHRASE": RISK_PHRASE,
        "AGENDA": AGENDA, "SUPPORT_WORDS": SUPPORT_WORDS, "AUTHORITY_WORDS": AUTHORITY_WORDS,
    }, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def load(case_dir: Path) -> List[dict]:
    return [json.loads(l) for l in (case_dir / "features.jsonl").read_text(encoding="utf-8-sig").splitlines() if l.strip()]


def in_scope(field: str, prefixes: List[str]) -> bool:
    return any(field == p or field.startswith(p + ".") for p in prefixes)


def is_agenda(text: str) -> bool:
    """待办/议题句：以「确认/了解/核实…」起头的动作项，不是已发生的事实。"""
    head = text.strip()[:12]
    return any(head.startswith(w) or (w in head and not any(k in head for k in ("已", "未", "没"))) for w in AGENDA)


def detect(rows: List[dict], extra_phrases: Dict[str, List[str]] | None = None) -> Dict[str, int]:
    """逐 seq 因果推进；某类一旦判定 present 即锁存（docs/02 §6）。

    extra_phrases 只给交互式自建商机用（对话里的口语说法），
    不影响封存评测：默认 None 时行为与原来完全一致。
    """
    onsets: Dict[str, int] = {}
    phrases = RISK_PHRASE
    if extra_phrases:
        phrases = {
            cat: [*RISK_PHRASE[cat], *extra_phrases.get(cat, [])] for cat in CATEGORIES
        }

    for row in rows:
        seq = int(row["seq"])
        for ch in row.get("changes", []):
            field = ch.get("field", "") or ""
            evidence = (ch.get("evidence") or "").strip()
            if not evidence:
                continue
            for cat in CATEGORIES:
                if cat in onsets:
                    continue

                # 规则 A：决策链基本盘（P6『不能算』的正面用法）
                if cat == "decision_chain" and field == "stakeholders":
                    if any(w in evidence for w in SUPPORT_WORDS) and not any(w in evidence for w in AUTHORITY_WORDS):
                        onsets[cat] = seq
                        continue

                # 规则 B：字段在范围内 + 原文命中该类风险状态词 + 不是议题句
                if not in_scope(field, FIELD_SCOPE[cat]):
                    continue
                if is_agenda(evidence):
                    continue
                if any(k in evidence for k in phrases[cat]):
                    onsets[cat] = seq
    return onsets


def snapshots(case: str, rows: List[dict], onsets: Dict[str, int]) -> List[dict]:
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
                "claim": (f"seq{on} 起按 P6 判据判定为{cat}风险" if present else "未检出"),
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
    print(f"规则集指纹（设计封存用）：{rules_fingerprint()}")
    print("信息来源：docs/02 §1.2–1.5、P6 五类表、§1.4 技术类排除、§6 锁存、features 原文")
    print("未使用：risk_labels.jsonl（只在下面打分环节读取）\n")

    cases = {p.name: load(p) for p in sorted(TRAIN.iterdir()) if (p / "features.jsonl").is_file()}
    stat = {c: [0, 0, 0] for c in CATEGORIES}
    lag_rows = []
    preds = []

    for case, rows in cases.items():
        onsets = detect(rows)
        preds += snapshots(case, rows, onsets)
        # ---- 以下才第一次接触标签，仅用于打分 ----
        gold = {int(json.loads(l)["seq"]): json.loads(l)["risks"]
                for l in (TRAIN / case / "risk_labels.jsonl").read_text(encoding="utf-8-sig").splitlines() if l.strip()}
        print(f"[{case}] 预测 onset：" + (", ".join(f"{k}={v}" for k, v in onsets.items()) or "无"))
        for cat in CATEGORIES:
            g_on = next((s for s in sorted(gold) if gold[s][cat]["status"] == "present"), None)
            p_on = onsets.get(cat)
            lag_rows.append((case, cat, g_on, p_on))
            for row in rows:
                seq = int(row["seq"])
                gp = gold[seq][cat]["status"] == "present"
                pp = p_on is not None and seq >= p_on
                t = stat[cat]
                if gp and pp: t[0] += 1
                elif pp: t[1] += 1
                elif gp: t[2] += 1

    print("\n" + "=" * 78)
    print("一、类型判定（盲设计，未看标签）")
    print("=" * 78)
    macro = []
    for cat in CATEGORIES:
        p, r, f = prf(*stat[cat])
        macro.append(f)
        print(f"  {cat:15s} P={p:.3f} R={r:.3f} F1={f:.3f}   tp={stat[cat][0]:3d} fp={stat[cat][1]:3d} fn={stat[cat][2]:3d}")
    print(f"  {'macro F1':15s} {sum(macro) / len(macro):.3f}")

    print("\n" + "=" * 78)
    print("二、识别时机")
    print("=" * 78)
    exact = early = late = miss = spurious = 0
    for case, cat, g_on, p_on in lag_rows:
        if g_on is None and p_on is None:
            continue
        if g_on is not None:
            if p_on is None:
                miss += 1
            elif p_on == g_on:
                exact += 1
            elif p_on < g_on:
                early += 1
            else:
                late += 1
        elif p_on is not None:
            spurious += 1
        g_txt = "—" if g_on is None else g_on
        p_txt = "未检出" if p_on is None else p_on
        print(f"  {case:9s}{cat:16s}金标={g_txt:>4}   预测={p_txt}")
    print(f"\n  当期 {exact}｜提前 {early}｜延迟 {late}｜漏检 {miss}｜额外误报 onset {spurious}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "risk_predictions_blind.jsonl"
    with out.open("w", encoding="utf-8") as fh:
        for row in preds:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"\n预测文件：{out}")

    print("\n" + "=" * 78)
    print("三、测试集预测（同样规则，无标签）")
    print("=" * 78)
    for p in sorted(TEST.iterdir()):
        if (p / "features.jsonl").is_file():
            rows = load(p)
            print(f"  {p.name}: {len(rows)} seq → " + (", ".join(f"{k}=seq{v}" for k, v in detect(rows).items()) or "无"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

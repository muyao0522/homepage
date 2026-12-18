# -*- coding: utf-8 -*-
"""Deterministic StrategyBundle generation.

This is the offline backbone.  It must always produce a valid bundle, even
when no LLM is configured.  The LLM layer may later rewrite the language, but
it must not change the main risk or the two archetypes.
"""
from __future__ import annotations

from .archetypes import ARCHETYPE_METRICS, select_archetypes
from .output_contract import CONTRACT_VERSION

CATEGORY_DEFAULT_GAPS = {
    "budget": "预算归属/额度/上会时间",
    "decision_chain": "最终决策人/评审节点/采购法务参与",
    "competition": "竞品名称/进展/客户选型标准",
    "timeline": "目标节点/关键前置条件",
    "relationship": "关键人当前状态/后续推动人",
}

CATEGORY_ASSUMPTIONS = {
    "budget": ["预算可能跨年度或需要上会审批"],
    "decision_chain": ["最终拍板人可能尚未出现在现有沟通中"],
    "competition": ["竞品可能已进入客户评估范围"],
    "timeline": ["目标节点可能受客户内部流程影响"],
    "relationship": ["关键人可能发生变动或优先级变化"],
}

DEFAULT_QUESTIONS = {
    "budget": ["预算归属哪个专项？", "额度上限与上会时间？", "谁有最终审批权？"],
    "decision_chain": ["最终决策人是谁？", "评审/采购/法务节点？", "是否存在一票否决角色？"],
    "competition": ["竞品名称与进展？", "客户选型标准？", "是否已经做过 POC？"],
    "timeline": ["目标节点是什么？", "关键前置条件？", "哪些环节不受控？"],
    "relationship": ["关键人当前状态？", "后续推动人是谁？", "是否有新的赞助者？"],
}

NOT_CLAIMED = ["预算已批", "客户已选择我们", "合同已签约"]

NOT_CLAIMED_BY_CATEGORY = {
    "budget": ["预算已批", "预算额度已确认"],
    "decision_chain": ["决策人已同意", "审批已全部通过"],
    "competition": ["客户已选择我们", "竞品已出局"],
    "timeline": ["客户已确认最终节点"],
    "relationship": ["关键人已明确支持"],
}

INFO_PREFERRED = {
    "budget": "information_route",
    "decision_chain": "path_mapping",
    "competition": "value_proof",
    "timeline": "expectation_management",
    "relationship": "low_cost_maintain",
}


def _fill(text: str, category: str, gaps: list[str], stage: str) -> str:
    gap_text = "、".join(gaps[:3]) if gaps else CATEGORY_DEFAULT_GAPS.get(category, "关键信息缺口")
    return text.replace("{gaps}", gap_text).replace("{stage}", stage or "当前阶段")


def _action_basis(
    main_risk: dict,
    category: str,
    gaps: list[str],
    index: int,
) -> dict:
    """Prefer distinct evidence refs, then fall back to distinct gaps.

    Reusing the same quote for every action makes the strategy look grounded
    while providing no extra verification, so evidence/gap rotation is
    deliberate.
    """
    refs = main_risk.get("evidence_refs") or []
    if refs and index < len(refs):
        ref = refs[index]
        return {
            "type": "evidence",
            "seq": ref["seq"],
            "quote": ref["quote"],
        }
    gap_index = index - len(refs) if refs else index
    if gaps:
        gap = gaps[gap_index % len(gaps)]
    else:
        gap = CATEGORY_DEFAULT_GAPS.get(category, "关键信息缺口")
    return {"type": "gap", "gap": gap}


def _action_why(what: str, output: str, basis: dict, index: int) -> str:
    if basis["type"] == "evidence":
        quote = str(basis["quote"])[:50]
        if index == 0:
            return (
                f"主风险依据 seq {basis['seq']}「{quote}」；这一步先{what}，"
                f"拿到{output}，为后续动作提供前提。"
            )
        return (
            f"在拿到上一步产出后，再{what}，产出{output}；"
            f"它依赖 seq {basis['seq']}「{quote}」所反映的主风险被确认。"
        )
    gap = basis.get("gap", "关键信息缺口")
    if index == 0:
        return f"主风险仍有缺口「{gap}」；这一步先{what}，拿到{output}，补齐这个前提。"
    return f"在拿到上一步产出后，再{what}，产出{output}；它依赖缺口「{gap}」被确认。"


def _build_strategy(
    archetype: dict,
    main_risk: dict,
    strategy_id: str,
    gaps: list[str],
    stage: str,
) -> dict:
    category = main_risk["category"]
    metrics = ARCHETYPE_METRICS.get(archetype["id"], {})
    actions = []
    for index, action in enumerate(archetype["actions"]):
        what = _fill(action["what"], category, gaps, stage)
        basis = _action_basis(main_risk, category, gaps, index)
        actions.append(
            {
                "when": action["when"],
                "who": action["who"],
                "what": what,
                "output": action["output"],
                "why": _action_why(what, action["output"], basis, index),
                "basis": basis,
            }
        )
    steps = [action["what"] for action in actions]
    prerequisite = archetype["prerequisites"][0] if archetype["prerequisites"] else "关键前提"
    if len(steps) <= 1:
        sequence_rationale = f"先{steps[0] if steps else '确认关键前提'}。顺序依据：{prerequisite}是后续动作成立的前提。"
    else:
        sequence_rationale = (
            f"先{steps[0]}；再" + "；再".join(steps[1:])
            + f"。顺序依据：{prerequisite}是后续动作成立的前提。"
        )
    return {
        "id": strategy_id,
        "name": archetype["name"],
        "archetype": archetype["id"],
        "target_risk": category,
        "actions": actions,
        "sequence_rationale": sequence_rationale,
        "prerequisites": list(archetype["prerequisites"]),
        "benefits": list(archetype["benefits"]),
        "benefit_metrics": list(metrics.get("benefit_metrics", [])),
        "costs": list(archetype["costs"]),
        "cost_breakdown": dict(metrics.get("cost_breakdown", {})),
        "new_risks": list(archetype["new_risks"]),
        "verification": _fill(archetype["verification"], category, gaps, stage),
        "stop_condition": _fill(archetype["stop_condition"], category, gaps, stage),
        "suitability": _fill(archetype["suitability"], category, gaps, stage),
    }


def _preferred_archetype(main_risk: dict, gaps: list[str], mode: str) -> str:
    category = main_risk["category"]
    status = main_risk["status"]
    level = main_risk["level"]

    if mode == "information_insufficient" or status in ("uncertain", "absent"):
        return INFO_PREFERRED[category]

    if category == "budget":
        gap_text = " ".join(gaps)
        if any(word in gap_text for word in ("审批", "上会", "额度", "批复")):
            return "information_route"
        return "solution_fit"
    if category == "decision_chain":
        return "lateral_alignment" if level in ("high", "critical") else "path_mapping"
    if category == "competition":
        return "value_proof"
    if category == "timeline":
        return "scope_for_time" if level in ("high", "critical") else "expectation_management"
    if category == "relationship":
        return "relationship_rebuild" if level in ("high", "critical") else "low_cost_maintain"
    return ""


def _join(items) -> str:
    if isinstance(items, list):
        return "；".join(str(item) for item in items if str(item).strip())
    return str(items or "").strip()


def build_matrix(strategies: list[dict]) -> list[dict]:
    first, second = strategies[0], strategies[1]
    rows = []
    for dimension, key in (
        ("适用条件", "prerequisites"),
        ("收益", "benefits"),
        ("代价", "costs"),
        ("新风险", "new_risks"),
        ("验证信号", "verification"),
        ("止损条件", "stop_condition"),
    ):
        rows.append(
            {
                "dimension": dimension,
                "A": _join(first.get(key)),
                "B": _join(second.get(key)),
            }
        )
    return rows


def build_recommendation_context(strategies: list[dict], recommendation: str) -> dict:
    preferred = next(
        (item for item in strategies if item["id"] == recommendation),
        strategies[0],
    )
    other = next(item for item in strategies if item["id"] != preferred["id"])
    other_prerequisite = (
        other["prerequisites"][0] if other["prerequisites"] else "关键前提"
    )
    reason = (
        f"当前选择 {preferred['id']}：{preferred['suitability']}；"
        f"而 {other['id']} 需要先满足“{other_prerequisite}”，当前尚未确认。"
    )
    switch_conditions = [
        f"如果“{other_prerequisite}”成立，可切换到 {other['id']}。",
        f"如果{preferred['stop_condition']}，应停止 {preferred['id']} 并重新评估。",
        "如果主风险等级或阶段发生变化，重新比较 A/B。",
    ]
    return {
        "recommendation_reason": reason,
        "switch_conditions": switch_conditions,
    }


def _build_comparison(strategies: list[dict], preferred_archetype: str) -> dict:
    preferred = next(
        (item for item in strategies if item["archetype"] == preferred_archetype),
        strategies[0],
    )
    other = next(item for item in strategies if item["id"] != preferred["id"])
    other_cost = other["costs"][0] if other["costs"] else "实施成本较高"
    why_not_other = (
        f"{other['id']}（{other['name']}）的主要代价是{other_cost}；"
        f"当前“{other['suitability']}”这一前提尚未确认。"
    )
    return {
        "dimensions": ["适用条件", "收益", "代价", "新风险", "验证信号", "止损条件"],
        "matrix": build_matrix(strategies),
        "recommendation": preferred["id"],
        "why_not_other": why_not_other,
        **build_recommendation_context(strategies, preferred["id"]),
    }


def _pending_questions(category: str, gaps: list[str]) -> list[str]:
    # 校验要求 pending_questions 覆盖主风险的全部缺口，不能截断
    questions = [gap for gap in dict.fromkeys(gaps) if gap]
    for question in DEFAULT_QUESTIONS.get(category, []):
        if len(questions) >= 3:
            break
        if question not in questions:
            questions.append(question)
    return questions[:8]


def _fact_boundary(
    main_risk: dict,
    stage: str,
    gaps: list[str],
    seq: int | None = None,
) -> dict:
    category = main_risk["category"]
    known = [
        f"{category}: {main_risk['status']}/{main_risk['level']}",
        f"stage: {stage or '未知'}",
    ]
    if isinstance(seq, int) and not isinstance(seq, bool) and seq > 0:
        known.append(f"截至 seq {seq} 的快照")
    for ref in main_risk.get("evidence_refs", [])[:2]:
        quote = str(ref.get("quote") or "")
        # What-if patches inject synthetic evidence; never present it as a
        # recorded fact.
        if "what-if" in quote.lower() or "条件变化" in quote:
            continue
        known.append(f"seq {ref['seq']}: {quote[:80]}")

    assumptions = list(CATEGORY_ASSUMPTIONS.get(category, []))
    if main_risk["status"] in ("uncertain", "absent"):
        assumptions.insert(0, "当前信息不足，主风险判断为待验证假设")
    if gaps:
        assumptions.append(f"需要确认：{'、'.join(gaps[:3])}")
    for ref in main_risk.get("evidence_refs", []):
        quote = str(ref.get("quote") or "")
        if "what-if" in quote.lower() or "条件变化" in quote:
            assumptions.append(f"what-if 假设（非记录事实）：{quote[:80]}")

    not_claimed = list(NOT_CLAIMED)
    for item in NOT_CLAIMED_BY_CATEGORY.get(category, []):
        if item not in not_claimed:
            not_claimed.append(item)
    for gap in gaps[:3]:
        item = f"未确认：{gap}"
        if item not in not_claimed:
            not_claimed.append(item)

    return {
        "known": known,
        "assumptions": assumptions,
        "not_claimed": not_claimed,
    }


def build_next_visit(
    strategies: list[dict],
    comparison: dict,
    main_risk: dict,
    pending_questions: list[str],
) -> dict:
    recommended = next(
        (
            strategy
            for strategy in strategies
            if strategy["id"] == comparison["recommendation"]
        ),
        strategies[0],
    )
    actions = recommended["actions"]
    first = actions[0]
    next_actions = [first]
    follow_ups = []
    for action in actions[1:]:
        if action["when"] == first["when"]:
            next_actions.append(action)
        else:
            follow_ups.append(
                {
                    "when": action["when"],
                    "what": action["what"],
                    "output": action["output"],
                }
            )
    return {
        "strategy_id": recommended["id"],
        "goal": f"推进 {main_risk['category']} 风险：{main_risk['reason']}",
        "agenda": [action["what"] for action in next_actions],
        "questions": pending_questions[:3],
        "desired_outputs": [action["output"] for action in next_actions],
        "follow_ups": follow_ups,
        "owner": first["who"],
        "timing": first["when"],
        "success_signal": recommended["verification"],
    }


def build_bundle(norm_snapshot: dict, selection: dict) -> dict:
    """Build a complete StrategyBundle from a normalized snapshot and selection."""
    main_risk = dict(selection["main_risk"])
    category = main_risk["category"]
    stage = norm_snapshot["context"].get("stage") or ""
    gaps = list(norm_snapshot["risks"][category].get("gaps", []))

    main_risk["runner_up"] = selection["runner_up"]
    main_risk["why_not_runner_up"] = selection["why_not_runner_up"]

    main_risk_state = norm_snapshot["risks"][category]
    archetypes = select_archetypes(
        category=category,
        status=main_risk["status"],
        level=main_risk["level"],
        mode=selection["mode"],
        evidence_count=int(main_risk_state.get("evidence_count") or 0),
        gaps_count=int(main_risk_state.get("gaps_count") or 0),
    )
    strategies = [
        _build_strategy(archetype, main_risk, strategy_id, gaps, stage)
        for strategy_id, archetype in zip(("A", "B"), archetypes)
    ]

    preferred_archetype = _preferred_archetype(main_risk, gaps, selection["mode"])
    comparison = _build_comparison(strategies, preferred_archetype)
    pending_questions = _pending_questions(category, gaps)
    next_visit = build_next_visit(
        strategies, comparison, main_risk, pending_questions
    )

    return {
        "contract_version": CONTRACT_VERSION,
        "case_id": norm_snapshot["case_id"],
        "seq": norm_snapshot["seq"],
        "mode": selection["mode"],
        "main_risk": main_risk,
        "secondary_risks": list(selection["secondary_risks"]),
        "strategies": strategies,
        "comparison": comparison,
        "next_visit": next_visit,
        "pending_questions": pending_questions,
        "fact_boundary": _fact_boundary(
            main_risk,
            stage,
            gaps,
            seq=norm_snapshot.get("seq"),
        ),
    }

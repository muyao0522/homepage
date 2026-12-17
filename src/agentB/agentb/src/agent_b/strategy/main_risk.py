# -*- coding: utf-8 -*-
"""Business-rule main-risk selection for T3 strategy reasoning.

There are no weights and no numeric scores.  The selection is a lexicographic
rule hierarchy:

1. absent risks are excluded;
2. risks are grouped into explicit status x level priority bands;
3. inside the same band, an ordered business-rule table decides;
4. if the runner-up is in the same band, ``tie`` is true so the card can show
   both risks instead of pretending the choice is certain.

The rule table is intentionally readable and reviewable.  It is still a
business policy, not ground truth.
"""
from __future__ import annotations

from .snapshot import CATEGORIES

# Bands are ordered from highest to lowest priority.  This is an ordinal
# ladder, not a weighted score.
PRIORITY_BANDS = (
    "present_critical",
    "present_high",
    "uncertain_critical",
    "present_medium",
    "uncertain_high",
    "uncertain_medium",
    "present_low",
    "uncertain_low",
)

BAND_LABELS = {
    "present_critical": "已确认 / 严重",
    "present_high": "已确认 / 高",
    "uncertain_critical": "待确认 / 严重",
    "present_medium": "已确认 / 中",
    "uncertain_high": "待确认 / 高",
    "uncertain_medium": "待确认 / 中",
    "present_low": "已确认 / 低",
    "uncertain_low": "待确认 / 低",
    "absent": "无明确信号",
}

RULE_LABELS = {
    "budget_gate": "预算门槛优先",
    "early_competition": "早期竞品优先",
    "key_relationship": "关键人风险优先",
    "decision_chain": "决策链推进优先",
    "competition": "竞争风险顺位",
    "timeline": "时间风险顺位",
    "relationship": "关系风险顺位",
    "fallback": "默认顺位",
    "info_budget": "信息不足先确认预算",
    "info_decision_chain": "信息不足先确认决策链",
    "info_fallback": "信息不足按顺位确认",
    "all_absent": "全无信号先确认真实性",
}

# Business rule: competition that appeared during the first 20 events is an
# early selection-window threat.  This is a rule threshold, not a weight.
EARLY_COMPETITION_ONSET = 20

# Deterministic fallback if two categories ever land in the same tier.
CATEGORY_ORDER = ("budget", "decision_chain", "competition", "timeline", "relationship")

CATEGORY_REASON = {
    "budget": {
        "present": "预算归属、额度或审批路径仍未确认",
        "uncertain": "预算信息不足，尚未拿到书面批复或上会安排",
        "absent": "当前没有预算风险的明确信号",
    },
    "decision_chain": {
        "present": "决策链未完全打通，评审、采购或法务节点仍需确认",
        "uncertain": "最终决策人和审批路径尚不清晰",
        "absent": "当前没有决策链风险的明确信号",
    },
    "competition": {
        "present": "竞品已进入客户视野，选型标准和进展仍不明确",
        "uncertain": "是否有竞品参与、客户如何比选尚不清楚",
        "absent": "当前没有竞争风险的明确信号",
    },
    "timeline": {
        "present": "时间节点与前置条件不匹配，存在延期风险",
        "uncertain": "目标节点和关键前置条件尚未确认",
        "absent": "当前没有时间进度风险的明确信号",
    },
    "relationship": {
        "present": "关键人状态或推动力存在不确定性",
        "uncertain": "关键人是否持续推动、后续由谁负责尚不清楚",
        "absent": "当前没有客户关系风险的明确信号",
    },
}


def priority_band(status: str, level: str) -> str:
    """Return the status x level band id, or ``absent``."""
    if status == "absent":
        return "absent"
    return f"{status}_{level}"


def band_priority(status: str, level: str) -> int:
    """Ordinal position; lower is more urgent.  Absent is last."""
    band = priority_band(status, level)
    if band == "absent":
        return len(PRIORITY_BANDS)
    return PRIORITY_BANDS.index(band)


def _business_rule(category: str, risk: dict) -> tuple[int, str]:
    """Return (tier, rule id) inside one priority band.

    Rules are ordered business gates, not weights.  A lower tier wins inside
    the same band.
    """
    level = risk.get("level")
    onset = risk.get("onset")

    if category == "budget":
        return 1, "budget_gate"
    if (
        category == "competition"
        and level in ("high", "critical")
        and onset is not None
        and onset <= EARLY_COMPETITION_ONSET
    ):
        return 2, "early_competition"
    if category == "relationship" and level in ("high", "critical"):
        return 3, "key_relationship"
    if category == "decision_chain":
        return 4, "decision_chain"
    if category == "competition":
        return 5, "competition"
    if category == "timeline":
        return 6, "timeline"
    if category == "relationship":
        return 7, "relationship"
    return 8, "fallback"


def _evidence_refs(risk: dict, limit: int = 2) -> list[dict]:
    seen: set[tuple[int, str]] = set()
    refs: list[dict] = []
    for item in risk.get("evidence", []):
        key = (item["seq"], item["quote"])
        if key in seen:
            continue
        seen.add(key)
        refs.append({"seq": item["seq"], "quote": item["quote"]})
        if len(refs) >= limit:
            break
    return refs


def _secondary_action(risk: dict) -> str:
    """Use the official handling vocabulary: 暂缓 / 并行 / 监控 / 待确认."""
    if risk["status"] == "uncertain":
        return "待确认"
    if risk["status"] == "absent":
        return "不适用"
    if risk["level"] in ("critical", "high"):
        return "并行"
    if risk["level"] == "medium":
        return "监控"
    return "暂缓"


def _evidence_score(risk: dict) -> float:
    """Deterministic evidence signal used only as a same-band tie-breaker."""
    count = risk.get("evidence_count")
    if not isinstance(count, int) or isinstance(count, bool):
        count = len(risk.get("evidence") or [])
    return min(1.0, max(0, count) / 2.0)


def _gap_score(risk: dict) -> float:
    """More unresolved gaps mean less confidence, not a higher risk level."""
    count = risk.get("gaps_count")
    if not isinstance(count, int) or isinstance(count, bool):
        count = len(risk.get("gaps") or [])
    if count <= 0:
        return 1.0
    if count <= 2:
        return 0.6
    return 0.3


def _ranking(risks: dict) -> list[dict]:
    ranked = []
    for category in CATEGORIES:
        risk = risks[category]
        if risk["status"] == "absent":
            continue
        tier, rule = _business_rule(category, risk)
        ranked.append(
            {
                "category": category,
                "status": risk["status"],
                "level": risk["level"],
                "priority_band": priority_band(risk["status"], risk["level"]),
                "priority_rule": rule,
                "band_priority": band_priority(risk["status"], risk["level"]),
                "tier": tier,
                "evidence_count": risk.get("evidence_count", len(risk.get("evidence") or [])),
                "gaps_count": risk.get("gaps_count", len(risk.get("gaps") or [])),
                "evidence_score": round(_evidence_score(risk), 4),
                "gap_score": round(_gap_score(risk), 4),
            }
        )
    ranked.sort(
        key=lambda item: (
            item["band_priority"],
            item["tier"],
            -item["evidence_score"],
            -item["gap_score"],
            CATEGORY_ORDER.index(item["category"]),
        )
    )
    return ranked


def _runner_up(ranked: list[dict], main_category: str) -> dict | None:
    for item in ranked:
        if item["category"] != main_category:
            return {
                "category": item["category"],
                "status": item["status"],
                "level": item["level"],
                "priority_band": item["priority_band"],
                "priority_rule": item["priority_rule"],
            }
    return None


def _why_not_runner_up(
    main: dict,
    runner_up: dict | None,
    mode: str,
    tie: bool,
) -> str:
    if runner_up is None:
        return "其余类别当前没有形成明确风险信号。"
    main_category = main["category"]
    runner_category = runner_up["category"]
    if mode == "information_insufficient":
        return (
            f"信息不足模式下按业务规则「{RULE_LABELS[main['priority_rule']]}」"
            f"先确认 {main_category}；{runner_category} 作为后续风险保留。"
        )
    if tie:
        return (
            f"两者同属「{BAND_LABELS[main['priority_band']]}」；"
            f"按业务规则「{RULE_LABELS[main['priority_rule']]}」先处理 {main_category}，"
            f"{runner_category} 作为并行/次优风险保留。"
        )
    return (
        f"虽然 {runner_category} 为「{BAND_LABELS[runner_up['priority_band']]}」，"
        f"但 {main_category} 为「{BAND_LABELS[main['priority_band']]}」，"
        f"按业务优先级先处理 {main_category}。"
    )


def select_main_risk(norm_snapshot: dict) -> dict:
    """Select main risk with an explicit business-rule hierarchy."""
    risks = norm_snapshot["risks"]
    stage = norm_snapshot["context"].get("stage") or "当前阶段"

    ranked = _ranking(risks)
    all_absent = not ranked
    has_present_evidence = any(
        risks[category]["status"] == "present" and risks[category]["has_evidence"]
        for category in CATEGORIES
    )
    # A top-ranked present risk without any evidence cannot support an
    # action-oriented strategy, even when another category has evidence.
    top_without_evidence = bool(
        ranked
        and ranked[0]["status"] == "present"
        and ranked[0]["evidence_count"] == 0
    )
    mode = (
        "information_insufficient"
        if all_absent or not has_present_evidence or top_without_evidence
        else "risk_mitigation"
    )

    if all_absent:
        category = "decision_chain"
        status = risks[category]["status"]
        level = risks[category]["level"]
        band = priority_band(status, level)
        rule = "all_absent"
        tie = False
        runner_up = None
        why_main = "信息不足，先确认是否存在真实需求与可推进的决策链"
    else:
        if mode == "information_insufficient":
            if risks["budget"]["status"] != "absent":
                category = "budget"
                rule = "info_budget"
            elif risks["decision_chain"]["status"] != "absent":
                category = "decision_chain"
                rule = "info_decision_chain"
            else:
                category = ranked[0]["category"]
                rule = "info_fallback"
            chosen = next(item for item in ranked if item["category"] == category)
            band = chosen["priority_band"]
            status = chosen["status"]
            level = chosen["level"]
            runner_up = _runner_up(ranked, category)
            tie = bool(
                runner_up is not None
                and runner_up["priority_band"] == band
            )
            why_main = (
                f"当前信息不足，按业务规则「{RULE_LABELS[rule]}」先确认 {category}；"
                f"该风险有 {risks[category]['evidence_count']} 条证据、"
                f"{risks[category]['gaps_count']} 项缺口，策略以获取信息、补齐缺口为主"
            )
        else:
            chosen = ranked[0]
            category = chosen["category"]
            band = chosen["priority_band"]
            status = chosen["status"]
            level = chosen["level"]
            rule = chosen["priority_rule"]
            runner_up = _runner_up(ranked, category)
            tie = bool(
                runner_up is not None
                and runner_up["priority_band"] == band
            )
            why_main = (
                f"该风险为「{BAND_LABELS[band]}」，按业务规则"
                f"「{RULE_LABELS[rule]}」优先；有 {risks[category]['evidence_count']} 条"
                f"可回指证据、{risks[category]['gaps_count']} 项待确认缺口，"
                f"不解决会影响{stage}推进"
            )

    main_risk = {
        "category": category,
        "status": status,
        "level": level,
        "reason": CATEGORY_REASON[category][status],
        "evidence_refs": [] if all_absent else _evidence_refs(risks[category]),
        "why_main": why_main,
        "priority_band": band,
        "priority_rule": rule,
        "tie": tie,
    }

    secondary = []
    for item in ranked:
        if item["category"] == category:
            continue
        risk = risks[item["category"]]
        secondary.append(
            {
                "category": item["category"],
                "status": risk["status"],
                "level": risk["level"],
                "action": _secondary_action(risk),
            }
        )

    return {
        "main_risk": main_risk,
        "runner_up": runner_up,
        "why_not_runner_up": _why_not_runner_up(main_risk, runner_up, mode, tie),
        "secondary_risks": secondary,
        "mode": mode,
        "all_absent": all_absent,
        "ranking": ranked,
    }

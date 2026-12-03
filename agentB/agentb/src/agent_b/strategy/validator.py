# -*- coding: utf-8 -*-
"""Quality gates for StrategyBundle.

The validator is intentionally strict on structure, evidence anchoring and
fact boundaries.  The template generator must always pass; LLM output may be
repaired or rejected.
"""
from __future__ import annotations

import json
import re

from .main_risk import PRIORITY_BANDS, RULE_LABELS
from .snapshot import CATEGORIES, LEVELS, STATUSES

TOP_LEVEL = (
    "case_id",
    "seq",
    "mode",
    "main_risk",
    "secondary_risks",
    "strategies",
    "comparison",
    "next_visit",
    "pending_questions",
    "fact_boundary",
)

STRATEGY_FIELDS = (
    "id",
    "name",
    "archetype",
    "target_risk",
    "actions",
    "sequence_rationale",
    "prerequisites",
    "benefits",
    "benefit_metrics",
    "costs",
    "cost_breakdown",
    "new_risks",
    "verification",
    "stop_condition",
    "suitability",
)

ACTION_FIELDS = ("when", "who", "what", "output", "why")

FORBIDDEN_PHRASES = (
    "预算已批",
    "预算已批准",
    "已签约",
    "已中标",
    "客户已选择我们",
    "决策人已同意",
    "合同已签",
)

GENERIC_PHRASES = (
    "加强沟通",
    "持续跟进",
    "保持联系",
    "深化合作",
    "提升客户关系",
)

MODES = ("risk_mitigation", "information_insufficient")


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def _bigrams(text: str) -> set[str]:
    chars = re.findall(r"[一-鿿A-Za-z0-9]", str(text or ""))
    return {chars[index] + chars[index + 1] for index in range(len(chars) - 1)}


def similarity(left: str, right: str) -> float:
    """Character-bigram Jaccard similarity."""
    a = _bigrams(left)
    b = _bigrams(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _strategy_text(strategy: dict) -> str:
    actions = strategy.get("actions") or []
    return " ".join(
        [str(strategy.get("name") or "")]
        + [str(action.get("what") or "") for action in actions if isinstance(action, dict)]
    )


def _require_text(errors: list[str], path: str, value) -> None:
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{path} must be a non-empty string")


def _require_list(errors: list[str], path: str, value) -> None:
    if not isinstance(value, list):
        errors.append(f"{path} must be a list")


def _evidence_allowed(norm_snapshot: dict, category: str) -> str:
    risk = norm_snapshot.get("risks", {}).get(category, {})
    parts = [item.get("quote", "") for item in risk.get("evidence", [])]
    parts.append(risk.get("claim", ""))
    return "".join(_normalize_text(part) for part in parts if part)


def validate_bundle(bundle: dict, norm_snapshot: dict | None = None) -> dict:
    """Validate a StrategyBundle.

    Returns {"ok": bool, "errors": [...], "warnings": [...]}.
    """
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(bundle, dict):
        return {"ok": False, "errors": ["bundle must be an object"], "warnings": []}

    for key in TOP_LEVEL:
        if key not in bundle:
            errors.append(f"missing top-level field: {key}")
    if errors:
        return {"ok": False, "errors": errors, "warnings": warnings}

    if bundle.get("mode") not in MODES:
        errors.append(f"mode must be one of {MODES}")

    main = bundle.get("main_risk")
    if not isinstance(main, dict):
        errors.append("main_risk must be an object")
        main = {}
    for key in (
        "category",
        "status",
        "level",
        "reason",
        "evidence_refs",
        "why_main",
        "runner_up",
        "why_not_runner_up",
        "priority_band",
        "priority_rule",
        "tie",
    ):
        if key not in main:
            errors.append(f"main_risk missing field: {key}")
    if main.get("category") not in CATEGORIES:
        errors.append(f"main_risk.category must be one of {CATEGORIES}")
    if main.get("status") not in STATUSES:
        errors.append(f"main_risk.status must be one of {STATUSES}")
    if main.get("level") not in LEVELS:
        errors.append(f"main_risk.level must be one of {LEVELS}")
    allowed_bands = set(PRIORITY_BANDS) | {"absent"}
    if main.get("priority_band") not in allowed_bands:
        errors.append("main_risk.priority_band invalid")
    if main.get("priority_rule") not in RULE_LABELS:
        errors.append("main_risk.priority_rule invalid")
    if not isinstance(main.get("tie"), bool):
        errors.append("main_risk.tie must be a boolean")
    _require_text(errors, "main_risk.reason", main.get("reason"))
    _require_text(errors, "main_risk.why_main", main.get("why_main"))
    _require_text(errors, "main_risk.why_not_runner_up", main.get("why_not_runner_up"))
    _require_list(errors, "main_risk.evidence_refs", main.get("evidence_refs"))
    runner_up = main.get("runner_up")
    if runner_up is not None:
        if not isinstance(runner_up, dict):
            errors.append("main_risk.runner_up must be an object or null")
        else:
            if runner_up.get("category") not in CATEGORIES:
                errors.append("main_risk.runner_up.category invalid")
            if runner_up.get("status") not in STATUSES:
                errors.append("main_risk.runner_up.status invalid")
            if runner_up.get("level") not in LEVELS:
                errors.append("main_risk.runner_up.level invalid")
            if runner_up.get("priority_band") not in allowed_bands:
                errors.append("main_risk.runner_up.priority_band invalid")
            if runner_up.get("priority_rule") not in RULE_LABELS:
                errors.append("main_risk.runner_up.priority_rule invalid")
    tie = main.get("tie")
    if tie is True and runner_up is None:
        errors.append("main_risk.tie requires a runner_up")
    if tie is True and isinstance(runner_up, dict):
        if runner_up.get("priority_band") != main.get("priority_band"):
            errors.append("main_risk.tie requires runner_up in the same priority band")
    if tie is False and isinstance(runner_up, dict):
        if runner_up.get("priority_band") == main.get("priority_band"):
            errors.append("main_risk.tie must be true when runner_up has the same band")

    main_category = main.get("category")
    evidence_refs = main.get("evidence_refs") if isinstance(main.get("evidence_refs"), list) else []
    if main.get("status") == "present" and not evidence_refs:
        warnings.append("main_risk is present but has no evidence_refs")

    if norm_snapshot is not None:
        allowed = _evidence_allowed(norm_snapshot, main_category)
        for index, ref in enumerate(evidence_refs):
            if not isinstance(ref, dict):
                errors.append(f"main_risk.evidence_refs[{index}] must be an object")
                continue
            _require_text(errors, f"main_risk.evidence_refs[{index}].quote", ref.get("quote"))
            seq = ref.get("seq")
            if not isinstance(seq, int) or isinstance(seq, bool):
                errors.append(f"main_risk.evidence_refs[{index}].seq must be an integer")
            elif seq > norm_snapshot.get("seq", 0):
                errors.append(f"main_risk.evidence_refs[{index}] points to a future seq")
            quote = _normalize_text(ref.get("quote", ""))
            if quote and allowed and quote not in allowed and allowed not in quote:
                errors.append(f"main_risk.evidence_refs[{index}].quote is not found in the snapshot")

    secondary = bundle.get("secondary_risks")
    _require_list(errors, "secondary_risks", secondary)
    secondary_categories = set()
    if isinstance(secondary, list):
        for index, item in enumerate(secondary):
            if not isinstance(item, dict):
                errors.append(f"secondary_risks[{index}] must be an object")
                continue
            category = item.get("category")
            if category not in CATEGORIES:
                errors.append(f"secondary_risks[{index}].category invalid")
            else:
                secondary_categories.add(category)
            if item.get("status") not in STATUSES:
                errors.append(f"secondary_risks[{index}].status invalid")
            if item.get("level") not in LEVELS:
                errors.append(f"secondary_risks[{index}].level invalid")
            _require_text(errors, f"secondary_risks[{index}].action", item.get("action"))
            if category == main_category:
                warnings.append("secondary_risks must not repeat the main risk")
    if norm_snapshot is not None:
        for category in CATEGORIES:
            risk = norm_snapshot.get("risks", {}).get(category, {})
            if category != main_category and risk.get("status") == "present" and category not in secondary_categories:
                errors.append(f"secondary_risks missing present category: {category}")

    strategies = bundle.get("strategies")
    _require_list(errors, "strategies", strategies)
    if not isinstance(strategies, list) or len(strategies) < 2:
        errors.append("strategies must contain at least two items")
        strategies = strategies if isinstance(strategies, list) else []

    strategy_ids: set[str] = set()
    archetypes: set[str] = set()
    for index, strategy in enumerate(strategies):
        path = f"strategies[{index}]"
        if not isinstance(strategy, dict):
            errors.append(f"{path} must be an object")
            continue
        for key in STRATEGY_FIELDS:
            if key not in strategy:
                errors.append(f"{path} missing field: {key}")
        strategy_id = strategy.get("id")
        if strategy_id in strategy_ids:
            errors.append(f"{path}.id duplicated: {strategy_id}")
        elif isinstance(strategy_id, str):
            strategy_ids.add(strategy_id)
        else:
            errors.append(f"{path}.id must be a string")
        archetype = strategy.get("archetype")
        if not isinstance(archetype, str) or not archetype:
            errors.append(f"{path}.archetype must be a non-empty string")
        else:
            archetypes.add(archetype)
        if strategy.get("target_risk") != main_category:
            errors.append(f"{path}.target_risk must equal main_risk.category")
        _require_text(errors, f"{path}.name", strategy.get("name"))
        _require_text(
            errors, f"{path}.sequence_rationale", strategy.get("sequence_rationale")
        )
        _require_text(errors, f"{path}.verification", strategy.get("verification"))
        _require_text(errors, f"{path}.stop_condition", strategy.get("stop_condition"))
        _require_text(errors, f"{path}.suitability", strategy.get("suitability"))
        for key in ("prerequisites", "benefits", "benefit_metrics", "costs", "new_risks"):
            value = strategy.get(key)
            if (
                not isinstance(value, list)
                or not value
                or not all(isinstance(item, str) and item.strip() for item in value)
            ):
                errors.append(f"{path}.{key} must be a non-empty string list")
        cost_breakdown = strategy.get("cost_breakdown")
        if not isinstance(cost_breakdown, dict):
            errors.append(f"{path}.cost_breakdown must be an object")
        else:
            for key in ("time", "resource", "relationship", "opportunity_cost"):
                _require_text(
                    errors, f"{path}.cost_breakdown.{key}", cost_breakdown.get(key)
                )

        actions = strategy.get("actions")
        if not isinstance(actions, list):
            errors.append(f"{path}.actions must be a list")
            continue
        if not 2 <= len(actions) <= 4:
            errors.append(f"{path}.actions must contain 2-4 items")
        for action_index, action in enumerate(actions):
            action_path = f"{path}.actions[{action_index}]"
            if not isinstance(action, dict):
                errors.append(f"{action_path} must be an object")
                continue
            for key in ACTION_FIELDS:
                _require_text(errors, f"{action_path}.{key}", action.get(key))
            basis = action.get("basis")
            if not isinstance(basis, dict):
                errors.append(f"{action_path}.basis must be an object")
            else:
                basis_type = basis.get("type")
                if basis_type not in ("evidence", "gap"):
                    errors.append(f"{action_path}.basis.type must be evidence or gap")
                elif basis_type == "evidence":
                    seq = basis.get("seq")
                    quote = basis.get("quote")
                    if not isinstance(seq, int) or isinstance(seq, bool):
                        errors.append(f"{action_path}.basis.seq must be an integer")
                    _require_text(errors, f"{action_path}.basis.quote", quote)
                    if norm_snapshot is not None:
                        if isinstance(seq, int) and seq > norm_snapshot.get("seq", 0):
                            errors.append(f"{action_path}.basis.seq points to a future seq")
                        allowed = _evidence_allowed(norm_snapshot, main_category)
                        normalized_quote = _normalize_text(quote or "")
                        if normalized_quote and allowed and normalized_quote not in allowed:
                            errors.append(
                                f"{action_path}.basis.quote is not found in the snapshot"
                            )
                else:
                    _require_text(errors, f"{action_path}.basis.gap", basis.get("gap"))
            what = str(action.get("what") or "")
            for phrase in GENERIC_PHRASES:
                if phrase in what and len(what) <= 20:
                    warnings.append(f"{action_path}.what is too generic: {phrase}")

    if len(strategies) >= 2 and len(archetypes) < 2:
        errors.append("the two strategies must use different archetypes")

    if len(strategies) >= 2:
        similarity_score = similarity(_strategy_text(strategies[0]), _strategy_text(strategies[1]))
        if similarity_score >= 0.7:
            errors.append(f"strategies are too similar (Jaccard={similarity_score:.2f})")

    comparison = bundle.get("comparison")
    if not isinstance(comparison, dict):
        errors.append("comparison must be an object")
    else:
        dimensions = comparison.get("dimensions")
        if not isinstance(dimensions, list) or not dimensions:
            errors.append("comparison.dimensions must be a non-empty list")
        matrix = comparison.get("matrix")
        if not isinstance(matrix, list) or len(matrix) < 6:
            errors.append("comparison.matrix must contain at least six rows")
        else:
            for index, row in enumerate(matrix):
                row_path = f"comparison.matrix[{index}]"
                if not isinstance(row, dict):
                    errors.append(f"{row_path} must be an object")
                    continue
                _require_text(errors, f"{row_path}.dimension", row.get("dimension"))
                _require_text(errors, f"{row_path}.A", row.get("A"))
                _require_text(errors, f"{row_path}.B", row.get("B"))
        recommendation = comparison.get("recommendation")
        if recommendation not in strategy_ids:
            errors.append("comparison.recommendation must reference a strategy id")
        why_not_other = comparison.get("why_not_other")
        if not isinstance(why_not_other, str) or len(why_not_other.strip()) < 10:
            errors.append("comparison.why_not_other is too short")
        _require_text(
            errors,
            "comparison.recommendation_reason",
            comparison.get("recommendation_reason"),
        )
        switch_conditions = comparison.get("switch_conditions")
        if (
            not isinstance(switch_conditions, list)
            or not switch_conditions
            or not all(
                isinstance(item, str) and item.strip() for item in switch_conditions
            )
        ):
            errors.append("comparison.switch_conditions must be a non-empty string list")

    next_visit = bundle.get("next_visit")
    if not isinstance(next_visit, dict):
        errors.append("next_visit must be an object")
    else:
        if next_visit.get("strategy_id") not in strategy_ids:
            errors.append("next_visit.strategy_id must reference a strategy id")
        for key in ("goal", "owner", "timing", "success_signal"):
            _require_text(errors, f"next_visit.{key}", next_visit.get(key))
        for key in ("agenda", "questions", "desired_outputs"):
            value = next_visit.get(key)
            if (
                not isinstance(value, list)
                or not value
                or not all(isinstance(item, str) and item.strip() for item in value)
            ):
                errors.append(f"next_visit.{key} must be a non-empty string list")
        follow_ups = next_visit.get("follow_ups")
        if follow_ups is not None:
            if not isinstance(follow_ups, list):
                errors.append("next_visit.follow_ups must be a list")
            else:
                for index, item in enumerate(follow_ups):
                    if not isinstance(item, dict):
                        errors.append(f"next_visit.follow_ups[{index}] must be an object")
                        continue
                    for key in ("when", "what", "output"):
                        _require_text(
                            errors,
                            f"next_visit.follow_ups[{index}].{key}",
                            item.get(key),
                        )

    _require_list(errors, "pending_questions", bundle.get("pending_questions"))
    if isinstance(bundle.get("pending_questions"), list) and not bundle["pending_questions"]:
        errors.append("pending_questions must not be empty")

    boundary = bundle.get("fact_boundary")
    if not isinstance(boundary, dict):
        errors.append("fact_boundary must be an object")
    else:
        for key in ("known", "assumptions", "not_claimed"):
            if not isinstance(boundary.get(key), list):
                errors.append(f"fact_boundary.{key} must be a list")
        if isinstance(boundary.get("known"), list) and not boundary["known"]:
            errors.append("fact_boundary.known must not be empty")
        if isinstance(boundary.get("not_claimed"), list) and not boundary["not_claimed"]:
            errors.append("fact_boundary.not_claimed must not be empty")

    scan_text = " ".join(
        [
            str(main.get("reason") or ""),
            str(main.get("why_main") or ""),
            json.dumps(strategies, ensure_ascii=False),
            json.dumps(comparison, ensure_ascii=False),
            json.dumps(bundle.get("pending_questions"), ensure_ascii=False),
        ]
    )
    for phrase in FORBIDDEN_PHRASES:
        if phrase in scan_text:
            errors.append(f"forbidden assertion found: {phrase}")

    return {"ok": not errors, "errors": errors, "warnings": warnings}

# -*- coding: utf-8 -*-
"""Fact ledger and claim audit for the strategy LLM layer.

The ledger is an internal artifact.  It is passed to the LLM prompt and to the
claim auditor, but it is never written into the external ``strategy_bundle_v2``
contract.  Every LLM-written claim must cite one or more ledger ids; claims
without valid citations are rejected before merging.

Ids:
    F*  snapshot facts (context / risk state / evidence)
    G*  gaps
    T*  template actions
    N*  forbidden claims
"""
from __future__ import annotations

from typing import Any

from .snapshot import CATEGORIES

# Keep in sync with validator.FORBIDDEN_PHRASES; duplicated here so the ledger
# can also be used without importing the full validator.
DEFAULT_FORBIDDEN = (
    "预算已批",
    "预算已批准",
    "已签约",
    "已中标",
    "客户已选择我们",
    "决策人已同意",
    "合同已签",
)

CLAIM_TYPES = ("rewrite", "recommendation", "assumption")

# Fields the LLM is allowed to talk about.  Anchors, basis, recommendation,
# next_visit and fact_boundary.known/not_claimed are system-owned.
ALLOWED_CLAIM_FIELDS = (
    "main_risk.reason",
    "main_risk.why_main",
    "main_risk.why_not_runner_up",
    "strategies[",
    "comparison.why_not_other",
    "pending_questions",
    "fact_boundary.assumptions",
)


def _text(value: Any) -> str:
    return str(value or "").strip()


def normalize_claims(raw: Any) -> list[dict]:
    """Return a defensive, deterministic copy of LLM claims.

    Missing ``claim_id`` values are assigned in list order (``c1``, ``c2``...).
    Unknown fields are dropped; nothing from the LLM is trusted as-is.
    """
    if not isinstance(raw, list):
        return []
    claims: list[dict] = []
    for index, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            continue
        citations = item.get("citations")
        if not isinstance(citations, list):
            citations = []
        claims.append(
            {
                "claim_id": _text(item.get("claim_id")) or f"c{index}",
                "field": _text(item.get("field")),
                "text": _text(item.get("text")),
                "type": _text(item.get("type")) or "rewrite",
                "citations": [str(c).strip() for c in citations if str(c).strip()],
            }
        )
    return claims


def _template_view(template_bundle: dict | None) -> dict:
    """Full template text the verifier may use as strategy scaffolding.

    Roles, prerequisites and suitability are template descriptions, not
    assertions about the customer.  They must still be visible to the verifier
    so a faithful rewrite is not mistaken for a fabricated fact.
    """
    if not isinstance(template_bundle, dict):
        return {}
    strategies = []
    for item in template_bundle.get("strategies", []) or []:
        if not isinstance(item, dict):
            continue
        strategies.append(
            {
                "id": item.get("id"),
                "name": item.get("name"),
                "archetype": item.get("archetype"),
                "target_risk": item.get("target_risk"),
                "actions": [
                    {
                        "when": action.get("when"),
                        "who": action.get("who"),
                        "what": action.get("what"),
                        "output": action.get("output"),
                        "why": action.get("why"),
                    }
                    for action in (item.get("actions") or [])
                    if isinstance(action, dict)
                ],
                "sequence_rationale": item.get("sequence_rationale"),
                "prerequisites": item.get("prerequisites"),
                "benefits": item.get("benefits"),
                "benefit_metrics": item.get("benefit_metrics"),
                "costs": item.get("costs"),
                "cost_breakdown": item.get("cost_breakdown"),
                "new_risks": item.get("new_risks"),
                "verification": item.get("verification"),
                "stop_condition": item.get("stop_condition"),
                "suitability": item.get("suitability"),
            }
        )
    main = template_bundle.get("main_risk") or {}
    return {
        "main_risk": {
            "category": main.get("category"),
            "status": main.get("status"),
            "level": main.get("level"),
            "reason": main.get("reason"),
            "why_main": main.get("why_main"),
            "why_not_runner_up": main.get("why_not_runner_up"),
        },
        "strategies": strategies,
        "fact_boundary": template_bundle.get("fact_boundary") or {},
    }


def build_fact_ledger(
    norm_snapshot: dict,
    main_risk: dict | None = None,
    template_bundle: dict | None = None,
) -> dict:
    """Build a numbered ledger from a normalized RiskSnapshot.

    ``main_risk`` is the selected main risk object; when present it is used to
    mark the main-risk gaps.  ``template_bundle`` is the deterministic skeleton
    used as the rewrite baseline.
    """
    facts: list[dict] = []
    gaps: list[dict] = []
    templates: list[dict] = []
    forbidden: list[dict] = []
    fact_no = 0
    gap_no = 0
    template_no = 0
    forbidden_no = 0

    def add_fact(**payload: Any) -> None:
        nonlocal fact_no
        fact_no += 1
        facts.append({"id": f"F{fact_no}", **payload})

    main_category = (main_risk or {}).get("category")
    add_fact(
        kind="context",
        case_id=norm_snapshot.get("case_id"),
        seq=norm_snapshot.get("seq"),
        stage=norm_snapshot.get("context", {}).get("stage"),
        cadence=norm_snapshot.get("context", {}).get("cadence", {}),
    )

    for category in CATEGORIES:
        risk = norm_snapshot.get("risks", {}).get(category) or {}
        add_fact(
            kind="risk",
            category=category,
            is_main=category == main_category,
            status=risk.get("status"),
            level=risk.get("level"),
            claim=_text(risk.get("claim")),
        )
        for evidence in risk.get("evidence", []) or []:
            if not isinstance(evidence, dict):
                continue
            add_fact(
                kind="evidence",
                category=category,
                is_main=category == main_category,
                seq=evidence.get("seq"),
                quote=_text(evidence.get("quote")),
                field=evidence.get("field"),
            )
        for gap in risk.get("gaps", []) or []:
            gap_no += 1
            gaps.append(
                {
                    "id": f"G{gap_no}",
                    "category": category,
                    "is_main": category == main_category,
                    "text": _text(gap),
                }
            )

    if isinstance(template_bundle, dict):
        for strategy in template_bundle.get("strategies", []) or []:
            if not isinstance(strategy, dict):
                continue
            strategy_id = strategy.get("id")
            for action_index, action in enumerate(strategy.get("actions", []) or []):
                if not isinstance(action, dict):
                    continue
                template_no += 1
                templates.append(
                    {
                        "id": f"T{template_no}",
                        "strategy_id": strategy_id,
                        "action_index": action_index,
                        "what": _text(action.get("what")),
                        "output": _text(action.get("output")),
                        "basis": action.get("basis"),
                    }
                )

    for phrase in DEFAULT_FORBIDDEN:
        forbidden_no += 1
        forbidden.append({"id": f"N{forbidden_no}", "text": phrase})

    return {
        "case_id": norm_snapshot.get("case_id"),
        "seq": norm_snapshot.get("seq"),
        "main_risk": main_category,
        "facts": facts,
        "gaps": gaps,
        "templates": templates,
        "template": _template_view(template_bundle),
        "forbidden": forbidden,
    }


def ledger_for_prompt(ledger: dict) -> dict:
    """Return a compact, JSON-friendly view for the LLM prompt."""
    return {
        "facts": ledger.get("facts", []),
        "gaps": ledger.get("gaps", []),
        "template_actions": ledger.get("templates", []),
        "template": ledger.get("template", {}),
        "forbidden_claims": ledger.get("forbidden", []),
    }


def ledger_id_map(ledger: dict) -> dict[str, dict]:
    ids: dict[str, dict] = {}
    for key in ("facts", "gaps", "templates", "forbidden"):
        for item in ledger.get(key, []) or []:
            if isinstance(item, dict) and item.get("id"):
                ids[str(item["id"])] = item
    return ids


def allowed_reference_text(ledger: dict) -> str:
    """All ledger text, used by conservative numeric/date guards."""
    parts: list[str] = []
    for key in ("facts", "gaps", "templates", "forbidden"):
        for item in ledger.get(key, []) or []:
            if not isinstance(item, dict):
                continue
            for value in item.values():
                if isinstance(value, str):
                    parts.append(value)
    return " ".join(parts)


def validate_claim_audit(
    claims: Any,
    ledger: dict,
    *,
    require_claims: bool = True,
) -> dict:
    """Rule-level validation of LLM claims against the fact ledger.

    This does not attempt semantic entailment; it verifies that every claim has
    a non-empty, existing citation and that the claim shape is valid.  Semantic
    support can be checked by an optional verifier LLM.
    """
    normalized = normalize_claims(claims)
    errors: list[str] = []
    warnings: list[str] = []
    id_map = ledger_id_map(ledger)

    if not normalized:
        message = "LLM claim audit missing: no claims returned"
        if require_claims:
            errors.append(message)
        else:
            warnings.append(message)
        return {
            "ok": not errors,
            "errors": errors,
            "warnings": warnings,
            "total": 0,
            "supported": 0,
            "claims": [],
            "ignored_claims": [],
        }

    supported = 0
    writable: list[dict] = []
    ignored: list[str] = []
    for claim in normalized:
        label = claim.get("claim_id") or "claim"
        field = claim.get("field") or ""
        if field and not any(
            field.startswith(prefix) for prefix in ALLOWED_CLAIM_FIELDS
        ):
            # next_visit / comparison.recommendation_reason etc. are rebuilt by
            # the system after merge.  The model may still describe them; that
            # is harmless but must not poison the whole audit.
            if field.startswith(
                (
                    "next_visit",
                    "comparison.recommendation_reason",
                    "comparison.matrix",
                    "comparison.switch_conditions",
                )
            ):
                warnings.append(
                    f"{label}: ignored non-writable field {field}"
                )
                ignored.append(label)
                continue

        claim_errors: list[str] = []
        if not claim.get("text"):
            claim_errors.append(f"{label}: text is empty")
        if not field:
            claim_errors.append(f"{label}: field is empty")
        elif not any(field.startswith(prefix) for prefix in ALLOWED_CLAIM_FIELDS):
            claim_errors.append(f"{label}: field is not writable by the LLM: {field}")
        if claim.get("type") not in CLAIM_TYPES:
            claim_errors.append(f"{label}: type must be one of {CLAIM_TYPES}")
        citations = claim.get("citations") or []
        if not citations and claim.get("type") != "assumption":
            claim_errors.append(f"{label}: citations are required")
        for citation in citations:
            if citation not in id_map:
                claim_errors.append(f"{label}: unknown citation {citation}")
        if claim_errors:
            errors.extend(claim_errors)
        else:
            supported += 1
            writable.append(claim)

    if not writable and not errors:
        errors.append("LLM claim audit has no writable claims")

    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "total": len(writable),
        "supported": supported,
        "claims": writable,
        "ignored_claims": ignored,
    }


__all__ = [
    "CLAIM_TYPES",
    "DEFAULT_FORBIDDEN",
    "allowed_reference_text",
    "build_fact_ledger",
    "ledger_for_prompt",
    "ledger_id_map",
    "normalize_claims",
    "validate_claim_audit",
]

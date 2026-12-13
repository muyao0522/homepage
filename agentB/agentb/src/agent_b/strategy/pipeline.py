# -*- coding: utf-8 -*-
"""T3 strategy pipeline with optional LLM enhancement.

Public contract:
    generate_strategies(snapshot, use_llm=False, client=None, cache=None)
    generate_strategies_checked(snapshot, use_llm=False, client=None, cache=None)

The template path is deterministic and always available.  When use_llm is
true, the LLM rewrites the template language, anchors are restored from the
template, and the merged bundle must pass the same validator.  Any failure
falls back to the template.
"""
from __future__ import annotations

import os
import re

from .confidence import compute_confidence, encode_confidence
from .facts import build_fact_ledger, validate_claim_audit
from .llm.cache import FileJsonCache
from .llm.client import LLMClient
from .llm.generator import enhance_with_llm, merge_llm_bundle
from .llm.prompt import PROMPT_VERSION
from .llm.verify import verify_claims_with_llm
from .main_risk import select_main_risk
from .snapshot import normalize_snapshot
from .templates import build_bundle
from .validator import validate_bundle


class StrategyValidationError(ValueError):
    """Raised when the generated bundle fails a hard validation check."""

    def __init__(self, errors: list[str], warnings: list[str] | None = None):
        self.errors = errors
        self.warnings = warnings or []
        super().__init__("; ".join(errors))


def _llm_meta(requested: bool) -> dict:
    return {
        "requested": requested,
        "used": False,
        "fallback": False,
        "error": None,
        "model": None,
        "prompt_version": PROMPT_VERSION,
        "cache_hit": False,
        "latency_ms": None,
        "usage": {},
        "samples": 1,
        "agreement": 1.0,
        "claim_audit": None,
        "confidence": None,
    }


def _llm_draft(
    norm: dict,
    template_bundle: dict,
    ledger: dict,
    client: LLMClient,
    cache: FileJsonCache | None,
    *,
    require_claims: bool,
    verify_claims: bool,
) -> dict:
    """Run one LLM draft through audit → semantic verify → merge → validate."""
    draft_temperature = getattr(client, "temperature", None)
    enhanced = enhance_with_llm(
        norm,
        template_bundle,
        client,
        cache,
        ledger=ledger,
    )
    meta = enhanced.get("meta") or {}
    if not isinstance(enhanced.get("candidate"), dict):
        return {
            "ok": False,
            "error": "LLM response has no bundle object",
            "meta": meta,
            "claim_audit": None,
        }
    claim_audit = validate_claim_audit(
        enhanced.get("claims"),
        ledger,
        require_claims=require_claims,
    )
    audit_summary = {
        "ok": claim_audit["ok"],
        "total": claim_audit["total"],
        "supported": claim_audit["supported"],
        "errors": claim_audit["errors"][:5],
        "warnings": claim_audit["warnings"][:5],
        "ignored_claims": claim_audit.get("ignored_claims", [])[:10],
    }
    if not claim_audit["ok"]:
        return {
            "ok": False,
            "error": "claim_audit_failed: " + "; ".join(claim_audit["errors"][:3]),
            "meta": meta,
            "claim_audit": audit_summary,
        }

    all_claims = claim_audit.get("claims") or []
    verifiable: list[dict] = []
    template_or_assumption = 0
    for claim in all_claims:
        field = str(claim.get("field") or "")
        # Only claims that assert case facts or action text are semantically
        # verified.  Template scaffolding (roles, prerequisites, suitability)
        # and explicit assumptions are not customer facts.
        is_factual = (
            claim.get("type") != "assumption"
            and (
                (
                    ".actions[" in field
                    and (field.endswith(".what") or field.endswith(".why"))
                )
                or field.startswith("main_risk.reason")
                or field.startswith("main_risk.why_main")
                or field.startswith("main_risk.why_not_runner_up")
                or field.startswith("comparison.why_not_other")
            )
        )
        if not is_factual:
            template_or_assumption += 1
            continue
        verifiable.append(claim)
    audit_summary["template_or_assumption_claims"] = template_or_assumption
    audit_summary["verifiable_claims"] = len(verifiable)

    if verify_claims and verifiable:
        if draft_temperature is not None:
            # Verification must stay deterministic even when the draft used
            # a non-zero sampling temperature.
            client.temperature = 0.0
        try:
            semantic = verify_claims_with_llm(
                ledger,
                verifiable,
                client,
                cache,
            )
        finally:
            if draft_temperature is not None:
                client.temperature = draft_temperature
        audit_summary["semantic"] = {
            "ok": semantic.get("ok"),
            "total": semantic.get("total"),
            "supported": semantic.get("supported"),
            "unsupported": semantic.get("unsupported", []),
            "uncertain": semantic.get("uncertain", []),
            "error": semantic.get("error"),
            "cache_hit": semantic.get("cache_hit", False),
            "verdicts": (semantic.get("verdicts") or [])[:20],
        }
        if not semantic.get("ok"):
            audit_summary["ok"] = False
            return {
                "ok": False,
                "error": "semantic_verification_failed: "
                + str(semantic.get("error") or "unsupported claims"),
                "meta": meta,
                "claim_audit": audit_summary,
            }
        claim_audit["supported"] = template_or_assumption + int(
            semantic.get("supported") or 0
        )
        claim_audit["total"] = len(all_claims)
        audit_summary["supported"] = claim_audit["supported"]
        audit_summary["total"] = claim_audit["total"]
    elif verify_claims and not verifiable:
        # Nothing factual to verify; template/assumption claims are already
        # covered by the rule audit.
        claim_audit["supported"] = len(all_claims)
        claim_audit["total"] = len(all_claims)
        audit_summary["supported"] = claim_audit["supported"]
        audit_summary["total"] = claim_audit["total"]

    merged = merge_llm_bundle(
        template_bundle,
        enhanced.get("candidate"),
        claims=enhanced.get("claims"),
    )
    merged_validation = validate_bundle(
        merged,
        norm,
        reference_bundle=template_bundle,
    )
    if not merged_validation["ok"]:
        return {
            "ok": False,
            "error": "validation_failed: " + "; ".join(
                merged_validation["errors"][:3]
            ),
            "meta": meta,
            "claim_audit": audit_summary,
            "validation": merged_validation,
        }
    return {
        "ok": True,
        "bundle": merged,
        "validation": merged_validation,
        "meta": meta,
        "claim_audit": claim_audit,
        "audit_summary": audit_summary,
    }


def _norm_text(value) -> str:
    return re.sub(r"\s+", "", str(value or ""))


def _decision_signature(bundle: dict) -> tuple:
    """Decision + wording signature used for cross-sample agreement."""
    strategies = bundle.get("strategies") or []
    signatures = []
    for item in strategies:
        if not isinstance(item, dict):
            continue
        actions = item.get("actions") or []
        signatures.append(
            (
                item.get("archetype"),
                tuple(_norm_text(action.get("what")) for action in actions),
            )
        )
    return (
        (bundle.get("comparison") or {}).get("recommendation"),
        tuple(signatures),
    )


def generate_strategies_checked(
    snapshot: dict,
    use_llm: bool = False,
    client: LLMClient | None = None,
    cache: FileJsonCache | None = None,
) -> dict:
    """Generate a bundle and return validation and LLM metadata.

    Raises SnapshotError if the input does not follow the five-risk contract.
    """
    norm = normalize_snapshot(snapshot)
    selection = select_main_risk(norm)
    template_bundle = build_bundle(norm, selection)
    template_validation = validate_bundle(template_bundle, norm)
    ledger = build_fact_ledger(
        norm,
        main_risk=template_bundle.get("main_risk"),
        template_bundle=template_bundle,
    )

    bundle = template_bundle
    validation = template_validation
    llm_meta = _llm_meta(bool(use_llm))
    claim_audit: dict | None = None
    require_claims = os.getenv("STRATEGY_LLM_REQUIRE_CLAIMS", "1").strip() != "0"
    verify_claims = os.getenv("STRATEGY_LLM_VERIFY", "1").strip() != "0"
    try:
        samples = int(os.getenv("STRATEGY_LLM_SAMPLES", "1") or 1)
    except ValueError:
        samples = 1
    samples = max(1, min(3, samples))
    llm_meta["samples"] = samples

    if use_llm:
        if client is None:
            llm_meta["fallback"] = True
            llm_meta["error"] = "llm_not_configured"
        else:
            drafts: list[dict] = []
            original_temperature = getattr(client, "temperature", None)
            try:
                for index in range(samples):
                    if samples > 1 and original_temperature is not None:
                        # A little diversity is required for agreement scoring;
                        # the first draft stays deterministic.
                        client.temperature = 0.0 if index == 0 else 0.3
                    drafts.append(
                        _llm_draft(
                            norm,
                            template_bundle,
                            ledger,
                            client,
                            cache if samples == 1 else None,
                            require_claims=require_claims,
                            verify_claims=verify_claims,
                        )
                    )
            finally:
                if original_temperature is not None:
                    client.temperature = original_temperature

            successful = [draft for draft in drafts if draft.get("ok")]
            if successful:
                chosen = max(
                    enumerate(successful),
                    key=lambda pair: (
                        int(pair[1].get("claim_audit", {}).get("supported") or 0),
                        -pair[0],
                    ),
                )[1]
                chosen_signature = _decision_signature(chosen["bundle"])
                agreement = sum(
                    1
                    for draft in successful
                    if _decision_signature(draft["bundle"]) == chosen_signature
                ) / len(successful)
                bundle = chosen["bundle"]
                validation = chosen["validation"]
                claim_audit = chosen["claim_audit"]
                # LLM 结果校验失败时退回已通过校验的模板，避免前端拿到空策略
                if not validation.get("ok") and template_validation.get("ok"):
                    bundle = template_bundle
                    validation = template_validation
                    llm_meta["fallback"] = True
                    llm_meta["error"] = "llm_validation_failed"
                    llm_meta["used"] = False
                else:
                    llm_meta["used"] = True
                llm_meta["agreement"] = round(agreement, 4)
                llm_meta["claim_audit"] = chosen["audit_summary"]
                for key in ("model", "prompt_version", "cache_hit", "latency_ms", "usage"):
                    if key in chosen["meta"]:
                        llm_meta[key] = chosen["meta"][key]
            else:
                llm_meta["fallback"] = True
                last = drafts[-1] if drafts else {}
                llm_meta["error"] = last.get("error") or "llm_generation_failed"
                llm_meta["claim_audit"] = last.get("claim_audit")
                if last.get("meta"):
                    for key in ("model", "prompt_version", "cache_hit", "latency_ms", "usage"):
                        if key in last["meta"]:
                            llm_meta[key] = last["meta"][key]
                llm_meta["sample_errors"] = [
                    draft.get("error") for draft in drafts if draft.get("error")
                ]

    confidence = compute_confidence(
        norm,
        bundle,
        claim_audit=claim_audit,
        llm_meta=llm_meta,
        warnings=validation.get("warnings"),
    )
    encode_confidence(bundle, confidence)
    if confidence["band"] == "low":
        validation["warnings"].append(confidence["summary"])
    llm_meta["confidence"] = confidence

    return {
        "bundle": bundle,
        "validation": validation,
        "ranking": selection["ranking"],
        "normalized_snapshot": norm,
        "llm": llm_meta,
        "confidence": confidence,
        "fact_ledger": ledger,
    }


def generate_strategies(
    snapshot: dict,
    use_llm: bool = False,
    client: LLMClient | None = None,
    cache: FileJsonCache | None = None,
) -> dict:
    """Generate a StrategyBundle, raising if the final output is invalid."""
    result = generate_strategies_checked(snapshot, use_llm=use_llm, client=client, cache=cache)
    if not result["validation"]["ok"]:
        raise StrategyValidationError(
            result["validation"]["errors"],
            result["validation"]["warnings"],
        )
    return result["bundle"]

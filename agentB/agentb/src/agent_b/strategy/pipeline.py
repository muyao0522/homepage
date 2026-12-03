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

from .llm.cache import FileJsonCache
from .llm.client import LLMClient
from .llm.generator import enhance_with_llm, merge_llm_bundle
from .llm.prompt import PROMPT_VERSION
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
    }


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

    bundle = template_bundle
    validation = template_validation
    llm_meta = _llm_meta(bool(use_llm))

    if use_llm:
        if client is None:
            llm_meta["fallback"] = True
            llm_meta["error"] = "llm_not_configured"
        else:
            try:
                enhanced = enhance_with_llm(norm, template_bundle, client, cache)
                meta = enhanced.get("meta") or {}
                for key in ("model", "prompt_version", "cache_hit", "latency_ms", "usage"):
                    if key in meta:
                        llm_meta[key] = meta[key]
                merged = merge_llm_bundle(template_bundle, enhanced.get("candidate"))
                merged_validation = validate_bundle(merged, norm)
                if merged_validation["ok"]:
                    bundle = merged
                    validation = merged_validation
                    llm_meta["used"] = True
                else:
                    llm_meta["fallback"] = True
                    llm_meta["error"] = "validation_failed: " + "; ".join(
                        merged_validation["errors"][:3]
                    )
            except Exception as exc:  # network, parse, provider errors
                llm_meta["fallback"] = True
                llm_meta["error"] = f"{type(exc).__name__}: {exc}"

    return {
        "bundle": bundle,
        "validation": validation,
        "ranking": selection["ranking"],
        "normalized_snapshot": norm,
        "llm": llm_meta,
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

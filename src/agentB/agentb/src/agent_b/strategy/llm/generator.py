# -*- coding: utf-8 -*-
"""LLM enhancement and safe merge into the template bundle."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from ..facts import build_fact_ledger
from ..templates import (
    build_matrix,
    build_next_visit,
    build_recommendation_context,
)
from .cache import FileJsonCache
from .client import LLMClient, LLMError
from .prompt import PROMPT_VERSION, build_messages


def _is_str_list(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(item, str) and item.strip() for item in value
    )


def _valid_actions(value: Any) -> bool:
    return (
        isinstance(value, list)
        and 2 <= len(value) <= 4
        and all(
            isinstance(action, dict)
            and all(
                isinstance(action.get(key), str) and action.get(key, "").strip()
                for key in ("when", "who", "what", "output")
            )
            for action in value
        )
    )


def _split_response(data: Any) -> tuple[Any, list]:
    """Accept either a top-level bundle or ``{"bundle": ..., "claims": ...}``."""
    if not isinstance(data, dict):
        return None, []
    claims = data.get("claims")
    if not isinstance(claims, list):
        claims = []
    nested = data.get("bundle")
    if isinstance(nested, dict):
        return nested, claims
    return data, claims


def merge_llm_bundle(
    template_bundle: dict,
    candidate: Any,
    claims: Any | None = None,
) -> dict:
    """Merge an LLM candidate into the template, preserving anchors.

    Anchors that are never taken from the LLM:
    - case_id, seq, mode
    - main_risk.category/status/level/evidence_refs
    - strategies[].id/archetype/target_risk
    - secondary_risks
    - fact_boundary.known/not_claimed
    """
    merged = deepcopy(template_bundle)
    if not isinstance(candidate, dict):
        return merged

    candidate_main = candidate.get("main_risk")
    if isinstance(candidate_main, dict):
        for key in ("reason", "why_main", "why_not_runner_up"):
            value = candidate_main.get(key)
            if isinstance(value, str) and value.strip():
                merged["main_risk"][key] = value.strip()

    candidate_strategies = candidate.get("strategies")
    if isinstance(candidate_strategies, list):
        by_id = {
            item.get("id"): item
            for item in candidate_strategies
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
        for strategy in merged["strategies"]:
            candidate_strategy = by_id.get(strategy["id"])
            if not isinstance(candidate_strategy, dict):
                continue
            name = candidate_strategy.get("name")
            if isinstance(name, str) and name.strip():
                strategy["name"] = name.strip()
            actions = candidate_strategy.get("actions")
            if _valid_actions(actions):
                # The system owns action.when/who/output/basis.  Only the
                # action text (what/why) may be rewritten; roles and outputs
                # stay anchored to the template.  Never create an action
                # beyond the template count.
                merged_actions = []
                template_actions = strategy.get("actions") or []
                for index, base in enumerate(template_actions):
                    new_action = deepcopy(base)
                    if index < len(actions):
                        candidate_action = actions[index]
                        for key in ("what", "why"):
                            value = candidate_action.get(key)
                            if isinstance(value, str) and value.strip():
                                new_action[key] = value.strip()
                    merged_actions.append(new_action)
                strategy["actions"] = merged_actions
            # Template scaffolding stays authoritative.  LLM may only rename
            # the strategy and explain the sequence; roles, prerequisites,
            # benefits, costs, new_risks, verification, stop_condition and
            # suitability are not rewritten.
            for key in ("name", "sequence_rationale"):
                value = candidate_strategy.get(key)
                if isinstance(value, str) and value.strip():
                    strategy[key] = value.strip()

    candidate_comparison = candidate.get("comparison")
    if isinstance(candidate_comparison, dict):
        # Recommendation is a deterministic business decision and is never
        # taken from the LLM.  Only the explanatory text may be rewritten.
        why_not_other = candidate_comparison.get("why_not_other")
        if isinstance(why_not_other, str) and why_not_other.strip():
            merged["comparison"]["why_not_other"] = why_not_other.strip()

    pending = candidate.get("pending_questions")
    if _is_str_list(pending) and pending:
        # Keep the template questions first so an LLM rewrite cannot drop a
        # main-risk gap from the pending list.  Candidate questions may add
        # context but must not shrink factual coverage.
        template_pending = list(template_bundle.get("pending_questions") or [])
        combined = list(dict.fromkeys(template_pending + list(pending)))
        merged["pending_questions"] = combined[:6]

    candidate_boundary = candidate.get("fact_boundary")
    if isinstance(candidate_boundary, dict):
        assumptions = candidate_boundary.get("assumptions")
        if _is_str_list(assumptions) and assumptions:
            merged["fact_boundary"]["assumptions"] = list(assumptions)

    # Derived fields must follow the merged strategies, not the old template.
    merged["comparison"]["matrix"] = build_matrix(merged["strategies"])
    merged["comparison"].update(
        build_recommendation_context(
            merged["strategies"], merged["comparison"]["recommendation"]
        )
    )
    merged["next_visit"] = build_next_visit(
        merged["strategies"],
        merged["comparison"],
        merged["main_risk"],
        merged["pending_questions"],
    )

    return merged


def enhance_with_llm(
    norm_snapshot: dict,
    template_bundle: dict,
    client: LLMClient,
    cache: FileJsonCache | None = None,
    ledger: dict | None = None,
) -> dict:
    """Call the LLM and return {"candidate": ..., "claims": ..., "meta": ...}.

    Raises LLMError if the client fails or returns a non-object.
    """
    if ledger is None:
        ledger = build_fact_ledger(
            norm_snapshot,
            main_risk=template_bundle.get("main_risk"),
            template_bundle=template_bundle,
        )
    system, user = build_messages(norm_snapshot, template_bundle, ledger=ledger)
    cache_key = None
    if cache is not None:
        cache_key = cache.make_key(
            client.model,
            PROMPT_VERSION,
            system,
            user,
            extra=f"temperature={getattr(client, 'temperature', None)}",
        )
        cached = cache.get(cache_key)
        if isinstance(cached, dict) and isinstance(cached.get("data"), dict):
            candidate, claims = _split_response(cached["data"])
            return {
                "candidate": candidate,
                "claims": claims,
                "ledger": ledger,
                "meta": {
                    "model": cached.get("model", client.model),
                    "prompt_version": PROMPT_VERSION,
                    "usage": cached.get("usage") or {},
                    "latency_ms": 0,
                    "cache_hit": True,
                    "claim_count": len(claims),
                },
            }

    response = client.complete_json(system, user)
    if not isinstance(response.data, dict):
        raise LLMError("LLM response data must be a JSON object")
    candidate, claims = _split_response(response.data)
    if cache is not None and cache_key is not None:
        cache.set(
            cache_key,
            {
                "data": response.data,
                "model": response.model,
                "usage": response.usage,
                "latency_ms": response.latency_ms,
            },
        )
    return {
        "candidate": candidate,
        "claims": claims,
        "ledger": ledger,
        "meta": {
            "model": response.model,
            "prompt_version": PROMPT_VERSION,
            "usage": response.usage,
            "latency_ms": response.latency_ms,
            "cache_hit": False,
            "claim_count": len(claims),
        },
    }

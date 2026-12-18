# -*- coding: utf-8 -*-
"""Orchestration for Agent B: outcome prediction followed by strategy reasoning."""
from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any

from ..outcome import predict_outcome
from ..strategy import generate_strategies_checked, run_what_if
from .adapters import (
    SnapshotAdapterError,
    prepare_shared_snapshot,
    validate_outcome_result,
    validate_shared_snapshot,
    validate_strategy_result,
)
from .contracts import RESULT_CONTRACT_VERSION


class AgentBIntegrationError(RuntimeError):
    """Raised in strict mode when outcome or strategy cannot be produced."""


@contextmanager
def _outcome_mode(mode: str | None):
    """Temporarily set OUTCOME_MODE for the outcome module, then restore it."""
    if mode is None:
        yield
        return
    previous = os.environ.get("OUTCOME_MODE")
    os.environ["OUTCOME_MODE"] = mode
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("OUTCOME_MODE", None)
        else:
            os.environ["OUTCOME_MODE"] = previous


def _error_text(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"


def run_agent_b(
    raw_snapshot: dict,
    *,
    use_llm: bool = False,
    client: Any = None,
    cache: Any = None,
    outcome_mode: str | None = None,
    strict: bool = False,
) -> dict:
    """Run outcome prediction and strategy reasoning on one shared snapshot.

    Args:
        raw_snapshot: Agent A RiskReport or a compatible RiskSnapshot.
        use_llm: Let the strategy pipeline use its optional LLM layer.
        client / cache: Optional strategy LLM client and cache.
        outcome_mode: Optional ``rule`` / ``hybrid`` / ``llm_only`` override.
        strict: Raise AgentBIntegrationError if either side fails.

    Returns:
        An ``agent_b_result_v1`` object.  In non-strict mode one side may be
        null while the other still returns a result.
    """
    shared = prepare_shared_snapshot(raw_snapshot)
    validate_shared_snapshot(shared)

    outcome_data: dict | None = None
    outcome_error: str | None = None
    try:
        with _outcome_mode(outcome_mode):
            outcome_data = validate_outcome_result(predict_outcome(shared), shared)
    except Exception as exc:  # outcome module / schema / provider errors
        outcome_error = _error_text(exc)
        if strict:
            raise AgentBIntegrationError(
                f"outcome prediction failed: {outcome_error}"
            ) from exc

    strategy_bundle: dict | None = None
    strategy_llm: dict = {}
    strategy_warnings: list[str] = []
    strategy_error: str | None = None
    try:
        strategy_result = generate_strategies_checked(
            shared,
            use_llm=use_llm,
            client=client,
            cache=cache,
        )
        strategy_llm = strategy_result.get("llm") or {}
        strategy_validation = strategy_result.get("validation") or {}
        strategy_warnings = list(strategy_validation.get("warnings") or [])
        if not strategy_validation.get("ok"):
            strategy_error = "validation_failed: " + "; ".join(
                strategy_validation.get("errors") or ["unknown validation error"]
            )
            if strict:
                raise AgentBIntegrationError(strategy_error)
        else:
            strategy_result = validate_strategy_result(strategy_result, shared)
            strategy_bundle = strategy_result["bundle"]
    except AgentBIntegrationError:
        raise
    except Exception as exc:  # snapshot / validation / unexpected errors
        strategy_error = _error_text(exc)
        if strict:
            raise AgentBIntegrationError(
                f"strategy generation failed: {strategy_error}"
            ) from exc

    result = {
        "contract_version": RESULT_CONTRACT_VERSION,
        "case_id": shared["case_id"],
        "seq": shared["seq"],
        "snapshot": shared,
        "outcome": outcome_data,
        "strategy": strategy_bundle,
        "validation": {
            "outcome_ok": outcome_data is not None,
            "strategy_ok": strategy_bundle is not None,
            "outcome_error": outcome_error,
            "strategy_error": strategy_error,
            "strategy_warnings": strategy_warnings,
        },
        "meta": {
            "outcome_source": (outcome_data or {}).get("source"),
            "outcome_mode": outcome_mode,
            "strategy_contract_version": (
                strategy_bundle or {}
            ).get("contract_version"),
            "strategy_llm": strategy_llm,
        },
    }

    if strict and not (
        result["validation"]["outcome_ok"]
        and result["validation"]["strategy_ok"]
    ):
        raise AgentBIntegrationError(
            f"Agent B result is incomplete: {result['validation']}"
        )
    return result


def run_agent_b_what_if(
    raw_snapshot: dict,
    patch: str | dict,
    *,
    include_outcome: bool = False,
    outcome_mode: str | None = None,
) -> dict:
    """Run strategy-side what-if and optionally predict outcomes before/after."""
    shared = prepare_shared_snapshot(raw_snapshot)
    validate_shared_snapshot(shared)
    result = run_what_if(shared, patch)

    if include_outcome:
        outcomes: dict[str, dict | None] = {"before": None, "after": None}
        errors: dict[str, str] = {}
        for label, snapshot in (
            ("before", result.get("before_snapshot")),
            ("after", result.get("after_snapshot")),
        ):
            if not isinstance(snapshot, dict):
                errors[label] = "missing snapshot"
                continue
            try:
                with _outcome_mode(outcome_mode):
                    outcomes[label] = validate_outcome_result(
                        predict_outcome(snapshot), snapshot
                    )
            except Exception as exc:
                errors[label] = _error_text(exc)
        result["outcomes"] = {"before": outcomes["before"], "after": outcomes["after"]}
        result["outcome_errors"] = errors

    return result

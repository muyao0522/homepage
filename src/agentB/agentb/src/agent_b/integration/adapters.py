# -*- coding: utf-8 -*-
"""Adapters between Agent A output, outcome prediction, and strategy input."""
from __future__ import annotations

from typing import Any

from ..outcome import validate_outcome_output, validate_risk_snapshot
from ..strategy.output_contract import CONTRACT_VERSION
from ..strategy.snapshot import CATEGORIES, LEVELS, STATUSES


class SnapshotAdapterError(ValueError):
    """Raised when an upstream RiskReport cannot become a shared RiskSnapshot."""


def _as_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _require_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SnapshotAdapterError(f"{field} must be a non-empty string")
    return value.strip()


def _clean_evidence(raw: Any, path: str) -> list[dict]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise SnapshotAdapterError(f"{path}.evidence must be an array")
    cleaned: list[dict] = []
    for index, item in enumerate(raw):
        item_path = f"{path}.evidence[{index}]"
        if not isinstance(item, dict):
            raise SnapshotAdapterError(f"{item_path} must be an object")
        seq = _as_int(item.get("seq"))
        quote = item.get("quote")
        if seq is None or seq < 1:
            raise SnapshotAdapterError(f"{item_path}.seq must be a positive integer")
        if not isinstance(quote, str) or not quote.strip():
            raise SnapshotAdapterError(f"{item_path}.quote must be a non-empty string")
        entry = {"seq": seq, "quote": quote.strip()}
        field = item.get("field")
        if isinstance(field, str) and field.strip():
            entry["field"] = field.strip()
        cleaned.append(entry)
    return cleaned


def _clean_gaps(raw: Any, path: str) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise SnapshotAdapterError(f"{path}.gaps must be an array")
    gaps: list[str] = []
    for item in raw:
        text = str(item).strip()
        if text:
            gaps.append(text)
    return gaps


def prepare_shared_snapshot(raw: Any) -> dict:
    """Validate an upstream RiskReport and return a shared RiskSnapshot.

    The returned object is intentionally not normalized.  Outcome prediction
    consumes it directly, and the strategy pipeline normalizes it once.  This
    preserves an explicit ``onset_seq`` while still sharing one object.
    """
    if not isinstance(raw, dict):
        raise SnapshotAdapterError("snapshot must be an object")

    case_id = _require_text(raw.get("case_id"), "snapshot.case_id")
    seq = _as_int(raw.get("seq"))
    if seq is None or seq < 1:
        raise SnapshotAdapterError("snapshot.seq must be a positive integer")

    context_raw = raw.get("context")
    if not isinstance(context_raw, dict):
        raise SnapshotAdapterError("snapshot.context must be an object")
    stage = _require_text(context_raw.get("stage"), "snapshot.context.stage")
    cadence_raw = context_raw.get("cadence")
    if cadence_raw is None:
        cadence = {}
    elif isinstance(cadence_raw, dict):
        cadence = dict(cadence_raw)
    else:
        raise SnapshotAdapterError("snapshot.context.cadence must be an object")

    risks_raw = raw.get("risks")
    if not isinstance(risks_raw, dict):
        raise SnapshotAdapterError("snapshot.risks must be an object")
    missing = [category for category in CATEGORIES if category not in risks_raw]
    if missing:
        raise SnapshotAdapterError(
            "snapshot.risks missing categories: " + ", ".join(missing)
        )

    risks: dict[str, dict] = {}
    for category in CATEGORIES:
        path = f"snapshot.risks.{category}"
        item = risks_raw[category]
        if not isinstance(item, dict):
            raise SnapshotAdapterError(f"{path} must be an object")
        status = item.get("status")
        level = item.get("level")
        if status not in STATUSES:
            raise SnapshotAdapterError(f"{path}.status must be one of {STATUSES}")
        if level not in LEVELS:
            raise SnapshotAdapterError(f"{path}.level must be one of {LEVELS}")

        claim = item.get("claim", "")
        if claim is None:
            claim = ""
        if not isinstance(claim, str):
            raise SnapshotAdapterError(f"{path}.claim must be a string")
        evidence = _clean_evidence(item.get("evidence"), path)
        gaps = _clean_gaps(item.get("gaps"), path)

        onset = _as_int(item.get("onset_seq"))
        if onset is not None and onset < 1:
            raise SnapshotAdapterError(f"{path}.onset_seq must be a positive integer")
        if onset is None and evidence:
            onset = min(entry["seq"] for entry in evidence)

        risk = {
            "status": status,
            "level": level,
            "claim": claim.strip(),
            "evidence": evidence,
            "gaps": gaps,
        }
        if onset is not None:
            risk["onset_seq"] = onset
        confidence = item.get("confidence")
        if isinstance(confidence, (int, float)) and not isinstance(confidence, bool):
            risk["confidence"] = confidence
        risks[category] = risk

    return {
        "case_id": case_id,
        "seq": seq,
        "context": {"stage": stage, "cadence": cadence},
        "risks": risks,
    }


def validate_shared_snapshot(snapshot: dict) -> None:
    """Validate the shared snapshot against the stricter outcome schema."""
    validate_risk_snapshot(snapshot)


def validate_outcome_result(result: dict, snapshot: dict) -> dict:
    """Validate an outcome result and ensure it belongs to the shared snapshot."""
    if not isinstance(result, dict):
        raise SnapshotAdapterError("outcome result must be an object")
    if result.get("case_id") != snapshot.get("case_id"):
        raise SnapshotAdapterError("outcome case_id does not match snapshot")
    if result.get("seq") != snapshot.get("seq"):
        raise SnapshotAdapterError("outcome seq does not match snapshot")
    validate_outcome_output(result)
    return result


def validate_strategy_result(result: dict, snapshot: dict) -> dict:
    """Validate the strategy pipeline result shape and identity."""
    if not isinstance(result, dict):
        raise SnapshotAdapterError("strategy result must be an object")
    bundle = result.get("bundle")
    if not isinstance(bundle, dict):
        raise SnapshotAdapterError("strategy result has no bundle")
    if bundle.get("contract_version") != CONTRACT_VERSION:
        raise SnapshotAdapterError(
            f"strategy bundle contract_version must be {CONTRACT_VERSION!r}"
        )
    if bundle.get("case_id") != snapshot.get("case_id"):
        raise SnapshotAdapterError("strategy case_id does not match snapshot")
    if bundle.get("seq") != snapshot.get("seq"):
        raise SnapshotAdapterError("strategy seq does not match snapshot")
    return result

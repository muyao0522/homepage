# -*- coding: utf-8 -*-
"""RiskSnapshot normalization for strategy reasoning.

The strategy module accepts the same snapshot shape as Agent A / the student
package.  It deliberately does not read features, visit transcripts, outcome
labels or any file at call time.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

CATEGORIES = ("budget", "decision_chain", "competition", "timeline", "relationship")
STATUSES = ("present", "uncertain", "absent")
LEVELS = ("low", "medium", "high", "critical")

STAGE_ORDER = {
    "需求确认": 1,
    "方案探讨": 2,
    "价值验证": 3,
    "商务合同": 4,
}


class SnapshotError(ValueError):
    """Raised when a snapshot does not follow the five-risk contract."""


def read_jsonl(path: str | Path) -> list[dict]:
    """Read a UTF-8 JSONL file into a list of objects."""
    path = Path(path)
    rows: list[dict] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _as_int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _onset(risk: dict) -> int | None:
    """Use onset_seq when present, otherwise the earliest evidence seq."""
    onset = _as_int(risk.get("onset_seq"))
    if onset is not None:
        return onset
    seqs = [
        seq
        for seq in (_as_int(item.get("seq")) for item in risk.get("evidence", []) if isinstance(item, dict))
        if seq is not None
    ]
    return min(seqs) if seqs else None


def _clean_evidence(raw: Any) -> list[dict]:
    if not isinstance(raw, list):
        return []
    cleaned: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        seq = _as_int(item.get("seq"))
        quote = item.get("quote")
        if seq is None or not isinstance(quote, str) or not quote.strip():
            continue
        entry = {"seq": seq, "quote": quote.strip()}
        if item.get("field") is not None:
            entry["field"] = item.get("field")
        cleaned.append(entry)
    return cleaned


def _clean_gaps(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(item).strip() for item in raw if str(item).strip()]


def normalize_snapshot(raw: dict) -> dict:
    """Validate and normalize a raw RiskSnapshot.

    Returns a new dict; the input is not mutated.
    """
    if not isinstance(raw, dict):
        raise SnapshotError("snapshot must be an object")
    case_id = raw.get("case_id")
    if not isinstance(case_id, str) or not case_id.strip():
        raise SnapshotError("snapshot.case_id must be a non-empty string")
    seq = _as_int(raw.get("seq"))
    if seq is None or seq < 1:
        raise SnapshotError("snapshot.seq must be a positive integer")

    risks_raw = raw.get("risks")
    if not isinstance(risks_raw, dict):
        raise SnapshotError("snapshot.risks must be an object")
    missing = [cat for cat in CATEGORIES if cat not in risks_raw]
    if missing:
        raise SnapshotError(f"snapshot.risks missing categories: {', '.join(missing)}")

    context_raw = raw.get("context") if isinstance(raw.get("context"), dict) else {}
    stage = str(context_raw.get("stage") or "").strip()
    cadence = context_raw.get("cadence") if isinstance(context_raw.get("cadence"), dict) else {}

    risks: dict[str, dict] = {}
    for cat in CATEGORIES:
        item = risks_raw.get(cat)
        if not isinstance(item, dict):
            raise SnapshotError(f"snapshot.risks.{cat} must be an object")
        status = item.get("status")
        level = item.get("level")
        if status not in STATUSES:
            raise SnapshotError(f"snapshot.risks.{cat}.status must be one of {STATUSES}")
        if level not in LEVELS:
            raise SnapshotError(f"snapshot.risks.{cat}.level must be one of {LEVELS}")
        evidence = _clean_evidence(item.get("evidence"))
        gaps = _clean_gaps(item.get("gaps"))
        onset = _onset(item)
        risk = {
            "status": status,
            "level": level,
            "onset": onset,
            "age": (seq - onset) if onset is not None else None,
            "evidence": evidence,
            "evidence_count": len(evidence),
            "has_evidence": bool(evidence),
            "gaps": gaps,
            "gaps_count": len(gaps),
            "claim": str(item.get("claim") or "").strip(),
        }
        if item.get("confidence") is not None:
            risk["confidence"] = item.get("confidence")
        risks[cat] = risk

    return {
        "case_id": case_id.strip(),
        "seq": seq,
        "context": {
            "stage": stage,
            "stage_ord": STAGE_ORDER.get(stage, 0),
            "cadence": dict(cadence),
        },
        "risks": risks,
    }


def make_gold_snapshot(feature: dict, risk_row: dict) -> dict:
    """Build a raw snapshot from a training feature row and risk label row."""
    return {
        "case_id": feature.get("case_id") or risk_row.get("case_id"),
        "seq": feature.get("seq") or risk_row.get("seq"),
        "context": {
            "stage": feature.get("stage_after"),
            "cadence": feature.get("cadence", {}),
        },
        "risks": risk_row.get("risks", {}),
    }


def load_snapshots(path: str | Path) -> list[dict]:
    """Load full RiskSnapshots from a JSONL file (e.g. Agent A predictions)."""
    rows = read_jsonl(path)
    return [normalize_snapshot(row) for row in rows]


def iter_case_dirs(root: str | Path) -> Iterable[Path]:
    root = Path(root)
    return sorted(path for path in root.glob("case_*") if path.is_dir())

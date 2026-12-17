# -*- coding: utf-8 -*-
"""五类风险公共输出格式：把内部风险对象补齐为增强版 RiskOutput。

规范来源：`5类风险输出格式/5类风险输出格式/风险输出格式.md`。
只做格式归一化，不改判定结果（status / level / claim / evidence / gaps 原样保留）。
"""
from __future__ import annotations

from typing import Any, Iterable

RISK_TYPES = ("budget", "decision_chain", "competition", "timeline", "relationship")
LEVELS = ("low", "medium", "high", "critical")
EXTRA_KEYS = {
    "amount_range", "approval_stage", "fiscal_year", "budget_owner",
    "decision_maker", "review_stage", "procurement_stage", "veto_roles",
    "competitors", "our_position", "selection_criteria",
    "target_date", "prerequisites", "delay_days",
    "key_person_status", "successor", "response_latency",
}


def _as_rows(rows: Iterable[dict] | None) -> list[dict]:
    return list(rows or [])


def _infer_field(rows: list[dict], ev_seq: int, quote: str) -> str:
    """按 seq + 引文反查原始 field；引文可能来自 new / old / new_facts。"""
    if not quote:
        return "unknown"

    def match_row(row: dict) -> str:
        for change in row.get("changes", []) or []:
            field = str(change.get("field") or "").strip()
            if not field:
                continue
            for key in ("evidence", "new", "old", "label"):
                if quote in str(change.get(key) or ""):
                    return field
        if quote in str(row.get("new_facts") or ""):
            for change in row.get("changes", []) or []:
                field = str(change.get("field") or "").strip()
                if field and quote in str(change.get("new") or ""):
                    return field
            return "new_facts"
        return ""

    for row in rows:
        if int(row.get("seq", 0)) == ev_seq:
            field = match_row(row)
            if field:
                return field
    for row in rows:
        field = match_row(row)
        if field:
            return field
    return "unknown"


def _evidence(items: Any, rows: list[dict]) -> list[dict]:
    out = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        try:
            ev_seq = int(item["seq"])
        except (KeyError, TypeError, ValueError):
            continue
        quote = str(item.get("quote") or "").strip()
        if not quote:
            continue
        field = str(item.get("field") or "").strip()
        if not field:
            field = _infer_field(rows, ev_seq, quote)
        out.append({"seq": ev_seq, "field": field, "quote": quote})
    return out


def _gaps(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        text = str(item).strip()
        if text and text not in {"无", "暂无", "没有"}:
            out.append(text)
    return out


def _lifecycle(status: str, prev: dict | None, changed: bool) -> str:
    previous = (prev or {}).get("lifecycle")
    in_risk = previous in ("出现", "存续", "转变")
    if status == "present":
        if in_risk:
            return "转变" if changed else "存续"
        return "出现"
    if status == "uncertain":
        return "存续" if in_risk else "无"
    # absent
    return "消除" if in_risk else "无"


def _signature(risk: dict) -> tuple:
    return (
        risk.get("status"),
        risk.get("level"),
        risk.get("claim"),
        tuple((e.get("seq"), e.get("quote")) for e in risk.get("evidence") or []),
        tuple(risk.get("gaps") or []),
    )


def normalize_risk(
    category: str,
    risk: dict,
    seq: int,
    prev: dict | None,
    rows: list[dict],
    onset_seq: int | None,
    updated_seq: int | None,
) -> dict:
    """生成一条符合公共格式的 RiskOutput。"""
    status = str(risk.get("status") or "absent")
    if status not in ("present", "uncertain", "absent"):
        status = "absent"
    level = str(risk.get("level") or "low")
    if level not in LEVELS:
        level = "low"
    if status == "absent":
        level = "low"

    claim = str(risk.get("claim") or "").strip()
    level_reason = str(risk.get("level_reason") or "").strip()
    if not level_reason:
        level_reason = claim or f"{level} 级风险"
    if not claim:
        claim = "未描述具体风险"

    evidence = _evidence(risk.get("evidence"), rows)
    gaps = _gaps(risk.get("gaps"))

    changed = prev is None or _signature(risk) != _signature(prev)
    lifecycle = str(risk.get("lifecycle") or "").strip()
    valid_lifecycle = {
        "present": {"出现", "存续", "转变"},
        "uncertain": {"出现", "存续", "转变", "无"},
        "absent": {"消除", "无"},
    }
    if lifecycle not in valid_lifecycle[status]:
        lifecycle = _lifecycle(status, prev, changed)

    if status == "present":
        if onset_seq is None:
            onset_seq = seq
    # 非 present 不清空 onset：风险历史上出现过，onset 仍然有效。

    if updated_seq is None or changed:
        updated_seq = seq

    out: dict[str, Any] = {
        "risk_type": category,
        "status": status,
        "level": level,
        "level_reason": level_reason,
        "onset_seq": onset_seq,
        "lifecycle": lifecycle,
        "claim": claim,
        "evidence": evidence,
        "gaps": gaps,
        "updated_seq": updated_seq,
    }

    confidence = risk.get("confidence")
    if isinstance(confidence, (int, float)) and 0 <= float(confidence) <= 1:
        out["confidence"] = round(float(confidence), 3)

    extra = risk.get("extra")
    if isinstance(extra, dict):
        filtered = {k: v for k, v in extra.items() if k in EXTRA_KEYS}
        if filtered:
            out["extra"] = filtered

    return out


def normalize_snapshots(snaps: list[dict], rows: Iterable[dict] | None = None) -> list[dict]:
    """给整帧五类补齐增强版字段；保持原对象顺序与 meta。"""
    row_list = _as_rows(rows)
    onsets: dict[str, int | None] = {c: None for c in RISK_TYPES}
    updated: dict[str, int | None] = {c: None for c in RISK_TYPES}
    previous: dict[str, dict | None] = {c: None for c in RISK_TYPES}

    for snap in snaps:
        seq = int(snap["seq"])
        risks = snap.get("risks") or {}
        normalized = {}
        for category in RISK_TYPES:
            raw = risks.get(category) or {}
            if not isinstance(raw, dict):
                raw = {}
            item = normalize_risk(
                category, raw, seq, previous[category], row_list,
                onsets[category], updated[category],
            )
            normalized[category] = item
            previous[category] = item
            onsets[category] = item["onset_seq"]
            updated[category] = item["updated_seq"]
        snap["risks"] = normalized
    return snaps

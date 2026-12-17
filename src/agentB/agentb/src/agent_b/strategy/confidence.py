# -*- coding: utf-8 -*-
"""Internal confidence scoring for the strategy bundle.

There is no labelled strategy ground truth, so this module produces an
*ordinal reliability band* (high / medium / low) rather than a calibrated
probability.  The band is derived from observable signals only:

    coverage      evidence available for the main risk / missing gaps
    verification  how many LLM claims passed the claim audit
    agreement     cross-sample agreement (1.0 when a single template runs)
    stability     template path or verified LLM path
    warnings      validator warnings

The score is internal.  It is expressed through existing bundle fields:
``mode``, ``main_risk.tie``, free-text explanations, ``fact_boundary`` and
``validation.strategy_warnings``.  No new external field is introduced.
"""
from __future__ import annotations

from typing import Any

BAND_ZH = {"high": "高", "medium": "中", "low": "低"}


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _count(risk: dict, key: str, fallback_key: str) -> int:
    value = risk.get(key)
    if isinstance(value, int) and not isinstance(value, bool):
        return max(0, value)
    fallback = risk.get(fallback_key)
    return len(fallback) if isinstance(fallback, list) else 0


def compute_confidence(
    norm_snapshot: dict,
    bundle: dict,
    *,
    claim_audit: dict | None = None,
    llm_meta: dict | None = None,
    warnings: list[str] | None = None,
) -> dict:
    """Compute a reliability band and its component signals."""
    main = (bundle or {}).get("main_risk") or {}
    category = main.get("category")
    risk = (norm_snapshot.get("risks") or {}).get(category) or {}
    evidence_count = _count(risk, "evidence_count", "evidence")
    gaps_count = _count(risk, "gaps_count", "gaps")
    status = main.get("status") or risk.get("status") or "absent"

    coverage = (
        0.5 * min(1.0, evidence_count / 2.0)
        + 0.3 * (1.0 - min(1.0, gaps_count / 3.0))
        + 0.2 * (1.0 if status == "present" and evidence_count > 0 else 0.5 if status == "uncertain" else 0.0)
    )

    verification = 1.0
    if claim_audit is not None:
        total = int(claim_audit.get("total") or 0)
        supported = int(claim_audit.get("supported") or 0)
        if total:
            verification = supported / total
        elif claim_audit.get("errors"):
            verification = 0.0

    agreement = 1.0
    stability = 1.0
    fallback = False
    if isinstance(llm_meta, dict):
        agreement = _clamp(llm_meta.get("agreement", 1.0))
        fallback = bool(llm_meta.get("fallback"))
        if fallback:
            stability = 0.5
        if llm_meta.get("used") and claim_audit is None:
            verification = min(verification, 0.6)

    warning_list = [str(item) for item in (warnings or []) if str(item).strip()]
    penalty = min(0.30, 0.05 * len(warning_list))

    score = (
        0.35 * coverage
        + 0.40 * verification
        + 0.20 * agreement
        + 0.05 * stability
        - penalty
    )
    score = _clamp(score)

    hard_failure = bool(
        (claim_audit is not None and not claim_audit.get("ok"))
        or fallback
    )
    if hard_failure:
        # Keep the numeric score consistent with the ordinal band: a failed
        # verification must never look like a high-confidence result.
        score = min(score, 0.49)
        band = "low"
    elif score >= 0.80 and verification >= 0.90 and coverage >= 0.70 and agreement >= 0.80:
        band = "high"
    elif score >= 0.55 and verification >= 0.70 and coverage >= 0.40 and agreement >= 0.60:
        band = "medium"
    else:
        band = "low"

    reasons: list[str] = []
    reasons.append(f"主风险证据 {evidence_count} 条、缺口 {gaps_count} 项")
    if claim_audit is not None:
        reasons.append(
            f"声明校验 {claim_audit.get('supported', 0)}/{claim_audit.get('total', 0)} 通过"
        )
    if isinstance(llm_meta, dict) and llm_meta.get("used"):
        reasons.append(f"多采样一致性 {agreement:.2f}")
    if fallback:
        reasons.append("LLM 结果未通过校验，已回退模板")
    if warning_list:
        reasons.append(f"校验告警 {len(warning_list)} 条")

    return {
        "score": round(score, 4),
        "band": band,
        "band_zh": BAND_ZH[band],
        "components": {
            "coverage": round(_clamp(coverage), 4),
            "verification": round(_clamp(verification), 4),
            "agreement": round(_clamp(agreement), 4),
            "stability": round(_clamp(stability), 4),
            "warnings_penalty": round(penalty, 4),
        },
        "reasons": reasons,
        "evidence_count": evidence_count,
        "gaps_count": gaps_count,
        "summary": f"置信度{BAND_ZH[band]}：" + "；".join(reasons),
    }


def _append_once(text: str, suffix: str) -> str:
    text = str(text or "").strip()
    suffix = str(suffix or "").strip()
    if not suffix or suffix in text:
        return text
    return f"{text}{suffix}" if text else suffix


def encode_confidence(bundle: dict, report: dict) -> dict:
    """Express the confidence band through existing bundle string fields.

    Only fields already present in ``strategy_bundle_v2`` are touched.  The
    function is idempotent: calling it twice does not duplicate the suffix.
    """
    if not isinstance(bundle, dict):
        return bundle
    band_zh = report.get("band_zh") or BAND_ZH.get(report.get("band"), "中")
    main = bundle.get("main_risk")
    if isinstance(main, dict):
        main["why_main"] = _append_once(
            str(main.get("why_main") or ""),
            f"（置信度：{band_zh}；证据 {report.get('evidence_count', 0)} 条、"
            f"缺口 {report.get('gaps_count', 0)} 项）",
        )

    comparison = bundle.get("comparison")
    if isinstance(comparison, dict):
        comparison["recommendation_reason"] = _append_once(
            str(comparison.get("recommendation_reason") or ""),
            f"推荐置信度：{band_zh}。",
        )
        switch_conditions = comparison.get("switch_conditions")
        if isinstance(switch_conditions, list):
            hint = "若关键证据仍不足或主风险等级发生变化，重新比较 A/B，并优先补齐信息。"
            if hint not in switch_conditions:
                switch_conditions.append(hint)

    strategies = bundle.get("strategies")
    if isinstance(strategies, list):
        for strategy in strategies:
            if not isinstance(strategy, dict):
                continue
            if report.get("band") in ("low", "medium"):
                strategy["suitability"] = _append_once(
                    str(strategy.get("suitability") or ""),
                    "；当前证据有限，本策略应视为待验证建议，执行前先补齐关键缺口。",
                )

    boundary = bundle.get("fact_boundary")
    if isinstance(boundary, dict):
        assumptions = boundary.get("assumptions")
        if isinstance(assumptions, list):
            note = f"置信度评估：{band_zh}；" + "；".join(report.get("reasons") or [])
            if note not in assumptions:
                assumptions.append(note)

    return bundle


__all__ = ["BAND_ZH", "compute_confidence", "encode_confidence"]

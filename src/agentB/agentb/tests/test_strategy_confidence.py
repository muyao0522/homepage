# -*- coding: utf-8 -*-
"""Tests for the strategy confidence / hallucination hardening changes."""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agent_b.strategy.facts import (  # noqa: E402
    build_fact_ledger,
    validate_claim_audit,
)
from agent_b.strategy.llm.client import LLMResponse  # noqa: E402
from agent_b.strategy.pipeline import generate_strategies_checked  # noqa: E402
from agent_b.strategy.snapshot import normalize_snapshot  # noqa: E402
from agent_b.strategy.templates import build_bundle  # noqa: E402
from agent_b.strategy.validator import validate_bundle  # noqa: E402


def make_snapshot(
    *,
    evidence_count: int = 2,
    gaps: tuple[str, ...] = ("预算额度", "上会时间"),
    status: str = "present",
    level: str = "high",
    quote: str = "客户说预算还没批",
) -> dict:
    evidence = [
        {"seq": index + 1, "field": "budget.status", "quote": f"{quote}（{index + 1}）"}
        for index in range(evidence_count)
    ]
    return {
        "case_id": "case_confidence",
        "seq": 3,
        "context": {
            "stage": "方案探讨",
            "cadence": {"days_since_last_change": 2},
        },
        "risks": {
            "budget": {
                "status": status,
                "level": level,
                "claim": "预算尚未落实",
                "evidence": evidence,
                "gaps": list(gaps),
            },
            "decision_chain": {
                "status": "uncertain",
                "level": "medium",
                "claim": "决策人尚未确认",
                "evidence": [],
                "gaps": ["最终决策人"],
            },
            "competition": {
                "status": "absent",
                "level": "low",
                "claim": "未检出",
                "evidence": [],
                "gaps": [],
            },
            "timeline": {
                "status": "absent",
                "level": "low",
                "claim": "未检出",
                "evidence": [],
                "gaps": [],
            },
            "relationship": {
                "status": "absent",
                "level": "low",
                "claim": "未检出",
                "evidence": [],
                "gaps": [],
            },
        },
    }


def build_template(snapshot: dict) -> tuple[dict, dict]:
    norm = normalize_snapshot(snapshot)
    from agent_b.strategy.main_risk import select_main_risk

    selection = select_main_risk(norm)
    template = build_bundle(norm, selection)
    return norm, template


class FakeLLM:
    """Small deterministic client: generates from the template and verifies."""

    model = "fake-model"

    def __init__(self, verdict: str = "supported") -> None:
        self.verdict = verdict
        self.calls = 0

    def complete_json(self, system: str, user: str) -> LLMResponse:
        self.calls += 1
        if "事实核查器" in system:
            return LLMResponse(
                data={
                    "verdicts": [
                        {
                            "claim_id": "c1",
                            "verdict": self.verdict,
                            "supporting_ids": ["F3"],
                            "reason": "test verdict",
                        }
                    ]
                },
                model=self.model,
            )
        snapshot = make_snapshot()
        norm, template = build_template(snapshot)
        candidate = copy.deepcopy(template)
        candidate["claims"] = [
            {
                "claim_id": "c1",
                "field": "strategies[0].actions[0].what",
                "text": "向财务确认预算额度与上会时间",
                "citations": ["F3", "T1"],
                "type": "rewrite",
            }
        ]
        candidate["strategies"][0]["actions"][0]["what"] = (
            "向财务确认预算额度与上会时间"
        )
        return LLMResponse(data=candidate, model=self.model)


class TestStrategyConfidence(unittest.TestCase):
    def test_high_confidence_encoding(self) -> None:
        result = generate_strategies_checked(make_snapshot())
        bundle = result["bundle"]
        self.assertTrue(result["validation"]["ok"])
        self.assertEqual(result["confidence"]["band"], "high")
        self.assertIn("置信度：高", bundle["main_risk"]["why_main"])
        self.assertIn("推荐置信度", bundle["comparison"]["recommendation_reason"])
        self.assertTrue(
            any("置信度评估" in item for item in bundle["fact_boundary"]["assumptions"])
        )

    def test_no_evidence_forces_information_mode(self) -> None:
        result = generate_strategies_checked(make_snapshot(evidence_count=0))
        bundle = result["bundle"]
        self.assertEqual(bundle["mode"], "information_insufficient")
        self.assertEqual(result["confidence"]["band"], "low")
        self.assertTrue(
            all(
                item["archetype"] in {
                    "information_route",
                    "internal_sponsor",
                    "path_mapping",
                    "lateral_alignment",
                    "value_proof",
                    "standard_binding",
                    "expectation_management",
                    "process_parallel",
                    "low_cost_maintain",
                    "internal_referral",
                }
                for item in bundle["strategies"]
            )
        )
        self.assertTrue(
            any("无证据" in warning or "no evidence" in warning for warning in result["validation"]["warnings"])
            or result["confidence"]["band"] == "low"
        )

    def test_dynamic_fact_boundary_and_what_if(self) -> None:
        result = generate_strategies_checked(make_snapshot())
        bundle = result["bundle"]
        self.assertIn("未确认：预算额度", bundle["fact_boundary"]["not_claimed"])
        self.assertTrue(
            any("截至 seq 3" in item for item in bundle["fact_boundary"]["known"])
        )

        what_if = make_snapshot(evidence_count=1, quote="what-if：预算冻结")
        what_if_result = generate_strategies_checked(what_if)
        assumptions = what_if_result["bundle"]["fact_boundary"]["assumptions"]
        self.assertTrue(any("what-if 假设" in item for item in assumptions))
        self.assertFalse(
            any(
                "what-if" in item
                for item in what_if_result["bundle"]["fact_boundary"]["known"]
            )
        )

    def test_claim_audit_accepts_valid_and_rejects_invalid(self) -> None:
        norm, template = build_template(make_snapshot())
        ledger = build_fact_ledger(
            norm,
            main_risk=template["main_risk"],
            template_bundle=template,
        )
        valid = [
            {
                "field": "strategies[0].actions[0].what",
                "text": "确认预算额度",
                "citations": ["F3", "T1"],
                "type": "rewrite",
            }
        ]
        audit = validate_claim_audit(valid, ledger)
        self.assertTrue(audit["ok"])
        self.assertEqual(audit["supported"], 1)

        invalid = copy.deepcopy(valid)
        invalid[0]["citations"] = ["F999"]
        self.assertFalse(validate_claim_audit(invalid, ledger)["ok"])

        no_citation = copy.deepcopy(valid)
        no_citation[0]["citations"] = []
        self.assertFalse(validate_claim_audit(no_citation, ledger)["ok"])

        locked_field = copy.deepcopy(valid)
        locked_field[0]["field"] = "main_risk.category"
        self.assertFalse(validate_claim_audit(locked_field, ledger)["ok"])

        ignored = copy.deepcopy(valid)
        ignored.append(
            {
                "field": "next_visit.goal",
                "text": "推进预算风险",
                "citations": ["F3"],
                "type": "rewrite",
            }
        )
        audit = validate_claim_audit(ignored, ledger)
        self.assertTrue(audit["ok"])
        self.assertEqual(audit["total"], 1)
        self.assertEqual(audit["supported"], 1)
        self.assertEqual(len(audit["ignored_claims"]), 1)

    def test_validator_rejects_forbidden_claim_in_next_visit(self) -> None:
        norm, template = build_template(make_snapshot())
        broken = copy.deepcopy(template)
        broken["next_visit"]["goal"] = "客户预算已批，直接推进签约"
        result = validate_bundle(broken, norm)
        self.assertFalse(result["ok"])
        self.assertTrue(
            any("forbidden assertion" in error for error in result["errors"])
        )
        # The explicit not_claimed list is allowed to mention the phrase.
        self.assertTrue(validate_bundle(template, norm)["ok"])

    def test_validator_allows_forbidden_phrase_inside_evidence_quote(self) -> None:
        norm, template = build_template(make_snapshot(quote="客户说预算已批"))
        result = validate_bundle(template, norm)
        self.assertTrue(result["ok"], result["errors"])

    def test_validator_rejects_generic_action(self) -> None:
        norm, template = build_template(make_snapshot())
        broken = copy.deepcopy(template)
        broken["strategies"][0]["actions"][0]["what"] = "持续跟进"
        result = validate_bundle(broken, norm)
        self.assertFalse(result["ok"])
        self.assertTrue(any("too generic" in error for error in result["errors"]))

    def test_validator_rejects_new_numeric_token(self) -> None:
        norm, template = build_template(make_snapshot())
        broken = copy.deepcopy(template)
        broken["strategies"][0]["actions"][0]["what"] = "确认预算 500 万"
        result = validate_bundle(broken, norm, reference_bundle=template)
        self.assertFalse(result["ok"])
        self.assertTrue(
            any("new numeric/date token" in error for error in result["errors"])
        )

    def test_validator_rejects_future_seq_in_text(self) -> None:
        norm, template = build_template(make_snapshot())
        broken = copy.deepcopy(template)
        broken["next_visit"]["goal"] = "参考 seq 99 的记录继续推进"
        result = validate_bundle(broken, norm)
        self.assertFalse(result["ok"])
        self.assertTrue(any("future seq" in error for error in result["errors"]))

    def test_validator_requires_gap_coverage(self) -> None:
        norm, template = build_template(make_snapshot())
        broken = copy.deepcopy(template)
        broken["pending_questions"] = [
            item for item in broken["pending_questions"] if item != "预算额度"
        ]
        result = validate_bundle(broken, norm)
        self.assertFalse(result["ok"])
        self.assertTrue(
            any("misses main-risk gap" in error for error in result["errors"])
        )

    def test_llm_verified_path_and_fallback(self) -> None:
        supported = FakeLLM("supported")
        result = generate_strategies_checked(make_snapshot(), use_llm=True, client=supported)
        self.assertTrue(result["llm"]["used"])
        self.assertFalse(result["llm"]["fallback"])
        self.assertTrue(result["llm"]["claim_audit"]["semantic"]["ok"])
        self.assertEqual(result["confidence"]["band"], "high")
        self.assertEqual(
            result["bundle"]["strategies"][0]["actions"][0]["what"],
            "向财务确认预算额度与上会时间",
        )

        unsupported = FakeLLM("unsupported")
        fallback = generate_strategies_checked(
            make_snapshot(), use_llm=True, client=unsupported
        )
        self.assertFalse(fallback["llm"]["used"])
        self.assertTrue(fallback["llm"]["fallback"])
        self.assertEqual(fallback["confidence"]["band"], "low")
        self.assertIn("semantic_verification_failed", fallback["llm"]["error"])

    def test_template_output_is_deterministic(self) -> None:
        first = generate_strategies_checked(make_snapshot())
        second = generate_strategies_checked(make_snapshot())
        self.assertEqual(
            first["bundle"],
            second["bundle"],
            "template path must be byte-for-byte reproducible",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

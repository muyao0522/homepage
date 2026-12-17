# -*- coding: utf-8 -*-
"""数据层报告（prediction_strategy.schema.json）的出口测试。"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # agentB/agentb
sys.path.insert(0, str(ROOT / "src"))

from agent_b.outcome_agent import validate_risk_snapshot  # noqa: E402
from agent_b.report import DISPOSITIONS, SCHEMA_PATH, VALIDATOR  # noqa: E402
from agent_b.strategy_agent import (  # noqa: E402
    compare_scenarios,
    generate_prediction_strategy_report,
    validate_prediction_strategy_report,
)

OUTCOME_LABELS = {"赢单", "丢单", "停滞", "暂停", "延期"}
STRATEGY_FIELDS = (
    "strategy_id", "title", "target_role", "action_1_2w", "what_first", "which_path",
    "preconditions", "expected_gain", "cost", "new_risks", "validation_signal", "stop_loss",
)


def snapshot(case_id: str = "custom_db_report", seq: int = 2) -> dict:
    return {
        "case_id": case_id,
        "seq": seq,
        "context": {
            "stage": "方案探讨",
            "cadence": {"days_since_last_change": 3, "days_since_first": 20, "changes_count": 2},
        },
        "risks": {
            "budget": {
                "status": "present",
                "level": "high",
                "claim": "seq1 起预算审批未落实",
                "evidence": [{"seq": 1, "field": "budget.status", "quote": "客户表示预算还没批"}],
                "gaps": ["预算额度", "上会时间"],
            },
            "decision_chain": {
                "status": "uncertain",
                "level": "medium",
                "claim": "最终决策人尚未确认",
                "evidence": [],
                "gaps": ["最终决策人"],
            },
            "competition": {
                "status": "present",
                "level": "medium",
                "claim": "seq2 起竞品介入",
                "evidence": [{"seq": 2, "field": "competition.status", "quote": "竞品已经开始 POC"}],
                "gaps": ["竞品报价"],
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


class TestPredictionStrategyReport(unittest.TestCase):
    def setUp(self) -> None:
        self.snap = snapshot()

    def test_schema_and_core_fields(self) -> None:
        validate_risk_snapshot(self.snap, allow_gold=False)
        report = generate_prediction_strategy_report(self.snap)

        VALIDATOR.validate(report)
        validate_prediction_strategy_report(report)
        self.assertEqual((report["case_id"], report["seq"]), ("custom_db_report", 2))
        self.assertEqual(report["stage"], "方案探讨")
        self.assertIn(report["outcome"]["pred_outcome"], OUTCOME_LABELS)
        self.assertGreaterEqual(report["outcome"]["prob_win"], 0.0)
        self.assertLessEqual(report["outcome"]["prob_win"], 1.0)

        primary = report["primary_risk"]
        self.assertIn(
            primary["category"],
            {"budget", "decision_chain", "competition", "timeline", "relationship"},
        )
        self.assertTrue(primary["category_zh"])
        self.assertGreaterEqual(len(primary["evidence"]), 0)

        self.assertEqual(sorted(item["strategy_id"] for item in report["strategies"]), ["A", "B"])
        for card in report["strategies"]:
            for field in STRATEGY_FIELDS:
                self.assertTrue(str(card[field]).strip(), f"{field} 不能为空")

        self.assertIn(report["strategy_source"], {"template", "template+llm"})
        self.assertTrue(report["anti_pattern_check"]["passed"])
        self.assertTrue(report["fact_guard"]["passed"])
        self.assertEqual(report["fact_guard"]["violations"], [])

    def test_other_risks_disposition(self) -> None:
        report = generate_prediction_strategy_report(self.snap)
        primary = report["primary_risk"]["category_zh"]
        others = report["other_risks_disposition"]
        self.assertNotIn(primary, others)
        self.assertEqual(len(others), 4)
        self.assertTrue(set(others.values()) <= set(DISPOSITIONS))

    def test_schema_file_matches_delivery_contract(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(
            schema["required"],
            [
                "case_id", "seq", "stage", "outcome", "primary_risk",
                "other_risks_disposition", "strategies", "strategy_source",
                "anti_pattern_check", "fact_guard",
            ],
        )

    def test_compare_scenarios(self) -> None:
        after = snapshot(seq=2)
        after["risks"]["budget"] = {
            "status": "absent",
            "level": "low",
            "claim": "预算已批复",
            "evidence": [],
            "gaps": [],
        }
        result = compare_scenarios(self.snap, after)
        self.assertEqual(result["case_id"], "custom_db_report")
        self.assertIn("预算", result["summary"])
        self.assertTrue(result["changed_risks"])
        self.assertTrue(result["unchanged_risks"])

    def test_rejects_empty_stage(self) -> None:
        broken = snapshot()
        broken["context"]["stage"] = ""
        with self.assertRaises(Exception):
            generate_prediction_strategy_report(broken)

    def test_real_agent_a_snapshots(self) -> None:
        """有 Agent A 真实产出时，逐条确认也能通过数据层契约。"""
        path = ROOT.parents[1] / "agentA" / "runs" / "v1" / "submission.jsonl"
        if not path.is_file():
            self.skipTest("没有 Agent A 的 submission.jsonl")
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        for row in rows[:5]:
            report = generate_prediction_strategy_report(row)
            VALIDATOR.validate(report)
            self.assertEqual((report["case_id"], report["seq"]), (row["case_id"], row["seq"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)

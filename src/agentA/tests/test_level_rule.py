# -*- coding: utf-8 -*-
"""帧级等级规则回归。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.risk_core.level_rule import frame_level  # noqa: E402


def risks(present=(), uncertain=()):
    cats = ["budget", "decision_chain", "competition", "timeline", "relationship"]
    return {c: {"status": "present" if c in present else ("uncertain" if c in uncertain else "absent")} for c in cats}


class TestFrameLevel(unittest.TestCase):
    def test_budget_and_competition_is_critical(self):
        self.assertEqual(frame_level(risks(present=("budget", "competition")), 0.3), "critical")

    def test_budget_alone_is_critical(self):
        self.assertEqual(frame_level(risks(present=("budget",)), 0.5), "critical")

    def test_relationship_is_high(self):
        self.assertEqual(frame_level(risks(present=("relationship",)), 0.5), "high")

    def test_only_decision_is_low(self):
        self.assertEqual(frame_level(risks(present=("decision_chain",)), 0.5), "low")

    def test_nothing_present_with_uncertain_is_medium(self):
        self.assertEqual(frame_level(risks(uncertain=("budget", "decision_chain")), 0.1), "medium")

    def test_nothing_at_all_is_low(self):
        self.assertEqual(frame_level(risks(), 0.1), "low")

    def test_decision_and_competition_late_is_medium(self):
        self.assertEqual(frame_level(risks(present=("decision_chain", "competition")), 0.9), "medium")

    def test_early_competition_is_critical(self):
        self.assertEqual(
            frame_level(risks(present=("decision_chain", "competition")), 0.9, comp_onset=16),
            "critical",
        )

    def test_stall_evidence_gives_high(self):
        r = risks(present=("decision_chain", "competition"))
        r["decision_chain"]["evidence"] = [{"seq": 33, "field": "decision.chain",
                                            "quote": "评审会待排期，采购要求补充资质"}]
        self.assertEqual(frame_level(r, 0.5), "high")

    def test_stall_evidence_late_is_critical(self):
        r = risks(present=("decision_chain", "competition"))
        r["decision_chain"]["evidence"] = [{"seq": 46, "field": "decision.handoff",
                                            "quote": "评审会未排期，采购要求补充资质"}]
        self.assertEqual(frame_level(r, 0.95), "critical")


if __name__ == "__main__":
    unittest.main(verbosity=2)

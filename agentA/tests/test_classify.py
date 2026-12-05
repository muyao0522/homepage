# -*- coding: utf-8 -*-
"""分类层回归：强路由 / 弱路由 / 背景排除 / 反证 / 仲裁。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.risk_core import risk_router  # noqa: E402
route_change = risk_router.route_change


class TestRouter(unittest.TestCase):
    def test_strong_route_budget(self):
        r = route_change(1, 1, "budget.status", "预算还在审批")
        self.assertEqual(r.primary, "budget")
        self.assertEqual(r.candidates[0].source, "field_strong")

    def test_strong_route_relationship(self):
        r = route_change(30, 3, "attitudes", "叶知秋调岗，不再负责本项目")
        self.assertEqual(r.primary, "relationship")

    def test_background_excluded_even_with_risk_words(self):
        r = route_change(7, 1, "verification.scope", "验证范围扩大，导致里程碑推迟")
        self.assertIsNotNone(r.excluded)
        self.assertEqual(r.excluded["reason"], "background")
        self.assertIsNone(r.primary)

    def test_weak_route_arbitration(self):
        r = route_change(19, 1, "stakeholders", "客户说他支持，但还要走评审")
        self.assertEqual(r.primary, "decision_chain")
        self.assertIn("relationship", r.secondary)

    def test_keyword_budget_freeze(self):
        r = route_change(28, 1, "misc.budget", "今年预算被冻结")
        self.assertEqual(r.primary, "budget")
        self.assertEqual(r.candidates[0].source, "keyword")

    def test_counter_signal(self):
        r = route_change(41, 1, "budget.approval", "财务已批复预算，批复文号 CW-118")
        self.assertIn("budget", r.counters)
        # 反证不等于风险候选，仍然是预算类（字段路由），但计数器要记下来
        self.assertEqual(r.primary, "budget")

    def test_unrouted(self):
        r = route_change(3, 1, "unknown_field", "客户介绍了公司背景")
        self.assertIsNone(r.primary)
        self.assertEqual(r.note, "unrouted")

    def test_decision_priority_over_budget(self):
        r = route_change(19, 1, "procurement.stage", "采购负责人还没接触，预算也没批")
        self.assertEqual(r.primary, "decision_chain")
        self.assertIn("budget", r.secondary)


if __name__ == "__main__":
    unittest.main(verbosity=2)

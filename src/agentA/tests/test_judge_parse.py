# -*- coding: utf-8 -*-
"""判定解析层回归：状态×确定性组合修正、确定性归一、字段反查。"""
from __future__ import annotations

import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.risk_core.agent_judge import _parse_block, apply_latch  # noqa: E402

ROWS = [{
    "seq": 1,
    "changes": [
        {"field": "stakeholders", "evidence": "客户说支持但没拍板", "new": "多部门参与"},
        {"field": "decision.chain", "new": "确认决策链路与审批人", "evidence": ""},
    ],
    "new_facts": [],
}]


def block(state: str, certainty: str, basis: str = "seq 1「客户说支持但没拍板」") -> str:
    return f"类型：决策链\n状态：{state}\n确定性：{certainty}\n等级：high\n依据：{basis}\n缺口：无"


class TestParseBlock(unittest.TestCase):
    def test_absent_state_with_present_fixed(self):
        audit = Counter()
        r = _parse_block(block("无", "present"), ROWS, 0, "decision_chain", audit)
        self.assertEqual(r["status"], "uncertain")
        self.assertEqual(audit["combo_fixed"], 1)

    def test_eliminated_state_with_uncertain_fixed(self):
        audit = Counter()
        r = _parse_block(block("消除", "uncertain", "无"), ROWS, 0, "decision_chain", audit)
        self.assertEqual(r["status"], "absent")
        self.assertEqual(audit["combo_fixed"], 1)

    def test_appearing_state_with_absent_fixed(self):
        audit = Counter()
        r = _parse_block(block("出现", "absent"), ROWS, 0, "decision_chain", audit)
        self.assertEqual(r["status"], "uncertain")
        self.assertEqual(audit["combo_fixed"], 1)

    def test_capital_certainty_normalized(self):
        r = _parse_block(block("存续", "Present"), ROWS, 0, "decision_chain")
        self.assertEqual(r["status"], "present")

    def test_invalid_certainty_falls_back(self):
        audit = Counter()
        r = _parse_block(block("出现", "高"), ROWS, 0, "decision_chain", audit)
        self.assertEqual(r["status"], "present")
        self.assertEqual(audit["certainty_fallback"], 1)

    def test_present_without_evidence_downgraded(self):
        audit = Counter()
        r = _parse_block(block("出现", "present", "无"), ROWS, 0, "decision_chain", audit)
        self.assertEqual(r["status"], "uncertain")
        self.assertEqual(audit["present_without_evidence"], 1)

    def test_field_inferred_from_new(self):
        r = _parse_block(block("出现", "present", "seq 1「确认决策链路与审批人」"), ROWS, 0, "decision_chain")
        self.assertEqual(r["evidence"][0]["field"], "decision.chain")

    def test_quote_mismatch_dropped(self):
        audit = Counter()
        r = _parse_block(block("出现", "present", "seq 1「这句话不存在」"), ROWS, 0, "decision_chain", audit)
        self.assertEqual(r["evidence"], [])
        self.assertEqual(audit["quote_mismatch"], 1)
        self.assertEqual(r["status"], "uncertain")


REL_ROWS = [{
    "seq": 5,
    "changes": [
        {"field": "contact.response", "new": "客户回复变慢，会议两次改期", "evidence": ""},
        {"field": "attitudes", "new": "叶知秋调岗，不再负责本项目", "evidence": ""},
    ],
    "new_facts": [],
}]

def rel_block(certainty: str, basis: str) -> str:
    return f"类型：客户关系\n状态：出现\n确定性：{certainty}\n等级：medium\n依据：{basis}\n缺口：无"


class TestRelationshipGuard(unittest.TestCase):
    def test_contact_response_alone_downgraded(self):
        audit = Counter()
        r = _parse_block(rel_block("present", "seq 5「客户回复变慢，会议两次改期」"),
                         REL_ROWS, 0, "relationship", audit)
        self.assertEqual(r["status"], "uncertain")
        self.assertEqual(audit["relationship_evidence_guard"], 1)

    def test_attitudes_evidence_kept(self):
        r = _parse_block(rel_block("present", "seq 5「叶知秋调岗，不再负责本项目」"),
                         REL_ROWS, 0, "relationship")
        self.assertEqual(r["status"], "present")

    def test_positive_exec_review_downgraded(self):
        audit = Counter()
        rows = [{"seq": 48, "changes": [{"field": "exec_review",
                                        "new": "高总认可验证结果；要求 10 月内定；让郑总牵头商务",
                                        "evidence": ""}], "new_facts": []}]
        r = _parse_block(rel_block("present", "seq 48「高总认可验证结果；要求 10 月内定」"), rows, 0, "relationship", audit)
        self.assertEqual(r["status"], "uncertain")
        self.assertEqual(audit["relationship_evidence_guard"], 1)


TL_ROWS = [{
    "seq": 14,
    "changes": [
        {"field": "timeline.milestones", "new": "7月中方案初稿；8月初安全评审；8月底立项会", "evidence": ""},
        {"field": "contact.response", "new": "客户回复变慢，会议两次改期", "evidence": ""},
        {"field": "exec_focus", "new": "新负责人要求重新评估需求，会议多次取消", "evidence": ""},
    ],
    "new_facts": [],
}]


def tl_block(certainty: str, basis: str) -> str:
    return f"类型：时间进度\n状态：出现\n确定性：{certainty}\n等级：medium\n依据：{basis}\n缺口：无"


class TestTimelineGuard(unittest.TestCase):
    def test_planning_only_downgraded(self):
        audit = Counter()
        r = _parse_block(tl_block("present", "seq 14「8月底立项会」"), TL_ROWS, 0, "timeline", audit)
        self.assertEqual(r["status"], "uncertain")
        self.assertEqual(audit["timeline_evidence_guard"], 1)

    def test_real_change_kept(self):
        r = _parse_block(tl_block("present", "seq 14「客户回复变慢，会议两次改期」"),
                         TL_ROWS, 0, "timeline")
        self.assertEqual(r["status"], "present")

    def test_exec_focus_cancel_downgraded(self):
        audit = Counter()
        r = _parse_block(tl_block("present", "seq 14「新负责人要求重新评估需求，会议多次取消」"),
                         TL_ROWS, 0, "timeline", audit)
        self.assertEqual(r["status"], "uncertain")
        self.assertEqual(audit["timeline_evidence_guard"], 1)


class TestLatch(unittest.TestCase):
    PREV = {"status": "present", "level": "high", "claim": "调岗",
            "evidence": [{"seq": 30, "field": "attitudes", "quote": "叶知秋调岗"}], "gaps": []}

    def test_present_kept_without_counter_evidence(self):
        audit = Counter()
        new = {"status": "absent", "level": "low", "claim": "新负责人支持", "evidence": [], "gaps": []}
        out = apply_latch(self.PREV, new, "无", audit)
        self.assertEqual(out["status"], "present")
        self.assertEqual(audit["latch_kept"], 1)

    def test_uncertain_also_kept(self):
        audit = Counter()
        new = {"status": "uncertain", "level": "medium", "claim": "?", "evidence": [], "gaps": []}
        self.assertEqual(apply_latch(self.PREV, new, "存续", audit)["status"], "present")

    def test_elimination_with_counter_evidence_allowed(self):
        audit = Counter()
        new = {"status": "absent", "level": "low", "claim": "已批复",
               "evidence": [{"seq": 40, "field": "budget.approval", "quote": "预算已批复"}], "gaps": []}
        out = apply_latch(self.PREV, new, "消除", audit)
        self.assertEqual(out["status"], "absent")
        self.assertEqual(audit["latch_kept"], 0)

    def test_first_present_not_latched(self):
        audit = Counter()
        new = {"status": "present", "level": "medium", "claim": "x", "evidence": [], "gaps": []}
        self.assertEqual(apply_latch(None, new, "出现", audit)["status"], "present")


if __name__ == "__main__":
    unittest.main(verbosity=2)

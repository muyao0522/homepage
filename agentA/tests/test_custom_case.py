# -*- coding: utf-8 -*-
"""数据库接入：custom_db_ 商机的建单、顺序追加与快照契约。"""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sale_paths import PKG  # noqa: E402
from src.common.schema_check import validate  # noqa: E402
from src.service import ApiError, RiskService  # noqa: E402

SCHEMA = json.loads((PKG / "schema" / "risk.schema.json").read_text(encoding="utf-8"))


def visit(case_id: str, seq: int, field: str, evidence: str) -> dict:
    return {
        "case_id": case_id,
        "seq": seq,
        "after_visit": seq,
        "date": f"2026-12-0{min(seq, 9)}",
        "stage_before": "需求确认",
        "stage_after": "需求确认",
        "stage_changed": False,
        "changes": [
            {
                "field": field,
                "label": field,
                "old": None,
                "new": "新值",
                "evidence": evidence,
            }
        ],
        "new_facts": [],
        "cadence": {"days_since_last_change": 0, "days_since_first": 0, "changes_count": 1},
    }


class TestCustomCase(unittest.TestCase):
    def setUp(self) -> None:
        self._judge_mode = os.environ.get("JUDGE_MODE")
        os.environ["JUDGE_MODE"] = "blind"
        self.service = RiskService([PKG / "01_训练集"])

    def tearDown(self) -> None:
        if self._judge_mode is None:
            os.environ.pop("JUDGE_MODE", None)
        else:
            os.environ["JUDGE_MODE"] = self._judge_mode

    def test_create_returns_contract_snapshot(self) -> None:
        case_id = "custom_db_case_a"
        snap = self.service.create_case(
            {"case_id": case_id, "first_visit": visit(case_id, 1, "budget.status", "客户表示预算还没批")}
        )
        validate(snap, SCHEMA)
        self.assertEqual((snap["case_id"], snap["seq"]), (case_id, 1))
        self.assertEqual(set(snap["risks"]), {"budget", "decision_chain", "competition", "timeline", "relationship"})
        self.assertEqual(snap["risks"]["budget"]["status"], "present")
        self.assertEqual(snap["risks"]["budget"]["evidence"][0]["seq"], 1)
        self.assertEqual(snap["meta"]["judge_source"], "custom_evidence_rules")

    def test_append_is_sequential_and_latched(self) -> None:
        case_id = "custom_db_case_b"
        self.service.create_case(
            {"case_id": case_id, "first_visit": visit(case_id, 1, "budget.status", "客户表示预算还没批")}
        )
        second = self.service.append_frame(
            case_id, visit(case_id, 2, "competition.status", "竞品已经开始 POC")
        )
        validate(second, SCHEMA)
        self.assertEqual(second["seq"], 2)
        # 锁存：第 1 条的预算风险在第 2 条仍然 present
        self.assertEqual(second["risks"]["budget"]["status"], "present")
        self.assertEqual(second["risks"]["competition"]["status"], "present")

    def test_append_must_be_next_seq(self) -> None:
        case_id = "custom_db_case_c"
        self.service.create_case(
            {"case_id": case_id, "first_visit": visit(case_id, 1, "budget.status", "客户表示预算还没批")}
        )
        with self.assertRaises(ApiError) as ctx:
            self.service.append_frame(case_id, visit(case_id, 3, "timeline.status", "节点推迟到明年"))
        self.assertEqual(ctx.exception.status, 409)

    def test_duplicate_create_conflicts(self) -> None:
        case_id = "custom_db_case_d"
        first = {"case_id": case_id, "first_visit": visit(case_id, 1, "budget.status", "客户表示预算还没批")}
        self.service.create_case(first)
        # 同内容重复注册 → 幂等返回
        self.service.create_case(first)
        # 不同首条跟进 → 冲突
        other = {"case_id": case_id, "first_visit": visit(case_id, 1, "timeline.status", "节点推迟到明年")}
        with self.assertRaises(ApiError) as ctx:
            self.service.create_case(other)
        self.assertEqual(ctx.exception.status, 409)

    def test_reject_bad_case_id(self) -> None:
        with self.assertRaises(ApiError) as ctx:
            self.service.create_case(
                {"case_id": "case_bad", "first_visit": visit("case_bad", 1, "budget.status", "预算还没批")}
            )
        self.assertEqual(ctx.exception.code, "INVALID_CASE_ID")

    def test_builtin_append_still_marked_frozen(self) -> None:
        snap = self.service.append_frame("case_01", visit("case_01", 76, "budget.status", "客户表示预算还没批"))
        validate(snap, SCHEMA)
        self.assertEqual(snap["seq"], 76)
        self.assertEqual(snap["meta"]["judge_source"], "frozen+overlay")


if __name__ == "__main__":
    unittest.main(verbosity=2)

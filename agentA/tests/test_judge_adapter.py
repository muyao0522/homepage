# -*- coding: utf-8 -*-
"""判定层适配回归：分类候选 → 逐帧 Agent（dry-run，不调 API）。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.judge.agent_judge import CATEGORIES, candidates_from_router, judge_case  # noqa: E402

CASE = ROOT.parent / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集" / "case_09"


@unittest.skipUnless(CASE.exists(), "缺测试数据")
class TestJudgeAdapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cands = candidates_from_router(CASE)
        cls.res = judge_case(CASE, cls.cands, dry_run=True)

    def test_candidates_shape(self):
        self.assertIn(5, self.cands)          # 时间进度的起点帧（priority → timeline）
        self.assertIn("timeline", self.cands[5])

    def test_snapshot_count(self):
        self.assertEqual(len(self.res["snapshots"]), 57)

    def test_every_snapshot_has_five(self):
        for snap in self.res["snapshots"]:
            self.assertEqual(set(snap["risks"]), set(CATEGORIES))

    def test_non_candidate_is_absent(self):
        snap = next(s for s in self.res["snapshots"] if s["seq"] == 1)
        self.assertTrue(all(v["status"] == "absent" for v in snap["risks"].values()))

    def test_no_api_calls_in_dry_run(self):
        self.assertEqual(self.res["calls"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

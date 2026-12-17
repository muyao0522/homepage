# -*- coding: utf-8 -*-
"""模块一、二的回归测试：加载、形态保真、记忆上界、去重、分区、风险入库。"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sale_paths import PKG, TEST, TRAIN  # noqa: E402
from src.memory.case_memory import CaseMemory, MemoryStore  # noqa: E402
from src.memory.loader import Frame, load_case, value_text, value_type  # noqa: E402


class TestLoader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames, cls.issues = [], []
        for d in sorted(TRAIN.glob("case_*")):
            f, i = load_case(d)
            cls.frames += f
            cls.issues += i

    def test_total_frames_and_changes(self):
        self.assertEqual(len(self.frames), 354)
        self.assertEqual(sum(len(f.changes) for f in self.frames), 502)

    def test_no_fatal_issues(self):
        fatal = [i for i in self.issues if i.level == "A"]
        self.assertEqual(fatal, [], f"存在致命数据问题：{fatal[:3]}")

    def test_three_value_shapes_preserved(self):
        kinds = set()
        for f in self.frames:
            for c in f.changes:
                kinds.add(c.new_type)
        self.assertEqual(kinds, {"str", "list", "dict"})

    def test_value_text(self):
        self.assertEqual(value_text(["a", "b"]), "a；b")
        self.assertEqual(value_text({"叶知秋": "调岗"}), "叶知秋：调岗")
        self.assertEqual(value_text(None), "")
        self.assertEqual(value_type(None), "null")

    def test_field_split(self):
        f = next(f for f in self.frames if any(c.field == "budget.status" for c in f.changes))
        c = next(c for c in f.changes if c.field == "budget.status")
        self.assertEqual((c.group, c.subfield), ("budget", "status"))
        single = next(c for f2 in self.frames for c in f2.changes if "." not in c.field)
        self.assertEqual((single.group, single.subfield), (single.field, ""))

    def test_no_change_frames_kept(self):
        self.assertEqual(sum(1 for f in self.frames if f.no_change), 17)


class TestMemory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames, _ = load_case(TRAIN / "case_01")
        cls.mem = CaseMemory("case_01")
        cls.mem.ingest(cls.frames)

    def test_upper_bound_required(self):
        with self.assertRaises(ValueError):
            self.mem.frames_upto(None)
        with self.assertRaises(ValueError):
            self.mem.evidence_pool(None)
        with self.assertRaises(ValueError):
            self.mem.risks_at(None)

    def test_evidence_pool_grows(self):
        a = len(self.mem.evidence_pool(10))
        b = len(self.mem.evidence_pool(40))
        self.assertLessEqual(a, b)
        self.assertGreater(b, 0)

    def test_evidence_pool_is_prefix(self):
        early = self.mem.evidence_pool(20)
        self.assertTrue(all(e.seq <= 20 for e in early))

    def test_quote_refs(self):
        quote = "他说他支持这个方向，但强调别搞成 IT 自嗨，要让研发人员真用起来。"
        self.assertTrue(self.mem.quote_refs(quote))

    def test_idempotent_ingest(self):
        before = len(self.mem.frames)
        self.mem.ingest(self.frames)
        self.assertEqual(len(self.mem.frames), before)

    def test_entities(self):
        people = [e.name for e in self.mem.entities(kind="person", seq=75)]
        self.assertTrue(people)

    def test_risk_store_and_history(self):
        snaps = [{
            "seq": 1,
            "risks": {"budget": {"status": "absent", "level": "low", "claim": "x", "evidence": [], "gaps": []}},
        }, {
            "seq": 2,
            "risks": {"budget": {"status": "present", "level": "medium", "claim": "y", "evidence": [], "gaps": []}},
        }]
        self.mem.add_risks(snaps, "v1")
        self.assertEqual(self.mem.risks_at(1)["budget"].status, "absent")
        self.assertEqual(self.mem.risks_at(2)["budget"].status, "present")
        self.assertEqual(len(self.mem.risk_history("budget", "v1")), 2)

    def test_cross_case_isolated(self):
        store = MemoryStore()
        store.get("case_01").ingest(self.frames)
        self.assertEqual(store.stats()["cases"], 1)
        with self.assertRaises(ValueError):
            store.get("case_02").ingest(self.frames[:1])


class TestPipelineV1(unittest.TestCase):
    def test_end_to_end_one_case(self):
        from src.pipeline import PipelineV1

        res = PipelineV1().run_case(TRAIN / "case_01")
        self.assertEqual(len(res.frames), 75)
        self.assertEqual(len(res.snapshots), 75)
        self.assertEqual(res.validation_errors, [])
        self.assertEqual(res.risk_rows, 75 * 5)

    def test_test_set_counts(self):
        from src.pipeline import PipelineV1

        pipe = PipelineV1()
        res = pipe.run_split(TEST)
        self.assertEqual(sum(len(r.frames) for r in res), 104)
        self.assertEqual(sum(len(r.snapshots) for r in res), 104)


if __name__ == "__main__":
    unittest.main(verbosity=2)


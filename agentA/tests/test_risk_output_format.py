# -*- coding: utf-8 -*-
"""风险输出格式的契约回归：schema、示例、交叉规则、定义不漂移。"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FMT = ROOT / "5类风险输出格式"
sys.path.insert(0, str(FMT))
sys.path.insert(0, str(ROOT))

import validate_risk_output as v  # noqa: E402
from src.common.schema_check import SchemaError, validate_or_raise  # noqa: E402

DATA = ROOT.parent / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集" / "case_02"


def load(name: str) -> dict:
    return json.loads((FMT / name).read_text(encoding="utf-8"))


class TestRiskOutputFormat(unittest.TestCase):
    def test_sample_valid(self):
        self.assertEqual(v.check_risk(load("示例_预算.json")), [])

    def test_snapshot_valid(self):
        self.assertEqual(v.check_snapshot(load("示例_整帧.json")), [])

    def test_snapshot_definition_not_drifted(self):
        risk = load("risk_output.schema.json")
        snap = load("risk_snapshot.schema.json")
        stripped = {k: val for k, val in risk.items() if k not in ("$schema", "$id", "title")}
        self.assertEqual(snap["definitions"]["risk"], stripped)

    def test_absent_must_be_low(self):
        obj = load("示例_预算.json")
        obj.update({"status": "absent", "level": "medium", "lifecycle": "无", "evidence": []})
        errs = v.check_risk(obj)
        self.assertTrue(any("level" in e for e in errs), errs)

    def test_present_needs_evidence(self):
        obj = load("示例_预算.json")
        obj["evidence"] = []
        errs = v.check_risk(obj)
        self.assertTrue(any("evidence" in e for e in errs), errs)

    def test_lifecycle_status_mismatch(self):
        obj = load("示例_预算.json")
        obj["lifecycle"] = "无"        # present + 无 不合法
        self.assertTrue(v.check_risk(obj))

    def test_lifecycle_transition(self):
        obj = load("示例_预算.json")
        obj["lifecycle"] = "出现"
        errs = v.check_risk(obj, prev_lifecycle="出现")   # 出现不能接出现
        self.assertTrue(any("转移" in e for e in errs), errs)

    def test_extra_whitelist(self):
        obj = load("示例_预算.json")
        obj["extra"]["unknown_field"] = "x"
        with self.assertRaises(SchemaError):
            validate_or_raise(obj, load("risk_output.schema.json"), "RiskOutput")

    @unittest.skipUnless(DATA.exists(), "缺测试数据")
    def test_corpus_quote(self):
        corpus = (DATA / "features.jsonl").read_text(encoding="utf-8")
        self.assertEqual(v.check_risk(load("示例_预算.json"), corpus=corpus), [])
        bad = load("示例_预算.json")
        bad["evidence"][0]["quote"] = "这句话不存在于原文"
        self.assertTrue(v.check_risk(bad, corpus=corpus))


if __name__ == "__main__":
    unittest.main(verbosity=2)

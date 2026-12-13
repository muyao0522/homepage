# -*- coding: utf-8 -*-
"""HTTP 接口回归测试：起一个本地服务，按前端调用方式验证。"""
from __future__ import annotations

import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.api_server import SERVICE, Handler  # noqa: E402


def _get(path: str):
    url = f"{BASE}{path}"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            body = r.read().decode("utf-8")
            return r.status, json.loads(body) if body.strip().startswith(("{", "[")) else body
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def _post(path: str, payload: dict):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


BASE = ""


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global BASE
        # 产品默认不加载内置案例；API 契约测试临时装载数据集实例
        from sale_paths import PKG

        # 测试不调用真实模型：暂时移除共享配置注入的 Key，强制走盲判
        cls._saved_keys = {
            key: os.environ.pop(key, None)
            for key in ("DEEPSEEK_API_KEY", "LLM_API_KEY")
        }
        SERVICE._load([PKG / "01_训练集", PKG / "02_学生测试集"])
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = cls.srv.server_address[1]
        BASE = f"http://127.0.0.1:{port}"
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        SERVICE.cases.clear()
        for key, value in cls._saved_keys.items():
            if value:
                os.environ[key] = value

    def test_health(self):
        code, body = _get("/api/health")
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["cases_loaded"], 8)

    def test_list_cases(self):
        code, body = _get("/api/cases")
        self.assertEqual(code, 200)
        self.assertEqual(len(body["cases"]), 8)
        self.assertIn("risk_summary", body["cases"][0])

    def test_snapshot(self):
        code, body = _get("/api/cases/case_01/snapshots?seq=10")
        self.assertEqual(code, 200)
        self.assertEqual(body["seq"], 10)
        self.assertEqual(set(body["risks"]), {"budget", "decision_chain", "competition", "timeline", "relationship"})
        self.assertEqual(body["risks"]["decision_chain"]["status"], "present")

    def test_evidence_requires_upper_bound(self):
        code, body = _get("/api/cases/case_01/evidence")
        self.assertEqual(code, 400)
        self.assertEqual(body["error"]["code"], "MISSING_UPPER_BOUND")

    def test_evidence_filter(self):
        code, body = _get("/api/cases/case_01/evidence?upto_seq=43&group=budget")
        self.assertEqual(code, 200)
        self.assertTrue(all(i["field"].startswith("budget") for i in body["items"]))

    def test_risk_history(self):
        code, body = _get("/api/cases/case_01/risks?type=decision_chain")
        self.assertEqual(code, 200)
        self.assertEqual(body["onset_seq"], 10)
        self.assertTrue(body["timeline"])

    def test_frames(self):
        code, body = _get("/api/cases/case_01/frames?upto_seq=10")
        self.assertEqual(code, 200)
        self.assertEqual(len(body["frames"]), 10)

    def test_entities(self):
        code, body = _get("/api/cases/case_01/entities?upto_seq=43&kind=person")
        self.assertEqual(code, 200)
        self.assertTrue(all(i["kind"] == "person" for i in body["items"]))

    def test_unknown_case(self):
        code, body = _get("/api/cases/nope/snapshots")
        self.assertEqual(code, 404)
        self.assertEqual(body["error"]["code"], "CASE_NOT_FOUND")

    def test_create_case_rejects_bad_id(self):
        # 数据库接入后，POST /api/cases 只接受 custom_db_ 编号
        code, body = _post("/api/cases", {"title": "x"})
        self.assertEqual(code, 422)
        self.assertEqual(body["error"]["code"], "INVALID_CASE_ID")

    def test_create_case_http(self):
        case_id = "custom_db_http"
        payload = {
            "case_id": case_id,
            "first_visit": {
                "case_id": case_id,
                "seq": 1,
                "after_visit": 1,
                "date": "2026-12-01",
                "stage_before": "需求确认",
                "stage_after": "需求确认",
                "stage_changed": False,
                "changes": [{
                    "field": "budget.status", "label": "预算状态",
                    "old": None, "new": "待审批", "evidence": "客户表示预算还没批",
                }],
                "new_facts": [],
                "cadence": {"days_since_last_change": 0, "days_since_first": 0, "changes_count": 1},
            },
        }
        try:
            code, body = _post("/api/cases", payload)
            self.assertEqual(code, 201, body)
            self.assertEqual((body["case_id"], body["seq"]), (case_id, 1))
            # 无 Key 时走盲判：可能判 present 或 uncertain，但证据必须带上
            self.assertIn(body["risks"]["budget"]["status"], {"present", "uncertain"})
            self.assertTrue(body["risks"]["budget"]["evidence"])
        finally:
            SERVICE.cases.pop(case_id, None)  # 不影响其它用例的案例计数

    def test_append_frame(self):
        code, body = _post("/api/cases/case_09/frames", {
            "seq": 58,
            "after_visit": 58,
            "date": "2026-09-26",
            "stage_before": "方案探讨",
            "stage_after": "方案探讨",
            "stage_changed": False,
            "changes": [{
                "field": "budget.status", "label": "预算状态",
                "old": "未批", "new": "口头确认", "evidence": "客户口头确认预算没问题",
            }],
            "cadence": {"days_since_last_change": 1, "days_since_first": 113, "changes_count": 1},
        })
        self.assertEqual(code, 200, body)
        self.assertEqual(body["seq"], 58)
        self.assertEqual(set(body["risks"]), {"budget", "decision_chain", "competition", "timeline", "relationship"})
        self.assertEqual(body["meta"]["judge_source"], "frozen+overlay")

    def test_append_conflict(self):
        code, body = _post("/api/cases/case_09/frames", {
            "seq": 1, "after_visit": 1, "date": "2026-06-05",
            "stage_before": "需求确认", "stage_after": "需求确认", "stage_changed": False,
            "changes": [], "cadence": {},
        })
        self.assertEqual(code, 409)
        self.assertEqual(body["error"]["code"], "SEQ_CONFLICT")

    def test_append_invalid(self):
        code, body = _post("/api/cases/case_09/frames", {
            "seq": 99, "after_visit": 99, "date": "2026-09-27",
            "stage_before": "方案探讨", "stage_after": "方案探讨", "stage_changed": False,
            "changes": [{"field": "x", "label": "x", "old": None, "new": "x", "evidence": ""}],
            "cadence": {},
        })
        self.assertEqual(code, 422)
        self.assertEqual(body["error"]["code"], "INVALID_FRAME")

    def test_export(self):
        url = f"{BASE}/api/cases/case_01/export"
        with urllib.request.urlopen(url, timeout=10) as r:
            text = r.read().decode("utf-8")
        self.assertEqual(len([l for l in text.splitlines() if l.strip()]), 75)


if __name__ == "__main__":
    unittest.main(verbosity=2)

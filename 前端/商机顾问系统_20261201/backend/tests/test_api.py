import os
import tempfile
import unittest
from pathlib import Path

os.environ["CHAT_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "test_chat.db")
os.environ["CHAT_USE_AGENTS"] = "false"
os.environ["CHAT_EXTRACTOR"] = "rules"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


class ChatApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def test_chat_pipeline(self):
        created = self.client.post("/api/chat/sessions", json={"title": "新对话"})
        self.assertEqual(created.status_code, 200)
        session_id = created.json()["id"]

        first = self.client.post(
            f"/api/chat/sessions/{session_id}/messages",
            json={
                "text": "新建商机：某精密制造 MCP 平台，今天第一次拜访，客户说预算要推迟到下一季度",
                "clientMessageId": "c_test_1",
            },
        )
        self.assertEqual(first.status_code, 200)
        body = first.json()
        types = [item["type"] for item in body["messages"]]
        self.assertIn("extraction_card", types)
        self.assertIn("risk_card", types)
        self.assertIn("outcome_card", types)
        self.assertIn("notification_card", types)

        notification = next(
            item for item in body["messages"] if item["type"] == "notification_card"
        )
        self.assertEqual(notification["payload"]["action"], "created_opportunity")
        case_id = notification["payload"]["caseId"]
        self.assertTrue(case_id.startswith("custom_db_"))

        cases = self.client.get("/api/chat/cases").json()["cases"]
        self.assertEqual(cases[0]["caseId"], case_id)
        self.assertEqual(cases[0]["seqCount"], 1)

        second = self.client.post(
            f"/api/chat/sessions/{session_id}/messages",
            json={
                "text": "给这个商机追加一次拜访，客户说预算批了",
                "clientMessageId": "c_test_2",
            },
        )
        self.assertEqual(second.status_code, 200)
        second_body = second.json()
        appended = next(
            item
            for item in reversed(second_body["messages"])
            if item["type"] == "notification_card"
        )
        self.assertEqual(appended["payload"]["action"], "appended_visit")
        self.assertEqual(appended["payload"]["visitNo"], 2)

        cases = self.client.get("/api/chat/cases").json()["cases"]
        self.assertEqual(cases[0]["seqCount"], 2)

        features = self.client.get(
            f"/api/chat/cases/{case_id}/features"
        ).json()["features"]
        self.assertEqual(len(features), 2)
        self.assertEqual(features[1]["seq"], 2)
        self.assertEqual(features[1]["after_visit"], 2)

        snapshots = self.client.get(
            f"/api/chat/cases/{case_id}/snapshots"
        ).json()["snapshots"]
        self.assertEqual(len(snapshots), 2)
        self.assertEqual(snapshots[0]["risks"]["budget"]["status"], "present")


if __name__ == "__main__":
    unittest.main()

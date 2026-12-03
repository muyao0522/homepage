import unittest
from unittest import mock

from app import llm_extractor

TEXT = "昨天又去了趟客户那边，采购说竞品报价低了三成，预算还砍了"
CONTEXT = {
    "boundCase": {"caseId": "custom_db_1", "displayName": "北科大项目", "customer": "北科大"},
    "candidates": [{"caseId": "custom_db_1", "displayName": "北科大项目", "customer": "北科大"}],
    "history": [],
}


def llm_payload(**overrides):
    payload = {
        "intent": "new_visit",
        "targetCaseId": "custom_db_1",
        "displayName": "",
        "customer": "",
        "date": "2026-11-30",
        "stageAfter": "方案探讨",
        "changes": [
            {
                "field": "competition",
                "label": "竞争",
                "old": None,
                "new": "竞品报价低三成",
                "evidence": "竞品报价低了三成",
            }
        ],
        "newFacts": ["竞品报价低三成"],
        "mentionedRisks": ["competition", "unknown"],
        "missing": [],
        "clarification": [],
        "needsConfirmation": False,
        "confidence": 0.82,
    }
    payload.update(overrides)
    return payload


class LlmExtractorTest(unittest.TestCase):
    def test_normalize_valid_output(self):
        draft = llm_extractor.normalize_draft(llm_payload(), TEXT, "需求确认", CONTEXT)
        assert draft is not None
        self.assertEqual(draft["intent"], "new_visit")
        self.assertTrue(draft["wantsVisit"])
        self.assertEqual(draft["targetCaseId"], "custom_db_1")
        self.assertEqual(draft["displayName"], "北科大项目")
        self.assertEqual(draft["customer"], "北科大")
        self.assertEqual(draft["changes"][0]["field"], "competition.status")
        self.assertEqual(draft["mentionedRisks"], ["competition"])
        self.assertEqual(draft["source"], "llm")
        self.assertEqual(draft["missing"], [])

    def test_evidence_must_be_verbatim(self):
        raw = llm_payload(
            changes=[
                {
                    "field": "budget.status",
                    "label": "预算状态",
                    "old": None,
                    "new": "预算砍半",
                    "evidence": "模型编造的原话",
                }
            ],
            newFacts=[],
            mentionedRisks=["budget"],
        )
        draft = llm_extractor.normalize_draft(raw, TEXT, "需求确认", CONTEXT)
        assert draft is not None
        self.assertEqual(draft["changes"], [])
        self.assertTrue(any("具体变化" in item for item in draft["missing"]))

    def test_unknown_target_is_dropped(self):
        draft = llm_extractor.normalize_draft(
            llm_payload(targetCaseId="custom_db_404"), TEXT, "需求确认", CONTEXT
        )
        assert draft is not None
        self.assertIsNone(draft["targetCaseId"])

    def test_invalid_intent_returns_none(self):
        self.assertIsNone(
            llm_extractor.normalize_draft(llm_payload(intent="follow_up"), TEXT, "需求确认", CONTEXT)
        )

    def test_with_llm_uses_model_output(self):
        with mock.patch.object(llm_extractor, "call_llm_json", return_value=llm_payload()):
            draft = llm_extractor.extract_fields_with_llm(TEXT, "需求确认", CONTEXT)
        assert draft is not None
        self.assertEqual(draft["source"], "llm")

    def test_smart_falls_back_to_rules(self):
        with mock.patch.object(llm_extractor, "llm_enabled", return_value=True), mock.patch.object(
            llm_extractor, "extract_fields_with_llm", return_value=None
        ):
            draft = llm_extractor.extract_fields_smart("新建商机：客户A，预算推迟", "需求确认")
        self.assertEqual(draft["source"], "rules")
        self.assertFalse(draft["wantsVisit"])


if __name__ == "__main__":
    unittest.main()

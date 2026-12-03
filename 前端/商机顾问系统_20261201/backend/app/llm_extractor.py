"""LLM 抽取：自由文本 → 商机/拜访结构化字段；失败时回退到规则抽取。"""

import json
import re
from datetime import date
from typing import Any

from .agents import RISK_KEYS, RISK_LABELS
from .extractor import STAGES, extract_fields
from .llm import call_llm_json, llm_enabled

FIELD_LABELS = {f"{key}.status": f"{label}状态" for key, label in RISK_LABELS.items()}
FIELD_LABELS["custom.note"] = "对话记录"
ALLOWED_FIELDS = set(FIELD_LABELS)

SYSTEM_PROMPT = """你是销售商机对话解析器。只输出 JSON 对象，不要输出 Markdown 或解释。

任务：判断用户这句话是在【新建商机】还是给已有商机【追加拜访】，并抽取本次拜访的结构化字段。

规则：
1. intent 只能是 new_visit 或 new_opportunity。
2. 用户提到“又去了、跟进、补充、再聊、上次那个”等，且上下文有 boundCase/candidates 时，用 new_visit，并在 targetCaseId 填对应的 caseId。
3. 只有用户明确在说新的商机/项目/客户时才用 new_opportunity。
4. 无法确定是指哪个已有商机时：targetCaseId=null，needsConfirmation=true，并在 clarification 里给出候选商机让用户选。
5. changes 只能来自用户原话，evidence 必须是原话中的连续片段，禁止改写或编造。
6. changes[].field 只能取：budget.status、decision_chain.status、competition.status、timeline.status、relationship.status、custom.note。
7. mentionedRisks 只能取：budget、decision_chain、competition、timeline、relationship。
8. date 用 YYYY-MM-DD；今天/昨天/前天/下周二等结合 today 换算；无法确定用 today。
9. stageAfter 只能是：需求确认、方案探讨、价值验证、商务合同；用户没说就沿用 currentStage。
10. 信息不足时在 missing 写中文追问，不要编造字段。
11. confidence 为 0~1；低于 0.6 时 needsConfirmation=true。
12. 用户只是闲聊或信息完全无法落库时，intent 仍给 new_opportunity，missing 写清需要补充什么，needsConfirmation=true。

输出 JSON 键：
{
  "intent": "new_visit|new_opportunity",
  "targetCaseId": "custom_db_...|null",
  "displayName": "商机名称",
  "customer": "客户名称",
  "date": "YYYY-MM-DD",
  "stageAfter": "需求确认|方案探讨|价值验证|商务合同",
  "changes": [
    {"field": "budget.status", "label": "预算状态", "old": null, "new": "描述", "evidence": "用户原话片段"}
  ],
  "newFacts": ["本次拜访的新事实"],
  "mentionedRisks": ["budget"],
  "missing": ["需要向用户追问的问题"],
  "clarification": ["需要用户确认的问题"],
  "needsConfirmation": false,
  "confidence": 0.8
}"""


def _compact(value: str) -> str:
    return re.sub(r"\s+", "", value)


def _parse_date(value: Any, fallback: date) -> date:
    text = str(value or "").strip()[:10]
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return fallback
    return parsed if 2000 <= parsed.year <= 2100 else fallback


def _string_list(value: Any, limit: int = 6) -> list[str]:
    if not isinstance(value, list):
        return []
    items = [str(item).strip() for item in value if isinstance(item, str) and item.strip()]
    return list(dict.fromkeys(items))[:limit]


def _target_case(raw_target: Any, context: dict[str, Any]) -> dict[str, Any] | None:
    bound = context.get("boundCase") or {}
    candidates = {
        item.get("caseId"): item
        for item in context.get("candidates") or []
        if isinstance(item, dict)
    }
    if raw_target and raw_target in candidates:
        return candidates[raw_target]
    if raw_target and raw_target == bound.get("caseId"):
        return bound
    return None


def normalize_draft(
    raw: dict[str, Any],
    text: str,
    current_stage: str,
    context: dict[str, Any],
) -> dict[str, Any] | None:
    """校验模型输出：证据必须是用户原话，字段与阶段必须在允许范围内。"""
    intent = raw.get("intent")
    if intent not in ("new_visit", "new_opportunity"):
        return None
    wants_visit = intent == "new_visit"

    target = _target_case(raw.get("targetCaseId"), context)
    display_name = str(raw.get("displayName") or "").strip()
    customer = str(raw.get("customer") or "").strip()
    if target:
        display_name = display_name or str(target.get("displayName") or "")
        customer = customer or str(target.get("customer") or "")

    text_compact = _compact(text)
    changes: list[dict[str, Any]] = []
    for item in raw.get("changes") or []:
        if not isinstance(item, dict):
            continue
        field = str(item.get("field") or "").strip()
        if field in RISK_KEYS:
            field = f"{field}.status"
        if field not in ALLOWED_FIELDS:
            continue
        evidence = str(item.get("evidence") or "").strip()
        if not evidence or _compact(evidence) not in text_compact:
            continue
        changes.append(
            {
                "field": field,
                "label": str(item.get("label") or FIELD_LABELS[field]),
                "old": item.get("old"),
                "new": item.get("new"),
                "evidence": evidence,
            }
        )

    mentioned: list[str] = []
    for key in RISK_KEYS:
        if any(item["field"].startswith(f"{key}.") for item in changes):
            mentioned.append(key)
    for key in raw.get("mentionedRisks") or []:
        if key in RISK_KEYS and key not in mentioned:
            mentioned.append(key)

    missing = _string_list(raw.get("missing"))
    if intent == "new_opportunity" and not display_name:
        missing.append("请补充商机或客户名称")
    if not changes and not _string_list(raw.get("newFacts")):
        missing.append("请补充本次拜访的具体变化（预算/决策链/竞争/时间/关系）")
    missing = list(dict.fromkeys(missing))

    return {
        "intent": intent,
        "wantsVisit": wants_visit,
        "targetCaseId": target.get("caseId") if target else None,
        "displayName": display_name,
        "customer": customer or "待补充",
        "date": _parse_date(raw.get("date"), date.today()).isoformat(),
        "stageBefore": current_stage,
        "stageAfter": raw.get("stageAfter")
        if raw.get("stageAfter") in STAGES
        else current_stage,
        "changes": changes,
        "newFacts": _string_list(raw.get("newFacts")),
        "missing": missing,
        "mentionedRisks": mentioned,
        "clarification": _string_list(raw.get("clarification")),
        "needsConfirmation": bool(raw.get("needsConfirmation")),
        "confidence": max(0.0, min(1.0, float(raw.get("confidence") or 0.5))),
        "source": "llm",
    }


def _context_payload(text: str, current_stage: str, context: dict[str, Any]) -> str:
    return json.dumps(
        {
            "today": date.today().isoformat(),
            "text": text,
            "currentStage": current_stage,
            "boundCase": context.get("boundCase"),
            "candidates": context.get("candidates") or [],
            "history": context.get("history") or [],
        },
        ensure_ascii=False,
    )


def extract_fields_with_llm(
    text: str,
    current_stage: str,
    context: dict[str, Any],
) -> dict[str, Any] | None:
    raw = call_llm_json(SYSTEM_PROMPT, _context_payload(text, current_stage, context))
    if not isinstance(raw, dict):
        return None
    return normalize_draft(raw, text, current_stage, context)


def extract_fields_smart(
    text: str,
    current_stage: str,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """优先 LLM 抽取；未配置模型、超时或输出不合法时回退规则抽取。"""
    if llm_enabled():
        try:
            result = extract_fields_with_llm(text, current_stage, context or {})
        except Exception:
            result = None
        if result:
            return result
    draft = extract_fields(text, current_stage)
    draft["source"] = "rules"
    draft["needsConfirmation"] = False
    draft["clarification"] = []
    draft["targetCaseId"] = None
    return draft

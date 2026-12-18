# -*- coding: utf-8 -*-
"""把自由文本抽成结构化草稿：优先 LLM，失败/无 Key 时规则兜底。"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from datetime import date
from typing import Any, Dict, List

from .config import llm_settings

STAGES = ["需求确认", "方案探讨", "价值验证", "商务合同"]
STAGE_ALIASES = {
    "需求": "需求确认",
    "方案": "方案探讨",
    "验证": "价值验证",
    "价值": "价值验证",
    "合同": "商务合同",
    "商务": "商务合同",
}

SYSTEM_PROMPT = """你是销售商机的信息抽取器。根据用户的一句话，输出严格 JSON，不要解释、不要 Markdown。
字段：
- intent: new_opportunity（新建商机）| new_visit（给已有商机追加拜访）| query（只是提问）| unknown
- displayName: 商机名称（尽量短，没有就空字符串）
- customer: 客户名称（没有就空字符串）
- date: YYYY-MM-DD，今天
- stageBefore / stageAfter: 只能取 需求确认 / 方案探讨 / 价值验证 / 商务合同
- changes: 数组，每项 {field, label, old, new, evidence}；evidence 必须是用户原句或原句片段；old 可为 null
  字段归属必须按业务含义，不要只看字面：
  - 预算金额、批复、冻结、削减、报价区间 → budget.*
  - 评审、审批、决策人、采购、法务、流程节点 → decision.*（“评审会已排期”属于 decision，不属于 timeline）
  - 竞品、比价、POC、自研、竞品退出 → competition.*
  - 客户要求的上线/交付日期、里程碑、项目延期、会议取消 → timeline.*
  - 关键人态度、支持/反对、调岗、离职、换人 → relationship.*
  - 其他无法归类 → custom.note
- newFacts: 字符串数组，本次提到的客观事实
- missing: 字符串数组，缺失的关键信息（商机名、客户、具体变化）
规则：
1) 用户只是提问、没有提供新的商机事实时 intent=query；
2) 商机/客户不明确时放进 missing，不要编造；
3) 至少产出一条 changes，evidence 不能为空；
4) 已有商机上下文时，追加拜访 intent=new_visit。"""


def _post_llm(messages: List[Dict[str, str]]) -> str:
    settings = llm_settings()
    if not settings:
        raise RuntimeError("missing_llm")
    payload = {
        "model": settings["model"],
        "messages": messages,
        "temperature": 0.1,
        "max_tokens": 1200,
        "response_format": {"type": "json_object"},
        "stream": False,
    }
    request = urllib.request.Request(
        f"{settings['base_url']}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings['api_key']}",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8", "replace"))
    return data["choices"][0]["message"]["content"]


ROUTES = [
    ("decision", ("审批", "决策", "评审", "采购", "法务", "上会", "排期", "拍板"), "decision.review_status", "决策链"),
    ("budget", ("预算", "报价", "批复", "冻结", "削减", "费用", "价格"), "budget.status", "预算状态"),
    ("competition", ("竞品", "对手", "比价", "POC", "自研", "投标"), "competition.activity", "竞争"),
    ("relationship", ("调岗", "离职", "换人", "不再负责", "态度", "支持", "反对", "认可"), "relationship.key_person", "关键人关系"),
    ("timeline", ("上线", "交付", "里程碑", "延期", "推迟", "取消", "改期"), "timeline.target", "时间进度"),
]


def _rule_changes(text: str) -> List[Dict[str, Any]]:
    """规则兜底：按短语拆分并归类，尽量产出和 LLM 同构的 changes。"""
    clauses = [item.strip(" ：:，,。；;、\n") for item in re.split(r"[，,。；;、\n]", text)]
    changes: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for clause in clauses:
        if not clause:
            continue
        for _cat, keywords, field, label in ROUTES:
            if any(keyword in clause for keyword in keywords):
                if field in seen:
                    break
                seen.add(field)
                changes.append(
                    {
                        "field": field,
                        "label": label,
                        "old": None,
                        "new": clause,
                        "evidence": clause,
                    }
                )
                break
    if not changes:
        changes.append(
            {
                "field": "custom.note",
                "label": "对话记录",
                "old": None,
                "new": text.strip(),
                "evidence": text.strip(),
            }
        )
    return changes


def _rule_draft(text: str, has_case: bool, current_stage: str) -> Dict[str, Any]:
    clean = text.strip()
    wants_visit = bool(re.search(r"(追加|再拜访|又拜访|再次拜访|跟进|补充拜访)", clean))
    intent = "new_visit" if wants_visit and has_case else "new_opportunity"
    if re.search(r"(吗|呢|怎么|如何|为什么|多少|是否)\s*[?？]?$", clean) and not re.search(
        r"(预算|决策|竞争|时间|关系|拜访|反馈|需求|采购|批|风险|进度)", clean
    ):
        intent = "query"

    name_match = re.search(r"(?:商机|项目)[：:]\s*([^\s，,。；;]+)", clean)
    customer_match = re.search(r"客户[：:]\s*([^\s，,。；;]+)", clean)
    guess = _guess(clean)
    display_name = name_match.group(1) if name_match else guess["name"]
    customer = customer_match.group(1) if customer_match else guess["customer"]
    if not display_name:
        display_name = re.sub(r"^(新建商机|新建拜访|追加拜访|新建|追加)[：:，,\s]*", "", clean)[:18]

    missing: List[str] = []
    if not customer:
        missing.append("请补充客户名称")
    if len(clean) < 8 and not name_match:
        missing.append("请补充商机名称")

    stage = current_stage if has_case and current_stage in STAGES else "需求确认"
    for alias, real in STAGE_ALIASES.items():
        if alias in clean:
            stage = real
            break

    changes = _rule_changes(clean)
    if all(item["field"] == "custom.note" for item in changes):
        missing.append("请补充本次拜访的具体变化（预算/决策链/竞争/时间/关系）")
    return {
        "intent": intent,
        "displayName": display_name,
        "customer": customer or "待补充",
        "date": date.today().isoformat(),
        "stageBefore": current_stage if has_case and current_stage in STAGES else "需求确认",
        "stageAfter": stage,
        "changes": changes,
        "newFacts": [clean] if clean else [],
        "missing": missing,
    }


def _guess(text: str) -> Dict[str, str]:
    """从中文原句里兜底识别客户与商机名（LLM 漏抽时使用）。"""
    customer = ""
    name = ""
    match = re.search(r"客户[:：]?\s*([\u4e00-\u9fa5A-Za-z0-9（）()\-]{2,20})", text)
    if match:
        customer = match.group(1)
    match = re.search(r"(?:商机名称|商机|项目)[:：]?\s*([^\s，,。；;]{2,30})", text)
    if match:
        name = match.group(1)
    if not name:
        cleaned = re.sub(r"^(新建商机|新建拜访|追加拜访|新建|追加)[：:，,\s]*", "", text)
        name = cleaned[:18]
    return {"customer": customer, "name": name}


def _route_field(field: str, text: str) -> str:
    """按业务含义纠正明显放错类的字段（LLM 偶发把决策/审批归到 timeline）。"""
    low = f"{field} {text}"
    if field.startswith("timeline") and re.search(r"(评审|审批|决策|采购|法务|上会)", low):
        return "decision.review_status"
    if field.startswith("timeline") and re.search(r"(调岗|离职|换人|不再负责)", low):
        return "relationship.key_person"
    if field.startswith("budget") and re.search(r"(竞品|对手|比价|POC|自研)", low):
        return "competition.activity"
    return field


def _normalize(raw: Dict[str, Any], text: str, has_case: bool, current_stage: str) -> Dict[str, Any]:
    fallback = _rule_draft(text, has_case, current_stage)
    intent = raw.get("intent") if raw.get("intent") in {"new_opportunity", "new_visit", "query", "unknown"} else fallback["intent"]
    if intent == "unknown":
        intent = fallback["intent"]

    def stage(value: Any, default: str) -> str:
        return value if value in STAGES else default

    changes = raw.get("changes")
    normalized_changes: List[Dict[str, Any]] = []
    if isinstance(changes, list):
        for item in changes[:8]:
            if not isinstance(item, dict):
                continue
            evidence = str(item.get("evidence") or "").strip() or text
            raw_field = str(item.get("field") or "custom.note")
            normalized_changes.append(
                {
                    "field": _route_field(raw_field, evidence),
                    "label": str(item.get("label") or "对话记录"),
                    "old": item.get("old"),
                    "new": item.get("new") if item.get("new") is not None else evidence,
                    "evidence": evidence,
                }
            )
    if not normalized_changes:
        normalized_changes = fallback["changes"]

    facts = raw.get("newFacts")
    new_facts = [str(x) for x in facts if str(x).strip()] if isinstance(facts, list) else fallback["newFacts"]

    missing = raw.get("missing")
    missing_list = [str(x) for x in missing if str(x).strip()] if isinstance(missing, list) else []

    guess = _guess(text)
    display_name = str(raw.get("displayName") or "").strip() or fallback["displayName"]
    if not display_name or display_name.startswith("客户"):
        display_name = guess["name"] or fallback["displayName"]
    customer = str(raw.get("customer") or "").strip()
    if not customer or customer == "待补充":
        customer = guess["customer"] or fallback["customer"]
    if customer and customer != "待补充":
        missing_list = [item for item in missing_list if "客户" not in item]
    elif "请补充客户名称" not in missing_list:
        missing_list.append("请补充客户名称")

    return {
        "intent": intent,
        "displayName": display_name,
        "customer": customer,
        "date": str(raw.get("date") or date.today().isoformat())[:10],
        "stageBefore": stage(raw.get("stageBefore"), "需求确认"),
        "stageAfter": stage(raw.get("stageAfter"), fallback["stageAfter"]),
        "changes": normalized_changes,
        "newFacts": new_facts,
        "missing": missing_list,
    }


def extract_draft(text: str, has_case: bool, current_stage: str = "需求确认") -> Dict[str, Any]:
    clean = text.strip()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"当前会话是否已有商机：{'是' if has_case else '否'}\n"
                f"当前阶段：{current_stage}\n"
                f"今天日期：{date.today().isoformat()}\n"
                f"用户原话：{clean}"
            ),
        },
    ]
    try:
        raw = json.loads(_post_llm(messages))
        if not isinstance(raw, dict):
            raise ValueError("llm_not_object")
        draft = _normalize(raw, clean, has_case, current_stage)
    except Exception:
        print("[chat-extract] LLM 抽取失败，回退规则", file=sys.stderr)
        draft = _rule_draft(clean, has_case, current_stage)

    # 会话已绑定商机时，明确的“追加/拜访”措辞优先判为追加拜访
    if has_case and re.search(r"(追加|再拜访|又拜访|再次拜访|跟进|补充拜访)", clean):
        draft["intent"] = "new_visit"
    return draft

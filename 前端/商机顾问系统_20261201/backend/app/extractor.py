import re
from datetime import date, timedelta
from typing import Any

STAGES = ["需求确认", "方案探讨", "价值验证", "商务合同"]

RISK_PATTERNS = [
    ("budget", "预算状态", r"预算|费用|价格|报价|批复|审批|资金|付款"),
    ("decision_chain", "决策链", r"决策|拍板|领导|采购|评审|签批|负责人|老板"),
    ("competition", "竞争", r"竞品|竞争|友商|对比|替代|其他供应商|暂缓|缩减"),
    ("timeline", "时间进度", r"时间|节点|上线|交付|延期|进度|截止|季度|优先级|排期|里程碑"),
    ("relationship", "客户关系", r"关系|信任|支持|反对|调岗|态度|沟通|认可"),
]

# 风险键 → 内核 risk_detector_blind.FIELD_SCOPE 认的字段前缀
FIELD_PREFIX = {
    "budget": "budget",
    "decision_chain": "decision",
    "competition": "competition",
    "timeline": "timeline",
    "relationship": "relationship",  # 内核 scope 是 attitudes/support，暂不改，避免关系类假阳性
}

# 与内核 risk_detector_blind 的 SUPPORT_WORDS / AUTHORITY_WORDS 保持一致
SUPPORT_WORDS = ("支持", "认可", "没意见", "同意")
AUTHORITY_WORDS = ("拍板", "已定", "定了", "签了", "批准了", "决策了")


def has_support_without_authority(text: str) -> bool:
    """「表态支持但没有拍板证据」——内核 P6 规则 A 的触发条件。

    「认可度」是名词（如「确认内部认可度」），不是表态，先排除再判断。
    """
    probe = str(text or "").replace("认可度", "")
    if any(word in probe for word in AUTHORITY_WORDS):
        return False
    return any(word in probe for word in SUPPORT_WORDS)


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


# 对话里常带的「指令前缀」：补充拜访 + 日期、商机/客户抬头 + 日期。
# 这些不是拜访原文，记录证据前要剥掉，避免污染证据链。
INTENT_PREAMBLE = re.compile(
    r"^\s*(?:给这个商机)?(?:补充拜访|追加拜访|再次拜访|又拜访|再拜访|跟进)"
    r"[，,：:。.\s]*(?:\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?)?[，,：:。.\s]*"
)
CREATE_PREAMBLE = re.compile(
    r"^\s*(?:商机|项目)\s*[：:][^，,。]*[，,]\s*客户\s*[：:][^，,。]*[，,]?\s*"
    r"(?:\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?)?\s*(?:拜访|沟通|会议)?[，,。：:\s]*"
)


def strip_preamble(text: str) -> str:
    """去掉消息开头的「补充拜访，2026-10-28」或「商机：X，客户：Y，…拜访」前缀。"""
    cleaned = text.strip()
    for pattern in (INTENT_PREAMBLE, CREATE_PREAMBLE):
        stripped = pattern.sub("", cleaned).strip()
        if stripped and stripped != cleaned:
            return stripped
    return cleaned


def parse_date(text: str) -> date:
    today = date.today()
    if "今天" in text:
        return today
    if "昨天" in text:
        return today - timedelta(days=1)
    if "前天" in text:
        return today - timedelta(days=2)

    match = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})", text)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            pass

    match = re.search(r"(\d{1,2})月(\d{1,2})日", text)
    if match:
        try:
            return date(today.year, int(match.group(1)), int(match.group(2)))
        except ValueError:
            pass
    return today


def detect_stage(text: str, fallback: str) -> str:
    lowered = text.lower()
    if "商务" in text or "合同" in text:
        return "商务合同"
    if "价值" in text or "验证" in text or "试点" in text:
        return "价值验证"
    if "方案" in text or "演示" in text or "poc" in lowered:
        return "方案探讨"
    return fallback


def fallback_title(text: str) -> str:
    if not text:
        return "新商机"
    return text if len(text) <= 18 else f"{text[:18]}…"


def split_sentences(text: str) -> list[str]:
    """按句拆开：A 的判定 prompt 期望「一条变化一段原文」，整条消息会稀释证据。"""
    return [part.strip() for part in re.split(r"[。；;\n]+", text) if len(part.strip()) >= 4]


def extract_fields(text: str, current_stage: str = "需求确认") -> dict[str, Any]:
    clean = normalize_text(text)
    evidence_text = strip_preamble(clean)
    wants_visit = bool(re.search(r"追加|再拜访|又拜访|再次拜访|跟进|补充拜访", clean))
    name_match = re.search(r"(?:商机|项目)[：:]\s*([^\s，,。；;]+)", clean)
    customer_match = re.search(r"客户[：:]\s*([^\s，,。；;]+)", clean)
    display_name = name_match.group(1) if name_match else fallback_title(clean)
    customer = customer_match.group(1) if customer_match else "待补充"

    sentences = split_sentences(evidence_text) or ([evidence_text] if evidence_text else [])
    changes: list[dict[str, Any]] = []
    matched_keys: list[str] = []
    seen: set[tuple[str, str]] = set()
    for sentence in sentences:
        for key, label, pattern in RISK_PATTERNS:
            if not re.search(pattern, sentence):
                continue
            if key not in matched_keys:
                matched_keys.append(key)
            token = (key, sentence)
            if token in seen:
                continue
            seen.add(token)
            changes.append(
                {
                    # 必须写内核 FIELD_SCOPE 认的前缀，否则 judge_custom_risks 永远判不出来
                    "field": f"{FIELD_PREFIX[key]}.status",
                    "label": label,
                    "old": None,
                    "new": sentence,
                    "evidence": sentence,
                }
            )
    matched = [
        (key, label) for key, label, _pattern in RISK_PATTERNS if key in matched_keys
    ]

    # 决策链的 P6 规则 A：「业务方表态支持，但没有拍板证据」本身就是决策链风险。
    # 内核只在 field == "stakeholders" 时走这条规则，所以这里显式补一条变更。
    for sentence in sentences:
        if has_support_without_authority(sentence):
            changes.append(
                {
                    "field": "stakeholders",
                    "label": "决策链（支持未拍板）",
                    "old": None,
                    "new": sentence,
                    "evidence": sentence,
                }
            )

    if not changes and evidence_text:
        changes = [
            {
                "field": "custom.note",
                "label": "对话记录",
                "old": None,
                "new": evidence_text,
                "evidence": evidence_text,
            }
        ]

    missing: list[str] = []
    if not name_match and not customer_match and len(clean) < 8:
        missing.append("请补充客户或商机名称")
    if not matched and not re.search(r"拜访|沟通|反馈|需求|会议", clean):
        missing.append("请补充本次拜访的具体变化（预算/决策链/竞争/时间/关系）")

    return {
        "intent": "new_visit" if wants_visit else "new_opportunity",
        "wantsVisit": wants_visit,
        "displayName": display_name,
        "customer": customer,
        "date": parse_date(clean).isoformat(),
        "stageBefore": current_stage,
        "stageAfter": detect_stage(clean, current_stage),
        "changes": changes,
        "newFacts": [evidence_text] if evidence_text else [],
        "missing": missing,
        "mentionedRisks": [key for key, _ in matched],
    }

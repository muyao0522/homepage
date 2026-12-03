import os
from typing import Any
from urllib.parse import quote

import httpx

AGENT_A_BASE = os.getenv("AGENT_A_BASE_URL", "http://127.0.0.1:8787").rstrip("/")
AGENT_B_BASE = os.getenv("AGENT_B_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
AGENT_TIMEOUT = float(os.getenv("AGENT_TIMEOUT", "65"))
USE_AGENTS = os.getenv("CHAT_USE_AGENTS", "true").lower() == "true"

RISK_KEYS = ["budget", "decision_chain", "competition", "timeline", "relationship"]
RISK_LABELS = {
    "budget": "预算",
    "decision_chain": "决策链",
    "competition": "竞争",
    "timeline": "时间进度",
    "relationship": "客户关系",
}
RISK_GAPS = {
    "budget": ["预算额度", "审批层级", "上会/批复时间"],
    "decision_chain": ["最终决策人", "评审节点", "采购/法务参与情况"],
    "competition": ["竞品名称", "客户比较维度", "替换成本"],
    "timeline": ["客户期望时点", "关键节点", "延期原因"],
    "relationship": ["关键人态度", "支持者", "反对者"],
}


def call_agent_a(case_id: str, feature: dict[str, Any], *, register: bool = False) -> dict[str, Any] | None:
    """取风险快照：新建商机走 POST /api/cases，追加拜访走 POST /api/cases/{id}/frames。"""
    if not USE_AGENTS:
        return None
    try:
        path = "/api/cases" if register else f"/api/cases/{quote(case_id, safe='')}/frames"
        payload = {"case_id": case_id, "first_visit": feature} if register else feature
        with httpx.Client(timeout=AGENT_TIMEOUT) as client:
            response = client.post(f"{AGENT_A_BASE}{path}", json=payload)
        if response.status_code >= 400:
            return None
        body = response.json()
        if isinstance(body, dict) and isinstance(body.get("risks"), dict):
            snapshot = body
        elif isinstance(body, dict) and isinstance(body.get("data"), dict):
            snapshot = body["data"]
        else:
            return None
        snapshot.setdefault("case_id", case_id)
        snapshot.setdefault("seq", feature["seq"])
        return snapshot
    except Exception:
        return None


def call_agent_b(snapshot: dict[str, Any]) -> dict[str, Any] | None:
    if not USE_AGENTS:
        return None
    try:
        payload = {
            "snapshot": snapshot,
            "options": {"use_llm": False, "outcome_mode": "rule"},
        }
        with httpx.Client(timeout=AGENT_TIMEOUT) as client:
            response = client.post(f"{AGENT_B_BASE}/api/agent-b/generate", json=payload)
        if response.status_code >= 400:
            return None
        body = response.json()
        if isinstance(body, dict) and body.get("ok") is True:
            data = body.get("data")
            return data if isinstance(data, dict) else None
        if isinstance(body, dict) and "outcome" in body:
            return body
        return None
    except Exception:
        return None


def fallback_snapshot(
    case_id: str,
    feature: dict[str, Any],
    mentioned: list[str],
) -> dict[str, Any]:
    seq = feature["seq"]
    quote = feature["changes"][0]["evidence"] if feature["changes"] else ""
    risks: dict[str, Any] = {}
    for key in RISK_KEYS:
        if key in mentioned:
            status = "present"
            level = "high" if key in ("budget", "decision_chain") else "medium"
            claim = f"对话中提到了{RISK_LABELS[key]}相关信息，需要进一步确认。"
            evidence = [{"seq": seq, "field": f"{key}.status", "quote": quote}]
        else:
            status = "uncertain"
            level = "medium" if key in ("budget", "decision_chain") else "low"
            claim = "资料不足，待确认。"
            evidence = []
        risks[key] = {
            "status": status,
            "level": level,
            "claim": claim,
            "evidence": evidence,
            "gaps": RISK_GAPS[key],
        }
    return {
        "case_id": case_id,
        "seq": seq,
        "context": {
            "stage": feature["stage_after"],
            "cadence": feature["cadence"],
        },
        "risks": risks,
    }


def fallback_outcome(snapshot: dict[str, Any]) -> dict[str, Any]:
    risks = snapshot.get("risks", {})
    statuses = {key: risks.get(key, {}).get("status", "uncertain") for key in RISK_KEYS}
    if statuses["budget"] == "present" or statuses["timeline"] == "present":
        pred, prob, confidence = "延期", 0.42, "medium"
    elif statuses["decision_chain"] == "present":
        pred, prob, confidence = "停滞", 0.35, "medium"
    elif statuses["competition"] == "present":
        pred, prob, confidence = "丢单", 0.25, "low"
    else:
        pred, prob, confidence = "赢单", 0.6, "medium"
    drivers = [
        f"{RISK_LABELS[key]}：{statuses[key]} / {risks.get(key, {}).get('level', 'low')}"
        for key in RISK_KEYS
    ]
    return {
        "pred_outcome": pred,
        "prob_win": prob,
        "confidence": confidence,
        "drivers": drivers,
        "source": "fallback",
    }


def risk_card(snapshot: dict[str, Any], mock: bool) -> dict[str, Any]:
    risks = snapshot.get("risks", {})
    present = [key for key in RISK_KEYS if risks.get(key, {}).get("status") == "present"]
    top = present[0] if present else "budget"
    return {
        "topRisk": top,
        "risks": [
            {
                "key": key,
                "label": RISK_LABELS[key],
                "status": risks.get(key, {}).get("status", "uncertain"),
                "level": risks.get(key, {}).get("level", "low"),
                "claim": risks.get(key, {}).get("claim", "资料不足，待确认。"),
            }
            for key in RISK_KEYS
        ],
        "mock": mock,
    }


def outcome_card(outcome: dict[str, Any], mock: bool) -> dict[str, Any]:
    return {
        "predOutcome": outcome.get("pred_outcome", "延期"),
        "probWin": float(outcome.get("prob_win", 0.42) or 0.42),
        "confidence": outcome.get("confidence", "medium"),
        "drivers": outcome.get("drivers", []),
        "mock": mock,
    }

# -*- coding: utf-8 -*-
"""对话落库与卡片构建：调用数据服务完成商机/拜访写入，并把分析转成前端卡片。"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from datetime import date
from typing import Any, Dict, List, Optional

from .config import DB_API_URL

LABELS = {
    "budget": "预算",
    "decision_chain": "决策链",
    "competition": "竞争",
    "timeline": "时间进度",
    "relationship": "客户关系",
}
SEVERITY = {"critical": 3, "high": 2, "medium": 1, "low": 0}


class ChatError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _request(method: str, path: str, payload: Optional[Dict[str, Any]] = None, timeout: float = 180.0) -> Dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        f"{DB_API_URL}{path}",
        data=body,
        headers={"Content-Type": "application/json"} if body else {},
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:300]
        except Exception:  # noqa: BLE001
            pass
        raise ChatError(f"DB_HTTP_{exc.code}", f"数据服务返回 {exc.code}：{detail}") from exc
    except Exception as exc:  # noqa: BLE001
        raise ChatError("DB_UNAVAILABLE", f"数据服务不可用：{exc}") from exc


def list_visits(case_id: str) -> List[Dict[str, Any]]:
    data = _request("GET", f"/api/cases/{case_id}/visits")
    return data.get("data") or []


def get_analysis(case_id: str, seq: int) -> Optional[Dict[str, Any]]:
    try:
        data = _request("GET", f"/api/cases/{case_id}/analysis?seq={seq}", timeout=30)
    except ChatError as exc:
        if exc.code == "DB_HTTP_404":
            return None
        raise
    return data.get("data")


def build_feature(
    draft: Dict[str, Any],
    case_id: str,
    seq: int,
    after_visit: int,
    stage_before: str,
) -> Dict[str, Any]:
    return {
        "case_id": case_id,
        "seq": seq,
        "after_visit": after_visit,
        "date": draft.get("date") or date.today().isoformat(),
        "stage_before": stage_before,
        "stage_after": draft.get("stageAfter") or stage_before,
        "stage_changed": (draft.get("stageAfter") or stage_before) != stage_before,
        "changes": draft.get("changes") or [],
        "new_facts": draft.get("newFacts") or [],
        "cadence": {
            "days_since_last_change": 0,
            "days_since_first": 0,
            "changes_count": len(draft.get("changes") or []),
        },
    }


def create_opportunity(draft: Dict[str, Any]) -> Dict[str, Any]:
    case_id = f"custom_db_chat_{int(time.time() * 1000)}"
    feature = build_feature(draft, case_id, 1, 1, draft.get("stageBefore") or "需求确认")
    data = _request(
        "POST",
        "/api/opportunities",
        {
            "display_name": draft.get("displayName") or "对话创建的商机",
            "customer": draft.get("customer") or "",
            "first_visit": feature,
        },
    )
    result = data.get("data") or {}
    return {"case_id": result.get("case_id", case_id), "seq": 1}


def append_visit(case_id: str, draft: Dict[str, Any]) -> Dict[str, Any]:
    visits = list_visits(case_id)
    if not visits:
        raise ChatError("CASE_NOT_FOUND", "该商机还没有拜访记录，请先创建一个商机")
    last = max(visits, key=lambda item: int(item["seq"]))
    seq = int(last["seq"]) + 1
    after_visit = int(last.get("after_visit") or last["seq"]) + 1
    stage_before = last.get("stage_after") or "需求确认"
    feature = build_feature(draft, case_id, seq, after_visit, stage_before)
    data = _request("POST", f"/api/cases/{case_id}/visits", feature)
    result = data.get("data") or {}
    return {"case_id": case_id, "seq": int(result.get("snapshot", {}).get("seq") or seq)}


def risk_card(snapshot: Dict[str, Any], report: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    risks = snapshot.get("risks") or {}
    items: List[Dict[str, Any]] = []
    for key in ("budget", "decision_chain", "competition", "timeline", "relationship"):
        item = risks.get(key) or {}
        items.append(
            {
                "key": key,
                "label": LABELS[key],
                "status": item.get("status") or "absent",
                "level": item.get("level") or "low",
                "claim": item.get("claim") or "",
            }
        )
    primary = ((report or {}).get("primary_risk") or {}).get("category")
    if primary not in LABELS:
        active = [item for item in items if item["status"] != "absent"]
        primary = max(active, key=lambda item: SEVERITY.get(item["level"], 0))["key"] if active else "budget"
    return {"topRisk": primary, "risks": items}


def outcome_card(report: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    outcome = (report or {}).get("outcome") or {}
    if not outcome.get("pred_outcome"):
        return None
    return {
        "predOutcome": outcome.get("pred_outcome"),
        "probWin": float(outcome.get("prob_win") or 0),
        "confidence": outcome.get("confidence") or "low",
        "drivers": outcome.get("drivers") or [],
        "source": outcome.get("source"),
        "apiAttempts": outcome.get("api_attempts"),
    }

def create_from_feature(display_name: str, customer: str, feature: dict) -> dict:
    data = _request(
        "POST",
        "/api/opportunities",
        {"display_name": display_name, "customer": customer, "first_visit": feature},
    )
    result = data.get("data") or {}
    return {"case_id": result.get("case_id", feature.get("case_id")), "seq": int(feature.get("seq") or 1)}


def append_feature(case_id: str, feature: dict) -> dict:
    data = _request("POST", f"/api/cases/{case_id}/visits", feature)
    result = data.get("data") or {}
    return {"case_id": case_id, "seq": int((result.get("snapshot") or {}).get("seq") or feature.get("seq") or 1)}

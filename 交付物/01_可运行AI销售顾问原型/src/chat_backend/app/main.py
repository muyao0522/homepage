# -*- coding: utf-8 -*-
"""对话编排后端：会话/消息持久化 + 自由文本抽取 + 调用 Agent A/B 与数据服务。"""
from __future__ import annotations

import json
import re
import time
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import service, store
from .extract import extract_draft


class CreateSession(BaseModel):
    title: str = "新对话"


class SessionPatch(BaseModel):
    title: Optional[str] = None
    caseId: Optional[str] = None
    pinned: Optional[bool] = None


class SendMessage(BaseModel):
    text: str = Field(min_length=1)
    clientMessageId: Optional[str] = None


def _payload(session_id: str) -> Dict[str, Any]:
    session = store.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return {"session": session, "messages": store.list_messages(session_id)}


def _current_stage(session: Dict[str, Any]) -> str:
    case_id = session.get("caseId")
    if not case_id:
        return "需求确认"
    try:
        visits = service.list_visits(case_id)
    except service.ChatError:
        return "需求确认"
    if not visits:
        return "需求确认"
    latest = max(visits, key=lambda item: int(item["seq"]))
    return latest.get("stage_after") or "需求确认"


def _append_cards(session_id: str, case_id: str, seq: int) -> None:
    analysis = service.get_analysis(case_id, seq)
    if not analysis:
        return
    snapshot = analysis.get("snapshot") or {}
    report = analysis.get("report") or {}
    store.add_message(session_id, "assistant", "risk_card", None, service.risk_card(snapshot, report))
    outcome = service.outcome_card(report)
    if outcome:
        store.add_message(session_id, "assistant", "outcome_card", None, outcome)


def _handle(session_id: str, text: str, client_message_id: Optional[str]) -> Dict[str, Any]:
    session = store.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="会话不存在")

    store.add_message(session_id, "user", "user_text", text, message_id=client_message_id or None)
    has_case = bool(session.get("caseId"))
    stage = _current_stage(session)
    draft = extract_draft(text, has_case, stage)

    if draft["intent"] == "query":
        store.add_message(
            session_id,
            "assistant",
            "assistant_text",
            "我目前负责把商机/拜访信息落库并做风险分析。你可以直接描述：客户、商机名称、本次沟通的变化。",
        )
        store.touch_session(session_id, last_message=text)
        return _payload(session_id)

    store.add_message(session_id, "assistant", "extraction_card", None, {**draft, "mock": False})

    # 只有身份/事实类缺口才阻断落库；预算金额、上线年份等属于补充信息，不拦流程
    if draft["intent"] == "new_visit" and has_case:
        blocking = [item for item in draft["missing"] if any(key in item for key in ("具体变化", "拜访"))]
    else:
        blocking = [
            item
            for item in draft["missing"]
            if any(key in item for key in ("客户", "商机名", "具体变化", "拜访"))
        ]
    if blocking:
        store.add_message(
            session_id,
            "assistant",
            "clarification_card",
            None,
            {"questions": blocking},
        )
        store.touch_session(session_id, last_message=text)
        return _payload(session_id)

    case_id = session.get("caseId") or ""
    display_name = draft["displayName"] or session.get("title") or "对话创建的商机"
    try:
        if draft["intent"] == "new_visit" and has_case:
            result = service.append_visit(case_id, draft)
            action = "appended_visit"
            seq = result["seq"]
        else:
            result = service.create_opportunity(draft)
            case_id = result["case_id"]
            action = "created_opportunity"
            seq = 1
            store.update_session(session_id, {"caseId": case_id, "title": display_name})
    except service.ChatError as exc:
        store.add_message(
            session_id,
            "assistant",
            "error_card",
            None,
            {"code": exc.code, "message": exc.message},
        )
        store.touch_session(session_id, last_message=text)
        return _payload(session_id)

    _append_cards(session_id, case_id, seq)
    store.add_message(
        session_id,
        "assistant",
        "notification_card",
        None,
        {
            "action": action,
            "caseId": case_id,
            "displayName": display_name,
            "visitNo": seq,
            "seq": seq,
            "detailUrl": f"/opportunities/{case_id}/risks?at={seq}",
        },
    )
    store.touch_session(session_id, last_message=text, case_id=case_id)
    return _payload(session_id)


def _parse_feature_file(raw: bytes) -> List[Dict[str, Any]]:
    text = raw.decode("utf-8-sig", "replace").strip()
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
    if not text:
        return []
    try:
        parsed = json.loads(text)
        values = parsed if isinstance(parsed, list) else [parsed]
    except json.JSONDecodeError:
        values = [json.loads(line) for line in text.splitlines() if line.strip()]
    features = []
    for item in values:
        if isinstance(item, dict) and {"seq", "stage_after", "changes"} <= set(item):
            features.append(item)
    return sorted(features, key=lambda item: int(item["seq"]))


def _upload(session_id: str, upload: UploadFile, client_message_id: Optional[str]) -> Dict[str, Any]:
    session = store.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    raw = upload.file.read()
    name = upload.filename or "上传文件"
    store.add_message(
        session_id,
        "user",
        "user_file",
        name,
        {"fileName": name, "size": len(raw), "mime": upload.content_type},
        message_id=client_message_id or None,
    )
    try:
        features = _parse_feature_file(raw)
    except Exception:  # noqa: BLE001
        features = []
    if not features:
        store.add_message(
            session_id,
            "assistant",
            "clarification_card",
            None,
            {"questions": ["暂不支持该文件格式，请上传 features.jsonl 或粘贴文字描述。"]},
        )
        store.touch_session(session_id, last_message=name)
        return _payload(session_id)

    display_name = re.sub(r"\.(json|jsonl)$", "", name, flags=re.I) or "文件导入商机"
    case_id = session.get("caseId") or ""
    try:
        if session.get("caseId"):
            for feature in features[:20]:
                feature = dict(feature, case_id=case_id)
                result = service.append_feature(case_id, feature)
            seq = result["seq"]
            action = "appended_visit"
        else:
            case_id = f"custom_db_chat_{int(time.time() * 1000)}"
            first = dict(features[0], case_id=case_id, seq=1, after_visit=1)
            service.create_from_feature(display_name, "", first)
            seq = 1
            for feature in features[1:21]:
                feature = dict(feature, case_id=case_id)
                result = service.append_feature(case_id, feature)
                seq = result["seq"]
            action = "created_opportunity"
            store.update_session(session_id, {"caseId": case_id, "title": display_name})
    except service.ChatError as exc:
        store.add_message(session_id, "assistant", "error_card", None, {"code": exc.code, "message": exc.message})
        store.touch_session(session_id, last_message=name)
        return _payload(session_id)

    _append_cards(session_id, case_id, seq)
    store.add_message(
        session_id,
        "assistant",
        "notification_card",
        None,
        {
            "action": action,
            "caseId": case_id,
            "displayName": display_name,
            "visitNo": seq,
            "seq": seq,
            "detailUrl": f"/opportunities/{case_id}/risks?at={seq}",
        },
    )
    store.touch_session(session_id, last_message=name, case_id=case_id)
    return _payload(session_id)


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.init_schema()
    yield


app = FastAPI(title="Chat Backend", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/chat/health")
def health() -> Dict[str, Any]:
    return {"ok": True, "service": "chat-backend"}


@app.get("/api/chat/sessions")
def list_sessions() -> Dict[str, Any]:
    return {"sessions": store.list_sessions()}


@app.post("/api/chat/sessions")
def create_session(body: CreateSession) -> Dict[str, Any]:
    return store.create_session(body.title)


@app.get("/api/chat/sessions/{session_id}")
def get_session(session_id: str) -> Dict[str, Any]:
    return _payload(session_id)


@app.patch("/api/chat/sessions/{session_id}")
def patch_session(session_id: str, body: SessionPatch) -> Dict[str, Any]:
    session = store.update_session(session_id, body.model_dump(exclude_none=True))
    if session is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return session


@app.delete("/api/chat/sessions/{session_id}")
def delete_session(session_id: str) -> Dict[str, Any]:
    if store.get_session(session_id) is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    store.delete_session(session_id)
    return {"ok": True}


@app.delete("/api/chat/sessions/{session_id}/messages")
def clear_messages(session_id: str) -> Dict[str, Any]:
    if store.get_session(session_id) is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    store.clear_messages(session_id)
    return {"ok": True}


@app.post("/api/chat/sessions/{session_id}/messages")
def send_message(session_id: str, body: SendMessage) -> Dict[str, Any]:
    return _handle(session_id, body.text.strip(), body.clientMessageId)


@app.post("/api/chat/sessions/{session_id}/upload")
def upload(session_id: str, file: UploadFile = File(...), clientMessageId: Optional[str] = Form(None)) -> Dict[str, Any]:
    return _upload(session_id, file, clientMessageId)

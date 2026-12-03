from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import service
from .agents import AGENT_A_BASE, AGENT_B_BASE, USE_AGENTS
from .db import init_db
from .llm import extractor_mode, llm_model


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="商机顾问编排后端", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:5174",
        "http://localhost:5174",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)


class SessionCreate(BaseModel):
    title: str = "新对话"


class SessionPatch(BaseModel):
    title: str | None = None
    caseId: str | None = None
    pinned: bool | None = None


class MessageIn(BaseModel):
    text: str
    clientMessageId: str | None = None


@app.exception_handler(HTTPException)
async def http_exception_handler(_, exc: HTTPException):
    detail = exc.detail
    if isinstance(detail, dict) and "code" in detail:
        body = {"error": detail}
    else:
        body = {
            "error": {
                "code": "INTERNAL_ERROR",
                "message": str(detail),
                "details": {},
            }
        }
    return JSONResponse(status_code=exc.status_code, content=body)


def not_found(code: str, message: str):
    raise HTTPException(404, {"code": code, "message": message, "details": {}})


@app.get("/api/chat/health")
def health():
    return {
        "ok": True,
        "service": "chat-backend",
        "useAgents": USE_AGENTS,
        "agentA": AGENT_A_BASE,
        "agentB": AGENT_B_BASE,
        "extractor": extractor_mode(),
        "llmModel": llm_model() if extractor_mode() == "llm" else None,
    }


@app.post("/api/chat/sessions")
def create_session(payload: SessionCreate):
    return service.create_session(payload.title)


@app.get("/api/chat/sessions")
def list_sessions():
    return {"sessions": service.list_sessions()}


@app.get("/api/chat/sessions/{session_id}")
def get_session(session_id: str):
    session = service.get_session(session_id)
    if not session:
        not_found("SESSION_NOT_FOUND", f"会话 {session_id} 不存在")
    return {"session": session, "messages": service.list_messages(session_id)}


@app.patch("/api/chat/sessions/{session_id}")
def patch_session(session_id: str, payload: SessionPatch):
    session = service.update_session(
        session_id,
        title=payload.title,
        case_id=payload.caseId,
        pinned=payload.pinned,
    )
    if not session:
        not_found("SESSION_NOT_FOUND", f"会话 {session_id} 不存在")
    return session


@app.delete("/api/chat/sessions/{session_id}")
def delete_session(session_id: str):
    if not service.get_session(session_id):
        not_found("SESSION_NOT_FOUND", f"会话 {session_id} 不存在")
    service.delete_session(session_id)
    return {"ok": True}


@app.delete("/api/chat/sessions/{session_id}/messages")
def clear_messages(session_id: str):
    if not service.get_session(session_id):
        not_found("SESSION_NOT_FOUND", f"会话 {session_id} 不存在")
    service.clear_messages(session_id)
    return {"ok": True}


@app.get("/api/chat/sessions/{session_id}/messages")
def list_messages(session_id: str):
    if not service.get_session(session_id):
        not_found("SESSION_NOT_FOUND", f"会话 {session_id} 不存在")
    return {"messages": service.list_messages(session_id)}


@app.post("/api/chat/sessions/{session_id}/messages")
def post_message(session_id: str, payload: MessageIn):
    try:
        return service.process_message(session_id, payload.text, payload.clientMessageId)
    except KeyError:
        not_found("SESSION_NOT_FOUND", f"会话 {session_id} 不存在")
    except ValueError:
        raise HTTPException(
            422,
            {"code": "INVALID_MESSAGE", "message": "消息不能为空", "details": {}},
        ) from None


@app.get("/api/chat/cases")
def list_cases():
    return {"cases": service.list_cases()}


@app.get("/api/chat/cases/{case_id}/features")
def get_features(case_id: str):
    features = service.get_features(case_id)
    if not features:
        not_found("CASE_NOT_FOUND", f"商机 {case_id} 不存在")
    return {"caseId": case_id, "features": features}


@app.get("/api/chat/cases/{case_id}/snapshots")
def get_snapshots(case_id: str, seq: int | None = Query(default=None)):
    if seq is not None:
        snapshot = service.get_snapshot(case_id, seq)
        if not snapshot:
            not_found("SNAPSHOT_NOT_FOUND", f"第 {seq} 条快照不存在")
        return snapshot
    snapshots = service.list_snapshots(case_id)
    if not snapshots:
        not_found("SNAPSHOT_NOT_FOUND", f"商机 {case_id} 还没有快照")
    return {"caseId": case_id, "snapshots": snapshots}


@app.get("/api/chat/cases/{case_id}/outcomes")
def get_outcomes(case_id: str):
    outcomes = service.list_outcomes(case_id)
    if not outcomes:
        not_found("OUTCOME_NOT_FOUND", f"商机 {case_id} 还没有结局")
    return {"caseId": case_id, "outcomes": outcomes}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8788)

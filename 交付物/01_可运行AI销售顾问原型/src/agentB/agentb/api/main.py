# -*- coding: utf-8 -*-
"""FastAPI wrapper for the Agent B integration pipeline."""
from __future__ import annotations

import logging
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from src.agent_b.integration import (
    AgentBIntegrationError,
    RESULT_CONTRACT_VERSION,
    SnapshotAdapterError,
    run_agent_b,
    run_agent_b_what_if,
)
from src.agent_b.strategy import WhatIfError
from src.agent_b.strategy.llm import FileJsonCache, client_from_env
from src.agent_b.strategy.llm.client import load_dotenv
from src.agent_b.model_config_bridge import apply_env as apply_shared_model_config

logger = logging.getLogger("agent_b.api")

load_dotenv()

# Cached, verified LLM output keeps repeated demo requests stable.  The cache
# is only created when the LLM path is actually requested.
STRATEGY_CACHE_DIR = Path(
    os.getenv(
        "STRATEGY_LLM_CACHE_DIR",
        str(Path(__file__).resolve().parent.parent / ".strategy_llm_cache"),
    )
)

OutcomeMode = Literal["rule", "hybrid", "llm_only"]


class GenerateOptions(BaseModel):
    use_llm: bool = False
    outcome_mode: OutcomeMode = "rule"


class GenerateRequest(BaseModel):
    snapshot: dict[str, Any]
    options: GenerateOptions = Field(default_factory=GenerateOptions)


class WhatIfRequest(BaseModel):
    snapshot: dict[str, Any]
    patch: str | dict[str, Any]
    include_outcome: bool = False
    options: GenerateOptions = Field(default_factory=GenerateOptions)


class ErrorBody(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ErrorResponse(BaseModel):
    ok: bool = False
    error: ErrorBody


def _frontend_origins() -> list[str]:
    raw = os.getenv("FRONTEND_ORIGINS", "*").strip()
    if not raw:
        return ["*"]
    return [item.strip() for item in raw.split(",") if item.strip()]


def _error_response(
    status_code: int,
    code: str,
    message: str,
    details: Any | None = None,
    request_id: str | None = None,
) -> JSONResponse:
    headers = {"X-Request-ID": request_id} if request_id else None
    return JSONResponse(
        status_code=status_code,
        content=jsonable_encoder(
            {
                "ok": False,
                "error": {
                    "code": code,
                    "message": message,
                    "details": details,
                },
            }
        ),
        headers=headers,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Loading .env at startup keeps LLM configuration in the process env.
    load_dotenv()
    yield


app = FastAPI(
    title="Agent B API",
    version="1.0.0",
    description="Outcome prediction + strategy reasoning for Agent B.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_frontend_origins(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    request.state.request_id = request_id
    # 前端设置页写入的共享模型配置在每个请求前同步，改 Key 后无需重启 B
    apply_shared_model_config()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(RequestValidationError)
async def request_validation_handler(request: Request, exc: RequestValidationError):
    return _error_response(
        422,
        "INVALID_REQUEST",
        "request validation failed",
        exc.errors(),
        getattr(request.state, "request_id", None),
    )


@app.exception_handler(SnapshotAdapterError)
async def snapshot_error_handler(request: Request, exc: SnapshotAdapterError):
    return _error_response(
        422,
        "INVALID_SNAPSHOT",
        str(exc),
        None,
        getattr(request.state, "request_id", None),
    )


@app.exception_handler(WhatIfError)
async def what_if_error_handler(request: Request, exc: WhatIfError):
    return _error_response(
        422,
        "INVALID_PATCH",
        str(exc),
        None,
        getattr(request.state, "request_id", None),
    )


@app.exception_handler(AgentBIntegrationError)
async def integration_error_handler(request: Request, exc: AgentBIntegrationError):
    return _error_response(
        502,
        "AGENT_B_INTEGRATION_FAILED",
        str(exc),
        None,
        getattr(request.state, "request_id", None),
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", None)
    logger.exception("unexpected API error request_id=%s", request_id, exc_info=exc)
    return _error_response(
        500,
        "INTERNAL_ERROR",
        "internal server error",
        None,
        request_id,
    )


@app.get("/api/agent-b/health")
def health() -> dict:
    from src.agent_b.model_config_bridge import status as model_status

    return {
        "ok": True,
        "service": "agent-b",
        "contract_version": RESULT_CONTRACT_VERSION,
        "llm": model_status(),
    }


@app.post("/api/agent-b/generate")
def generate(req: GenerateRequest) -> dict:
    client = client_from_env() if req.options.use_llm else None
    cache = FileJsonCache(STRATEGY_CACHE_DIR) if req.options.use_llm else None
    result = run_agent_b(
        req.snapshot,
        use_llm=req.options.use_llm,
        client=client,
        cache=cache,
        outcome_mode=req.options.outcome_mode,
    )
    return {"ok": True, "data": result}


@app.post("/api/agent-b/what-if")
def what_if(req: WhatIfRequest) -> dict:
    result = run_agent_b_what_if(
        req.snapshot,
        req.patch,
        include_outcome=req.include_outcome,
        outcome_mode=req.options.outcome_mode,
    )
    return {"ok": True, "data": result}

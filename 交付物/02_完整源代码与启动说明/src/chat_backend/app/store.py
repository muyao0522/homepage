# -*- coding: utf-8 -*-
"""对话会话与消息的 PostgreSQL 存储。"""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .config import PG

SCHEMA = """
CREATE TABLE IF NOT EXISTS public.chat_sessions (
    id text PRIMARY KEY,
    title text NOT NULL,
    case_id text,
    pinned boolean NOT NULL DEFAULT false,
    unread boolean NOT NULL DEFAULT false,
    last_message text,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS public.chat_messages (
    id text PRIMARY KEY,
    session_id text NOT NULL REFERENCES public.chat_sessions(id) ON DELETE CASCADE,
    role text NOT NULL,
    type text NOT NULL,
    content text,
    payload jsonb,
    created_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS chat_messages_session_idx
    ON public.chat_messages (session_id, created_at);
"""


def connect() -> psycopg.Connection:
    return psycopg.connect(**PG)


def init_schema() -> None:
    # PostgreSQL 刚启动时可能还在恢复，端口已监听但还不接受连接；重试等待
    last_error: Optional[Exception] = None
    for _ in range(60):
        try:
            with connect() as connection:
                connection.execute(SCHEMA)
            return
        except psycopg.OperationalError as exc:
            last_error = exc
            time.sleep(1)
    if last_error is not None:
        raise last_error


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _session(row: Dict[str, Any]) -> Dict[str, Any]:
    item = {
        "id": row["id"],
        "title": row["title"],
        "createdAt": iso(row["created_at"]),
        "updatedAt": iso(row["updated_at"]),
        "pinned": row["pinned"],
        "unread": row["unread"],
    }
    if row.get("case_id"):
        item["caseId"] = row["case_id"]
    if row.get("last_message"):
        item["lastMessage"] = row["last_message"]
    return item


def _message(row: Dict[str, Any]) -> Dict[str, Any]:
    item = {
        "id": row["id"],
        "sessionId": row["session_id"],
        "role": row["role"],
        "type": row["type"],
        "createdAt": iso(row["created_at"]),
    }
    if row.get("content"):
        item["content"] = row["content"]
    if row.get("payload") is not None:
        item["payload"] = row["payload"]
    return item


def list_sessions() -> List[Dict[str, Any]]:
    with connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            "SELECT * FROM public.chat_sessions ORDER BY pinned DESC, updated_at DESC"
        )
        return [_session(row) for row in cursor]


def get_session(session_id: str) -> Optional[Dict[str, Any]]:
    with connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SELECT * FROM public.chat_sessions WHERE id = %s", (session_id,))
        row = cursor.fetchone()
        return _session(row) if row else None


def create_session(title: str = "新对话") -> Dict[str, Any]:
    session_id = f"chat_{uuid.uuid4().hex}"
    moment = now()
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO public.chat_sessions (id, title, created_at, updated_at)
            VALUES (%s, %s, %s, %s)
            """,
            (session_id, title.strip() or "新对话", moment, moment),
        )
    return get_session(session_id)  # type: ignore[return-value]


def update_session(session_id: str, patch: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    fields: List[str] = []
    values: List[Any] = []
    if "title" in patch and isinstance(patch["title"], str):
        fields.append("title = %s")
        values.append(patch["title"].strip() or "新对话")
    if "caseId" in patch:
        fields.append("case_id = %s")
        values.append(patch["caseId"] or None)
    if "pinned" in patch:
        fields.append("pinned = %s")
        values.append(bool(patch["pinned"]))
    if not fields:
        return get_session(session_id)
    fields.append("updated_at = %s")
    values.append(now())
    values.append(session_id)
    with connect() as connection:
        connection.execute(
            f"UPDATE public.chat_sessions SET {', '.join(fields)} WHERE id = %s",
            values,
        )
    return get_session(session_id)


def delete_session(session_id: str) -> None:
    with connect() as connection:
        connection.execute("DELETE FROM public.chat_sessions WHERE id = %s", (session_id,))


def clear_messages(session_id: str) -> None:
    with connect() as connection:
        connection.execute("DELETE FROM public.chat_messages WHERE session_id = %s", (session_id,))
        connection.execute(
            "UPDATE public.chat_sessions SET last_message = NULL, updated_at = %s WHERE id = %s",
            (now(), session_id),
        )


def list_messages(session_id: str) -> List[Dict[str, Any]]:
    with connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            "SELECT * FROM public.chat_messages WHERE session_id = %s ORDER BY created_at, id",
            (session_id,),
        )
        return [_message(row) for row in cursor]


def add_message(
    session_id: str,
    role: str,
    type_: str,
    content: Optional[str] = None,
    payload: Any = None,
    message_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    moment = created_at or now()
    mid = message_id or f"msg_{uuid.uuid4().hex}"
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO public.chat_messages
                (id, session_id, role, type, content, payload, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (mid, session_id, role, type_, content, Jsonb(payload) if payload is not None else None, moment),
        )
    return {
        "id": mid,
        "sessionId": session_id,
        "role": role,
        "type": type_,
        "content": content,
        "payload": payload,
        "createdAt": iso(moment),
    }


def touch_session(
    session_id: str,
    *,
    title: Optional[str] = None,
    case_id: Optional[str] = None,
    last_message: Optional[str] = None,
) -> None:
    fields = ["updated_at = %s"]
    values: List[Any] = [now()]
    if title is not None:
        fields.append("title = %s")
        values.append(title)
    if case_id is not None:
        fields.append("case_id = %s")
        values.append(case_id)
    if last_message is not None:
        fields.append("last_message = %s")
        values.append(last_message)
    values.append(session_id)
    with connect() as connection:
        connection.execute(
            f"UPDATE public.chat_sessions SET {', '.join(fields)} WHERE id = %s", values
        )

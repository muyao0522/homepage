# -*- coding: utf-8 -*-
"""把对话产生的拜访同步到 PostgreSQL（经历史接口 8790 的 /api/sync/visit）。

- 数据库是基准：同步成功才算落库；
- 同步失败不阻塞对话，只在日志里报错，并在返回结果里带上错误信息；
- 版本号默认 `chat_YYYY-MM-DD`，可用 CHAT_JUDGE_VERSION 覆盖。
"""
from __future__ import annotations

import logging
import os
from datetime import date
from typing import Any

import httpx

logger = logging.getLogger("chat.pg_sync")

SYNC_URL = os.getenv("PG_SYNC_URL", "http://127.0.0.1:8790/api/sync/visit")
JUDGE_VERSION = os.getenv("CHAT_JUDGE_VERSION", "").strip()


def sync_visit(
    case_id: str,
    display_name: str,
    customer: str,
    event: dict[str, Any],
    snapshot: dict[str, Any],
) -> dict[str, Any] | None:
    payload = {
        "case_id": case_id,
        "display_name": display_name,
        "customer": customer,
        "event": event,
        "snapshot": snapshot,
        "judge_version": JUDGE_VERSION or f"chat_{date.today().isoformat()}",
    }
    try:
        response = httpx.post(SYNC_URL, json=payload, timeout=10)
        response.raise_for_status()
        body = response.json()
    except Exception as error:  # noqa: BLE001
        logger.warning("同步数据库失败（%s）：%s", case_id, error)
        return None
    if not body.get("ok"):
        logger.warning("同步数据库被拒绝（%s）：%s", case_id, body)
        return None
    return body.get("data")

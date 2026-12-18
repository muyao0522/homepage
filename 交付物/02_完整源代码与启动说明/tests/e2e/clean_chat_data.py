# -*- coding: utf-8 -*-
"""清理对话测试数据：SQLite 的全部会话/商机 + PostgreSQL 的全部 custom_db_ 商机。

用途：每轮回放都会新建一个会话和一个商机，跑多了前端会堆一大堆。
回放前先跑一次，或回放后清理：

    python tests/e2e/clean_chat_data.py
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import psycopg

REPO = Path(__file__).resolve().parents[2]
SQLITE = REPO / "前端" / "商机顾问系统_20261201" / "backend" / "data" / "chat.db"
PG = {
    "host": os.getenv("PGHOST", "127.0.0.1"),
    "port": int(os.getenv("PGPORT", "5432")),
    "user": os.getenv("PGUSER", "postgres"),
    "password": os.getenv("PGPASSWORD", "postgres"),
    "dbname": os.getenv("PGDATABASE", "sales_agent_dev"),
}


def clean_sqlite() -> None:
    if not SQLITE.is_file():
        print("SQLite：没有 chat.db，跳过")
        return
    connection = sqlite3.connect(SQLITE)
    try:
        counts = {}
        for table in ("messages", "sessions", "outcomes", "snapshots", "visits", "opportunities"):
            counts[table] = connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            connection.execute(f"DELETE FROM {table}")
        connection.commit()
    finally:
        connection.close()
    print(f"SQLite：已清空 {counts}")


def clean_postgres() -> None:
    with psycopg.connect(**PG) as connection:
        cases = [
            row[0]
            for row in connection.execute(
                "SELECT case_id FROM public.opportunities WHERE case_id LIKE 'custom_db_%'"
            ).fetchall()
        ]
        for case_id in cases:
            connection.execute(
                """
                DELETE FROM public.strategy_reports WHERE prediction_id IN (
                    SELECT prediction_id FROM public.outcome_predictions
                    WHERE snapshot_id IN (
                        SELECT snapshot_id FROM public.risk_snapshots WHERE case_id = %s
                    )
                )
                """,
                (case_id,),
            )
            connection.execute(
                """
                DELETE FROM public.outcome_predictions WHERE snapshot_id IN (
                    SELECT snapshot_id FROM public.risk_snapshots WHERE case_id = %s
                )
                """,
                (case_id,),
            )
            connection.execute("DELETE FROM public.risk_snapshots WHERE case_id = %s", (case_id,))
            connection.execute("DELETE FROM public.opportunity_events WHERE case_id = %s", (case_id,))
            connection.execute("DELETE FROM public.opportunities WHERE case_id = %s", (case_id,))
        remaining = connection.execute("SELECT count(*) FROM public.opportunities").fetchone()[0]
    print(f"PostgreSQL：删除 {len(cases)} 个对话商机，剩余 {remaining} 个商机")


if __name__ == "__main__":
    clean_sqlite()
    clean_postgres()

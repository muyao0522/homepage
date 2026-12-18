# -*- coding: utf-8 -*-
"""检查之前全链测试是否把数据正确写进了数据库：
① 库级全链 → PostgreSQL（sales_agent_test / sales_agent_dev）
② 对话全链 → 对话后端 SQLite（chat.db）

用法：python tests/e2e/check_db_sync.py
"""
from __future__ import annotations

import json
import os
import sqlite3
import urllib.request
from pathlib import Path

import psycopg

REPO = Path(__file__).resolve().parents[2]
SQLITE = REPO / "前端" / "商机顾问系统_20261201" / "backend" / "data" / "chat.db"
PG = {
    "host": os.getenv("PGHOST", "127.0.0.1"),
    "port": int(os.getenv("PGPORT", "5432")),
    "user": os.getenv("PGUSER", "postgres"),
    "password": os.getenv("PGPASSWORD", "postgres"),
    "connect_timeout": 5,
}
TABLES = ("opportunities", "opportunity_events", "risk_snapshots", "outcome_predictions", "strategy_reports")


def pg_database(name: str) -> dict:
    try:
        with psycopg.connect(**dict(PG, dbname=name)) as connection:
            counts = {
                table: connection.execute(f"SELECT count(*) FROM public.{table}").fetchone()[0]
                for table in TABLES
            }
            per_case = connection.execute(
                """
                SELECT e.case_id, count(DISTINCT e.seq) AS events,
                       count(DISTINCT r.snapshot_id) AS snapshots,
                       count(DISTINCT p.prediction_id) AS predictions,
                       count(DISTINCT s.strategy_id) AS strategies
                FROM public.opportunity_events e
                LEFT JOIN public.risk_snapshots r USING (case_id, seq)
                LEFT JOIN public.outcome_predictions p USING (snapshot_id)
                LEFT JOIN public.strategy_reports s USING (prediction_id)
                GROUP BY e.case_id ORDER BY e.case_id
                """
            ).fetchall()
            latest = connection.execute(
                "SELECT max(created_at) FROM public.risk_snapshots"
            ).fetchone()[0]
            has_version = connection.execute(
                """
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'risk_snapshots'
                  AND column_name = 'judge_version'
                """
            ).fetchone()
            versions = (
                connection.execute(
                    """
                    SELECT case_id, judge_version, count(*)
                    FROM public.risk_snapshots
                    GROUP BY case_id, judge_version
                    ORDER BY case_id, judge_version
                    """
                ).fetchall()
                if has_version
                else []
            )
            # 缺快照的事件 + 缺预测/策略的快照
            missing = connection.execute(
                """
                SELECT e.case_id, e.seq FROM public.opportunity_events e
                LEFT JOIN public.risk_snapshots r USING (case_id, seq)
                WHERE r.snapshot_id IS NULL
                UNION
                SELECT r.case_id, r.seq FROM public.risk_snapshots r
                LEFT JOIN public.outcome_predictions p USING (snapshot_id)
                LEFT JOIN public.strategy_reports s USING (prediction_id)
                WHERE p.prediction_id IS NULL OR s.strategy_id IS NULL
                ORDER BY 1, 2
                """
            ).fetchall()
        return {"ok": True, "counts": counts, "per_case": per_case, "latest": latest,
                "missing": missing, "versions": versions}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def sqlite_report() -> list[dict]:
    if not SQLITE.is_file():
        return []
    connection = sqlite3.connect(SQLITE)
    connection.row_factory = sqlite3.Row
    cases = connection.execute("SELECT case_id, display_name, created_at FROM opportunities ORDER BY created_at").fetchall()
    out = []
    for case in cases:
        case_id = case["case_id"]
        row = {
            "case_id": case_id,
            "created_at": case["created_at"],
            "visits": connection.execute("SELECT count(*) FROM visits WHERE case_id = ?", (case_id,)).fetchone()[0],
            "snapshots": connection.execute("SELECT count(*) FROM snapshots WHERE case_id = ?", (case_id,)).fetchone()[0],
            "outcomes": connection.execute("SELECT count(*) FROM outcomes WHERE case_id = ?", (case_id,)).fetchone()[0],
            "sessions": connection.execute("SELECT count(*) FROM sessions WHERE case_id = ?", (case_id,)).fetchone()[0],
            "messages": connection.execute(
                "SELECT count(*) FROM messages WHERE session_id IN (SELECT id FROM sessions WHERE case_id = ?)",
                (case_id,),
            ).fetchone()[0],
            "missing_snapshot": connection.execute(
                "SELECT count(*) FROM visits v WHERE v.case_id = ? AND NOT EXISTS "
                "(SELECT 1 FROM snapshots s WHERE s.case_id = v.case_id AND s.seq = v.seq)",
                (case_id,),
            ).fetchone()[0],
            "missing_outcome": connection.execute(
                "SELECT count(*) FROM snapshots s WHERE s.case_id = ? AND NOT EXISTS "
                "(SELECT 1 FROM outcomes o WHERE o.case_id = s.case_id AND o.seq = s.seq)",
                (case_id,),
            ).fetchone()[0],
        }
        out.append(dict(row))
    connection.close()
    return out


def chat_api_counts(case_id: str) -> dict:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:8788/api/chat/cases/{case_id}/snapshots", timeout=10) as r:
            snapshots = json.loads(r.read().decode("utf-8")).get("snapshots", [])
        with urllib.request.urlopen(f"http://127.0.0.1:8788/api/chat/cases/{case_id}/outcomes", timeout=10) as r:
            outcomes = json.loads(r.read().decode("utf-8")).get("outcomes", [])
        return {"api_snapshots": len(snapshots), "api_outcomes": len(outcomes)}
    except Exception as exc:  # noqa: BLE001
        return {"api_error": f"{type(exc).__name__}: {exc}"}


def main() -> None:
    print("=" * 78)
    print("① PostgreSQL：库级全链")
    print("=" * 78)
    for name in ("sales_agent_test", "sales_agent_dev"):
        report = pg_database(name)
        if not report["ok"]:
            print(f"\n[{name}] {report['error']}")
            continue
        print(f"\n[{name}] 行数：{report['counts']}")
        print(f"         最新写入：{report['latest']}")
        for row in report["per_case"]:
            print(f"         {row[0]}: events={row[1]} snapshots={row[2]} predictions={row[3]} strategies={row[4]}")
        if report["versions"]:
            by_case: dict[str, dict[str, int]] = {}
            for case_id, version, count in report["versions"]:
                by_case.setdefault(case_id, {})[version] = count
            for case_id, versions in by_case.items():
                print(f"         {case_id} 版本：{json.dumps(versions, ensure_ascii=False)}")
        print(f"         缺行（事件缺快照/预测/策略）：{len(report['missing'])} 条 {report['missing'][:5]}")

    print()
    print("=" * 78)
    print("② SQLite：对话全链（chat.db）")
    print("=" * 78)
    rows = sqlite_report()
    if not rows:
        print("没有找到 chat.db 或没有商机")
    for row in rows:
        api = chat_api_counts(row["case_id"]) if row["snapshots"] else {}
        print(
            f"{row['case_id']:26s} visits={row['visits']:3d} snapshots={row['snapshots']:3d} "
            f"outcomes={row['outcomes']:3d} messages={row['messages']:3d} "
            f"缺快照={row['missing_snapshot']} 缺结局={row['missing_outcome']} "
            f"API={api.get('api_snapshots', '-')}/{api.get('api_outcomes', '-')} "
            f"({row['created_at']})"
        )


if __name__ == "__main__":
    main()

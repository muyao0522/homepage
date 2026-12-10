# -*- coding: utf-8 -*-
"""本地联调助手（**不是**交付包的一部分，只为本机免交互启动而加）。

交付包原有的 `python -m database.import_opportunities` / `database.history_api`
都需要在终端手动输入 PostgreSQL 密码。这里用环境变量提供密码，并显式把
Agent A / Agent B 指到本仓库的实现。

用法：

    set PGPASSWORD=postgres
    python local_dev.py init        # 建表 + 导入 8 个内置案例（含风险/结局/策略）
    python local_dev.py serve       # 启动历史查询接口 8790（可选 --agent-a-url）

环境变量：

    PGHOST / PGPORT / PGUSER / PGPASSWORD / PGDATABASE   默认 127.0.0.1:5432 postgres/postgres/sales_agent_dev
    AGENT_A_DIR                                          默认 ../agentA
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date
from functools import partial
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import unquote, urlparse

import psycopg

HERE = Path(__file__).resolve().parent                 # 数据库/
DELIVERY = HERE / "ai-sales-agent-codex-team-delivery"
AGENT_A_DIR = Path(os.getenv("AGENT_A_DIR", str(HERE.parent / "agentA"))).resolve()
AGENT_B_SRC = HERE.parent / "agentB" / "agentb" / "src"

# 先让 Agent B 用本仓库的实现，再让交付包的 database 包可导入
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(AGENT_B_SRC))
sys.path.insert(0, str(DELIVERY))

DB_CONFIG = {
    "host": os.getenv("PGHOST", "127.0.0.1"),
    "port": int(os.getenv("PGPORT", "5432")),
    "user": os.getenv("PGUSER", "postgres"),
    "password": os.getenv("PGPASSWORD", "postgres"),
    "dbname": os.getenv("PGDATABASE", "sales_agent_dev"),
    "connect_timeout": 5,
}


def connect():
    return psycopg.connect(**DB_CONFIG)


def init_database(with_import: bool = True) -> dict:
    """执行 5 个建表脚本，并把 8 个内置案例的历史分析回填进库。"""
    from database import import_opportunities as importer

    with connect() as connection:
        for script in sorted((DELIVERY / "database").glob("00*.sql")):
            connection.execute(script.read_text(encoding="utf-8"))
        if not with_import:
            return {}
        return importer.import_built_in(connection, AGENT_A_DIR)


def serve(port: int = 8790, agent_a_url: str | None = None, outcome_mode: str = "rule") -> None:
    """复用交付包的 HistoryHandler，并额外挂一个对话同步入口。"""
    from database import history_api

    import versioned_storage

    class LocalHistoryHandler(history_api.HistoryHandler):
        """在交付包 handler 上补两个接口：对话落库、整案读取。"""

        def do_GET(self):  # noqa: N802
            path = urlparse(self.path).path
            bundle = re.fullmatch(r"/api/cases/([^/]+)/bundle", path)
            if bundle:
                self.get_bundle(unquote(bundle.group(1)))
                return
            super().do_GET()

        def get_bundle(self, case_id: str) -> None:
            from database.analysis_storage import list_events

            try:
                with connect() as connection:
                    events = list_events(connection, case_id)
                    analyses = connection.execute(
                        """
                        SELECT DISTINCT ON (r.seq) r.seq, r.snapshot, s.report
                        FROM public.risk_snapshots AS r
                        JOIN public.outcome_predictions AS p USING (snapshot_id)
                        JOIN public.strategy_reports AS s USING (prediction_id)
                        WHERE r.case_id = %s
                        ORDER BY r.seq, s.strategy_id DESC
                        """,
                        (case_id,),
                    ).fetchall()
            except psycopg.Error as error:
                self.log_error("Bundle query failed: %s", error)
                self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "DATABASE_ERROR", "暂时无法查询该商机")
                return
            self.send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "data": {
                        "case_id": case_id,
                        "features": events,
                        "analyses": [
                            {"seq": row[0], "snapshot": row[1], "report": row[2]} for row in analyses
                        ],
                    },
                },
            )

        def do_POST(self):  # noqa: N802
            if urlparse(self.path).path == "/api/sync/visit":
                self.sync_visit()
                return
            super().do_POST()

        def sync_visit(self) -> None:
            try:
                payload = self.read_json_body()
                event = payload["event"]
                snapshot = payload["snapshot"]
                case_id = payload["case_id"]
                display_name = payload.get("display_name") or case_id
                customer = payload.get("customer") or ""
                judge_version = payload.get("judge_version") or f"chat_{date.today().isoformat()}"
            except (KeyError, ValueError, json.JSONDecodeError) as error:
                self.send_error_json(HTTPStatus.BAD_REQUEST, "INVALID_PAYLOAD", str(error)[:200])
                return

            try:
                from agent_b.strategy_agent import generate_prediction_strategy_report

                report = generate_prediction_strategy_report(snapshot)
                with connect() as connection:
                    connection.execute(
                        """
                        INSERT INTO public.opportunities (case_id, display_name, customer)
                        VALUES (%s, %s, %s) ON CONFLICT (case_id) DO NOTHING
                        """,
                        (case_id, display_name, customer),
                    )
                    saved = versioned_storage.save_analysis(
                        connection, event, snapshot, report, judge_version
                    )
            except Exception as error:  # noqa: BLE001
                self.log_error("sync visit failed: %s", error)
                self.send_error_json(HTTPStatus.BAD_REQUEST, "SYNC_FAILED", str(error)[:200])
                return
            self.send_json(
                HTTPStatus.CREATED,
                {"ok": True, "data": {**saved, "judge_version": judge_version}},
            )

    os.environ["OUTCOME_MODE"] = outcome_mode
    os.environ["OUTCOME_ALLOW_RULE_FALLBACK"] = "0"
    os.environ["STRATEGY_USE_LLM"] = "0"
    if outcome_mode == "hybrid":
        from agent_b.outcome_agent import VERSION  # noqa: F401

        if not os.getenv("LLM_API_KEY", "").strip():
            raise SystemExit("hybrid 模式需要 LLM_API_KEY")

    server = ThreadingHTTPServer(("127.0.0.1", port), LocalHistoryHandler)
    server.agent_a_url = agent_a_url
    server.visit_lock = Lock()
    server.connect_database = connect
    if agent_a_url and os.getenv("SKIP_AGENT_A_RESTORE", "").strip() != "1":
        from database.visit_workflow import restore_agent_a_history

        restored = restore_agent_a_history(connect, agent_a_url)
        for case_id, span in restored.items():
            print(f"已恢复 {case_id} 第 {span[0]} 至 {span[1]} 条", flush=True)
    print(f"历史查询接口 http://127.0.0.1:{port}/api/cases/case_06/analysis?seq=1", flush=True)
    server.serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="建表并导入内置案例")
    init.add_argument("--skip-import", action="store_true")

    serve_cmd = sub.add_parser("serve", help="启动历史查询接口")
    serve_cmd.add_argument("--port", type=int, default=8790)
    serve_cmd.add_argument("--agent-a-url", default=os.getenv("AGENT_A_URL"))
    serve_cmd.add_argument("--outcome-mode", choices=("rule", "hybrid"), default="rule")

    args = parser.parse_args()
    if args.command == "init":
        counts = {} if args.skip_import else init_database(with_import=True)
        print(json.dumps(counts, ensure_ascii=False, indent=2))
    else:
        serve(args.port, args.agent_a_url, args.outcome_mode)


if __name__ == "__main__":
    main()

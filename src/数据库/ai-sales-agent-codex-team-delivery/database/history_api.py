"""本机联调用的历史分析查询接口。"""

import argparse
import json
import os
import re
import threading
from functools import partial
from getpass import getpass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from urllib.parse import parse_qs, unquote, urlsplit

import psycopg
from jsonschema import ValidationError

from database.analysis_storage import list_events, load_latest_analysis
from database.opportunity_storage import (
    create_opportunity,
    delete_opportunity,
    list_opportunities,
    opportunity_visit,
    update_opportunity,
)
from database.visit_edit import delete_visit, update_visit
from database.plan_storage import (
    create_plan,
    delete_plan,
    ensure_schema as ensure_plan_schema,
    list_plans,
    update_plan,
)
from database.visit_workflow import VisitAnalysisError, analyze_saved_visit, submit_visit


class HistoryHandler(BaseHTTPRequestHandler):
    def read_json_body(self):
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= 262_144:
            raise ValueError("请求必须包含不超过 256 KiB 的 JSON")
        return json.loads(self.rfile.read(size))

    def post_opportunity(self):
        try:
            payload = self.read_json_body()
            with self.server.connect_database() as connection:
                created = create_opportunity(connection, payload)
        except ValidationError as error:
            self.send_error_json(HTTPStatus.BAD_REQUEST, "INVALID_EVENT", f"首条跟进校验失败：{error.json_path}")
            return
        except ValueError as error:
            self.send_error_json(HTTPStatus.BAD_REQUEST, "INVALID_OPPORTUNITY", str(error))
            return
        except psycopg.Error:
            self.log_error("Opportunity storage failed")
            self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "DATABASE_ERROR", "暂时无法保存商机")
            return
        if getattr(self.server, "agent_a_url", None):
            try:
                self.analyze_opportunity(created["case_id"])
                created["analysis_status"] = "complete"
            except (VisitAnalysisError, ValueError, psycopg.Error):
                self.log_error("First visit saved; analysis still pending")
        self.send_json(HTTPStatus.CREATED, {"ok": True, "data": created})

    def analyze_opportunity(self, case_id, seq=1):
        with self.server.visit_lock:
            with self.server.connect_database() as connection:
                event = opportunity_visit(connection, case_id, seq)
            if event is None:
                raise ValueError("找不到这条已保存的拜访")
            return analyze_saved_visit(
                self.server.connect_database, self.server.agent_a_url, event, register=seq == 1,
            )

    def post_opportunity_analysis(self, case_id, query):
        if not getattr(self.server, "agent_a_url", None):
            self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "ANALYSIS_UNAVAILABLE", "Agent A 尚未连接")
            return
        try:
            seqs = parse_qs(query, keep_blank_values=True).get("seq", ["1"])
            if len(seqs) != 1 or not re.fullmatch(r"[0-9]{1,10}", seqs[0]):
                raise ValueError("seq 必须是正整数")
            seq = int(seqs[0])
            if not 1 <= seq <= 2_147_483_647:
                raise ValueError("seq 超出允许范围")
            analysis = self.analyze_opportunity(case_id, seq)
        except VisitAnalysisError as error:
            self.send_error_json(HTTPStatus.BAD_GATEWAY, "ANALYSIS_INCOMPLETE", str(error))
            return
        except ValueError as error:
            self.send_error_json(HTTPStatus.BAD_REQUEST, "INVALID_OPPORTUNITY", str(error))
            return
        except psycopg.Error:
            self.log_error("Opportunity analysis storage failed")
            self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "DATABASE_ERROR", "暂时无法保存分析")
            return
        self.send_json(HTTPStatus.OK, {"ok": True, "data": analysis})

    def do_POST(self):
        request = urlsplit(self.path)
        path = request.path
        if path == "/api/opportunities":
            self.post_opportunity()
            return
        if path == "/api/plans":
            try:
                body = self.read_json_body()
                with self.server.connect_database() as connection:
                    ensure_plan_schema(connection)
                    plan = create_plan(connection, body)
            except ValueError as error:
                self.send_error_json(HTTPStatus.BAD_REQUEST, "INVALID_PLAN", str(error))
                return
            except psycopg.Error:
                self.log_error("Plan storage failed")
                self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "DATABASE_ERROR", "暂时无法保存计划")
                return
            self.send_json(HTTPStatus.CREATED, {"ok": True, "data": plan})
            return
        reanalyze = re.fullmatch(r"/api/cases/([^/]+)/reanalyze", path)
        if reanalyze:
            if not getattr(self.server, "agent_a_url", None):
                self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "ANALYSIS_UNAVAILABLE", "Agent A 尚未连接")
                return
            case_id = unquote(reanalyze.group(1))
            self.start_reanalysis(case_id)
            self.send_json(HTTPStatus.ACCEPTED, {"ok": True, "data": {"case_id": case_id, "status": "running"}})
            return
        opportunity = re.fullmatch(r"/api/opportunities/([^/]+)/analysis", path)
        if opportunity:
            self.post_opportunity_analysis(unquote(opportunity.group(1)), request.query)
            return
        match = re.fullmatch(r"/api/cases/([^/]+)/visits", path)
        if match is None or not getattr(self.server, "agent_a_url", None):
            self.send_error_json(HTTPStatus.NOT_FOUND, "NOT_FOUND", "新增跟进接口未启用")
            return
        try:
            event = self.read_json_body()
            with self.server.visit_lock:
                analysis = submit_visit(
                    self.server.connect_database, self.server.agent_a_url,
                    unquote(match.group(1)), event,
                )
        except ValidationError as error:
            self.send_error_json(HTTPStatus.BAD_REQUEST, "INVALID_EVENT", f"跟进字段校验失败：{error.json_path}")
            return
        except ValueError as error:
            self.send_error_json(HTTPStatus.BAD_REQUEST, "INVALID_EVENT", str(error))
            return
        except VisitAnalysisError as error:
            self.send_json(HTTPStatus.BAD_GATEWAY, {
                "ok": False, "event_saved": True,
                "error": {"code": "ANALYSIS_INCOMPLETE", "message": str(error)},
            })
            return
        except psycopg.Error:
            self.log_error("Visit storage failed")
            self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "DATABASE_ERROR", "暂时无法保存分析")
            return
        self.send_json(HTTPStatus.OK, {"ok": True, "data": analysis})

    def start_reanalysis(self, case_id):
        server = self.server
        lock = getattr(server, "reanalysis_lock", None)
        if lock is None:
            server.reanalysis = {}
            server.reanalysis_lock = threading.Lock()
            lock = server.reanalysis_lock
        with lock:
            status = server.reanalysis.setdefault(case_id, {"status": "idle"})
            if status.get("status") == "running":
                return status
            status.clear()
            status.update({"status": "running", "done": 0, "total": 0})

        def run():
            try:
                from database.reanalysis import replay_case

                def progress(done, total):
                    with lock:
                        status.update({"done": done, "total": total})

                replay_case(server.connect_database, server.agent_a_url, case_id, progress)
                with lock:
                    status.update({"status": "complete"})
            except Exception as exc:  # noqa: BLE001
                with lock:
                    status.update({"status": "error", "error": str(exc)[:300]})

        threading.Thread(target=run, daemon=True).start()
        return status

    def do_PATCH(self):
        request = urlsplit(self.path)
        opportunity = re.fullmatch(r"/api/opportunities/([^/]+)", request.path)
        visit = re.fullmatch(r"/api/cases/([^/]+)/visits/([0-9]+)", request.path)
        plan = re.fullmatch(r"/api/plans/([^/]+)", request.path)
        if opportunity is None and visit is None and plan is None:
            self.send_error_json(HTTPStatus.NOT_FOUND, "NOT_FOUND", "接口不存在")
            return
        try:
            body = self.read_json_body()
            with self.server.connect_database() as connection:
                if opportunity is not None:
                    result = update_opportunity(connection, unquote(opportunity.group(1)), body)
                elif plan is not None:
                    ensure_plan_schema(connection)
                    result = update_plan(connection, unquote(plan.group(1)), body)
                else:
                    result = update_visit(
                        connection, unquote(visit.group(1)), int(visit.group(2)), body,
                    )
        except ValueError as error:
            self.send_error_json(HTTPStatus.BAD_REQUEST, "INVALID_REQUEST", str(error))
            return
        except psycopg.Error:
            self.log_error("Update failed")
            self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "DATABASE_ERROR", "暂时无法更新")
            return
        if visit is not None:
            self.start_reanalysis(unquote(visit.group(1)))
            result["analysis_status"] = "reanalyzing"
        self.send_json(HTTPStatus.OK, {"ok": True, "data": result})

    def do_DELETE(self):
        request = urlsplit(self.path)
        opportunity = re.fullmatch(r"/api/opportunities/([^/]+)", request.path)
        visit = re.fullmatch(r"/api/cases/([^/]+)/visits/([0-9]+)", request.path)
        plan = re.fullmatch(r"/api/plans/([^/]+)", request.path)
        if opportunity is None and visit is None and plan is None:
            self.send_error_json(HTTPStatus.NOT_FOUND, "NOT_FOUND", "接口不存在")
            return
        try:
            with self.server.connect_database() as connection:
                if opportunity is not None:
                    result = delete_opportunity(connection, unquote(opportunity.group(1)))
                elif plan is not None:
                    ensure_plan_schema(connection)
                    result = delete_plan(connection, unquote(plan.group(1)))
                else:
                    result = delete_visit(
                        connection, unquote(visit.group(1)), int(visit.group(2)),
                    )
        except ValueError as error:
            self.send_error_json(HTTPStatus.BAD_REQUEST, "INVALID_REQUEST", str(error))
            return
        except psycopg.Error:
            self.log_error("Delete failed")
            self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "DATABASE_ERROR", "暂时无法删除")
            return
        if visit is not None:
            if result.get("remaining", 1) > 0:
                self.start_reanalysis(unquote(visit.group(1)))
                result["analysis_status"] = "reanalyzing"
            else:
                result["analysis_status"] = "empty"
        self.send_json(HTTPStatus.OK, {"ok": True, "data": result})

    def do_GET(self):
        request = urlsplit(self.path)
        if request.path == "/api/opportunities":
            try:
                with self.server.connect_database() as connection:
                    opportunities = list_opportunities(connection)
            except psycopg.Error:
                self.log_error("Opportunity list query failed")
                self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "DATABASE_ERROR", "暂时无法查询商机")
                return
            self.send_json(HTTPStatus.OK, {"ok": True, "data": opportunities})
            return
        if request.path == "/api/plans":
            try:
                with self.server.connect_database() as connection:
                    ensure_plan_schema(connection)
                    plans = list_plans(connection)
            except psycopg.Error:
                self.log_error("Plan list query failed")
                self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "DATABASE_ERROR", "暂时无法查询计划")
                return
            self.send_json(HTTPStatus.OK, {"ok": True, "data": plans})
            return
        visits = re.fullmatch(r"/api/cases/([^/]+)/visits", request.path)
        if visits:
            try:
                with self.server.connect_database() as connection:
                    events = list_events(connection, unquote(visits.group(1)))
            except psycopg.Error:
                self.log_error("Visit history query failed")
                self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "DATABASE_ERROR", "暂时无法查询跟进")
                return
            self.send_json(HTTPStatus.OK, {"ok": True, "data": events})
            return
        reanalysis = re.fullmatch(r"/api/cases/([^/]+)/reanalysis", request.path)
        if reanalysis:
            case_id = unquote(reanalysis.group(1))
            lock = getattr(self.server, "reanalysis_lock", None)
            if lock is None:
                data = {"status": "idle"}
            else:
                with lock:
                    data = dict(self.server.reanalysis.get(case_id, {"status": "idle"}))
            self.send_json(HTTPStatus.OK, {"ok": True, "data": data})
            return
        match = re.fullmatch(r"/api/cases/([^/]+)/analysis", request.path)
        if match is None:
            self.send_error_json(HTTPStatus.NOT_FOUND, "NOT_FOUND", "接口不存在")
            return

        case_id = unquote(match.group(1))
        seqs = parse_qs(request.query, keep_blank_values=True).get("seq", [])
        if len(seqs) != 1 or not re.fullmatch(r"[0-9]{1,10}", seqs[0]):
            self.send_error_json(HTTPStatus.BAD_REQUEST, "INVALID_SEQ", "seq 必须是正整数")
            return
        seq = int(seqs[0])
        if not 1 <= seq <= 2_147_483_647:
            self.send_error_json(HTTPStatus.BAD_REQUEST, "INVALID_SEQ", "seq 超出允许范围")
            return

        try:
            with self.server.connect_database() as connection:
                analysis = load_latest_analysis(connection, case_id, seq)
        except psycopg.Error:
            self.log_error("History query failed")
            self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "DATABASE_ERROR", "暂时无法查询分析结果")
            return

        if analysis is None:
            self.send_error_json(HTTPStatus.NOT_FOUND, "ANALYSIS_NOT_FOUND", "该跟进暂无完整分析")
            return
        self.send_json(HTTPStatus.OK, {"ok": True, "data": analysis})

    def send_error_json(self, status, code, message):
        self.send_json(status, {"ok": False, "error": {"code": code, "message": message}})

    def send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            self.close_connection = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--agent-a-url", help="启用新增跟进试跑，使用此 Agent A 地址")
    parser.add_argument(
        "--outcome-mode", choices=("rule", "hybrid"), default="rule",
        help="新增跟进的结局预测模式。hybrid 使用规则参考分和大模型",
    )
    args = parser.parse_args()
    if args.outcome_mode == "hybrid" and not args.agent_a_url:
        parser.error("--outcome-mode hybrid 需要同时提供 --agent-a-url")
    if args.agent_a_url:
        os.environ["OUTCOME_MODE"] = args.outcome_mode
        os.environ["OUTCOME_ALLOW_RULE_FALLBACK"] = "0"
        # 本轮只验证大模型结局预测，策略继续用本地模板。
        os.environ["STRATEGY_USE_LLM"] = "0"
        if args.outcome_mode == "hybrid":
            # 导入现有 Agent B 配置，允许它加载本机 .env。
            from agent_b.outcome_agent import VERSION

            if not os.getenv("LLM_API_KEY", "").strip():
                parser.exit(1, "Agent B 缺少 LLM_API_KEY，请检查本机 .env。\n")
    with ThreadingHTTPServer(("127.0.0.1", args.port), HistoryHandler) as server:
        server.agent_a_url = args.agent_a_url
        server.visit_lock = Lock()
        password = getpass("PostgreSQL postgres 用户密码：")
        server.connect_database = partial(
            psycopg.connect,
            host="localhost", port=5432, dbname="sales_agent_dev", user="postgres",
            password=password, connect_timeout=5,
        )
        try:
            with server.connect_database():
                pass
        except psycopg.Error as error:
            detail = str(error).strip()
            if password:
                detail = detail.replace(password, "[已隐藏]")
            parser.exit(1, f"无法连接 sales_agent_dev。PostgreSQL 返回：\n{detail}\n")
        if args.agent_a_url:
            from database.visit_workflow import restore_agent_a_history

            try:
                restored = restore_agent_a_history(server.connect_database, args.agent_a_url)
            except VisitAnalysisError as error:
                parser.exit(1, f"Agent A 跟进恢复失败：{error}\n")
            except psycopg.Error:
                parser.exit(1, "无法读取或保存恢复所需的数据库记录。\n")
            for case_id, (first, last) in restored.items():
                print(f"已恢复 Agent A 跟进：{case_id} 第 {first} 至 {last} 条", flush=True)
        print(f"历史查询接口 http://127.0.0.1:{server.server_port}/api/cases/case_06/analysis?seq=1", flush=True)
        if args.outcome_mode == "hybrid":
            print(f"Agent B v{VERSION}：结局 hybrid，策略模板", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

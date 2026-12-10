# -*- coding: utf-8 -*-
"""HTTP 服务：给前端调用的风险诊断接口（零第三方依赖）。

启动：python -m app.api_server --port 8787
文档：docs/06_前后端接口规范.md
"""
from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import model_config  # noqa: E402
from src.service import ApiError, RiskService  # noqa: E402

# 产品只处理用户输入：不再加载内置 8 个案例，商机一律来自数据库（custom_db_）
SERVICE = RiskService([])
CASE_WRITE_LOCK = Lock()   # 数据层会串行建单/追加，这里保证同一进程内状态一致
API_VERSION = "api_v1"

# 进程启动时加载已保存的模型配置（前端设置页写入的 Key 对 A/B 同时生效）
_STORED_CONFIG = model_config.load()
model_config.apply_env(_STORED_CONFIG)


def _q1(qs: Dict[str, list]) -> Dict[str, Optional[str]]:
    return {k: (v[0] if v else None) for k, v in qs.items()}


class Handler(BaseHTTPRequestHandler):
    server_version = "SaleAgentAPI/1.0"

    def log_message(self, fmt, *args):  # 静默，避免刷屏
        return

    # ---------------------------------------------------------------- 基础
    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj: Any, status: int = 200) -> None:
        payload = {"api_version": API_VERSION, **obj} if isinstance(obj, dict) else obj
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _error(self, err: ApiError) -> None:
        self._json({"error": {"code": err.code, "message": err.message, "details": err.details}}, err.status)

    # ---------------------------------------------------------------- 路由
    def do_OPTIONS(self):  # noqa: N802
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):  # noqa: N802
        try:
            u = urlparse(self.path)
            parts = [unquote(p) for p in u.path.strip("/").split("/") if p]
            q = _q1(parse_qs(u.query))

            if parts == ["api", "health"]:
                self._json(SERVICE.health())
                return
            if parts == ["api", "models", "providers"]:
                self._json(model_config.providers())
                return
            if parts == ["api", "models", "active"]:
                cfg = model_config.load()
                if not cfg:
                    self._json({"error": {"code": "MODEL_NOT_CONFIGURED", "message": "尚未配置模型"}}, 404)
                    return
                self._json(model_config.public(cfg))
                return
            if parts == ["api", "cases"]:
                self._json({"cases": SERVICE.list_cases()})
                return
            if len(parts) >= 3 and parts[:2] == ["api", "cases"]:
                case_id = parts[2]
                rest = parts[3:]
                if not rest:
                    self._json(SERVICE.get_case(case_id))
                    return
                if rest == ["snapshots"]:
                    seq = q.get("seq")
                    self._json(SERVICE.snapshot(case_id, int(seq) if seq else None))
                    return
                if rest == ["risks"]:
                    risk_type = q.get("type") or ""
                    upto = q.get("upto_seq")
                    self._json(SERVICE.risk_history(case_id, risk_type, int(upto) if upto else None))
                    return
                if rest == ["evidence"]:
                    upto = q.get("upto_seq")
                    self._json(SERVICE.evidence(case_id, int(upto) if upto else None,
                                                q.get("group"), q.get("q")))
                    return
                if rest == ["entities"]:
                    upto = q.get("upto_seq")
                    self._json(SERVICE.entities(case_id, int(upto) if upto else None, q.get("kind")))
                    return
                if rest == ["frames"]:
                    upto = q.get("upto_seq")
                    self._json(SERVICE.frames(case_id, int(upto) if upto else None, q.get("group")))
                    return
                if rest == ["export"]:
                    body = SERVICE.export(case_id).encode("utf-8")
                    self._send(200, body, "application/x-ndjson; charset=utf-8")
                    return
            self._json({"error": {"code": "NOT_FOUND", "message": "接口不存在", "details": {}}}, 404)
        except ApiError as err:
            self._error(err)
        except Exception as exc:  # 兜底，避免前端拿到空响应
            self._json({"error": {"code": "INTERNAL", "message": f"{type(exc).__name__}: {exc}", "details": {}}}, 500)

    def do_POST(self):  # noqa: N802
        try:
            u = urlparse(self.path)
            parts = [unquote(p) for p in u.path.strip("/").split("/") if p]
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError as exc:
                raise ApiError("INVALID_JSON", 400, f"请求体不是合法 JSON：{exc}") from exc

            if parts == ["api", "models", "test"]:
                try:
                    cfg = model_config.merge(body, model_config.load())
                except ValueError as exc:
                    raise ApiError("INVALID_MODEL_CONFIG", 422, str(exc)) from exc
                self._json(model_config.test_connection(cfg, body.get("apiKey")))
                return
            if parts == ["api", "cases"]:
                with CASE_WRITE_LOCK:
                    result = SERVICE.create_case(body)
                self._json(result, 201)
                return
            if len(parts) == 4 and parts[:2] == ["api", "cases"] and parts[3] == "frames":
                with CASE_WRITE_LOCK:
                    result = SERVICE.append_frame(parts[2], body)
                self._json(result)
                return
            self._json({"error": {"code": "NOT_FOUND", "message": "接口不存在", "details": {}}}, 404)
        except ApiError as err:
            self._error(err)
        except Exception as exc:
            self._json({"error": {"code": "INTERNAL", "message": f"{type(exc).__name__}: {exc}", "details": {}}}, 500)


    def do_DELETE(self):  # noqa: N802
        try:
            u = urlparse(self.path)
            parts = [unquote(p) for p in u.path.strip("/").split("/") if p]
            if len(parts) == 3 and parts[:2] == ["api", "cases"]:
                with CASE_WRITE_LOCK:
                    self._json(SERVICE.drop_case(parts[2]))
                return
            self._json({"error": {"code": "NOT_FOUND", "message": "接口不存在", "details": {}}}, 404)
        except ApiError as err:
            self._error(err)
        except Exception as exc:
            self._json({"error": {"code": "INTERNAL", "message": f"{type(exc).__name__}: {exc}", "details": {}}}, 500)

    def do_PUT(self):  # noqa: N802
        try:
            u = urlparse(self.path)
            parts = [unquote(p) for p in u.path.strip("/").split("/") if p]
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError as exc:
                raise ApiError("INVALID_JSON", 400, f"请求体不是合法 JSON：{exc}") from exc
            if parts == ["api", "models", "active"]:
                try:
                    cfg = model_config.merge(body, model_config.load())
                except ValueError as exc:
                    raise ApiError("INVALID_MODEL_CONFIG", 422, str(exc)) from exc
                saved = model_config.save(cfg)
                model_config.apply_env(saved)
                self._json(model_config.public(saved))
                return
            self._json({"error": {"code": "NOT_FOUND", "message": "接口不存在", "details": {}}}, 404)
        except ApiError as err:
            self._error(err)
        except Exception as exc:
            self._json({"error": {"code": "INTERNAL", "message": f"{type(exc).__name__}: {exc}", "details": {}}}, 500)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"风险诊断 API -> http://{args.host}:{args.port}/api/health  （案例 {len(SERVICE.cases)} 个）")
    srv.serve_forever()


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""对话后端配置：模型配置、数据库、下游服务地址。"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional


def repo_root() -> Path:
    env = os.getenv("SALE_AGENT_HOME", "").strip()
    if env:
        return Path(env)
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "runtime").is_dir() and (parent / "README.md").is_file():
            return parent
    return current.parents[3]


ROOT = repo_root()
MODEL_CONFIG_PATH = Path(
    os.getenv("SALE_AGENT_MODEL_CONFIG", str(ROOT / "runtime" / "model_config.json"))
)

DB_API_URL = os.getenv("DB_API_URL", "http://127.0.0.1:8790").rstrip("/")
AGENT_A_URL = os.getenv("AGENT_A_URL", "http://127.0.0.1:8787").rstrip("/")
AGENT_B_URL = os.getenv("AGENT_B_URL", "http://127.0.0.1:8000").rstrip("/")

PG = {
    "host": os.getenv("PGHOST", "127.0.0.1"),
    "port": int(os.getenv("PGPORT", "5432")),
    "user": os.getenv("PGUSER", "postgres"),
    "password": os.getenv("PGPASSWORD", "postgres"),
    "dbname": os.getenv("PGDATABASE", "sales_agent_dev"),
}


def model_config() -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(MODEL_CONFIG_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None
    if not isinstance(data, dict):
        return None
    if not (data.get("apiKey") or "").strip() or not (data.get("model") or "").strip():
        return None
    return data


def llm_settings() -> Optional[Dict[str, str]]:
    config = model_config()
    if config:
        return {
            "api_key": config["apiKey"].strip(),
            "base_url": (config.get("baseUrl") or "https://api.deepseek.com").rstrip("/"),
            "model": config["model"].strip(),
        }
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    model = os.getenv("DEEPSEEK_MODEL", "").strip()
    if key and model:
        return {
            "api_key": key,
            "base_url": os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/"),
            "model": model,
        }
    return None

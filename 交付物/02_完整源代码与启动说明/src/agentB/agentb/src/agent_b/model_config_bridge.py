# -*- coding: utf-8 -*-
"""读取前端设置页写入的共享模型配置，同步到 Agent B 的 LLM_* 环境变量。

配置文件与 Agent A 共用：<repo>/runtime/model_config.json（可用 SALE_AGENT_MODEL_CONFIG 覆盖）。
每个请求前调用一次 apply_env()，用户在页面改 Key 后无需重启 B。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional


def _home() -> Path:
    env = os.getenv("SALE_AGENT_HOME", "").strip()
    if env:
        return Path(env)
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "runtime").is_dir() and (parent / "README.md").is_file():
            return parent
    return current.parents[5]


def config_path() -> Path:
    return Path(
        os.getenv("SALE_AGENT_MODEL_CONFIG", str(_home() / "runtime" / "model_config.json"))
    )


def load() -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def apply_env() -> Optional[Dict[str, Any]]:
    config = load()
    if not config:
        return None
    key = (config.get("apiKey") or "").strip()
    base = (config.get("baseUrl") or "").strip()
    model = (config.get("model") or "").strip()
    if key:
        os.environ["LLM_API_KEY"] = key
    if base:
        os.environ["LLM_BASE_URL"] = base
    if model:
        os.environ["LLM_MODEL"] = model
    return config


def status() -> Dict[str, Any]:
    config = load()
    key = bool((config or {}).get("apiKey"))
    return {
        "configured": bool(config and key and (config.get("model") or "").strip()),
        "provider": (config or {}).get("provider"),
        "model": (config or {}).get("model"),
        "baseUrl": (config or {}).get("baseUrl"),
        "hasKey": key,
    }

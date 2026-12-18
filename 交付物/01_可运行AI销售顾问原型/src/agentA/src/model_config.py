# -*- coding: utf-8 -*-
"""共享模型配置：前端设置页写入一次，Agent A / Agent B 共用同一份 Key。

配置文件默认在 <repo>/runtime/model_config.json，可用 SALE_AGENT_MODEL_CONFIG 覆盖。
写入后同步到环境变量：
  Agent A 读 DEEPSEEK_API_KEY / DEEPSEEK_BASE_URL / DEEPSEEK_MODEL
  Agent B 读 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional


def _home() -> Path:
    env = os.getenv("SALE_AGENT_HOME", "").strip()
    if env:
        return Path(env)
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "runtime").is_dir() and (parent / "README.md").is_file():
            return parent
    return current.parents[3]


CONFIG_PATH = Path(
    os.getenv("SALE_AGENT_MODEL_CONFIG", str(_home() / "runtime" / "model_config.json"))
)

PROVIDERS: List[Dict[str, Any]] = [
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "description": "OpenAI-compatible，性价比高，适合批量分析",
        "baseUrl": "https://api.deepseek.com",
        "compatible": "openai",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "requiresKey": True,
        "docsUrl": "https://api-docs.deepseek.com",
    },
    {
        "id": "qwen",
        "name": "通义千问",
        "description": "阿里云百炼 DashScope 兼容模式",
        "baseUrl": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "compatible": "openai",
        "models": ["qwen-plus", "qwen-max", "qwen-turbo"],
        "requiresKey": True,
        "docsUrl": "https://help.aliyun.com/zh/model-studio/",
    },
    {
        "id": "zhipu",
        "name": "智谱 GLM",
        "description": "GLM 系列，OpenAI-compatible",
        "baseUrl": "https://open.bigmodel.cn/api/paas/v4",
        "compatible": "openai",
        "models": ["glm-4-plus", "glm-4-air", "glm-4-flash"],
        "requiresKey": True,
        "docsUrl": "https://open.bigmodel.cn/dev/api",
    },
    {
        "id": "moonshot",
        "name": "Moonshot Kimi",
        "description": "长上下文，OpenAI-compatible",
        "baseUrl": "https://api.moonshot.cn/v1",
        "compatible": "openai",
        "models": ["moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"],
        "requiresKey": True,
        "docsUrl": "https://platform.moonshot.cn/docs",
    },
    {
        "id": "doubao",
        "name": "火山方舟豆包",
        "description": "火山引擎 Ark 接入点，模型 ID 以控制台为准",
        "baseUrl": "https://ark.cn-beijing.volces.com/api/v3",
        "compatible": "openai",
        "models": ["doubao-pro-32k", "doubao-lite-32k"],
        "requiresKey": True,
        "docsUrl": "https://www.volcengine.com/docs/82379",
    },
    {
        "id": "baichuan",
        "name": "百川智能",
        "description": "Baichuan 系列，OpenAI-compatible",
        "baseUrl": "https://api.baichuan-ai.com/v1",
        "compatible": "openai",
        "models": ["Baichuan4", "Baichuan3-Turbo"],
        "requiresKey": True,
        "docsUrl": "https://platform.baichuan-ai.com/docs",
    },
    {
        "id": "minimax",
        "name": "MiniMax",
        "description": "abab 系列，OpenAI-compatible",
        "baseUrl": "https://api.minimax.chat/v1",
        "compatible": "openai",
        "models": ["abab6.5s-chat", "abab6.5g-chat"],
        "requiresKey": True,
        "docsUrl": "https://platform.minimaxi.com/document",
    },
    {
        "id": "openai-compatible",
        "name": "自定义兼容接口",
        "description": "私有网关、Ollama、vLLM 或其他 OpenAI-compatible 服务",
        "baseUrl": "",
        "compatible": "openai",
        "models": [],
        "requiresKey": True,
    },
]

PROVIDER_BY_ID = {item["id"]: item for item in PROVIDERS}


def providers() -> List[Dict[str, Any]]:
    return PROVIDERS


def load() -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def save(config: Dict[str, Any]) -> Dict[str, Any]:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(config)
    payload["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    temp = CONFIG_PATH.with_suffix(".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, CONFIG_PATH)
    try:
        CONFIG_PATH.chmod(0o600)
    except OSError:
        pass
    return payload


def mask_key(key: str) -> str:
    key = (key or "").strip()
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:3]}***{key[-4:]}"


def public(config: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not config:
        return None
    return {
        "provider": config.get("provider") or "deepseek",
        "model": config.get("model") or "",
        "baseUrl": config.get("baseUrl") or "",
        "temperature": config.get("temperature"),
        "maxTokens": config.get("maxTokens"),
        "useServerKey": bool(config.get("useServerKey", True)),
        "hasKey": bool((config.get("apiKey") or "").strip()),
        "keyMasked": mask_key(config.get("apiKey") or ""),
        "updatedAt": config.get("updatedAt"),
    }


def merge(body: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    base = dict(existing or {})
    provider = str(body.get("provider") or base.get("provider") or "deepseek").strip()
    if provider not in PROVIDER_BY_ID:
        raise ValueError(f"未知的模型厂商：{provider}")
    model = str(body.get("model") or base.get("model") or "").strip()
    if not model:
        raise ValueError("model 不能为空")
    base_url = str(
        body.get("baseUrl") or base.get("baseUrl") or PROVIDER_BY_ID[provider].get("baseUrl") or ""
    ).strip()
    if not base_url:
        raise ValueError("baseUrl 不能为空")
    api_key = body.get("apiKey")
    if api_key is None or not str(api_key).strip():
        api_key = base.get("apiKey") or ""
    merged = {
        "provider": provider,
        "model": model,
        "baseUrl": base_url.rstrip("/"),
        "temperature": body.get("temperature", base.get("temperature")),
        "maxTokens": body.get("maxTokens", base.get("maxTokens")),
        "useServerKey": bool(body.get("useServerKey", base.get("useServerKey", True))),
        "apiKey": str(api_key).strip(),
    }
    return merged


def apply_env(config: Optional[Dict[str, Any]]) -> None:
    if not config:
        return
    key = (config.get("apiKey") or "").strip()
    base = (config.get("baseUrl") or "").strip()
    model = (config.get("model") or "").strip()
    if key:
        os.environ["DEEPSEEK_API_KEY"] = key
        os.environ["LLM_API_KEY"] = key
    if base:
        os.environ["DEEPSEEK_BASE_URL"] = base
        os.environ["LLM_BASE_URL"] = base
    if model:
        os.environ["DEEPSEEK_MODEL"] = model
        os.environ["LLM_MODEL"] = model


def test_connection(config: Dict[str, Any], api_key: Optional[str] = None) -> Dict[str, Any]:
    key = (api_key or config.get("apiKey") or "").strip()
    model = (config.get("model") or "").strip()
    base = (config.get("baseUrl") or "").strip().rstrip("/")
    if not key:
        return {"ok": False, "code": "MISSING_API_KEY", "message": "请先填写 API Key", "model": model, "latencyMs": 0}
    if not model:
        return {"ok": False, "code": "MISSING_MODEL", "message": "请先选择或填写模型", "model": model, "latencyMs": 0}
    if not base:
        return {"ok": False, "code": "MISSING_BASE_URL", "message": "请填写 Base URL", "model": model, "latencyMs": 0}
    url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 1,
        "stream": False,
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
        method="POST",
    )
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            response.read()
        latency = int((time.time() - started) * 1000)
        return {"ok": True, "message": "连接成功", "model": model, "latencyMs": latency}
    except urllib.error.HTTPError as exc:
        latency = int((time.time() - started) * 1000)
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:200]
        except Exception:  # noqa: BLE001
            pass
        return {
            "ok": False,
            "code": f"HTTP_{exc.code}",
            "message": f"模型返回 {exc.code}：{detail}",
            "model": model,
            "latencyMs": latency,
        }
    except Exception as exc:  # noqa: BLE001
        latency = int((time.time() - started) * 1000)
        return {"ok": False, "code": "NETWORK_ERROR", "message": f"连接失败：{exc}", "model": model, "latencyMs": latency}

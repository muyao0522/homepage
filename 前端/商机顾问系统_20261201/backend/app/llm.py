"""LLM 客户端：只负责调用 OpenAI-compatible 接口，不依赖具体厂商。"""

import json
import os
import re
from pathlib import Path

import httpx

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent.parent


def _load_env_file(path: Path) -> None:
    """读取简单的 KEY=VALUE 配置；已存在的环境变量优先。"""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


for _candidate in (os.getenv("CHAT_ENV_FILE"), BACKEND_DIR / ".env", REPO_ROOT / ".env"):
    if _candidate:
        _load_env_file(Path(_candidate))

EXTRACTOR_MODE = os.getenv("CHAT_EXTRACTOR", "auto").strip().lower()
BASE_URL = (
    os.getenv("CHAT_LLM_BASE_URL") or os.getenv("LLM_BASE_URL") or "https://api.deepseek.com/v1"
).rstrip("/")
API_KEY = os.getenv("CHAT_LLM_API_KEY") or os.getenv("LLM_API_KEY") or ""
MODEL = os.getenv("CHAT_LLM_MODEL") or os.getenv("LLM_MODEL") or "deepseek-chat"
TIMEOUT = float(os.getenv("CHAT_LLM_TIMEOUT", "30"))


def extractor_mode() -> str:
    """返回当前生效的抽取方式：llm 或 rules。"""
    if EXTRACTOR_MODE == "rules":
        return "rules"
    return "llm" if API_KEY and BASE_URL else "rules"


def llm_enabled() -> bool:
    return extractor_mode() == "llm"


def llm_model() -> str:
    return MODEL


def _strip_fence(content: str) -> str:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _request(payload: dict) -> httpx.Response:
    with httpx.Client(timeout=TIMEOUT) as client:
        return client.post(
            f"{BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {API_KEY}"},
            json=payload,
        )


def call_llm_json(system: str, user: str) -> dict | None:
    """调用模型并解析 JSON；任何失败都返回 None，由调用方回退到规则抽取。"""
    if not llm_enabled():
        return None
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.1,
        "max_tokens": 1600,
        "response_format": {"type": "json_object"},
        "stream": False,
    }
    try:
        response = _request(payload)
        if response.status_code == 400:
            # 部分兼容接口不支持 response_format，去掉后重试一次。
            payload.pop("response_format", None)
            response = _request(payload)
        if response.status_code >= 400:
            return None
        body = response.json()
        content = body["choices"][0]["message"]["content"]
        data = json.loads(_strip_fence(content))
        return data if isinstance(data, dict) else None
    except Exception:
        return None

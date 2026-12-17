# -*- coding: utf-8 -*-
"""Minimal OpenAI-compatible JSON client using only the standard library."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


class LLMError(RuntimeError):
    """Raised when an LLM call fails or returns unusable JSON."""


@dataclass
class LLMResponse:
    data: dict
    model: str
    usage: dict = field(default_factory=dict)
    latency_ms: int = 0


class LLMClient(Protocol):
    model: str

    def complete_json(self, system: str, user: str) -> LLMResponse:
        """Return a parsed JSON object plus call metadata."""


def _strip_code_fence(text: str) -> str:
    text = text.strip()
    if not text.startswith("```"):
        return text
    lines = text.splitlines()
    if lines and lines[0].strip().startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip().startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()


def load_dotenv(path: str | Path | None = None) -> dict:
    """Load simple KEY=VALUE lines into os.environ without overriding.

    Checks cwd/.env and the project-root .env when path is not given.  This is
    intentionally minimal: no export syntax, no interpolation, no dependency.
    """
    candidates: list[Path]
    if path is not None:
        candidates = [Path(path)]
    else:
        candidates = [
            Path.cwd() / ".env",
            Path(__file__).resolve().parents[4] / ".env",
        ]
    loaded: dict[str, str] = {}
    env_path = next((item for item in candidates if item.exists()), None)
    if env_path is None:
        return loaded
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
            loaded[key] = value
    return loaded


def _env_float(name: str, default: float) -> float:
    value = os.getenv(name, "").strip()
    if not value:
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        return default


class OpenAICompatibleClient:
    """POST /chat/completions and parse a JSON object from the message."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout: float = 60.0,
        max_tokens: int = 16000,
        temperature: float = 0.0,
        max_retries: int = 2,
        thinking: str | None = None,
        reasoning_effort: str | None = None,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.max_retries = max_retries
        self.thinking = thinking if thinking in ("enabled", "disabled") else None
        self.reasoning_effort = (
            reasoning_effort
            if reasoning_effort in ("none", "low", "high", "max")
            else None
        )

    def _url(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return self.base_url + "/chat/completions"

    def _post(self, payload: dict) -> dict:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            self._url(),
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    text = response.read().decode("utf-8", errors="replace")
                data = json.loads(text)
                if not isinstance(data, dict):
                    raise LLMError("LLM response is not a JSON object")
                return data
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")
                last_error = LLMError(f"HTTP {exc.code}: {detail[:500]}")
                if exc.code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    time.sleep(1.0 * (attempt + 1))
                    continue
                raise last_error from exc
            except urllib.error.URLError as exc:
                last_error = LLMError(f"network error: {exc}")
                if attempt < self.max_retries:
                    time.sleep(1.0 * (attempt + 1))
                    continue
                raise last_error from exc
            except json.JSONDecodeError as exc:
                raise LLMError(f"LLM response is not valid JSON: {exc}") from exc
        raise last_error or LLMError("LLM call failed")

    def complete_json(self, system: str, user: str) -> LLMResponse:
        start = time.perf_counter()
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "response_format": {"type": "json_object"},
        }
        # Optional DeepSeek/OpenAI-compatible controls.  They are only sent
        # when explicitly configured, so other providers are unaffected.
        if self.thinking is not None:
            payload["thinking"] = {"type": self.thinking}
        if self.reasoning_effort is not None:
            payload["reasoning_effort"] = self.reasoning_effort
        try:
            data = self._post(payload)
        except LLMError as exc:
            # Some OpenAI-compatible providers reject response_format.
            if "400" in str(exc) or "response_format" in str(exc).lower():
                payload.pop("response_format", None)
                data = self._post(payload)
            else:
                raise

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise LLMError("LLM response has no choices")
        choice = choices[0] if isinstance(choices[0], dict) else {}
        if choice.get("finish_reason") == "length":
            raise LLMError(
                "LLM output truncated (finish_reason=length); "
                f"increase LLM_MAX_TOKENS (current {self.max_tokens})"
            )
        message = choice.get("message")
        if not isinstance(message, dict):
            raise LLMError("LLM response has no message")
        content = message.get("content")
        if isinstance(content, dict):
            parsed = content
        elif isinstance(content, str):
            try:
                parsed = json.loads(_strip_code_fence(content))
            except json.JSONDecodeError as exc:
                raise LLMError(f"message.content is not valid JSON: {exc}") from exc
        else:
            raise LLMError("message.content is missing")
        if not isinstance(parsed, dict):
            raise LLMError("message.content must be a JSON object")

        latency_ms = int((time.perf_counter() - start) * 1000)
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        return LLMResponse(
            data=parsed,
            model=str(data.get("model") or self.model),
            usage=usage,
            latency_ms=latency_ms,
        )


def client_from_env() -> OpenAICompatibleClient | None:
    """Build a client from LLM_* env vars; return None when not configured."""
    load_dotenv()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()
    if not api_key or not model:
        return None
    base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").strip()
    thinking = os.getenv("LLM_THINKING", "").strip().lower() or None
    reasoning_effort = os.getenv("LLM_REASONING_EFFORT", "").strip().lower() or None
    return OpenAICompatibleClient(
        api_key=api_key,
        base_url=base_url or "https://api.openai.com/v1",
        model=model,
        timeout=_env_float("LLM_TIMEOUT", 60.0),
        max_tokens=_env_int("LLM_MAX_TOKENS", 16000),
        temperature=_env_float("LLM_TEMPERATURE", 0.0),
        thinking=thinking,
        reasoning_effort=reasoning_effort,
    )


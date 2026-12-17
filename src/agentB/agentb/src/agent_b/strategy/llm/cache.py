# -*- coding: utf-8 -*-
"""Tiny file-based JSON cache for LLM responses."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


class FileJsonCache:
    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def make_key(
        model: str,
        prompt_version: str,
        system: str,
        user: str,
        extra: str = "",
    ) -> str:
        payload = json.dumps(
            {
                "model": model,
                "prompt_version": prompt_version,
                "system": system,
                "user": user,
                "extra": extra,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _path(self, key: str) -> Path:
        return self.directory / f"{key}.json"

    def get(self, key: str) -> dict | None:
        path = self._path(key)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def set(self, key: str, value: dict) -> None:
        path = self._path(key)
        path.write_text(
            json.dumps(value, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

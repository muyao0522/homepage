# -*- coding: utf-8 -*-
"""兼容层：增量判定实现已合并到 `src.risk_core.custom_judge`。

保留本文件是为了不修改 core 之外的调用方（service）。
"""
from __future__ import annotations

from src.risk_core.custom_judge import (  # noqa: F401
    CATEGORIES,
    call_count,
    candidates_for_frame,
    judge_frame_llm,
)

__all__ = [
    "CATEGORIES",
    "call_count",
    "candidates_for_frame",
    "judge_frame_llm",
]

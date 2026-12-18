# -*- coding: utf-8 -*-
"""兼容层：判定适配实现已合并到 `src.risk_core.agent_judge`。

保留本文件是为了不修改 core 之外的调用方（service / run_judge_agent / tests）。
"""
from __future__ import annotations

from src.risk_core import agent_judge as _impl
from src.risk_core.agent_judge import (  # noqa: F401
    CATEGORIES,
    CN,
    CN2EN,
    CN_NAMES,
    HYBRID_CORE,
    VALID_LEVELS,
    candidate_mode,
    candidates_for_case,
    candidates_from_router,
    carry_forward,
    judge_case,
    resolve_config,
)

_GUIDE_PATCH = _impl._GUIDE_PATCH
_parse_block = _impl._parse_block
_blank_block = _impl._blank_block
ra = _impl.ra
risk_router = _impl.risk_router

__all__ = [
    "CATEGORIES",
    "CN",
    "CN2EN",
    "CN_NAMES",
    "HYBRID_CORE",
    "VALID_LEVELS",
    "candidate_mode",
    "candidates_for_case",
    "candidates_from_router",
    "carry_forward",
    "judge_case",
    "resolve_config",
]

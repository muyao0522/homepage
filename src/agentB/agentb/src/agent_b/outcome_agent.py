# -*- coding: utf-8 -*-
"""数据层兼容入口：``from agent_b.outcome_agent import ...``。

PostgreSQL 交付包的 ``database/visit_workflow.py`` 按这个模块名导入结局模块。
本项目把实现放在 ``agent_b.outcome`` 子包里，这里只做转发，避免两套代码。
"""
from __future__ import annotations

from .outcome.outcome_agent import (  # noqa: F401
    LLMError,
    OUTCOME_LIST,
    VERSION,
    predict_outcome,
    validate_outcome_output,
    validate_risk_snapshot,
)

__all__ = [
    "LLMError",
    "OUTCOME_LIST",
    "VERSION",
    "predict_outcome",
    "validate_outcome_output",
    "validate_risk_snapshot",
]

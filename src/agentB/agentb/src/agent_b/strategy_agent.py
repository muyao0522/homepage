# -*- coding: utf-8 -*-
"""数据层兼容入口：``from agent_b.strategy_agent import ...``。

PostgreSQL 交付包的 ``database/visit_workflow.py`` 与 ``import_opportunities.py``
按这个模块名导入策略报告。实现见 ``agent_b.report``（基于 strategy_bundle_v2 裁剪）。
"""
from __future__ import annotations

from .report import (  # noqa: F401
    CATEGORY_ZH,
    build_report,
    compare_scenarios,
    generate_prediction_strategy_report,
    validate_prediction_strategy_report,
)

__all__ = [
    "CATEGORY_ZH",
    "build_report",
    "compare_scenarios",
    "generate_prediction_strategy_report",
    "validate_prediction_strategy_report",
]

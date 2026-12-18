"""T3 strategy reasoning module.

Public entry points:
    generate_strategies(snapshot) -> StrategyBundle
    generate_strategies_checked(snapshot) -> {"bundle": ..., "validation": ...}

The module is deliberately dependency-free (Python standard library only) and
uses deterministic templates. An LLM enhancement layer can be added later
without changing the public contract.
"""

from .output_contract import CONTRACT_VERSION, check_bundle, check_bundles
from .pipeline import (
    StrategyValidationError,
    generate_strategies,
    generate_strategies_checked,
)
from .render import render_card
from .what_if import (
    PRESETS,
    WhatIfError,
    apply_condition_change,
    render_what_if,
    run_what_if,
)

__all__ = [
    "CONTRACT_VERSION",
    "PRESETS",
    "StrategyValidationError",
    "WhatIfError",
    "apply_condition_change",
    "check_bundle",
    "check_bundles",
    "generate_strategies",
    "generate_strategies_checked",
    "render_card",
    "render_what_if",
    "run_what_if",
]

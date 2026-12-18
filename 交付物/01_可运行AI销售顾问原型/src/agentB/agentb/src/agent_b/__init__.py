"""Agent B: outcome prediction and strategy reasoning.

This initial implementation covers T3 strategy reasoning only.
"""

from .strategy.pipeline import (
    StrategyValidationError,
    generate_strategies,
    generate_strategies_checked,
)

__all__ = [
    "StrategyValidationError",
    "generate_strategies",
    "generate_strategies_checked",
]

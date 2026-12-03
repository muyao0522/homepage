"""Integration layer for Agent B outcome + strategy."""

from .adapters import (
    SnapshotAdapterError,
    prepare_shared_snapshot,
    validate_outcome_result,
    validate_shared_snapshot,
    validate_strategy_result,
)
from .contracts import RESULT_CONTRACT_VERSION
from .orchestrator import (
    AgentBIntegrationError,
    run_agent_b,
    run_agent_b_what_if,
)

__all__ = [
    "AgentBIntegrationError",
    "RESULT_CONTRACT_VERSION",
    "SnapshotAdapterError",
    "prepare_shared_snapshot",
    "run_agent_b",
    "run_agent_b_what_if",
    "validate_outcome_result",
    "validate_shared_snapshot",
    "validate_strategy_result",
]

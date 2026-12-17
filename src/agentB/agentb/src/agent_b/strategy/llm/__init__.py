# -*- coding: utf-8 -*-
"""Optional LLM enhancement layer for strategy reasoning.

The template generator remains the source of truth.  The LLM may rewrite the
language of a template bundle, but it cannot change the main risk, archetypes,
target risks or evidence anchors.  Any failure falls back to the template.
"""

from .cache import FileJsonCache
from .client import (
    LLMClient,
    LLMError,
    LLMResponse,
    OpenAICompatibleClient,
    client_from_env,
    load_dotenv,
)
from .generator import enhance_with_llm, merge_llm_bundle
from .prompt import PROMPT_VERSION, build_messages
from .verify import VERIFIER_VERSION, build_verifier_messages, verify_claims_with_llm

__all__ = [
    "PROMPT_VERSION",
    "VERIFIER_VERSION",
    "FileJsonCache",
    "LLMClient",
    "LLMError",
    "LLMResponse",
    "OpenAICompatibleClient",
    "build_messages",
    "build_verifier_messages",
    "client_from_env",
    "enhance_with_llm",
    "load_dotenv",
    "merge_llm_bundle",
    "verify_claims_with_llm",
]

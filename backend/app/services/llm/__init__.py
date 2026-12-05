"""LLM providers: one adapter per API family, a common call, and failover."""

from app.services.llm.base import LLMError, LLMRefusal, LLMReply, Turn
from app.services.llm.registry import (
    KINDS,
    PRESETS,
    call_provider,
    call_with_failover,
    list_models,
    model_limits,
    ping,
    provider_config,
    set_transport,
)

__all__ = ["KINDS", "LLMError", "LLMRefusal", "LLMReply", "PRESETS", "Turn", "call_provider", "call_with_failover", "list_models", "model_limits", "ping", "provider_config", "set_transport"]

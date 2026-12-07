"""Pydantic schemas for LLM decisions and telemetry."""

from __future__ import annotations

from typing import Any, Dict, Literal, Optional
from pydantic import BaseModel, Field


class LLMUsageMetrics(BaseModel):
    """Token and latency metrics for an LLM API call."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    # Thinking tokens as the provider reported them; None when it reported no count (llama.cpp's servers, some
    # upstreams), which is not a 0: an API that says 0 counted none (the thinking tag tells the two apart)
    reasoning_tokens: Optional[int] = None
    cached_tokens: int = 0  # of the prompt, read from the provider's prompt cache (as the provider reports)
    cache_write_tokens: int = 0  # of the prompt, written to the cache (Claude bills them at 1.25x)
    total_tokens: int = 0
    latency_ms: float = 0.0
    finish_reason: str = ""
    cost_usd: float = 0.0  # as reported by the provider (OpenRouter); 0 for local models
    cost_estimated: bool = False  # OpenRouter reported no cost: tokens x its list prices (llm/pricing.py)
    # The request at the model's list prices, whatever it was billed (a batched one at a discount); None when not
    # priced (local models, relayed turns, a model with no listed price) or recorded before c6
    list_cost_usd: Optional[float] = None
    model: str = ""  # the model id requested
    served_model: str = ""  # the model id the response names (response.model): what the provider says it served
    provider: str = ""
    upstream: str = ""  # who served it behind OpenRouter (e.g. "Google AI Studio"), as OpenRouter reports
    # What the request asked for, as sent: the thinking fields ({"reasoning": {"max_tokens": 4096}}, a chat template's
    # switches, a reasoning effort; {} when none) and the temperature (None when it was not sent: Claude thinking
    # batched, or a relayed turn typed by hand)
    thinking_sent: Dict[str, Any] = Field(default_factory=dict)
    temperature_sent: Optional[float] = None

    def add(self, other: "LLMUsageMetrics") -> "LLMUsageMetrics":
        """Both requests of a decision that took a second try, as one: tokens, time and cost add up (each try's own
        record is kept on the breadcrumb, TurnBreadcrumb.attempt_metrics)."""
        return self.model_copy(update={
            "prompt_tokens": self.prompt_tokens + other.prompt_tokens,
            "completion_tokens": self.completion_tokens + other.completion_tokens,
            "reasoning_tokens": (None if self.reasoning_tokens is None and other.reasoning_tokens is None
                                 else (self.reasoning_tokens or 0) + (other.reasoning_tokens or 0)),
            "cached_tokens": self.cached_tokens + other.cached_tokens,
            "cache_write_tokens": self.cache_write_tokens + other.cache_write_tokens,
            "total_tokens": self.total_tokens + other.total_tokens,
            "latency_ms": self.latency_ms + other.latency_ms,
            "cost_usd": self.cost_usd + other.cost_usd,
            "cost_estimated": self.cost_estimated or other.cost_estimated,
            "list_cost_usd": (None if self.list_cost_usd is None or other.list_cost_usd is None
                              else self.list_cost_usd + other.list_cost_usd),
            "finish_reason": other.finish_reason,
            "upstream": other.upstream or self.upstream,
            "served_model": other.served_model or self.served_model,
        })


class ActionDecision(BaseModel):
    """An LLM's parsed answer for one turn. `parse_error` is set when the answer has no usable action."""

    action_type: Optional[Literal["MOVE", "SWITCH", "LEAD"]] = Field(
        default=None, description="MOVE, SWITCH or (at team preview) LEAD; None when parsing failed"
    )
    target: str = Field(
        default="", description="Showdown id of the move or species (lowercase letters and digits)"
    )
    mega_evolve: bool = Field(
        default=False, description="True only when the action line carries a [MEGA] tag (Mega Evolve, then move)"
    )
    terastallize: bool = Field(
        default=False, description="True only when the action line carries a [TERA] tag"
    )
    reasoning: str = Field(
        default="", description="Contents of the <thought> block"
    )
    parse_error: Optional[str] = None
    hidden_reasoning: str = ""
    raw_response: str = ""
    metrics: Optional[LLMUsageMetrics] = None

"""OpenRouter's list prices: the cost of a request at the model's own rates, recorded with every request beside what
was billed (a batched request is billed at a discount; a tier of models by price reads the list price), and the cost
of requests whose cost OpenRouter leaves out of its usage report (Google's Gemini 3.8 Flash on 10 Oct)."""

from __future__ import annotations

import json
import urllib.request
from typing import Dict, Optional

PRICES_URL = "https://openrouter.ai/api/v1/models"
_prices: Optional[Dict[str, Dict[str, float]]] = None


def prices() -> Dict[str, Dict[str, float]]:
    """{model id: {"prompt", "completion", and when listed "input_cache_read", "input_cache_write": USD per token}},
    fetched once per process ({} when offline)."""
    global _prices
    if _prices is None:
        try:
            with urllib.request.urlopen(PRICES_URL, timeout=20) as r:
                models = json.load(r)["data"]
            _prices = {m["id"]: {k: float(v) for k, v in m["pricing"].items()
                                 if k in ("prompt", "completion", "input_cache_read", "input_cache_write")}
                       for m in models}
        except Exception:
            return {}  # try again next time
    return _prices


def list_cost(model: str, prompt_tokens: int, completion_tokens: int, cached_tokens: int = 0,
              cache_write_tokens: int = 0) -> Optional[float]:
    """One request at the model's list prices (completion tokens include the thinking; cached prompt tokens at the
    cache-read price, written ones at the cache-write price, where the model lists them), or None for a model with
    no listed price."""
    price = prices().get(model)
    if not price or "prompt" not in price or "completion" not in price:
        return None
    cached = min(cached_tokens, prompt_tokens)
    written = min(cache_write_tokens, prompt_tokens - cached)
    fresh = prompt_tokens - cached - written
    return (fresh * price["prompt"] + cached * price.get("input_cache_read", price["prompt"])
            + written * price.get("input_cache_write", price["prompt"]) + completion_tokens * price["completion"])

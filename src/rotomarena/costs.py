"""Rough cost estimates for paid models, from OpenRouter's public price list."""

from __future__ import annotations

import json
import urllib.request
from functools import lru_cache
from typing import Dict, Optional

from rotomarena.config import AgentConfig, AppConfig

# Typical per-game token usage by format: Champions BSS (pick=3) averages ~15 non-forced decisions and ~800
# completion tokens per turn; full 6v6 averages ~25 decisions. Decision models write only a few tokens.
DECISIONS_PER_GAME = 25
BSS_DECISIONS_PER_GAME = 15
PROMPT_TOKENS_PER_DECISION = 2200
BSS_COMPLETION_TOKENS = 800
FULL_COMPLETION_TOKENS = 1200


@lru_cache(maxsize=1)
def openrouter_prices() -> Dict[str, Dict[str, float]]:
    """{model id: {"prompt": $/token, "completion": $/token}} from openrouter.ai (no key needed)."""
    with urllib.request.urlopen("https://openrouter.ai/api/v1/models", timeout=30) as r:
        data = json.load(r)["data"]
    return {
        m["id"]: {"prompt": float(m["pricing"].get("prompt") or 0), "completion": float(m["pricing"].get("completion") or 0)}
        for m in data if m.get("pricing")
    }


def is_free(cfg: AgentConfig) -> bool:
    """Bots, local models and :free API models cost nothing to run."""
    return not cfg.is_model or cfg.provider == "local" or (cfg.model or "").endswith(":free")


def estimated_cost_per_game(cfg: AgentConfig, app_cfg: AppConfig) -> Optional[float]:
    """Dollars per game for one player, or None when the price is unknown (treated as expensive)."""
    if is_free(cfg):
        return 0.0
    version = app_cfg.ruleset.version
    batch_factor = 0.5 if cfg.batch.get(version) else 1.0
    hold = app_cfg.ladder.hold.get(version)
    if hold and cfg.name in hold.estimates:
        return hold.estimates[cfg.name] * batch_factor
    if cfg.provider != "openrouter":
        return None
    try:
        price = openrouter_prices().get(cfg.model or "")
    except OSError:
        return None
    if price is None:
        return None
    bss = app_cfg.ruleset.pick == 3
    decisions = BSS_DECISIONS_PER_GAME if bss else DECISIONS_PER_GAME
    if cfg.type == "decision":
        completion = 10.0
    else:
        cap = app_cfg.ruleset.thinking_budget or app_cfg.ruleset.max_output_tokens
        typical = BSS_COMPLETION_TOKENS if bss else FULL_COMPLETION_TOKENS
        completion = min(cap / 2, typical)
    return decisions * (PROMPT_TOKENS_PER_DECISION * price["prompt"] + completion * price["completion"]) * batch_factor

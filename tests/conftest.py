"""Shared test settings."""

import pytest


@pytest.fixture(autouse=True)
def _no_price_fetch(monkeypatch):
    """Every OpenRouter request is priced at list price (llm/pricing.py), which fetches OpenRouter's price list once:
    tests get an empty list instead of the network (a test that needs prices sets its own)."""
    from rotomarena.llm import pricing

    monkeypatch.setattr(pricing, "_prices", {})

"""c6's thinking tag: a published flag for models that think far past the budget, not a gate.

docs/plan-epoch-verified.md, WS 2.3 item 1. Over a model's rated, non-forced battle attempts (draft attempts are
never counted), each attempt once with its own reasoning tokens (a turn's two attempts are never summed): N attempts,
H at or over line_tokens, U with no reported count. The states, in this order:

- "not reported": no attempt has a count (a local llama.cpp server enforces its budget itself and reports none);
- "too few turns": fewer than min_attempts attempts have a count;
- "tagged": H/N >= share, whatever the missing counts would have been;
- "not tagged": (H+U)/N < share, even if every missing count were over the line;
- "insufficient telemetry": otherwise (the missing counts decide it).

Separately, every attempt reporting more than cap_tokens is listed with its count, upstream and finish
reason. Every model is held to the same line (effort models included), pooled over its upstreams, with
the same figures per upstream. The tag feeds /methods and one exploratory refit without the tagged models; it feeds no
rating, admission, withdrawal, retry, schedule or cost figure (nothing outside the export and that refit imports this).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional

from rotomarena.results import player_turns

STATES = ("not reported", "too few turns", "tagged", "not tagged", "insufficient telemetry")
# The label the site shows is in one place: site/src/lib/data.ts, thinkingTagLabel


def battle_attempts(matches: Iterable[Any], config_id: str) -> List[Dict[str, Any]]:
    """Every attempt this model made in these games' non-forced battle turns, each its own record (the breadcrumbs'
    attempt_metrics), with the game and turn it belongs to. Draft attempts live in the draft records, not here."""
    out = []
    for m in matches:
        for p in m.players:
            if p.config_id != config_id:
                continue
            for b in player_turns(m, p.role):
                if b.decision_source == "forced":
                    continue
                for a in b.attempt_metrics:
                    out.append({**a, "match_id": m.match_id, "turn": b.turn})
    return out


def _count(attempt: Dict[str, Any]) -> Optional[int]:
    """Its reported reasoning tokens; None when the response carried no count (a reported 0 is a count)."""
    value = attempt.get("reasoning_tokens")
    return None if value is None else int(value)


def _figures(attempts: List[Dict[str, Any]], line: int) -> Dict[str, Any]:
    n = len(attempts)
    counts = [_count(a) for a in attempts]
    high = sum(1 for c in counts if c is not None and c >= line)
    unknown = sum(1 for c in counts if c is None)
    return {"attempts": n, "at_or_over": high, "no_count": unknown, "share": round(high / n, 4) if n else None}


def state_of(high: int, n: int, unknown: int, share: float, min_attempts: int) -> str:
    """The tag's state from the counts (the order is the rule's: no count at all first, then the sample)."""
    if n == 0 or n - unknown == 0:
        return "not reported"
    if n - unknown < min_attempts:
        return "too few turns"
    if high / n >= share:
        return "tagged"
    if (high + unknown) / n < share:
        return "not tagged"
    return "insufficient telemetry"


def asked_for(thinking_sent: Optional[Dict[str, Any]], provider: Optional[str]) -> Optional[str]:
    """What the requests asked for, in the label's words: "4,096-token budget", "medium effort", or "server-side
    budget" for a local server (its budget is a server flag)."""
    if provider == "local":
        return "server-side budget"
    sent = thinking_sent or {}
    reasoning = sent.get("reasoning") or {}
    if isinstance(reasoning, dict) and reasoning.get("max_tokens"):
        return f"{int(reasoning['max_tokens']):,}-token budget"
    effort = (reasoning.get("effort") if isinstance(reasoning, dict) else None) or sent.get("reasoning_effort")
    return f"{effort} effort" if effort else None


def thinking_tag(attempts: List[Dict[str, Any]], settings: Dict[str, Any],
                 provider: Optional[str] = None) -> Dict[str, Any]:
    """The tag's figures for one model's battle attempts (battle_attempts), under a version's thinking_tag settings
    (line_tokens, share, min_attempts, cap_tokens): its state, H, N, U and the share, the same per upstream, the
    attempts above the cap, and what it was asked for."""
    line, share, least, cap = (settings["line_tokens"], settings["share"], settings["min_attempts"],
                               settings["cap_tokens"])
    pooled = _figures(attempts, line)
    state = state_of(pooled["at_or_over"], pooled["attempts"], pooled["no_count"], share, least)
    by_upstream: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for a in attempts:
        by_upstream[a.get("upstream") or ""].append(a)
    above = [{"reasoning_tokens": _count(a), "upstream": a.get("upstream") or "", "finish_reason": a.get("finish_reason") or "",
              "match_id": a.get("match_id"), "turn": a.get("turn")}
             for a in attempts if _count(a) is not None and _count(a) > cap]
    sent = next((a["thinking_sent"] for a in attempts if "thinking_sent" in a), None)
    return {
        "state": state,
        "line_tokens": line,  # the rule's line, so a page can word the label without the version's rules
        **pooled,
        # a local server's budget is a server flag and its usage carries no thinking count
        **({"note": "server-side budget, usage not reported"} if state == "not reported" and provider == "local" else {}),
        "asked": asked_for(sent, provider),
        "upstreams": [{"upstream": u, **_figures(rows, line)} for u, rows in
                      sorted(by_upstream.items(), key=lambda kv: (-len(kv[1]), kv[0]))],
        "above_cap": sorted(above, key=lambda r: (r["match_id"] or "", r["turn"] or 0)),
    }


def thinking_tags(matches: List[Any], settings: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{config id: its tag} for every language model in these (rated) games, under a version's thinking_tag
    settings; {} when the version has none (s1-c5)."""
    if not settings:
        return {}
    models = {p.config_id: p.provider for m in matches for p in m.players if p.agent_type == "direct_llm"}
    return {cid: thinking_tag(battle_attempts(matches, cid), settings, provider) for cid, provider in sorted(models.items())}


def tagged(tags: Dict[str, Dict[str, Any]]) -> List[str]:
    return sorted(cid for cid, t in tags.items() if t["state"] == "tagged")

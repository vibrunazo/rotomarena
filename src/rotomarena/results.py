"""Loading recorded matches and turning them into rated outcomes."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from rotomarena.telemetry.breadcrumbs import MatchTelemetry, TurnBreadcrumb


@dataclass
class Outcome:
    """A rated game: config ids of p1 and p2 and p1's score (1 win, 0.5 draw, 0 loss)."""

    match_id: str
    p1: str
    p2: str
    score_p1: float
    match_kind: Optional[str] = None  # "own_team" or "mirror" (c6); None before c6


# Parsed matches by file, kept while the file is unchanged: the run monitor and the round robin load every match
# many times a minute (13 Oct: 1,900 files read once per model, a minute per status refresh)
_parsed: Dict[Path, Tuple[Tuple[float, int], MatchTelemetry]] = {}


def load_matches(runs_dir: str | Path, version: Optional[str] = None) -> List[MatchTelemetry]:
    """All recorded matches in `runs_dir`, optionally only those played under one ruleset version. Files already
    read are parsed again only when they change (a game voided or tagged by hand)."""
    matches = []
    for path in sorted(Path(runs_dir).glob("*/breadcrumbs.json")):
        stat = path.stat()
        stamp = (stat.st_mtime, stat.st_size)
        hit = _parsed.get(path)
        if hit is None or hit[0] != stamp:
            hit = (stamp, MatchTelemetry.model_validate(json.loads(path.read_text(encoding="utf-8"))))
            _parsed[path] = hit
        match = hit[1]
        if version is None or match.ruleset.get("version") == version:
            matches.append(match)
    return matches


def player_turns(match: MatchTelemetry, role: str) -> List[TurnBreadcrumb]:
    player = match.player(role)
    return [b for b in match.breadcrumbs if player and b.agent_name == player.username]


def autopilot_rate(match: MatchTelemetry, role: str) -> float:
    """Share of a side's turns where the fallback, not the agent, picked the move. Turns with one legal action
    ("forced": nothing to choose) don't count either way."""
    turns = [b for b in player_turns(match, role) if b.decision_source != "forced"]
    if not turns:
        return 0.0
    return sum(1 for b in turns if b.decision_source != "model") / len(turns)


# Why a default move was played: the infrastructure's failures (the request, the provider, the harness) and the
# model's own (an illegal, unreadable or cut-off answer)
INFRA_SOURCES = ("api_error", "timeout", "error", "context")
# "context": the request outgrew the context the harness serves the model with (WS 2.3: never the model's fault). A
# game voided by such turns is counted apart, so the long games lost to it can be seen
CONTEXT_VOID = "outgrew the context it is served with"
MODEL_SOURCES = ("invalid", "parse_error", "length")


def decisions(match: MatchTelemetry, role: str) -> List[TurnBreadcrumb]:
    """A side's decisions with a choice to make (a "forced" turn had one legal action, played without asking)."""
    return [b for b in player_turns(match, role) if b.decision_source != "forced"]


def infra_failed(match: MatchTelemetry, role: str) -> Tuple[int, int]:
    """(decisions that failed for the infrastructure, decisions with a choice) for one side."""
    asked = decisions(match, role)
    return sum(1 for b in asked if b.decision_source in INFRA_SOURCES), len(asked)


def void_culprits(match: MatchTelemetry, max_autopilot: float) -> List[str]:
    """The config ids whose turns void this game under its own recorded rules: from c6 (ruleset infra_void_turns)
    a side with at least that many infrastructure failures, over infra_void_share of its decisions; before, a side
    on autopilot for over max_autopilot of its turns, whatever the cause."""
    rules = match.ruleset or {}
    out = []
    for p in match.players:
        if rules.get("infra_void_turns"):
            failed, asked = infra_failed(match, p.role)
            if failed >= rules["infra_void_turns"] and failed > rules["infra_void_share"] * asked:
                out.append(p.config_id)
        elif autopilot_rate(match, p.role) > max_autopilot:
            out.append(p.config_id)
    return out


def void_reason(match: MatchTelemetry, max_autopilot: float) -> Optional[str]:
    """Why a match can't be rated, or None when it counts. Each game is judged by the rules it recorded: from c6
    only infrastructure failures void a game (turns a model spoils are its play); s1-c5 void on autopilot."""
    if match.voided:
        return match.voided
    p1, p2 = match.player("p1"), match.player("p2")
    if not p1 or not p2:
        return "missing player records"
    if p1.config_id == p2.config_id:
        return "self-play"
    if match.total_turns == 0:
        return "no turns played"
    rules = match.ruleset or {}
    for player in (p1, p2):
        if player.config_id not in void_culprits(match, max_autopilot):
            continue
        if rules.get("infra_void_turns"):
            failed, asked = infra_failed(match, player.role)
            context = sum(1 for b in decisions(match, player.role) if b.decision_source == "context")
            if context >= rules["infra_void_turns"] and context > rules["infra_void_share"] * asked:
                return (f"{player.config_id}: {CONTEXT_VOID}: {context} of its {asked} decisions came past it (the "
                        "harness's limit, not the model's)")
            return (f"{player.config_id}: {failed} of its {asked} decisions failed for the infrastructure (API errors, "
                    f"timeouts, harness errors, context)")
        return f"{player.config_id} was on autopilot for {autopilot_rate(match, player.role):.0%} of its turns"
    return None


def fault_rate(matches: List[MatchTelemetry], config_id: str) -> Tuple[int, int]:
    """(decisions that ended in a default move because of the model's own answer, decisions with a choice) over these
    games: a c6 model past ruleset.fault_rate_threshold is withdrawn, DNF (fault rate)."""
    faults = asked = 0
    for m in matches:
        for p in m.players:
            if p.config_id == config_id:
                mine = decisions(m, p.role)
                asked += len(mine)
                faults += sum(1 for b in mine if b.decision_source in MODEL_SOURCES)
    return faults, asked


def outcome(match: MatchTelemetry) -> Outcome:
    p1, p2 = match.player("p1"), match.player("p2")
    if match.winner == p1.username:
        score = 1.0
    elif match.winner == p2.username:
        score = 0.0
    else:
        score = 0.5
    return Outcome(match.match_id, p1.config_id, p2.config_id, score, match.match_kind)


def rated_outcomes(matches: List[MatchTelemetry], max_autopilot: float) -> List[Outcome]:
    return [outcome(m) for m in matches if void_reason(m, max_autopilot) is None]


def games_by_kind(outcomes: List[Outcome]) -> Dict[Tuple[frozenset, Optional[str]], int]:
    """Rated games per (pair, match kind): own-team and mirror games are two ladders, counted apart."""
    counts: Dict[Tuple[frozenset, Optional[str]], int] = {}
    for o in outcomes:
        key = (frozenset((o.p1, o.p2)), o.match_kind)
        counts[key] = counts.get(key, 0) + 1
    return counts


def games_between(outcomes: List[Outcome]) -> Dict[frozenset, int]:
    counts: Dict[frozenset, int] = {}
    for o in outcomes:
        key = frozenset((o.p1, o.p2))
        counts[key] = counts.get(key, 0) + 1
    return counts


def served_model_change(matches: List[MatchTelemetry], config_id: str, pinned: Optional[List[str]] = None,
                        check_run: int = 1) -> Optional[str]:
    """Where a model's provider started serving something else, or None. The reference is the set of (upstream,
    served model) pairs its responses named in its first `check_run` games (its check run, in date order): one model
    can come back under different strings from different upstreams. A later game with a pair outside the set is a
    change, and so is any response from an upstream outside its pinned providers (provider_routing). The reason
    names the pair and the reference, since the stop is final."""
    mine = sorted((m for m in matches if any(p.config_id == config_id for p in m.players)), key=lambda m: m.match_id)
    reference: set = set()
    for n, m in enumerate(mine):
        role = next(p.role for p in m.players if p.config_id == config_id)
        tries = [a for b in player_turns(m, role) for a in b.attempt_metrics]
        pairs = {(a.get("upstream") or "", a["served_model"]) for a in tries if a.get("served_model")}
        outside = sorted({u for u, _ in pairs if u} - set(pinned)) if pinned else []
        if outside:
            return f"{m.match_id}: served by {', '.join(outside)}, outside its pinned providers ({', '.join(pinned)})"
        if n < check_run:
            reference |= pairs
            continue
        new = sorted(pairs - reference)
        if new and reference:
            seen = "; ".join(f"{u or '?'}: {s}" for u, s in sorted(reference))
            return (f"{m.match_id}: {'; '.join(f'{u or chr(63)}: {s}' for u, s in new)}, not among its check-run "
                    f"games' {seen}")
    return None


def judged_games(matches: List[MatchTelemetry], config_id: str, check_run: int, least: int) -> Optional[List[MatchTelemetry]]:
    """A layered version's fault-rate sample (c7): a model's first games, in date order, through its check run and on
    until they hold `least` decisions with a choice; None while it has fewer. Judged once on these, never again."""
    mine = sorted((m for m in matches if any(p.config_id == config_id for p in m.players)), key=lambda m: m.match_id)
    for n in range(check_run, len(mine) + 1):
        if fault_rate(mine[:n], config_id)[1] >= least:
            return mine[:n]
    return None


def served_name_change(matches: List[MatchTelemetry], config_id: str, pinned: Optional[List[str]] = None,
                       check_run: int = 1, accepted: Optional[List[str]] = None) -> Optional[str]:
    """A layered version's served-model test (c7), or None: the served model names its responses gave in its first
    `check_run` games (in date order) are the reference, with the names the maintainer ruled the same model
    (ladder.served_names); a later game with a name outside them, or a response from an upstream outside its pinned
    providers (provider_routing), pauses the model. Hosts are recorded, not judged: an unpinned model is routed
    by OpenRouter to any host of its slug."""
    mine = sorted((m for m in matches if any(p.config_id == config_id for p in m.players)), key=lambda m: m.match_id)
    reference = set(accepted or [])
    for n, m in enumerate(mine):
        role = next(p.role for p in m.players if p.config_id == config_id)
        tries = [a for b in player_turns(m, role) for a in b.attempt_metrics]
        names = {a["served_model"] for a in tries if a.get("served_model")}
        upstreams = {a.get("upstream") for a in tries if a.get("upstream")}
        outside = sorted(upstreams - set(pinned)) if pinned else []
        if outside:
            return f"{m.match_id}: served by {', '.join(outside)}, outside its pinned providers ({', '.join(pinned)})"
        if n < check_run:
            reference |= names
            continue
        new = sorted(names - reference)
        if new and reference:
            return f"{m.match_id}: served as {', '.join(new)}, not among {', '.join(sorted(reference))}"
    return None


def withdrawals(matches: List[MatchTelemetry], rules: Dict, rulings=None) -> Dict[str, str]:
    """{config id: why} for the models a frozen version (c6 onward) has stopped, from every game of the version and
    its stored rules. Their games stay published; the export and the ladder decide which stay rated (gate.unrated_models).
    c6: DNF (fault rate) past fault_rate_threshold once it has fault_rate_min_decisions decisions, judged after
    every game, and "incomplete: served model changed" (served_model_change, final). A layered version (c7) judges
    on its rated games only: the fault rate once, on judged_games; a new served model name or an unpinned upstream
    "paused" (served_name_change) until the maintainer rules (ladder.served_names: `rulings`, a ServedNamesConfig):
    the name accepted (it plays on) or a change confirmed ("incomplete: served model changed", unrated from that game
    on). {} before c6."""
    if not (rules or {}).get("frozen"):
        return {}
    layered = bool(rules.get("layered"))
    if layered:
        matches = [m for m in matches if void_reason(m, 1.0) is None]
    out: Dict[str, str] = {}
    threshold, least = rules.get("fault_rate_threshold"), rules.get("fault_rate_min_decisions") or 0
    gameplay_only = bool(rules.get("gameplay_only"))
    check_run = rules.get("served_reference_games") or rules.get("check_run_games") or (10 if gameplay_only else 1)
    fault_min_games = 1 if gameplay_only else check_run
    models = sorted({p.config_id for m in matches for p in m.players if p.agent_type in ("direct_llm", "decision")})
    for cid in models:
        judged = judged_games(matches, cid, fault_min_games, least) if layered else matches
        faults, asked = fault_rate(judged or [], cid)
        if threshold and asked and asked >= least and faults / asked > threshold:
            out[cid] = (f"DNF (fault rate): {faults} of its {asked} decisions ended in a default move after its second "
                        f"try, over the {threshold:.0%} threshold"
                        + (f" (judged once, on its first {len(judged)} games)" if layered else ""))
            continue
        pinned = (((rules.get("per_model") or {}).get(cid) or {}).get("provider_routing"))
        if not layered:
            changed = served_model_change(matches, cid, pinned, check_run)
            if changed:
                out[cid] = f"incomplete: served model changed ({changed})"
            continue
        if rulings is not None and cid in rulings.changed:
            ruling = rulings.changed[cid]
            out[cid] = (f"incomplete: served model changed (from {ruling.match_id}, the maintainer's ruling of "
                        f"{ruling.date}: {ruling.evidence})")
            continue
        paused = served_name_change(matches, cid, pinned, check_run,
                                    [r.name for r in rulings.accepted.get(cid, [])] if rulings is not None else None)
        if paused:
            out[cid] = f"paused: served model changed? ({paused}), until the maintainer rules"
    return out

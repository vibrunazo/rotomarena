"""Exports every benchmark's games and ratings (and the retracted v0 archive) as JSON for the Astro site."""

from __future__ import annotations

import datetime
import hashlib
import json
import re
import statistics
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from rotomarena.config import MODEL_TYPES, AppConfig, derived_model_key
from rotomarena.ladder import LadderState, versions_state
from rotomarena.rulesets import current_rules, stored_rules
from rotomarena.rating import Rating
from rotomarena.thinking_tag import tagged
from rotomarena.results import (
    CONTEXT_VOID, INFRA_SOURCES, MODEL_SOURCES, autopilot_rate, load_matches, player_turns, void_reason, withdrawals,
)
from rotomarena.telemetry.breadcrumbs import MatchPlayer, MatchTelemetry, TurnBreadcrumb
from rotomarena.teams.draft import _id, is_champions, load_drafts, team_species
from rotomarena.teams.loader import parse_smogon_team
from rotomarena.replay_names import rename_players, shown_names
from rotomarena.telemetry.replay_saver import flatten_logs

RETRACTED_SEASON = "v0"
GAME = "pokemon"  # this harness's game; a multi-game site keys its data folders and rankings by it
_SECRETS = re.compile(r"sk-[A-Za-z0-9_\-*]{6,}|AIza[0-9A-Za-z_\-]{10,}|Bearer\s+\S+")
_CHOICE = re.compile(r"/choose (move|switch) (\S+)( terastallize| mega)?")
_PROPOSED = re.compile(r"'((?:MOVE|SWITCH): [^']*)'")


def scrub(value: Any) -> Any:
    """Removes anything shaped like an API key from every string in a JSON-able structure."""
    if isinstance(value, str):
        return _SECRETS.sub("[redacted]", value)
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items()}
    return value


def parse_choice(chosen_action: str) -> Dict[str, Any]:
    """'/choose move terablast terastallize' -> {'kind': 'move', 'target': 'terablast', 'tera': True, 'mega': False}
    ('/choose move earthquake mega': Mega Evolution, in Champions)."""
    lead = re.search(r"/team \d+ lead=(\S+)", chosen_action or "")
    if lead:
        return {"kind": "lead", "target": lead.group(1), "tera": False, "mega": False}
    bring = re.search(r"/team \d+ bring=(\S+)", chosen_action or "")  # bring-N formats: the picks, the lead first
    if bring:
        return {"kind": "bring", "target": bring.group(1), "tera": False, "mega": False}
    m = _CHOICE.search(chosen_action or "")
    if not m:
        return {"kind": "default", "target": "", "tera": False, "mega": False}
    return {"kind": m.group(1), "target": m.group(2), "tera": m.group(3) == " terastallize", "mega": m.group(3) == " mega"}


def _thought(crumb: TurnBreadcrumb) -> str:
    return crumb.reasoning if crumb.decision_source == "model" and crumb.agent_type in MODEL_TYPES else ""


# What a turn's own record and each of its tries export, when recorded (older games recorded less: what they lack
# is left out, never filled in)
_TURN_METRICS = ("prompt_tokens", "completion_tokens", "reasoning_tokens", "finish_reason", "upstream", "served_model")
_ATTEMPT_FIELDS = ("finish_reason", "upstream", "served_model", "thinking_sent", "temperature_sent", "problem",
                   "prompt_tokens", "completion_tokens", "reasoning_tokens", "cost_usd")


def _turn_entries(match: MatchTelemetry) -> List[Dict[str, Any]]:
    roles = {p.username: p.role for p in match.players}
    entries = []
    for crumb in match.breadcrumbs:
        metrics = crumb.llm_metrics or {}
        entry = {
            "turn": crumb.turn,
            "role": roles.get(crumb.agent_name, "?"),
            "action": parse_choice(crumb.chosen_action),
            "source": crumb.decision_source,
            "thought": _thought(crumb),
            "note": crumb.reasoning if crumb.decision_source != "model" else "",
            "tokens": metrics.get("total_tokens", 0),
            "latency_ms": round(metrics.get("latency_ms", 0.0)),
            "cost_usd": metrics.get("cost_usd", 0.0),
            "probabilities": crumb.probabilities,
        }
        if crumb.llm_metrics:
            entry["attempts"] = crumb.attempts
            entry.update({k: metrics[k] for k in _TURN_METRICS if metrics.get(k) not in (None, "")})
        if crumb.attempt_metrics:
            entry["attempt_records"] = [{k: a[k] for k in _ATTEMPT_FIELDS if k in a} for a in crumb.attempt_metrics]
        entries.append(entry)
    return entries


def reasoning_traces(match: MatchTelemetry) -> Dict[str, str]:
    """The hidden reasoning traces of a match, by decision number (the position in its record's `decisions`). They
    are most of what a game's record weighs (173 of 240 MB in c5), so they go to a file of their own beside the
    record (reasoning/<match id>.json), read by the match's page alone: the site's build can't hold them all at once."""
    return {str(i): b.hidden_reasoning for i, b in enumerate(match.breadcrumbs) if b.hidden_reasoning}


def _user_id(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def public_log(lines: List[str]) -> List[str]:
    """The battle without its room: drops chat and HTML notices, and joins, leaves and renames by anyone who is not
    a player (spectators are real people with real usernames)."""
    players = {_user_id(line.split("|")[3]) for line in lines if line.startswith("|player|") and line.count("|") >= 3}
    kept = []
    for line in lines:
        parts = line.split("|")
        kind = parts[1] if len(parts) > 1 else ""
        if kind in ("c", "chat", "c:", "html", "uhtml", "raw"):
            continue
        if kind in ("j", "J", "join", "l", "L", "leave", "n", "N", "name") and _user_id(parts[2] if len(parts) > 2 else "") not in players:
            continue
        kept.append(line)
    return kept


def _battle_log(runs_dir: Path, match_id: str) -> Dict[str, Any]:
    """The saved battle_log.json ({} when the game kept none)."""
    path = runs_dir / match_id / "battle_log.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def served_rulings(app_cfg: AppConfig) -> List[Dict[str, Any]]:
    """Every served-name ruling of every version (ladder.served_names): the model, the ruling (the same model, or a
    change from a game on), the name or the game, its date and its evidence."""
    rows = []
    for version, rulings in sorted(app_cfg.ladder.served_names.items()):
        for cid, accepted in sorted(rulings.accepted.items()):
            rows += [{"version": version, "model": cid, "ruling": "same model", "served_name": r.name,
                      "date": r.date, "evidence": r.evidence} for r in accepted]
        for cid, r in sorted(rulings.changed.items()):
            rows.append({"version": version, "model": cid, "ruling": "changed", "from_match": r.match_id,
                         "date": r.date, "evidence": r.evidence})
    return rows


def rules_hash(rules: Dict[str, Any]) -> str:
    """A recorded ruleset's id: sha256 of its JSON with sorted keys (the rules themselves are in rulesets.json)."""
    return hashlib.sha256(json.dumps(rules, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def model_key(player: MatchPlayer, app_cfg: AppConfig) -> Optional[str]:
    """The weights' cross-game id: from the registry, or derived for players that left it (pilot models)."""
    registry = app_cfg.agents.get(player.config_id)
    if registry:
        return registry.canonical_model_key()
    return derived_model_key(player.agent_type, player.provider, player.model)


# Player fields first recorded in c6: a game from before has none, and its record leaves them out (absent, not null)
_FROM_C6 = ("draft_owner", "draft_index", "team_hash")


def _sent(match: MatchTelemetry, player: MatchPlayer) -> Dict[str, Any]:
    """What this player's requests sent, from its first recorded try (every try of a game is sent alike): the
    thinking fields and the temperature. {} for a game from before c6, or a player that calls no model."""
    for b in player_turns(match, player.role):
        for a in b.attempt_metrics:
            if "thinking_sent" in a:
                return {"thinking_sent": a["thinking_sent"], "temperature_sent": a.get("temperature_sent")}
    return {}


def match_record(match: MatchTelemetry, runs_dir: Path, app_cfg: AppConfig, status: str = "rated",
                 reason: Optional[str] = None) -> Dict[str, Any]:
    """A game's public record. `status`: rated, void (`reason` says why; void_reason too), excluded_rules or
    excluded_settings (left out of the ratings, `reason` says why), or retracted (the v0 pilot)."""
    winner_role = next((p.role for p in match.players if p.username == match.winner), None)
    if status == "rated":
        reason = void_reason(match, app_cfg.ladder.max_autopilot)
        status = "void" if reason else "rated"

    def shown(p: MatchPlayer) -> str:
        # the name it has now (Random AI became Chimps at the Zoo), not the one it played under
        agent = app_cfg.agents.get(p.config_id)
        return agent.display_name if agent and agent.display_name else p.display_name

    # the replay shows display names, not Showdown usernames with their lane numbers ("Opus 5.5 2")
    names = shown_names({p.username: shown(p) for p in match.players})
    battle_log = _battle_log(runs_dir, match.match_id)
    record = {
        "id": match.match_id,
        "game": GAME,
        "format": match.format,
        "version": match.ruleset.get("version"),
        "date": match.match_id.split("_")[1] if match.match_id.count("_") > 1 else "",
        "status": status,
        **({"reason": reason} if reason else {}),
        "rules_hash": rules_hash(match.ruleset),
        "tags": match.tags,
        **({"match_kind": match.match_kind} if match.match_kind else {}),
        "players": [
            {**{k: v for k, v in p.model_dump().items() if v is not None or k not in _FROM_C6},
             **_sent(match, p),
             "model_key": model_key(p, app_cfg), "autopilot_rate": round(autopilot_rate(match, p.role), 3),
             "display_name": shown(p), "replay_name": names.get(p.username, p.username)}
            for p in match.players
        ],
        "winner_role": winner_role,
        "turns": match.total_turns,
        "duration_seconds": match.duration_seconds,
        # every game not rated says why here, so a page that skips games with a void_reason skips excluded ones too
        # (a retracted pilot game: why it would have been void, if it would, as before)
        "void_reason": (void_reason(match, app_cfg.ladder.max_autopilot) if status == "retracted"
                        else reason if status != "rated" else None),
        # played in the simulator: its seed and every player input replay the game exactly (with the drafts and the
        # repo at the recorded rules); games on the chat server have neither
        **{k: (battle_log.get("metadata") or {})[k] for k in ("seed", "input_log") if (battle_log.get("metadata") or {}).get(k)},
        "log": rename_players(public_log(flatten_logs(battle_log.get("raw_logs", []))), names),
        # how many decisions have a hidden reasoning trace, kept in reasoning/<match id>.json (0: no such file)
        "reasoning_traces": len(reasoning_traces(match)),
        "decisions": _turn_entries(match),
    }
    return record


def _median(values: Iterable[float]) -> Optional[float]:
    values = list(values)
    return statistics.median(values) if values else None




def _paid_turn(metrics: Dict[str, Any], registry: Any) -> bool:
    """A turn that counts toward a model's cost: not one played on a free endpoint before the model moved off it
    (Gemma 4 31B played its first games on ':free')."""
    model = metrics.get("model") or ""
    return not (model.endswith(":free") and registry is not None and not (registry.model or "").endswith(":free"))


def _quantile(values: List[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))]


def realised_thinking(turns: List[TurnBreadcrumb], budget: Optional[int]) -> Optional[Dict[str, Any]]:
    """Thinking tokens per request, as the provider reported them: each try's own count where recorded (from c6),
    else turns answered in one try (a two-try turn's record adds both). None when no request reported any thinking
    (local servers and some providers report none)."""
    counts = []  # a request that reported no count (None, from c6) is left out, not read as 0
    for b in turns:
        if b.attempt_metrics:
            counts += [a["reasoning_tokens"] for a in b.attempt_metrics if a.get("reasoning_tokens") is not None]
        elif b.llm_metrics and b.attempts == 1 and b.llm_metrics.get("reasoning_tokens") is not None:
            counts.append(b.llm_metrics["reasoning_tokens"])
    if not counts or not any(counts):
        return None
    return {"requests": len(counts), "median": round(statistics.median(counts)), "p90": round(_quantile(counts, 0.9)),
            "at_or_over_budget": round(sum(1 for c in counts if c >= budget) / len(counts), 3) if budget else None}


def model_stats(config_id: str, matches: List[MatchTelemetry], registry: Any = None,
                thinking_budget: Optional[int] = None) -> Dict[str, Any]:
    """Behaviour across these matches (a leaderboard's rated games): rates, tokens, cost, style. Cost and tokens
    leave out games relayed through a chat app (no API bill, no token counts) and free-endpoint turns of a model
    that has since moved to a paid one; batched games count at what they cost, and are counted (batched_games).
    Three costs per game: as billed (what was spent), billed without the batch discount (direct games only), and at
    list prices (games recorded from c6). Each is None when no game was priced that way (a bot is never priced)."""
    turns: List[TurnBreadcrumb] = []
    api_turns: List[TurnBreadcrumb] = []  # its turns answered through an API (not relayed by hand)
    metrics: List[Dict[str, Any]] = []  # every request's usage (tokens)
    paid: List[float] = []  # cost of each priced game
    direct: List[float] = []  # cost of each priced game played without the batch discount
    listed: List[float] = []  # each priced game at the model's list prices (recorded from c6, every request priced)
    tera_turns, mega_turns, played, batched, formats = [], [], 0, 0, set()
    provider = model = quantization = None
    upstreams: Counter = Counter()
    for m in matches:
        for p in m.players:
            if p.config_id != config_id:
                continue
            played += 1
            provider, model = p.provider, p.model  # the latest game's (matches are in date order)
            quantization = (p.quantization if p.provider == "local"
                            else "provider-served" if p.agent_type in MODEL_TYPES else None)
            formats.add("mega" if is_champions(m.format) else "tera")  # Champions has Mega Evolution, not Tera
            mine = player_turns(m, p.role)
            turns.extend(mine)
            relayed = any(t.startswith("relay:") and t.endswith(f":{config_id}") for t in m.tags)
            if not relayed:
                api_turns.extend(mine)
            used = [b.llm_metrics for b in mine if b.llm_metrics]
            if used and not relayed:
                metrics.extend(used)
                priced = [x for x in used if _paid_turn(x, registry)]
                if priced:  # a game played wholly on a free endpoint it has since left doesn't price the model
                    cost = sum(x.get("cost_usd", 0.0) for x in priced)
                    is_batched = f"batch:{config_id}" in m.tags
                    batched += is_batched
                    paid.append(cost)
                    if not is_batched:
                        direct.append(cost)
                    if all(x.get("list_cost_usd") is not None for x in priced):
                        listed.append(sum(x["list_cost_usd"] for x in priced))
            for b in mine:
                for a in (b.attempt_metrics or ([b.llm_metrics] if b.llm_metrics else [])):
                    if a.get("upstream"):
                        upstreams[a["upstream"]] += 1
            tera = next((b.turn for b in mine if parse_choice(b.chosen_action)["tera"]), None)
            if tera is not None:
                tera_turns.append(tera)
            mega = next((b.turn for b in mine if parse_choice(b.chosen_action)["mega"]), None)
            if mega is not None:
                mega_turns.append(mega)

    sources = Counter(b.decision_source for b in turns)
    choices = [parse_choice(b.chosen_action) for b in turns if b.decision_source == "model"]
    moves = Counter(c["target"] for c in choices if c["kind"] == "move")
    thoughts = [t for t in (_thought(b) for b in turns) if t.strip()]
    hallucinations = Counter(
        m.group(1) for b in turns if b.decision_source == "invalid" and (m := _PROPOSED.search(b.reasoning))
    )
    n = len(turns) or 1
    asked = [b for b in turns if b.decision_source != "forced"]  # turns with a choice to make
    decision_model = any(p.agent_type == "decision" for m in matches for p in m.players if p.config_id == config_id)
    total_up = sum(upstreams.values())
    return {
        "matches_played": played,
        "turns": len(turns),
        "provider": provider,
        "model": model,
        "quantization": quantization,
        "upstreams": [{"name": k, "share": round(v / total_up, 3)} for k, v in upstreams.most_common()],
        "autopilot_rate": round(sum(1 for b in asked if b.decision_source != "model") / max(len(asked), 1), 3),
        "model_error_rate": round(sum(sources.get(k, 0) for k in MODEL_SOURCES) / max(len(asked), 1), 3),
        "infra_error_rate": round(sum(sources.get(k, 0) for k in INFRA_SOURCES) / max(len(asked), 1), 3),
        "second_try_rate": round(sum(1 for b in asked if b.attempts >= 2) / max(len(asked), 1), 3),
        "decision_sources": dict(sources),
        "hallucinated_move_rate": round(sources.get("invalid", 0) / n, 3),
        # completion tokens (thinking included) per request; a decision model writes none: no figure
        "tokens_per_turn": (round(statistics.mean(x.get("completion_tokens", 0) for x in metrics))
                            if metrics and not decision_model else None),
        "cost_usd": round(sum(paid), 4) if paid else None,
        "cost_per_game_usd": round(sum(paid) / len(paid), 4) if paid else None,
        "direct_cost_per_game_usd": round(sum(direct) / len(direct), 4) if direct else None,
        # at list prices (from c6): what the price tier reads, since a model batched in every game has no direct game
        "list_cost_per_game_usd": round(sum(listed) / len(listed), 4) if listed else None,
        "batched_games": batched,
        "thinking": realised_thinking([b for b in api_turns if b.decision_source != "forced"], thinking_budget),
        "switch_rate": round(sum(1 for c in choices if c["kind"] == "switch") / (len(choices) or 1), 3),
        "signature_move": moves.most_common(1)[0][0] if moves else None,
        "most_used_pokemon": Counter(b.active_pokemon for b in turns).most_common(1)[0][0] if turns else None,
        "median_tera_turn": _median(tera_turns),
        "median_mega_turn": _median(mega_turns),
        "gimmicks": sorted(formats),  # which of Terastallization and Mega Evolution its games allowed
        "longest_thought": max(thoughts, key=lambda t: len(t.split()), default=None),
        "shortest_thought": min(thoughts, key=lambda t: len(t.split()), default=None),
        "hallucinations": [{"action": a, "count": c} for a, c in hallucinations.most_common(10)],
    }


def _pearson(xs: List[float], ys: List[float]) -> Optional[float]:
    if len(xs) < 3 or statistics.pstdev(xs) == 0 or statistics.pstdev(ys) == 0:
        return None
    return round(statistics.correlation(xs, ys), 3)


def findings(models: List[Dict[str, Any]], retracted: List[MatchTelemetry]) -> List[Dict[str, Any]]:
    """Superlatives with real numbers, from the main board's figures (`models`). The site's copy decides how to
    phrase them; `show` hides empty ones. Zero-token wins are the retracted pilot's (v0) alone: that finding is the
    reason it was retracted."""
    llms = [m for m in models if m["type"] in MODEL_TYPES]
    ranked = sorted((m for m in models if m["rating"] is not None and m["role"] != "anchor"),
                    key=lambda m: m["rating"], reverse=True)
    out: List[Dict[str, Any]] = []

    if len(ranked) >= 2:
        top, bottom = ranked[0], ranked[-1]
        out.append({"id": "top-model", "show": True, "config_id": top["config_id"], "rating": top["rating"],
                    "ci": [top["ci_low"], top["ci_high"]], "bottom": bottom["config_id"],
                    "overlaps_bottom": top["ci_low"] <= bottom["ci_high"]})
    else:
        out.append({"id": "top-model", "show": False})

    with_tokens = [m for m in llms if m["tokens_per_turn"] and m["games"] > 0]
    r = _pearson([m["tokens_per_turn"] for m in with_tokens], [m["win_rate"] for m in with_tokens])
    out.append({"id": "tokens-vs-wins", "show": r is not None, "r": r, "models": len(with_tokens)})

    if len(with_tokens) >= 2:
        top_tokens = max(with_tokens, key=lambda m: m["tokens_per_turn"])
        median = statistics.median(m["tokens_per_turn"] for m in with_tokens)
        out.append({"id": "most-tokens", "show": True, "config_id": top_tokens["config_id"],
                    "tokens_per_turn": top_tokens["tokens_per_turn"],
                    "times_median": round(top_tokens["tokens_per_turn"] / median, 1)})
    else:
        out.append({"id": "most-tokens", "show": False})

    zero_token_wins = [
        {"config_id": p.config_id, "match_id": m.match_id, "version": m.ruleset.get("version")}
        for m in retracted for p in m.players
        if p.username == m.winner and p.agent_type in MODEL_TYPES and autopilot_rate(m, p.role) == 1.0
    ]
    out.append({"id": "zero-token-wins", "show": bool(zero_token_wins), "wins": zero_token_wins})

    moves = Counter()
    for m in llms:
        if m["signature_move"]:
            moves[m["signature_move"]] += 1
    out.append({"id": "most-common-signature-move", "show": bool(moves),
                "move": moves.most_common(1)[0][0] if moves else None,
                "models": moves.most_common(1)[0][1] if moves else 0})

    hallucinators = [m for m in llms if m["hallucinations"]]
    if hallucinators:
        worst = max(hallucinators, key=lambda m: m["hallucinated_move_rate"])
        out.append({"id": "most-hallucinations", "show": True, "config_id": worst["config_id"],
                    "rate": worst["hallucinated_move_rate"], "example": worst["hallucinations"][0]["action"]})
    else:
        out.append({"id": "most-hallucinations", "show": False})
    return out


def _sprite_ids(app_cfg: AppConfig, names: List[str]) -> Dict[str, Optional[str]]:
    """Showdown sprite ids for species names, from the local Showdown install."""
    if not names:
        return {}
    script = Path(__file__).resolve().parent.parent / "teams" / "sprite_ids.js"
    result = subprocess.run(["node", str(script), *names], cwd=Path(app_cfg.server.server_dir).resolve(),
                            capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(result.stdout)


REFERENCE_TEAMS = Path("data/teams/smogon/index.json")


def smogon_usage(index: Path = REFERENCE_TEAMS) -> Tuple[Dict[str, int], int]:
    """({species id: how many of Smogon's sample teams use it}, how many sample teams there are): a rough meta yardstick."""
    if not index.exists():
        return {}, 0
    teams = json.loads(index.read_text(encoding="utf-8"))["teams"]
    usage: Dict[str, int] = {}
    for t in teams:
        path = index.parents[1] / f"{t['name']}.txt"
        for species in {_id(s) for s in team_species(path.read_text(encoding="utf-8"))} if path.exists() else ():
            usage[species] = usage.get(species, 0) + 1
    return usage, len(teams)


_FALLBACK = re.compile(r"^(?:[^:]+ replaced by|empty slot filled with) (.+?)(?: \(.*)?$")


def fallbacks(draft: Dict[str, Any]) -> set:
    """Species ids the referee put in a model's team (a filled empty slot, or a whole Pokémon replaced): not its picks."""
    repairs = draft.get("picks", {}).get("repairs", []) + draft.get("repairs", [])
    return {_id(m.group(1)) for r in repairs if (m := _FALLBACK.match(r))}


def _bench_main(boards, bench: str) -> Optional[str]:
    """A bench's main leaderboard: its first current board (None when every board is archived)."""
    return next((b.id for b in boards if b.bench == bench and not b.archived), None)


def _bench_boards(boards, bench: str) -> List[Any]:
    """A bench's current boards, or every board of it when all are archived."""
    mine = [b for b in boards if b.bench == bench]
    return [b for b in mine if not b.archived] or mine


def _bench_first(boards, bench: str) -> Optional[str]:
    """A bench's first board, archived or not: whose drafts the teams page shows for it."""
    return next((b.id for b in boards if b.bench == bench), None)


# Natures: the stat each raises and lowers by 10% (the five neutral ones change nothing)
_NATURES = {
    "lonely": ("atk", "def"), "brave": ("atk", "spe"), "adamant": ("atk", "spa"), "naughty": ("atk", "spd"),
    "bold": ("def", "atk"), "relaxed": ("def", "spe"), "impish": ("def", "spa"), "lax": ("def", "spd"),
    "timid": ("spe", "atk"), "hasty": ("spe", "def"), "jolly": ("spe", "spa"), "naive": ("spe", "spd"),
    "modest": ("spa", "atk"), "mild": ("spa", "def"), "quiet": ("spa", "spe"), "rash": ("spa", "spd"),
    "calm": ("spd", "atk"), "gentle": ("spd", "def"), "sassy": ("spd", "spe"), "careful": ("spd", "spa"),
}
_STAT_NAMES = {"atk": "Attack", "def": "Defense", "spa": "Sp. Atk", "spd": "Sp. Def", "spe": "Speed"}


def set_notes(member: Any, fmt: str) -> Dict[str, Any]:
    """What a set's item, ability, nature and moves do, for the team's hover tips: Showdown's tooltip texts for the
    format (Champions' own where they differ), and each move's type, category, power and accuracy."""
    from poke_env.battle import Move

    from rotomarena.llm.prompts import _desc

    up_down = _NATURES.get(_id(member.nature or ""))
    moves = {}
    for name in member.moves:
        try:
            move = Move(_id(name), gen=9)
            facts = [move.type.name.title() if move.type else "", move.category.name.title() if move.category else "",
                     f"power {move.base_power}" if move.base_power else "",
                     "never misses" if move.accuracy is True else f"{round(move.accuracy * 100)}% accuracy",
                     f"priority {move.priority:+d}" if move.priority else ""]
        except Exception:  # not in poke-env's data: the description alone
            facts = []
        desc = _desc("moves", name, fmt)
        moves[name] = " · ".join(f for f in facts if f) + (f". {desc}" if desc and facts else desc)
    return {
        "item": _desc("items", member.item, fmt), "ability": _desc("abilities", member.ability, fmt),
        "nature": (f"+10% {_STAT_NAMES[up_down[0]]}, -10% {_STAT_NAMES[up_down[1]]}" if up_down
                   else "Neutral: no stat changes"),
        "moves": moves,
    }


def draft_rows(app_cfg: AppConfig, drafts: Dict[str, Dict[str, Any]], version: str = "", fmt: str = "gen9ou",
               bench: Optional[str] = None) -> List[Dict[str, Any]]:
    """Every model's self-built team for the site: the final team, parsed, and each attempt with the validator's
    verdict. Raw answers and reasoning traces stay in data/drafts. The meta score compares against Smogon's Gen 9
    OU sample teams, so other formats get none. A model with several drafts (ruleset.drafts) gets a row per draft,
    numbered in the order its games play them."""
    every = [(cid, i + 1, rec, 1 + len(d.get("more") or []))
             for cid, d in sorted(drafts.items()) for i, rec in enumerate([d] + list(d.get("more") or []))]
    parsed = {(cid, i): parse_smogon_team(d["team"]).members if d.get("team") else [] for cid, i, d, _ in every}
    sprites = _sprite_ids(app_cfg, sorted({m.species for members in parsed.values() for m in members}))
    usage, sample_teams = smogon_usage() if fmt == "gen9ou" else ({}, 0)
    rows = []
    for cid, number, d, count in every:
        registry = app_cfg.agents.get(cid)
        counts = [usage.get(_id(m.species), 0) for m in parsed[(cid, number)]]
        filler = fallbacks(d)
        own = [n for m, n in zip(parsed[(cid, number)], counts) if _id(m.species) not in filler]
        rows.append({
            "config_id": cid, "version": version, "format": fmt, "bench": bench, "draft": number, "drafts": count,
            "display_name": (registry.display_name if registry and registry.display_name else cid),
            "model": d.get("model"), "model_key": d.get("model_key"), "format": d["format"],
            "prompt_version": d["prompt_version"], "drafted_at": d["drafted_at"],
            "legal": d["legal"], "repaired": d.get("repaired", False), "repairs": d.get("repairs", []),
            "thought": d.get("thought"), "team_text": d.get("team"),
            "members": [{"species": m.species, "sprite": sprites.get(m.species), "item": m.item, "ability": m.ability,
                         "tera_type": m.tera_type, "nature": m.nature,
                         "evs": {k: v for k, v in m.evs.items() if v}, "moves": m.moves,
                         "smogon_teams": n, "fallback": _id(m.species) in filler, "notes": set_notes(m, d["format"])}
                        for m, n in zip(parsed[(cid, number)], counts)],
            # The meta score: how many of its own picks appear in at least one of Smogon's sample teams (the referee's
            # fallbacks aren't its choice, so they don't count)
            "meta": {"used": sum(1 for n in own if n), "of": len(own), "slots": sum(own),
                     "fallbacks": len(counts) - len(own), "sample_teams": sample_teams},
            "picks": {"legal": d.get("picks", {}).get("legal", True), "species": d.get("picks", {}).get("species", []),
                      "repairs": d.get("picks", {}).get("repairs", []),
                      "attempts": [{"attempt": a["attempt"], "problems": a.get("problems") or [], "error": a.get("error"),
                                    "pokemon": a.get("pokemon", []), "thought": a.get("thought"), "tokens": a.get("tokens", 0)}
                                   for a in d.get("picks", {}).get("attempts", [])]},
            "attempts": [{"attempt": a["attempt"], "problems": a.get("problems") or [], "error": a.get("error"),
                          "thought": a.get("thought"), "team_text": a.get("team"), "tokens": a.get("tokens", 0),
                          "cost_usd": a.get("cost_usd", 0.0), "finish_reason": a.get("finish_reason")}
                         for a in d["attempts"]],
        })
    return rows


def games_left(app_cfg: AppConfig, state: LadderState) -> set:
    """The models a scheduled version's run still has games for (the run monitor's projection: schedule.plan_wave
    run forward from the games played): their thinking tags are provisional. Empty for a version with no schedule
    or no longer configured, and for a withdrawn or Not run model (it plays no more)."""
    version = state.versions[-1] if state.versions else None
    if version not in app_cfg.rulesets or not app_cfg.rulesets[version].schedule:
        return set()
    from rotomarena.gate import load_run
    from rotomarena.ladder import check_run_cost, round_robin_ids
    from rotomarena.schedule import held, projected_plan

    cfg = app_cfg.playing(version)
    run = load_run(cfg, version)
    ids = [k for k in cfg.ruleset.schedule.roster or [] if k in round_robin_ids(cfg)]
    costs = {k: check_run_cost(cfg, state, k) for k in ids}
    waiting = held(cfg, ids, costs)
    plan = projected_plan(cfg, state, ids, costs, not_run=run["not_run"], held=waiting)
    if waiting:  # the run isn't over while a tier is held: once lifted, its models may meet anyone
        return {k for k in ids if k not in run["not_run"]}
    return {x for p in plan if p["planned"] > p["done"] for x in (p["a"], p["b"])}


def _board_entry(state: LadderState, config_id: str, app_cfg: AppConfig,
                 drafts: List[Dict[str, Any]], left: frozenset = frozenset()) -> Optional[Dict[str, Any]]:
    """One model's standing and behaviour on one leaderboard, from that board's games only (no figure mixes
    versions): its rating, and the stats of its rated games. None if it has no game there (rated, void or excluded).
    `drafts`: its draft records under the board's versions. The two-ladder ratings of c6 (main, mirror, own_team)
    are added by their fits; boards without them have none of those keys."""
    mine = [m for m in state.matches if any(p.config_id == config_id for p in m.players)]
    excluded = sum(1 for m, _, _ in state.excluded if any(p.config_id == config_id for p in m.players))
    if not mine and not excluded:
        return None
    rated_ids = {o.match_id for o in state.outcomes}
    rated = [m for m in mine if m.match_id in rated_ids]
    rating: Rating = state.ratings.get(config_id) or Rating(config_id, None, None, None, 0, 0, 0, 0)
    games = rating.games
    every = [d for record in drafts for d in [record] + list(record.get("more") or [])]
    settings = requested_settings(app_cfg, state.versions[-1] if state.versions else "", config_id, rated)
    version_rules = stored_rules(state.versions[-1], app_cfg.rulesets_dir) if state.versions else None
    withdrawn = None
    if (version_rules or {}).get("frozen"):  # c6: why it plays no more, if it doesn't
        from rotomarena.gate import load_run, rulings
        from rotomarena.teams.draft import draft_count

        least = version_rules.get("min_legal_drafts")
        withdrawn = (withdrawals(state.matches + [m for m, _, _ in state.excluded], version_rules,
                                 rulings(app_cfg, state.versions[-1])).get(config_id)
                     or (None if version_rules.get("gameplay_only")
                         else load_run(app_cfg, state.versions[-1])["not_run"].get(config_id))
                     or (f"DNF (no legal team): {draft_count(drafts[0])} of its drafts are its own legal team, "
                         f"fewer than {least}" if least and drafts and draft_count(drafts[0]) < least else None))
    return {
        "rating": rating.rating, "ci_low": rating.ci_low, "ci_high": rating.ci_high, "games": games,
        "wins": rating.wins, "losses": rating.losses, "draws": rating.draws,
        "win_rate": round((rating.wins + 0.5 * rating.draws) / games, 3) if games else 0.0,
        "provisional": games < app_cfg.ladder.provisional_games,
        **_two_ladders_entry(state, config_id, version_rules, app_cfg),
        "void_games": len(mine) - len(rated),
        "excluded_count": excluded,
        "repaired_draft_share": round(sum(1 for d in every if d.get("repaired")) / len(every), 3) if every else None,
        "settings": settings,
        # a frozen version (c6) withdrew it: DNF (fault rate), or incomplete (served model changed); None otherwise
        "withdrawn": withdrawn,
        # c6's thinking tag over its rated games (thinking_tag.py): provisional while the run has games left for it
        **({"thinking_tag": {**state.thinking_tags[config_id], "provisional": config_id in left}}
           if config_id in state.thinking_tags else {}),
        **model_stats(config_id, rated, app_cfg.agents.get(config_id), settings.get("thinking_budget")),
    }


def _fit(rating: Optional[Rating], provisional_games: int) -> Optional[Dict[str, Any]]:
    if rating is None or not rating.games:
        return None
    return {"rating": rating.rating, "ci_low": rating.ci_low, "ci_high": rating.ci_high, "games": rating.games,
            "provisional": rating.games < provisional_games}


def _schedule_dict(rules: Optional[Dict[str, Any]], app_cfg: Optional[AppConfig], version: str) -> Dict[str, Any]:
    """The schedule dict for a version: from stored rules (c6/c7), or from config.yaml when gameplay_only (c8+)."""
    stored_sched = (rules or {}).get("schedule")
    if stored_sched:
        return stored_sched
    if app_cfg and version in app_cfg.rulesets and app_cfg.rulesets[version].schedule:
        return app_cfg.rulesets[version].schedule.model_dump()
    return {}


def _two_ladders_entry(state: LadderState, config_id: str, rules: Optional[Dict[str, Any]],
                       app_cfg: Optional[AppConfig] = None) -> Dict[str, Any]:
    """c6's figures on a board with two ladders: Main (the mean; the rating and interval fields above are Main's),
    Mirror and Own-Team, each with its games and its provisional flag (a model is provisional while either kind is
    short of its schedule's threshold), and the same two refitted on language models' games alone. A control bot
    has Mirror only. Nothing on other boards."""
    if not state.ladders:
        return {}
    version = state.versions[-1] if state.versions else ""
    schedule = _schedule_dict(rules, app_cfg, version)
    own_min, mirror_min = schedule.get("provisional_own_games", 12), schedule.get("provisional_mirror_games", 10)
    own = _fit(state.ladders.own_team.get(config_id), own_min)
    mirror = _fit(state.ladders.mirror.get(config_id), mirror_min)
    main = state.ladders.main.get(config_id)
    out: Dict[str, Any] = {"games_own": own["games"] if own else 0, "games_mirror": mirror["games"] if mirror else 0}
    if mirror:
        out["mirror"] = mirror
    if own:
        out["own_team"] = own
    if main is not None and main.rating is not None:
        out["main"] = {"rating": main.rating, "ci_low": main.ci_low, "ci_high": main.ci_high, "games": main.games,
                       "provisional": bool((own or {}).get("provisional", True) or (mirror or {}).get("provisional", True))}
        out["provisional"] = out["main"]["provisional"]
    if state.llm_only:
        refit = {k: (r.rating if (r := getattr(state.llm_only, k).get(config_id)) else None) for k in ("own_team", "mirror")}
        if any(v is not None for v in refit.values()):
            out["llm_only"] = refit
    if state.untagged:  # the exploratory refit without the tagged models: /methods only, never a board
        refit = {k: (r.rating if (r := getattr(state.untagged, k).get(config_id)) else None)
                 for k in ("own_team", "mirror", "main")}
        if any(v is not None for v in refit.values()):
            out["untagged_refit"] = refit
    if config_id in state.ladders.own_minus_mirror:
        point, low, high = state.ladders.own_minus_mirror[config_id]
        out["own_minus_mirror"] = {"value": point, "ci_low": low, "ci_high": high}
    out.update(_draft_report(state, config_id))
    return out


def _draft_report(state: LadderState, config_id: str) -> Dict[str, Any]:
    """WS 2.4's description of a model's drafts on a two-ladder board: each draft's own-team W-L, and the range of
    its Own-Team rating when each draft's games are left out in turn. At a few games a draft these describe; they
    are not a stability test."""
    from rotomarena.rating import compute_ratings

    rated = {o.match_id: o for o in state.outcomes if o.match_kind == "own_team"}
    record: Dict[int, List[int]] = {}
    played: Dict[int, set] = {}
    for m in state.matches:
        o = rated.get(m.match_id)
        me = next((p for p in m.players if p.config_id == config_id), None)
        if o is None or me is None or me.draft_index is None or me.draft_owner != config_id:
            continue
        score = o.score_p1 if me.role == "p1" else 1.0 - o.score_p1
        wld = record.setdefault(me.draft_index, [0, 0, 0])
        wld[0 if score == 1.0 else 1 if score == 0.0 else 2] += 1
        played.setdefault(me.draft_index, set()).add(m.match_id)
    if not record:
        return {}
    anchor = next((k for k, r in state.ladders.own_team.items() if r.rating is not None and r.ci_low == r.ci_high), None)
    left_out = []
    for index, ids in played.items():
        if anchor is None:
            break
        refit = compute_ratings([o for o in rated.values() if o.match_id not in ids], anchor,
                                state.ladders.own_team[anchor].rating, bootstrap_samples=1).get(config_id)
        if refit and refit.rating is not None:
            left_out.append(refit.rating)
    return {"drafts": [{"draft": i, "wins": w, "losses": l, "draws": d} for i, (w, l, d) in sorted(record.items())],
            **({"leave_one_draft_out": [min(left_out), max(left_out)]} if left_out else {})}


def requested_settings(app_cfg: AppConfig, version: str, config_id: str,
                       games: List[MatchTelemetry]) -> Dict[str, Any]:
    """What this model's requests were set to, from the rules its rated games recorded (each game records the
    version's rules and every per-model entry in force when it was played; the stored version file kept only some
    per-model entries before c6): the most common setting, and `varied` when its games recorded more than one. The
    batch flag is the registry's. Falls back to the stored rules for a model with no rated game."""
    stored = stored_rules(version, app_cfg.rulesets_dir) or (app_cfg.rulesets[version].model_dump() if version in app_cfg.rulesets else {})
    recorded = [m.ruleset for m in games] or [stored]

    def setting(get) -> Tuple[Any, bool]:
        values = Counter(json.dumps(get(r), sort_keys=True) for r in recorded)
        return json.loads(values.most_common(1)[0][0]), len(values) > 1

    budget, b_varied = setting(lambda r: r.get("thinking_budget"))
    exception, e_varied = setting(lambda r: (r.get("thinking_exceptions") or {}).get(config_id))
    reasoning, r_varied = setting(lambda r: r.get("reasoning"))
    routing, p_varied = setting(
        lambda r: (r.get("provider_routing") or {}).get(config_id)
        or ((r.get("per_model") or {}).get(config_id) or {}).get("provider_routing")
    )
    registry = app_cfg.agents.get(config_id)
    batched_observed = any(f"batch:{config_id}" in (m.tags or ()) for m in games) if games else bool(registry and registry.batch.get(version))
    return {
        "thinking_budget": exception if isinstance(exception, int) else budget,
        "thinking_exception": exception,  # an effort level ("high") or a budget, set for this model alone
        "max_output_tokens": stored.get("max_output_tokens"),
        "reasoning": reasoning,
        "provider_routing": routing,
        "batch": batched_observed,
        # its games recorded more than one thinking or routing setting (c5's 13 Oct amendment, an exception set
        # partway): the most common is shown, and its games say which each was played under
        "varied": b_varied or e_varied or r_varied or p_varied,
    }


def _head_to_head(state: LadderState) -> List[Dict[str, Any]]:
    rows: Dict[frozenset, Dict[str, Any]] = {}
    for o in state.outcomes:
        a, b = sorted((o.p1, o.p2))
        row = rows.setdefault(frozenset((a, b)), {"a": a, "b": b, "games": 0, "a_wins": 0, "b_wins": 0, "draws": 0})
        row["games"] += 1
        score_a = o.score_p1 if o.p1 == a else 1.0 - o.score_p1
        if score_a == 1.0:
            row["a_wins"] += 1
        elif score_a == 0.0:
            row["b_wins"] += 1
        else:
            row["draws"] += 1
    return sorted(rows.values(), key=lambda r: (r["a"], r["b"]))


# Top-level fields of models.json: the model's home board's (BOARD_FIELDS); `boards` holds every board's
_IDENTITY = ("config_id", "display_name", "type", "weights", "retired", "params_b", "released", "role", "model_key")


def _model_rows(matches: List[MatchTelemetry], boards: List[Any], entries: Dict[str, Dict[str, Dict[str, Any]]],
                main_id: str, app_cfg: AppConfig) -> List[Dict[str, Any]]:
    """A row per model that played a game in an exported version. Its top-level figures are those of one board, its
    home board (`home_board`): the main benchmark's current board if it played there, else the first board it has
    games on, current boards before archived ones. Never a union of versions."""
    identities: Dict[str, MatchPlayer] = {}
    for m in matches:
        for p in m.players:
            identities[p.config_id] = p
    order = [main_id] + [b.id for b in boards if not b.archived and b.id != main_id] + [b.id for b in boards if b.archived]
    rows = []
    for config_id, identity in sorted(identities.items()):
        registry = app_cfg.agents.get(config_id)
        mine = entries.get(config_id, {})
        home = next((b for b in order if mine.get(b) and mine[b]["games"]), next((b for b in order if mine.get(b)), None))
        rows.append({
            "config_id": config_id,
            "display_name": registry.display_name if registry and registry.display_name else identity.display_name,
            "type": identity.agent_type,
            "weights": registry.weights if registry else None,
            # no longer played (switched off in the registry): left off the leaderboards, its games still rated
            "retired": bool(registry and not registry.active),
            "params_b": registry.params_b if registry else None,
            "released": registry.released if registry else None,
            "role": registry.role if registry else "contestant",
            "model_key": model_key(identity, app_cfg),
            "home_board": home,
            **(mine.get(home) or {}),
            "boards": mine,
        })
    return rows


def price_tiers(app_cfg: AppConfig, cost: Dict[str, float]) -> List[Dict[str, Any]]:
    """The tiers with their dollar edges ({name, low, high}), from the config and the reference models' costs per
    game (`cost`: config id -> cost in the main benchmark). Tiers whose reference model hasn't played are left out."""
    tiers, low = [], 0.0
    refs = [(t, cost.get(t.like or "", 0.0)) for t in app_cfg.price_tiers]
    present = [(t, c) for t, c in refs if not t.like or c > 0]
    for i, (t, c) in enumerate(present):
        if i == 0 and not t.under and not t.like:
            tiers.append({"name": t.name, "low": 0.0, "high": 0.0})  # free
            continue
        nxt = present[i + 1] if i + 1 < len(present) else None
        if t.under:
            high = t.under
        elif nxt and nxt[0].like:
            high = round((c * nxt[1]) ** 0.5, 5)
        else:
            high = None
        tiers.append({"name": t.name, "low": low, "high": high})
        low = high if high is not None else low
    return tiers


def tier_of(cost: float, tiers: List[Dict[str, Any]]) -> Optional[str]:
    for t in tiers:
        if (cost == 0 and t["high"] == 0.0) or (cost > 0 and t["high"] != 0.0 and cost >= t["low"]
                                                and (t["high"] is None or cost < t["high"])):
            return t["name"]
    return None


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(scrub(data), indent=2, ensure_ascii=False), encoding="utf-8")


def _board_drafts(app_cfg: AppConfig, versions: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    """{config id: its draft records} under these versions (drafted-team versions only)."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for version in versions:
        rules = stored_rules(version, app_cfg.rulesets_dir) or (app_cfg.rulesets[version].model_dump() if version in app_cfg.rulesets else {})
        if rules.get("team_mode") == "draft":
            for cid, record in load_drafts(app_cfg.drafts_dir, version=version, fmt=rules.get("format", "gen9ou")).items():
                out.setdefault(cid, []).append(record)
    return out


def _ledger_row(record: Dict[str, Any]) -> Dict[str, Any]:
    """A match's line in outcomes.json: who played, how it ended, whether it is rated and why not."""
    players = [{k: p[k] for k in ("role", "config_id", "draft_owner", "draft_index", "team_hash") if k in p}
               for p in record["players"]]
    return {
        "id": record["id"], "version": record["version"], "match_kind": record.get("match_kind"),
        "players": players, "winner_role": record["winner_role"], "status": record["status"],
        "reason": record.get("reason"), "tags": record.get("tags", []), "seed": record.get("seed"),
        "draft_indices": {p["role"]: p["draft_index"] for p in players if "draft_index" in p},
    }


def _context_limits(app_cfg: AppConfig, board: Any, per_version: Dict[str, Any]) -> Dict[str, Any]:
    """Where a game outgrows the context the harness serves a model with (WS 2.3: void and replayed, never the model's
    fault), from the board's stored rules: for local language models the prompt room (local_ctx less the output cap)
    and for Laya its input (max_len), each with the turn a prompt reaches it at, fitted on first tries' prompt sizes
    by turn in the board's games, or, before it has any, in the games of a version with the same battle prompt."""
    version = board.versions[-1]
    rules = stored_rules(version, app_cfg.rulesets_dir) or {}
    if not rules.get("frozen") or not rules.get("local_ctx"):
        return {}
    laya = ((rules.get("per_model") or {}).get("laya") or {}).get("decision_request") or {}
    rooms = {"local language models": rules["local_ctx"] - rules["max_output_tokens"]}
    if laya.get("max_len"):
        rooms["Laya"] = laya["max_len"]

    def points(versions: List[str], who: str) -> List[Tuple[int, int]]:
        out = []
        for v in versions:
            for m in per_version[v].matches if v in per_version else []:
                for p in m.players:
                    agent = app_cfg.agents.get(p.config_id)
                    if not agent or agent.provider != "local" or (who == "Laya") != (p.config_id == "laya"):
                        continue
                    if who != "Laya" and agent.type != "direct_llm":
                        continue
                    out += [(b.turn, b.llm_metrics["prompt_tokens"]) for b in m.breadcrumbs
                            if b.agent_name == p.username and b.decision_source == "model" and b.turn
                            and (b.attempts or 1) == 1 and (b.llm_metrics or {}).get("prompt_tokens")]
        return out

    same_prompt = [v for v in per_version if (stored_rules(v, app_cfg.rulesets_dir) or {}).get("battle_prompt")
                   == rules.get("battle_prompt") and v not in board.versions]
    limits = []
    for who, room in rooms.items():
        data, source = points(board.versions, who), board.versions
        if len(data) < 20:
            data, source = points(same_prompt, who), same_prompt
        turn = None
        if len(data) >= 20:
            n = len(data)
            mx, my = sum(t for t, _ in data) / n, sum(y for _, y in data) / n
            sxx = sum((t - mx) ** 2 for t, _ in data)
            slope = sum((t - mx) * (y - my) for t, y in data) / sxx if sxx else 0.0
            if slope > 0:
                turn = round(mx + (room - my) / slope)
        limits.append({"who": who, "room_tokens": room, "turn": turn, "from_versions": source if turn else []})
    return {"context_limits": limits}


def _board_exclusions(app_cfg: AppConfig, board: Any, entries: Dict[str, Dict[str, Dict[str, Any]]]) -> Dict[str, Any]:
    """A frozen version's board: the models of its roster that never got a board entry (DNF, no legal team; Not run
    (cost) before the run; Not yet run, held by ladder.hold) and the credit-funded models with who issued the credits. Nothing on other boards."""
    rules = stored_rules(board.versions[-1], app_cfg.rulesets_dir) or {}
    if not rules.get("frozen"):
        return {}
    from rotomarena.schedule import held
    from rotomarena.teams.draft import draft_count

    version = board.versions[-1]
    schedule = _schedule_dict(rules, app_cfg, version)
    drafts = _board_drafts(app_cfg, board.versions)
    least = rules.get("min_legal_drafts")
    never = [{"config_id": cid, "why": why} for cid, why in (schedule.get("not_run_before") or {}).items()]
    hold = app_cfg.ladder.hold.get(version)
    waiting = set(held(app_cfg.playing(version), schedule.get("roster") or [], {})) if hold else set()
    for cid in schedule.get("roster") or []:
        if board.id in entries.get(cid, {}) or cid in (schedule.get("not_run_before") or {}):
            continue
        if cid in waiting:
            if hold and cid in (hold.models or []):
                never.append({"config_id": cid, "why": "Not yet run: held back in ladder.hold (cost or availability)"})
            else:
                never.append({"config_id": cid, "why": f"Not yet run: the {' and '.join(hold.tiers)} tier is held until the "
                              "cheaper tiers have run cleanly"})
            continue
        records = drafts.get(cid) or []
        if not records:  # it never answered: the harness or its provider failed, which is no DNF (9 Dec: Drex 1.5)
            never.append({"config_id": cid, "why": "Not run: no draft could be made: its server or provider was "
                          "unavailable"})
            continue
        if least and draft_count(records[0]) < least:
            never.append({"config_id": cid, "why": f"DNF (no legal team): fewer than {least} of its drafts are its own "
                          "legal team"})
    return {"exclusions": never, "credit_funded": schedule.get("credit_funded") or {}}


def _version_facts(version: str, matches: List[MatchTelemetry], runs_dir: Path, rulesets_dir: Path) -> Dict[str, Any]:
    seeded = sum(1 for m in matches if (_battle_log(runs_dir, m.match_id).get("metadata") or {}).get("seed"))
    path = Path(rulesets_dir) / f"{version}.json"
    record = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    prereg = Path(rulesets_dir) / f"{version}.preregistration.json"
    run_path = Path(rulesets_dir) / f"{version}.run.json"
    run_data = json.loads(run_path.read_text(encoding="utf-8")) if run_path.exists() else {}
    out = {"engine": ("simulator" if seeded == len(matches) else "server" if not seeded else "mixed") if matches else None,
           "registered_at": record.get("registered_at"), "amendments": record.get("amendments", []),
           # what a frozen version published before its first game (ladder preregister)
           "preregistration": json.loads(prereg.read_text(encoding="utf-8")) if prereg.exists() else None}
    if run_data.get("run_changes"):
        out["run_changes"] = run_data["run_changes"]
    return out


def export_site(app_cfg: AppConfig, out_dir: str | Path) -> Dict[str, int]:
    """Writes meta, models, head-to-head, findings, the outcomes ledger and per-match files. Returns counts for the
    CLI. Every game of every exported version gets a match file, rated, void or excluded, and none is ever deleted:
    a file whose game is no longer exported (it shouldn't happen) is reported, not removed."""
    out = Path(out_dir)
    runs_dir = Path(app_cfg.telemetry.output_dir)
    boards = app_cfg.boards()
    states = {b.id: versions_state(app_cfg, b.versions, anchor=b.anchor) for b in boards}
    all_versions = list(dict.fromkeys(v for b in boards for v in b.versions))
    # each version once (a version on two boards is still one set of games), counted and listed, not rated
    per_version = {v: versions_state(app_cfg, [v], rate=False) for v in all_versions}
    matches = [m for v in all_versions for m in per_version[v].matches]
    excluded = [x for v in all_versions for x in per_version[v].excluded]
    retracted = load_matches(runs_dir, RETRACTED_SEASON)

    # The main board: the first bench's current board (price tiers and the home page's figures come from it)
    main_id = next((b.id for bench in app_cfg.benches for b in boards if b.bench == bench.id and not b.archived), boards[0].id)
    entries: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for b in boards:
        drafts = _board_drafts(app_cfg, b.versions)
        ids = {p.config_id for m in states[b.id].matches for p in m.players}
        ids |= {p.config_id for m, _, _ in states[b.id].excluded for p in m.players}
        left = frozenset(games_left(app_cfg, states[b.id])) if states[b.id].thinking_tags else frozenset()
        for cid in ids:
            entry = _board_entry(states[b.id], cid, app_cfg, drafts.get(cid, []), left)
            if entry:
                entries.setdefault(cid, {})[b.id] = entry
    models = _model_rows(matches + [m for m, _, _ in excluded], boards, entries, main_id, app_cfg)
    # Price tiers, by cost per game in the main benchmark at the model's own prices: list price (from c6), else what
    # its games cost without the batch discount (c5 and before), else as billed
    def own_price(stats: Dict[str, Any]) -> Optional[float]:
        for k in ("list_cost_per_game_usd", "direct_cost_per_game_usd", "cost_per_game_usd"):
            if stats.get(k) is not None:
                return stats[k]
        return None

    main_cost = {row["config_id"]: own_price(row["boards"].get(main_id) or {}) for row in models}
    tiers = price_tiers(app_cfg, {k: v or 0.0 for k, v in main_cost.items()})
    for row in models:
        own = own_price(row)
        row["tier_cost_usd"] = main_cost[row["config_id"]] if main_cost[row["config_id"]] is not None else own
        row["price_tier"] = (tier_of(row["tier_cost_usd"], tiers)
                             if row["type"] in MODEL_TYPES and row["tier_cost_usd"] is not None else None)

    written = set()
    records = []
    for m in matches:
        records.append(match_record(m, runs_dir, app_cfg))
    for m, status, reason in excluded:
        records.append(match_record(m, runs_dir, app_cfg, status=status, reason=reason))
    for r in records:
        _write_json(out / "matches" / f"{r['id']}.json", r)
        written.add(("matches", r["id"]))
    retracted_records = [match_record(m, runs_dir, app_cfg, status="retracted",
                                      reason="the v0 pilot, retracted: see the retracted page") for m in retracted]
    for r in retracted_records:
        _write_json(out / "retracted" / f"{r['id']}.json", r)
        written.add(("retracted", r["id"]))
    for m in matches + [m for m, _, _ in excluded] + retracted:
        traces = reasoning_traces(m)
        if traces:
            _write_json(out / "reasoning" / f"{m.match_id}.json", traces)
        written.add(("reasoning", m.match_id))
    orphans = [f"{sub}/{f.name}" for sub in ("matches", "retracted", "reasoning")
               for f in sorted((out / sub).glob("*.json")) if (sub, f.stem) not in written]
    _write_json(out / "outcomes.json", [_ledger_row(r) for r in records + retracted_records])
    _write_json(out / "rulesets.json", {rules_hash(m.ruleset): m.ruleset
                                        for m in matches + [m for m, _, _ in excluded] + retracted})

    # A layered version's served-name rulings (c7), one row each, so /methods and an auditor needn't read config.yaml
    _write_json(out / "served_rulings.json", served_rulings(app_cfg))
    _write_json(out / "models.json", models)
    # Each bench's teams: the drafts of its main board's own-teams versions
    drafts = []
    for board in boards:
        if not board.bench or board.id != _bench_first(boards, board.bench):
            continue
        for version in board.versions:
            rules = stored_rules(version, app_cfg.rulesets_dir) or (app_cfg.rulesets[version].model_dump() if version in app_cfg.rulesets else {})
            if rules.get("team_mode") == "draft":
                fmt = rules.get("format", "gen9ou")
                drafts += draft_rows(app_cfg, load_drafts(app_cfg.drafts_dir, version=version, fmt=fmt), version, fmt, board.bench)
    _write_json(out / "drafts.json", drafts)
    reference = REFERENCE_TEAMS  # credited community teams: tests, fixed-team benchmarks and the meta score
    _write_json(out / "reference_teams.json", json.loads(reference.read_text(encoding="utf-8")) if reference.exists() else {"teams": []})
    _write_json(out / "head_to_head.json", {b.id: _head_to_head(states[b.id]) for b in boards})
    # Findings: the main board's figures
    main_rows = [{**row, **row["boards"][main_id]} for row in models if main_id in row["boards"]]
    _write_json(out / "findings.json", findings(main_rows, retracted))
    rated = sum(len(per_version[v].outcomes) for v in all_versions)
    _write_json(out / "meta.json", {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "game": GAME,
        "formats": sorted({m.format for m in matches}),
        "version": app_cfg.ruleset.version,
        "versions": all_versions,
        # stored rules, or for a version still waiting for its first game the rules it will be played under
        "rulesets": {v: stored_rules(v, app_cfg.rulesets_dir) or (current_rules(app_cfg.playing(v)) if v in app_cfg.rulesets else None)
                     for v in all_versions},
        "rules_mismatch": sum(per_version[v].rules_mismatch for v in all_versions),
        "settings_superseded": sum(per_version[v].superseded for v in all_versions),
        "leaderboards": [{**b.model_dump(), **_board_exclusions(app_cfg, b, entries),
                          **_context_limits(app_cfg, b, per_version),
                          "rated_matches": len(states[b.id].outcomes),
                          # games void because a request outgrew the context the harness serves a model with
                          "void_context_matches": sum(1 for r in records if r["status"] == "void"
                                                      and r.get("version") in b.versions
                                                      and CONTEXT_VOID in (r.get("reason") or "")),
                          # c6: the models carrying the thinking tag, left out of the exploratory refit
                          **({"thinking_tagged": tagged(states[b.id].thinking_tags)} if states[b.id].thinking_tags else {}),
                          "models": sum(1 for r in states[b.id].ratings.values() if r.games),
                          "median_games_per_pair": _median(states[b.id].pair_games.values())} for b in boards],
        # The bench families (SWE-bench style): each with its leaderboards, the first being its main one
        "benches": [{**bench.model_dump(), "boards": [b.id for b in boards if b.bench == bench.id],
                     "main": _bench_main(boards, bench.id),
                     # every board of it archived: shown on the archive page only
                     "archived": bool([b for b in boards if b.bench == bench.id])
                                 and all(b.archived for b in boards if b.bench == bench.id),
                     # its current boards' games (all of them when the whole bench is archived)
                     "rated_matches": sum(len(states[b.id].outcomes) for b in _bench_boards(boards, bench.id)),
                     "models": len({k for b in _bench_boards(boards, bench.id)
                                    for k, r in states[b.id].ratings.items() if r.games})}
                    for bench in app_cfg.benches],
        "main_board": main_id,
        # per version: where its games were played (simulator games record a seed), when its rules were stored,
        # and the amendments recorded in data/rulesets/<version>.json
        "version_facts": {v: _version_facts(v, per_version[v].matches + [m for m, _, _ in per_version[v].excluded],
                                            runs_dir, app_cfg.rulesets_dir) for v in all_versions},
        "ruleset": app_cfg.ruleset.model_dump(),
        "ladder": app_cfg.ladder.model_dump(),
        "price_tiers": tiers,
        "matches": len(matches),
        "rated_matches": rated,
        "void_matches": len(matches) - rated,
        # of them, void because a request outgrew the context the harness serves a model with (counted apart)
        "void_context_matches": sum(1 for r in records
                                    if r["status"] == "void" and CONTEXT_VOID in (r.get("reason") or "")),
        "excluded_matches": len(excluded),
        "retracted_matches": len(retracted),
        "turns": sum(len(m.breadcrumbs) for m in matches),
        "tokens": sum((b.llm_metrics or {}).get("total_tokens", 0) for m in matches for b in m.breadcrumbs),
    })
    return {"models": len(models), "matches": len(matches), "rated": rated, "void": len(matches) - rated,
            "excluded": len(excluded), "retracted": len(retracted), "orphans": len(orphans), "orphan_files": orphans}

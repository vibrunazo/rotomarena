"""The ladder: ratings per ruleset version, placement games for new models, and top-up games where ratings overlap."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import itertools
import os
import threading
import time
from pathlib import Path
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from rotomarena.agents.factory import create_players
from rotomarena import local_servers
from rotomarena.config import AgentConfig, AppConfig
from rotomarena.costs import estimated_cost_per_game, is_free
from rotomarena.matchmaker.runner import MatchRunner
from rotomarena.rating import Rating, TwoLadders, compute_ratings, two_ladders
from rotomarena.rulesets import current_rules, draft_rules_hash, same_rules, settings_current, stored_rules
from rotomarena.thinking_tag import tagged, thinking_tags
from rotomarena.results import (Outcome, autopilot_rate, fault_rate, games_between, games_by_kind, load_matches,
                                rated_outcomes,
                                void_culprits, void_reason, withdrawals)
from rotomarena.teams.draft import draft_count, load_drafts, playable_drafts, playable_team
from rotomarena.teams.loader import Team, parse_smogon_team
from rotomarena.teams.presets import load_preset_team
from rotomarena.telemetry.breadcrumbs import MatchPlayer, MatchTelemetry


class RunHalted(RuntimeError):
    """Something outside a single game is wrong (a provider limit, games that keep coming out void). The run
    stops rather than void the rest of its schedule; placement resumes where it stopped."""


def watchdog(app_cfg: AppConfig, minutes: float, poll: float = 60.0) -> threading.Thread:
    """A thread that ends the process (exit code 4, which the run monitor's driver restarts) when nothing has moved
    for `minutes`: no decision written to runs/live and no local server writing its log. It works when the event
    loop itself is wedged, which stall_guard can't: on 10 Oct a failed server start cancelled the other stream
    mid-game, poke-env's connection thread died (InvalidStateError) and the process hung for 97 minutes."""
    live = Path(app_cfg.telemetry.output_dir) / "live"
    server_logs = Path(app_cfg.local_llm.gen).parent / "tools" / "llm" / "llamacpp" / "logs"
    started = time.time()

    def last_activity() -> float:  # live/heartbeat: the round robin waiting for resting models on purpose
        files = [*live.glob("*.jsonl"), live / "heartbeat", *server_logs.glob("server_*.log")]
        return max([started] + [f.stat().st_mtime for f in files if f.exists()])

    def watch() -> None:
        while True:
            time.sleep(poll)
            idle = (time.time() - last_activity()) / 60
            if idle > minutes:
                print(f"{time.strftime('%Y-%m-%d %H:%M')} RUN STALLED: nothing moved for {idle:.0f} minutes; "
                      "exiting so the driver restarts the run", flush=True)
                os._exit(4)

    thread = threading.Thread(target=watch, name="watchdog", daemon=True)
    thread.start()
    return thread


class RunStalled(RunHalted):
    """No player has decided anything for ladder.stall_minutes: the games can't go on. Seen on 9 Oct, when
    poke-env's connection loop crashed on a Windows socket error ("I/O operation has been aborted") and every player
    waited for a message that never came. Only a new process recovers, so the run exits (code 4) and its driver
    restarts it; the stuck games are replayed."""


async def stall_guard(players: List, minutes: float, label: str, poll: float = 30.0) -> None:
    """Raises RunStalled once no player has recorded a decision for `minutes` (a new game counts as progress)."""
    last, since = None, time.monotonic()
    while True:
        await asyncio.sleep(poll)
        state = tuple((id(p.breadcrumbs_recorder), len(p.breadcrumbs_recorder.breadcrumbs) if p.breadcrumbs_recorder else 0)
                      for p in players)
        if state != last:
            last, since = state, time.monotonic()
        elif time.monotonic() - since > minutes * 60:
            raise RunStalled(f"{label}: no decision for {minutes:.0f} minutes; the connection to Showdown is dead")


@dataclass
class LadderState:
    matches: List[MatchTelemetry]
    outcomes: List[Outcome]
    ratings: Dict[str, Rating]
    pair_games: Dict[frozenset, int]
    rules_mismatch: int = 0  # games left out because their recorded rules differ from their version's
    superseded: int = 0  # games left out because a player's per-model rules changed since (replayed under the new)
    # the games left out, each with its status ("excluded_rules" or "excluded_settings") and why: published, not rated
    excluded: List[Tuple[MatchTelemetry, str, str]] = field(default_factory=list)
    versions: List[str] = field(default_factory=list)  # the ruleset versions these games are of
    # c6's two ladders: rated games per (pair, kind), the two fits with Main (`ratings` is then Main), and the same
    # refitted on language models' games alone (a check published beside them). None/empty before c6
    kind_games: Dict[Tuple[frozenset, Optional[str]], int] = field(default_factory=dict)
    ladders: Optional[TwoLadders] = None
    llm_only: Optional[TwoLadders] = None
    # c6's thinking tag ({config id: its figures}, thinking_tag.py) over the rated games, and the exploratory refit
    # without the tagged models (None when none is tagged): published on /methods, never on a board. Nothing else
    # reads either: no rating, schedule or gate
    thinking_tags: Dict[str, Dict] = field(default_factory=dict)
    untagged: Optional[TwoLadders] = None

    def games(self, a: str, b: str, kind: Optional[str] = None) -> int:
        """Rated games between a and b: of one kind ("own_team", "mirror"), or of every kind."""
        if kind is None:
            return self.pair_games.get(frozenset((a, b)), 0)
        return self.kind_games.get((frozenset((a, b)), kind), 0)

    @property
    def void_count(self) -> int:
        return len(self.matches) - len(self.outcomes)


def version_state(app_cfg: AppConfig, rate: bool = True) -> LadderState:
    """Every match of the ruleset version being played, rated against its benchmark's anchor (rate=False: counted
    only, no ratings)."""
    return versions_state(app_cfg, [app_cfg.ruleset.version], rate, anchor=app_cfg.anchor_for())


def versions_state(app_cfg: AppConfig, versions: List[str], rate: bool = True,
                   anchor: Optional[str] = None) -> LadderState:
    """Every match of these ruleset versions, rated together (a leaderboard). A game whose recorded rules differ
    from its version's stored rules is left out and counted. rate=False skips the ratings (and their bootstrap,
    seconds of CPU) for callers that only count games."""
    matches, excluded = [], []
    for version in versions:
        stored = stored_rules(version, app_cfg.rulesets_dir)
        for m in load_matches(app_cfg.telemetry.output_dir, version):
            if stored is not None and not same_rules(m.ruleset, stored, [p.config_id for p in m.players]):
                excluded.append((m, "excluded_rules", f"its recorded rules differ from version {version}'s stored rules"))
            elif (stored or {}).get("frozen") and any(t.startswith("relay:") for t in m.tags):
                # from c6 a game answered by hand through a chat app is an exhibition, never rated
                excluded.append((m, "excluded_rules", "relayed by hand through a chat app: an exhibition, not rated"))
            elif not settings_current(m, app_cfg):
                excluded.append((m, "excluded_settings", "a player's per-model settings (thinking exception, provider "
                                 "routing or agent version) have changed since: its games under the old ones are replayed"))
            else:
                matches.append(m)
        if (stored or {}).get("frozen"):  # c6: a DNF or not-run model's games are published, unrated
            from rotomarena.gate import load_run, rulings, unrated_models

            out = unrated_models(stored, [m for m in matches if m.ruleset.get("version") == version],
                                 load_run(app_cfg, version), rulings(app_cfg, version))

            def unrated_by(m) -> Optional[str]:
                """Why this game is unrated, or None: a model's every game, or (c7) its games from a match on."""
                for p in m.players:
                    if p.config_id in out and (out[p.config_id][1] is None or m.match_id >= out[p.config_id][1]):
                        return out[p.config_id][0]
                return None
            for m in [m for m in matches if m.ruleset.get("version") == version and unrated_by(m)]:
                matches.remove(m)
                excluded.append((m, "excluded_withdrawn", unrated_by(m)))
    mismatch = sum(1 for _, status, _ in excluded if status == "excluded_rules")
    superseded = sum(1 for _, status, _ in excluded if status == "excluded_settings")
    outcomes = rated_outcomes(matches, app_cfg.ladder.max_autopilot)
    anchor = anchor or app_cfg.ladder.anchor
    ladders = llm_only = untagged = None
    rated_ids = {o.match_id for o in outcomes}
    tag_settings = (stored_rules(versions[-1], app_cfg.rulesets_dir) or {}).get("thinking_tag") if versions else None
    tags = thinking_tags([m for m in matches if m.match_id in rated_ids], tag_settings)
    if rate and any(o.match_kind for o in outcomes):  # c6: two ladders and their mean
        settings = dict(anchor=anchor, anchor_rating=app_cfg.ladder.anchor_rating,
                        bootstrap_samples=app_cfg.ladder.bootstrap_samples)
        ladders = two_ladders(outcomes, **settings)
        llms = {p.config_id for m in matches for p in m.players if p.agent_type == "direct_llm"}
        llm_only = two_ladders([o for o in outcomes if o.p1 in llms and o.p2 in llms], **settings)
        out = set(tagged(tags)) - {anchor}  # the anchor is never left out: it fixes the scale
        if out:
            untagged = two_ladders([o for o in outcomes if o.p1 not in out and o.p2 not in out], **settings)
        ratings = ladders.main
    else:
        ratings = compute_ratings(outcomes, anchor=anchor, anchor_rating=app_cfg.ladder.anchor_rating,
                                  bootstrap_samples=app_cfg.ladder.bootstrap_samples) if rate else {}
    return LadderState(matches, outcomes, ratings, games_between(outcomes), mismatch, superseded, excluded,
                       list(versions), games_by_kind(outcomes), ladders, llm_only, tags, untagged)


def control_opponents(config_id: str, app_cfg: AppConfig, force: bool = False,
                      log: Callable[[str], None] = print) -> List[str]:
    """The control bots a model meets first: every active one, whatever the model costs (c6: every contestant plays
    the three bots; a cost-based exception would leave the dearest models off the one scale the bots are on)."""
    return [k for k, a in app_cfg.agents.items() if a.role == "control" and a.active and k != config_id]


def fixed_placement_opponents(config_id: str, agents: Dict[str, AgentConfig]) -> List[str]:
    """Every anchor plus one sparring partner (not the model itself)."""
    anchors = [k for k, a in agents.items() if a.role == "anchor" and k != config_id]
    sparring = [k for k, a in agents.items() if a.role == "sparring" and k != config_id]
    return anchors + sparring[:1]


def closest_rated_llm(
    config_id: str, agents: Dict[str, AgentConfig], ratings: Dict[str, Rating], exclude: List[str]
) -> Optional[str]:
    """The ranked LLM whose rating is nearest to this model's provisional rating."""
    me = ratings.get(config_id)
    if not me or not me.ranked:
        return None
    candidates = [
        k for k, a in agents.items()
        if a.is_model and k != config_id and k not in exclude and k in ratings and ratings[k].ranked
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda k: abs(ratings[k].rating - me.rating))


def fill_pairs(state: LadderState, agents: Dict[str, AgentConfig], free_only: bool = True) -> List[Tuple[str, str]]:
    """Neighbouring models whose confidence intervals overlap, most overlap per game played first."""
    ranked = sorted(
        (r for r in state.ratings.values() if r.ranked and r.config_id in agents),
        key=lambda r: r.rating,
    )
    scored = []
    for low, high in zip(ranked, ranked[1:]):
        overlap = min(low.ci_high, high.ci_high) - max(low.ci_low, high.ci_low)
        if overlap <= 0:
            continue
        if free_only and not (is_free(agents[low.config_id]) and is_free(agents[high.config_id])):
            continue
        scored.append((overlap / (1 + state.games(low.config_id, high.config_id)), (high.config_id, low.config_id)))
    return [pair for _, pair in sorted(scored, reverse=True)]


def _pair_matches(app_cfg: AppConfig, id_a: str, id_b: str) -> List[MatchTelemetry]:
    """This version's matches between two registry entries, oldest first, void ones included."""
    pair = {id_a, id_b}
    return [
        m for m in load_matches(app_cfg.telemetry.output_dir, app_cfg.ruleset.version)
        if m.player("p1") and m.player("p2") and {m.player("p1").config_id, m.player("p2").config_id} == pair
    ]


class ModelUnavailable(RunHalted):
    """Models that can't play now: a provider limit (credits, a daily quota, a rate limit that outlasted the backoff),
    games going void because a model keeps failing (its provider down), or a local server that won't start. The round
    robin rests them and tries their pairs again later (ladder.rest_minutes); placement and fill stop."""

    def __init__(self, message: str, config_ids: List[str]):
        super().__init__(message)
        self.config_ids = config_ids


def check_halt(label: str, players: List, new_matches: List[MatchTelemetry], max_autopilot: float) -> None:
    """Raises ModelUnavailable when a player hit a provider limit, or the last two games of this set were void
    because the same model was on autopilot in both; RunHalted when they were void for another reason."""
    for player in players:
        limit = getattr(player, "provider_limit", None)
        if limit:
            raise ModelUnavailable(f"{label}: provider limit reached: {limit}", [player.identity.config_id])
    last = new_matches[-2:]
    reasons = [void_reason(m, max_autopilot) for m in last]
    if len(reasons) == 2 and all(reasons):
        # who voided them, by each game's own rule (from c6: infrastructure failures, not autopilot)
        failing = [set(void_culprits(m, max_autopilot)) for m in last]
        culprits = sorted(failing[0] & failing[1])
        if culprits:
            raise ModelUnavailable(f"{label}: two void games in a row ({reasons[-1]})", culprits)
        raise RunHalted(f"{label}: two void games in a row ({reasons[-1]})")


def lane_count(agent_a: AgentConfig, agent_b: AgentConfig, app_cfg: AppConfig, remaining: int) -> int:
    """Games of a set played at once: the ladder's setting, capped by either player's own limit."""
    limits = [app_cfg.ladder.parallel_games, remaining, agent_a.max_parallel_games, agent_b.max_parallel_games]
    return min(n for n in limits if n is not None)


def games_played(app_cfg: AppConfig, config_id: str) -> int:
    """Every game this registry entry has played in the version being played, voided ones included (each one cost
    tokens), except those voided by hand (MatchTelemetry.voided: our decision, such as a prompt fixed after they
    were played, shouldn't use up a model's games). The cap counts per version, so a new benchmark gets its own
    budget."""
    return sum(1 for m in load_matches(app_cfg.telemetry.output_dir, app_cfg.ruleset.version)
               if any(p.config_id == config_id for p in m.players) and settings_current(m, app_cfg) and not m.voided)


def cap_exempt(app_cfg: AppConfig, a: str, b: str) -> bool:
    """Whether this pair plays even past a player's game cap (ladder.cap_exempt_pairs, ladder.best_of_three)."""
    return any({a, b} == set(pair) for pair in app_cfg.ladder.cap_exempt_pairs + best_of_three(app_cfg))


def best_of_three(app_cfg: AppConfig) -> List[List[str]]:
    """The pairs playing a best of three in the version being played."""
    return app_cfg.ladder.best_of_three.get(app_cfg.ruleset.version, [])


def pair_target(app_cfg: AppConfig, state: LadderState, a: str, b: str, games_per_pair: int) -> int:
    """How many valid games this pair plays in the round robin: games_per_pair, or for a best of three
    (ladder.best_of_three) a deciding third game once its first two stand level."""
    if not any({a, b} == set(pair) for pair in best_of_three(app_cfg)):
        return games_per_pair
    games = [o for o in state.outcomes if {o.p1, o.p2} == {a, b}]
    score_a = sum(o.score_p1 if o.p1 == a else 1 - o.score_p1 for o in games)
    return max(games_per_pair, 3 if len(games) >= 2 and score_a == len(games) / 2 else 2)


def game_cap(app_cfg: AppConfig, agent: AgentConfig) -> Optional[int]:
    """Its game cap in the version being played (AgentConfig.cap), held under the version's check-run ceiling
    (ladder.ceiling) unless it is a placement opponent; None: no cap. A version with a schedule (c6) has none: its
    schedule sets every model's games and its dollar limits stop the spending (11 Dec: the registry's c5 caps stopped
    c6's API models at 8 games, or at none)."""
    if app_cfg.ruleset.schedule:
        return None
    cap = agent.cap(app_cfg.ruleset.version)
    ceiling = app_cfg.ladder.ceiling.get(app_cfg.ruleset.version)
    if ceiling is None or not agent.is_model or agent.name in placement_opponents(app_cfg):
        return cap
    return ceiling if cap is None else min(cap, ceiling)


def games_left(app_cfg: AppConfig, agent: AgentConfig) -> int:
    cap = game_cap(app_cfg, agent)
    return max(cap - games_played(app_cfg, agent.name), 0) if cap is not None else 10**9


def _drafts_of(agent: AgentConfig, app_cfg: AppConfig) -> List[Tuple[int, Dict]]:
    """[(draft index, draft record)] a model may play under the version (its playable drafts); raises if it has none,
    or (frozen versions) if they were made under other rules than the version's stored ones."""
    record = load_drafts(app_cfg.drafts_dir, version=app_cfg.ruleset.version, fmt=app_cfg.ruleset.format).get(agent.name)
    drafts = playable_drafts(record) if record else []
    if not drafts:
        raise ValueError(f"{agent.name} has no team of its own yet: run `rotomarena teams draft {agent.name}`")
    if app_cfg.ruleset.frozen:  # a frozen version plays only drafts made under its stored rules
        stored = stored_rules(app_cfg.ruleset.version, app_cfg.rulesets_dir)
        if any(d.get("rules_hash") != draft_rules_hash(stored or {}, agent.name) for d in drafts):
            raise ValueError(f"{agent.name}'s drafts were made under other rules than {app_cfg.ruleset.version}'s "
                             f"stored ones: it can't play them")
    every = [record] + list(record.get("more") or [])
    return [(d.get("draft_index") or next(i for i, x in enumerate(every, 1) if x is d), d) for d in drafts]


def opponent_group(app_cfg: AppConfig, config_id: str) -> str:
    """Whom a draft was played against, for rotation: PokéChamp, the two other bots together, or a model."""
    agent = app_cfg.agents.get(config_id)
    if agent and agent.type == "pokechamp":
        return "pokechamp"
    return "other bots" if agent and agent.role == "control" else "models"


def _digest(*parts: Any) -> str:
    """A tie-break that is the same in every process (Python's hash() of a string isn't)."""
    return hashlib.sha256("|".join(map(str, parts)).encode("utf-8")).hexdigest()


def plan_drafts(app_cfg: AppConfig, owner: str, opponent: str, kind: str, games: List[int],
                matches: Optional[List[MatchTelemetry]] = None) -> Dict[int, int]:
    """{game: draft index}: which of `owner`'s drafts each of these games of a set plays. Least used first: its uses
    in games of this kind against the same opponent group (so PokéChamp's six mirrors cover all six drafts, and Max
    Damage and Chimps together cover four different ones), then its uses in games of this kind, then a digest of
    (model, opponent, kind, game, draft). Planned for the whole set at once, counting each game as it is assigned:
    a set's games start together in parallel lanes."""
    drafts = [i for i, _ in _drafts_of(app_cfg.agents[owner], app_cfg)]
    group = opponent_group(app_cfg, opponent)
    vs_group, of_kind = {i: 0 for i in drafts}, {i: 0 for i in drafts}
    for m in matches if matches is not None else load_matches(app_cfg.telemetry.output_dir, app_cfg.ruleset.version):
        if m.match_kind != kind:
            continue
        played = {p.draft_index for p in m.players if p.draft_owner == owner and p.draft_index in of_kind}
        other = next((p.config_id for p in m.players if p.config_id != owner), None)
        for i in played:  # a mirror's two sides hold the same draft: one use
            of_kind[i] += 1
            if other is not None and opponent_group(app_cfg, other) == group:
                vs_group[i] += 1
    out = {}
    for game in games:
        pick = min(drafts, key=lambda i: (vs_group[i], of_kind[i], _digest(owner, opponent, kind, game, i)))
        out[game] = pick
        vs_group[pick] += 1
        of_kind[pick] += 1
    return out


def mirror_owner(a: str, b: str, game: int) -> str:
    """Whose draft a model-against-model mirror game plays: each side's in turn, starting from a digest of the pair,
    so the owner doesn't follow the side (sides alternate with the game number too)."""
    first = int(_digest(*sorted((a, b))), 16) % 2
    return sorted((a, b))[(game + first) % 2]


def _team(agent: AgentConfig, app_cfg: AppConfig, index: int) -> Team:
    draft = dict(_drafts_of(agent, app_cfg))[index]
    team = parse_smogon_team(draft["team"], name=f"{agent.display_name or agent.name}'s team")
    team.draft_owner, team.draft_index = agent.name, index
    return team


def plan_teams(agent_a: AgentConfig, agent_b: AgentConfig, app_cfg: AppConfig, games: List[int],
               kind: Optional[str]) -> Dict[int, Tuple[Optional[Team], Optional[Team]]]:
    """{game: (A's team, B's team)} for these games of a set. Draft mode: an own-team game gives each model one of
    its own drafts; a mirror gives both sides one draft, a model's against a control bot (which can't build one),
    and in a model-against-model mirror each side's in turn (mirror_owner). Drafts rotate (plan_drafts). Fixed
    mode: the ruleset's two teams; random formats deal them."""
    if app_cfg.ruleset.team_mode == "random":
        return {g: (None, None) for g in games}
    if app_cfg.ruleset.team_mode != "draft":
        fixed = tuple(load_preset_team(t) for t in app_cfg.ruleset.teams)
        return {g: fixed for g in games}
    a, b = agent_a.name, agent_b.name
    matches = load_matches(app_cfg.telemetry.output_dir, app_cfg.ruleset.version)
    if kind == "own_team":
        mine, theirs = (plan_drafts(app_cfg, a, b, kind, games, matches), plan_drafts(app_cfg, b, a, kind, games, matches))
        return {g: (_team(agent_a, app_cfg, mine[g]), _team(agent_b, app_cfg, theirs[g])) for g in games}
    if "control" in (agent_a.role, agent_b.role):
        owner = agent_b if agent_a.role == "control" else agent_a
        other = a if owner is agent_b else b
        plan = plan_drafts(app_cfg, owner.name, other, "mirror", games, matches)
        return {g: (_team(owner, app_cfg, plan[g]),) * 2 for g in games}
    out = {}
    for g in games:
        owner = agent_a if mirror_owner(a, b, g) == a else agent_b
        other = b if owner is agent_a else a
        index = plan_drafts(app_cfg, owner.name, other, "mirror", [g], matches)[g]
        out[g] = (_team(owner, app_cfg, index),) * 2
        matches = matches + [_planned(owner.name, other, index)]  # counted for the next game of the set
    return out


def _planned(owner: str, other: str, index: int) -> MatchTelemetry:
    """A stand-in for a mirror game planned but not played yet, for plan_drafts' counts."""
    players = [MatchPlayer(config_id=x, display_name=x, agent_type="", username=x, role=r, draft_owner=owner,
                           draft_index=index) for x, r in ((owner, "p1"), (other, "p2"))]
    return MatchTelemetry(match_id="planned", match_kind="mirror", players=players)


def round_robin_ids(app_cfg: AppConfig, log: Callable[[str], None] = lambda msg: None) -> List[str]:
    """Who plays the round robin: every active model with a team of its own under this version (a model without one
    yet, say its provider was down, joins later), and the active control bots, which borrow their opponent's."""
    ids = [k for k, a in app_cfg.agents.items() if a.is_model and a.active]
    schedule = app_cfg.ruleset.schedule
    if schedule and schedule.roster:  # c6: the roster's models only (the rest aren't in the run, nothing to say)
        ids = [k for k in ids if k in schedule.roster]
    if app_cfg.ruleset.team_mode == "draft":
        from rotomarena.schedule import held

        drafts = load_drafts(app_cfg.drafts_dir, version=app_cfg.ruleset.version, fmt=app_cfg.ruleset.format)
        least = app_cfg.ruleset.min_legal_drafts
        waiting = set(held(app_cfg, ids, {}))  # by the hold's estimates: a held model drafts nothing yet
        for k in [k for k in ids if not playable_team(drafts.get(k) or {})]:
            log(f"{k} sits out: " + (
                "held (ladder.hold), it drafts when the hold is lifted" if k in waiting and k not in drafts else
                "DNF (no legal team): none of its drafts is its own legal team" if least and k in drafts else
                f"no team of its own under {app_cfg.ruleset.version} yet (rotomarena teams draft {k})"))
            ids.remove(k)
        stored = stored_rules(app_cfg.ruleset.version, app_cfg.rulesets_dir) or {}
        from rotomarena.gate import rulings
        for k, why in withdrawals(load_matches(app_cfg.telemetry.output_dir, app_cfg.ruleset.version), stored,
                                  rulings(app_cfg)).items():
            if k in ids:
                log(f"{k} sits out: {why}")
                ids.remove(k)
        least = app_cfg.ruleset.min_legal_drafts
        for k in [k for k in ids if least and draft_count(drafts[k]) < least]:
            log(f"{k} sits out: DNF (no legal team): {draft_count(drafts[k])} of its drafts are its own legal team, "
                f"fewer than {least}")
            ids.remove(k)
    return ids + [k for k, a in app_cfg.agents.items() if a.role == "control" and a.active]


def round_robin_pairs(ids: List[str]) -> List[Tuple[str, str]]:
    """Every pair once, in rounds where each model plays at most one game (the circle method), so a run stopped
    halfway has given every model about the same number of games."""
    players: List[Optional[str]] = list(ids) + ([None] if len(ids) % 2 else [])
    n, pairs = len(players), []
    for r in range(n - 1):
        for i in range(n // 2):
            a, b = players[i], players[n - 1 - i]
            if a and b:
                pairs.append((a, b) if r % 2 == 0 else (b, a))
        players = [players[0], players[-1], *players[1:-1]]
    return pairs


def quick_pairs_first(pairs: List[Tuple[str, str]], app_cfg: AppConfig) -> List[Tuple[str, str]]:
    """The quickest pairs first, so most models are rated early: a local model's game takes tens of minutes, an API
    model's a few. A model is rated once its games connect it to the anchor, so the anchor's pairs with API models
    open, then API models among themselves, then pairs with one local model, the anchor's with local models, and
    local against local last. Within a tier the balanced rounds keep their order. Pairs with a model in
    ladder.play_last (slow local models) come after all of those, fewest such models first."""
    anchor = app_cfg.anchor_for()

    def tier(pair: Tuple[str, str]) -> int:
        local = [x for x in pair if app_cfg.agents[x].provider == "local"]
        others = [x for x in local if x != anchor]
        if anchor in pair:
            return 0 if not others else 3
        return {0: 1, 1: 2}.get(len(local), 4)

    last = set(app_cfg.ladder.play_last)
    return sorted(pairs, key=lambda pair: (sum(x in last for x in pair), tier(pair)))


def chosen_opponents(pairs: List[Tuple[str, str]], app_cfg: AppConfig) -> List[Tuple[str, str]]:
    """Leaves out the pairs a model's `opponents` list for this version doesn't name."""
    version = app_cfg.ruleset.version

    def allowed(x: str, other: str) -> bool:
        chosen = app_cfg.agents[x].opponents.get(version)
        return chosen is None or other in chosen

    return [(a, b) for a, b in pairs if allowed(a, b) and allowed(b, a)]


def strongest_opponents(pairs: List[Tuple[str, str]], app_cfg: AppConfig, state: LadderState,
                         games_per_pair: int, log: Callable[[str], None] = print) -> List[Tuple[str, str]]:
    """A model whose game cap can't cover all its pairs spends it on its strongest opponents: the highest rated,
    down the ladder while the cap lasts (models not rated yet last); its pairs with the rest are dropped. Sonnet and
    Opus play only the top 5 in c4; without this the order of the rounds decided whom a capped model met. Games
    already played count against the cap wherever they were played."""
    version = app_cfg.ruleset.version
    drop: set = set()
    for x, agent in app_cfg.agents.items():
        cap = game_cap(app_cfg, agent)
        mine = [p for p in pairs if x in p]
        if cap is None or not mine:
            continue
        exempt = [p for p in mine if cap_exempt(app_cfg, *p)]
        budget = cap - sum(max(pair_target(app_cfg, state, *p, games_per_pair), state.games(*p)) for p in exempt)
        ranked = [p for p in mine if p not in exempt]

        def strength(pair: Tuple[str, str]) -> float:
            other = state.ratings.get(pair[0] if pair[1] == x else pair[1])
            return float("-inf") if other is None or other.rating is None else other.rating

        ranked.sort(key=strength, reverse=True)
        kept_cost, dropped = 0, []
        for i, p in enumerate(ranked):
            cost = max(games_per_pair, state.games(*p))
            # keeping it must leave room for the games already played in every pair after it, should those be dropped;
            # the last one kept may be a short set (a cap of 2 against sets of 3: one pair, 2 games)
            if kept_cost + sum(state.games(*q) for q in ranked[i + 1:]) < budget:
                kept_cost += cost
            else:
                dropped.append(p)
        if dropped:
            drop.update(dropped)
            names = [q[0] if q[1] == x else q[1] for q in dropped]
            log(f"{x}: its cap of {cap} games covers its {len(ranked) - len(dropped)} strongest opponents; "
                f"it skips {', '.join(names)}")
    return [p for p in pairs if p not in drop]


def schedule(app_cfg: AppConfig, state: LadderState, games_per_pair: int,
             log: Callable[[str], None] = lambda msg: None) -> List[Tuple[str, str]]:
    """The round robin's pairs in playing order, as the run plays them and the run monitor plans them. `state` must
    carry ratings (strongest_opponents ranks by them)."""
    pairs = quick_pairs_first(round_robin_pairs(round_robin_ids(app_cfg, log)), app_cfg)
    # Two control bots: each borrows its opponent's team, and neither has one (PokéChamp against the chimps crashed
    # the run on 11 Oct). They measure models, not each other.
    pairs = [p for p in pairs if not all(app_cfg.agents[x].role == "control" for x in p)]
    # A neighbours-paired model (expensive) plays only its placement here; its other games come after (neighbours)
    placement = set(placement_opponents(app_cfg))
    pairs = [(a, b) for a, b in pairs
             if not any(pairing(app_cfg, x) == "neighbours" and y not in placement for x, y in ((a, b), (b, a)))]
    if app_cfg.ruleset.version in app_cfg.ladder.ceiling:  # a check run: every model against free opponents only
        pairs = [(a, b) for a, b in pairs if (a in placement) != (b in placement)]
        # the anchor first, then the control bots as configured (PokéChamp before the chimps: full-length games)
        order = placement_opponents(app_cfg)
        pairs.sort(key=lambda p: order.index(p[0] if p[0] in order else p[1]))
    return strongest_opponents(chosen_opponents(pairs, app_cfg), app_cfg, state, games_per_pair, log)


def pairing(app_cfg: AppConfig, config_id: str) -> str:
    """How this model meets the field in the version being played (AgentConfig.pairing)."""
    return app_cfg.agents[config_id].pairing.get(app_cfg.ruleset.version, "everyone")


def placement_opponents(app_cfg: AppConfig) -> List[str]:
    """Who a neighbours-paired model plays first: the version's anchor and the active control bots, all free."""
    anchor = app_cfg.anchor_for()
    controls = [k for k, a in app_cfg.agents.items() if a.role == "control" and a.active]
    return ([anchor] if anchor in app_cfg.agents else []) + [k for k in controls if k != anchor]


async def neighbours(app_cfg: AppConfig, games_per_pair: int, log: Callable[[str], None] = print) -> None:
    """After the round robin: each neighbours-paired model plays, set by set, whoever is nearest its current rating
    (results there are in doubt; a set against a far weaker or stronger model says little), until its game cap or
    until its rating is precise enough (ladder.precision). An opponent is met at most ladder.neighbour_repeats sets.
    One model at a time; each set's games run at once as usual. Resumable: it starts from the games played."""
    ids = round_robin_ids(app_cfg)
    limit = games_per_pair * app_cfg.ladder.neighbour_repeats
    for x in [k for k in ids if pairing(app_cfg, k) == "neighbours"]:
        skipped: set = set()  # opponents that couldn't play this run
        while True:
            state = version_state(app_cfg)  # rated, with intervals: every set moves them
            mine = state.ratings.get(x)
            if games_left(app_cfg, app_cfg.agents[x]) <= 0:
                log(f"neighbours: {x} reached its game cap")
                break
            if mine is None or mine.rating is None:
                log(f"neighbours: {x} isn't rated yet: its placement games must connect it to the anchor first")
                break
            half = (mine.ci_high - mine.ci_low) / 2 if mine.ci_high is not None and mine.ci_low is not None else None
            if half is not None and half <= app_cfg.ladder.precision:
                log(f"neighbours: {x} is rated {mine.rating:.0f} +-{half:.0f}, within ladder.precision: done")
                break
            options = []
            for k in ids:
                theirs = state.ratings.get(k)
                if k == x or k in skipped or theirs is None or theirs.rating is None:
                    continue
                if state.games(x, k) >= limit:
                    continue
                if game_cap(app_cfg, app_cfg.agents[k]) is not None and games_left(app_cfg, app_cfg.agents[k]) <= 0 \
                        and not cap_exempt(app_cfg, x, k):
                    continue
                options.append((abs(theirs.rating - mine.rating), k))
            if not options:
                log(f"neighbours: {x} has no opponent left within ladder.neighbour_repeats")
                break
            _, opponent = min(options)
            done = state.games(x, opponent)
            theirs = state.ratings[opponent]
            log(f"{time.strftime('%Y-%m-%d %H:%M')} neighbours: {x} ({mine.rating:.0f}"
                + (f" +-{half:.0f}" if half is not None else "") + f") vs {opponent} ({theirs.rating:.0f}), "
                f"{done} games so far")
            try:
                played = await play_set(x, opponent, app_cfg, done, games=done + games_per_pair)
            except ModelUnavailable as e:
                log(f"neighbours: {', '.join(e.config_ids)} unavailable: {str(e)[:200]}")
                if x in e.config_ids:
                    break
                skipped.add(opponent)
                continue
            except local_servers.ServerStartFailed as e:
                log(f"neighbours: {opponent}'s server didn't start: {str(e)[:200]}")
                skipped.add(opponent)
                continue
            if not played:  # its cap or the opponent's left no room
                skipped.add(opponent)


def split_streams(pairs: List[Tuple[str, str]], app_cfg: AppConfig) -> Tuple[list, list]:
    """(pairs with a local model, the rest), each keeping its order: the first need the GPU, the second only APIs,
    so the two play side by side."""
    indexed = list(enumerate(pairs, 1))
    gpu = [(i, p) for i, p in indexed if local_servers.local_agents([app_cfg.agents[x] for x in p])]
    return gpu, [(i, p) for i, p in indexed if (i, p) not in gpu]


async def round_robin(app_cfg: AppConfig, games_per_pair: int, log: Callable[[str], None] = print) -> None:
    """Every model plays every other one (and the control bot), pair by pair in balanced rounds, so coverage grows evenly.
    A pair's games (one from each side) run at once: each model's requests are then batched by its server, which
    for two local models costs about one game's time instead of two. Pairs with a local model and pairs without
    one play in two streams at once (the second never touches the GPU). Resumable."""
    pairs = schedule(app_cfg, version_state(app_cfg), games_per_pair, log)
    gpu, api = split_streams(pairs, app_cfg)
    playing: Dict[Tuple[str, str], int] = {}  # sets now playing -> the game count each stops at

    def promised(x: str) -> int:
        """Games of model x the sets now playing will still add, so the other stream leaves them out of its cap."""
        state = version_state(app_cfg, rate=False)
        return sum(max(stop - state.games(*pair), 0) for pair, stop in playing.items() if x in pair)

    rest_until: Dict[str, float] = {}  # models resting (ModelUnavailable) -> when to try them again
    rests: Dict[str, int] = {}  # how often each has rested this run
    gave_up: set = set()  # models that rested ladder.max_rests times: their pairs wait for the next run
    heartbeat = Path(app_cfg.telemetry.output_dir) / "live" / "heartbeat"  # the watchdog: waiting, not hung

    def rest(config_ids: List[str], why: str) -> None:
        for x in config_ids:
            rests[x] = rests.get(x, 0) + 1
            if rests[x] > app_cfg.ladder.max_rests:
                gave_up.add(x)
                log(f"{time.strftime('%Y-%m-%d %H:%M')} {x} still unavailable after {app_cfg.ladder.max_rests} rests: "
                    f"its pairs wait for the next run ({why[:200]})")
                continue
            minutes = min(app_cfg.ladder.rest_minutes * 2 ** (rests[x] - 1), 240)
            rest_until[x] = time.time() + minutes * 60
            log(f"{time.strftime('%Y-%m-%d %H:%M')} {x} sits out for {minutes:.0f} min, then its pairs are tried "
                f"again: {why[:300]}")

    def unavailable(pair: Tuple[str, str]) -> set:
        return {x for x in pair if x in gave_up or rest_until.get(x, 0) > time.time()}
    # A model limited to one game at a time (Gemma, for its provider's rate limit) plays in one stream at a time
    single = {k: asyncio.Lock() for k, a in app_cfg.agents.items() if a.max_parallel_games == 1}

    async def stream(items: list) -> None:
        queue = list(items)  # pairs still to play; a resting model's pairs wait at the back
        while queue:
            queue = [item for item in queue if not set(item[1]) & gave_up]
            ready = [item for item in queue if not unavailable(item[1])]
            if not ready:
                if not queue:
                    break
                wake = min(rest_until[x] for _, pair in queue for x in pair if rest_until.get(x, 0) > time.time())
                log(f"{time.strftime('%Y-%m-%d %H:%M')} only resting models' pairs are left in this stream: waiting "
                    f"{(wake - time.time()) / 60:.0f} min")
                while time.time() < wake:
                    heartbeat.parent.mkdir(parents=True, exist_ok=True)
                    heartbeat.touch()
                    await asyncio.sleep(min(60, max(wake - time.time(), 1)))
                continue
            item = ready[0]
            queue.remove(item)
            i, (a, b) = item
            async with contextlib.AsyncExitStack() as held:
                for x in sorted({a, b} & set(single)):  # always in the same order: no deadlock
                    await held.enter_async_context(single[x])
                while True:  # once more for a best of three's deciding game
                    state = version_state(app_cfg, rate=False)  # counting only: every pair asks
                    done, target = state.games(a, b), pair_target(app_cfg, state, a, b, games_per_pair)
                    if done >= target:
                        break
                    stop = target
                    if not cap_exempt(app_cfg, a, b):
                        for x in (a, b):
                            if game_cap(app_cfg, app_cfg.agents[x]) is not None:
                                stop = min(stop, done + games_left(app_cfg, app_cfg.agents[x]) - promised(x))
                    if stop <= done:
                        log(f"pair {i}/{len(pairs)}: {a} vs {b} skipped: a model reached its game cap")
                        break
                    log(f"pair {i}/{len(pairs)}: {a} vs {b} ({done}/{target} valid games so far)")
                    playing[(a, b)] = stop
                    try:
                        await play_set(a, b, app_cfg, done, games=stop)
                    except ModelUnavailable as e:  # it sits out; the others play on, its pairs come back later
                        rest(e.config_ids, str(e))
                        queue.append(item)
                        break
                    except local_servers.ServerStartFailed as e:  # its local model sits out like an unreachable one
                        rest([x.name for x in local_servers.local_agents([app_cfg.agents[a], app_cfg.agents[b]])],
                             f"its local server didn't start ({str(e).splitlines()[0]})")
                        queue.append(item)
                        break
                    finally:
                        del playing[(a, b)]

    try:
        async with asyncio.TaskGroup() as group:  # a halt in either stream stops both
            group.create_task(stream(gpu))
            group.create_task(stream(api))
    except ExceptionGroup as failed:
        raise failed.exceptions[0] from failed  # callers catch RunHalted itself
    await neighbours(app_cfg, games_per_pair, log)  # the expensive models' games, against settled ratings


# {config id: the lane numbers its players use right now}. Showdown names must be unique, so a model playing two
# games at once (lanes of a set, or both streams) numbers all but one; a model playing one game keeps a clean name.
_lanes_in_use: Dict[str, set] = {}


def take_lane(config_id: str) -> int:
    """The lowest lane number this model isn't using (1: its plain name)."""
    used = _lanes_in_use.setdefault(config_id, set())
    lane = next(n for n in range(1, len(used) + 2) if n not in used)
    used.add(lane)
    return lane


def release_lane(config_id: str, lane: int) -> None:
    _lanes_in_use.get(config_id, set()).discard(lane)


def rounds(first_game: int, n_games: int, parallel: int) -> List[List[int]]:
    """The games of a set (0-based, as in series_schedule) grouped into rounds played at once."""
    games = list(range(first_game, first_game + n_games))
    return [games[i:i + parallel] for i in range(0, len(games), parallel)]


async def play_set(id_a: str, id_b: str, app_cfg: AppConfig, already_played: int, games: Optional[int] = None,
                   match_kind: Optional[str] = None) -> int:
    """Plays the rest of a set between two registry entries; returns how many games were played.
    Up to ladder.parallel_games games run at once, each by its own pair of players (a lane). Between rounds the
    run checks for halts and restarts crashed local servers, as it did between games when they ran one by one."""
    remaining = (games or app_cfg.ladder.games_per_set) - already_played
    agent_a, agent_b = app_cfg.agents[id_a], app_cfg.agents[id_b]
    if not cap_exempt(app_cfg, id_a, id_b):
        remaining = min([remaining] + [games_left(app_cfg, a) for a in (agent_a, agent_b)
                                       if game_cap(app_cfg, a) is not None])
    if remaining <= 0:
        return 0
    taken: List[Tuple[str, int]] = []  # (config id, lane number) this set holds, released when it ends
    lane_numbers = []
    for _ in range(lane_count(agent_a, agent_b, app_cfg, remaining)):
        lane_a = take_lane(id_a)
        lane_b = lane_a if id_b == id_a else take_lane(id_b)  # a mirror match tags its two sides itself
        taken += [(id_a, lane_a)] + ([] if id_b == id_a else [(id_b, lane_b)])
        lane_numbers.append((lane_a, lane_b))
    lanes = [create_players(agent_a, agent_b, app_cfg, lane=a, lane_b=b) for a, b in lane_numbers]
    players = [p for lane in lanes for p in lane]
    own = app_cfg.ruleset.team_mode == "draft"
    # drafted teams: the kind the schedule asks for; without one (s1-c5), a pair with a control bot plays mirrors
    # (it borrows its opponent's team) and every other pair its own teams
    kind = (match_kind or ("mirror" if "control" in (agent_a.role, agent_b.role) else "own_team")) if own else None
    teams = plan_teams(agent_a, agent_b, app_cfg, list(range(already_played, already_played + remaining)), kind)

    runner = MatchRunner(telemetry_config=app_cfg.telemetry, rules=current_rules(app_cfg))
    played_before = len(_pair_matches(app_cfg, id_a, id_b))

    def halt_check() -> None:
        new = _pair_matches(app_cfg, id_a, id_b)[played_before:]
        check_halt(f"{id_a} vs {id_b}", players, new, app_cfg.ladder.max_autopilot)

    try:
        for round_games in rounds(already_played, remaining, len(lanes)):
            halt_check()
            if local_servers.local_agents([agent_a, agent_b]):  # an API pair leaves the GPU stream's servers alone
                local_servers.prepare([agent_a, agent_b], app_cfg)
            try:
                async with asyncio.TaskGroup() as group:  # one failed game cancels the round; the set resumes later
                    # each game its teams: with several drafts per model, game g plays draft g (in turn)
                    games = [group.create_task(runner.run_game(player_a, player_b, *teams[game], game, own_teams=own,
                                                               match_kind=kind))
                             for (player_a, player_b), game in zip(lanes, round_games)]
                    # a batched model's turn waits for its batch (Google's took over 20 minutes, 15 Oct): its window
                    stall = (26 * 60 if any(a.batch.get(app_cfg.ruleset.version) for a in (agent_a, agent_b))
                             else app_cfg.ladder.stall_minutes)
                    guard = group.create_task(stall_guard(players, stall, f"{id_a} vs {id_b}"))
                    await asyncio.gather(*games)
                    guard.cancel()
            except ExceptionGroup as failed:
                raise failed.exceptions[0] from failed  # the run log shows the actual error
        halt_check()
    finally:
        for player in players:
            try:  # bounded: after a stall the connection loop is dead and would never answer
                await asyncio.wait_for(player.ps_client.stop_listening(), timeout=10)
            except Exception:
                pass
        for config_id, lane in taken:
            release_lane(config_id, lane)
    return remaining


async def place(config_id: str, app_cfg: AppConfig, log: Callable[[str], None] = print,
                with_control: bool = False) -> LadderState:
    """Placement: a short set against the control bot (cheap models only), a set against each anchor and a
    sparring partner, then one against the closest-rated LLM.
    Sets already played under this version are skipped, so an interrupted placement resumes where it stopped."""
    agents = app_cfg.agents
    if config_id not in agents:
        raise ValueError(f"'{config_id}' is not in the agents registry ({', '.join(sorted(agents))})")

    state = version_state(app_cfg)
    for opponent in control_opponents(config_id, app_cfg, force=with_control, log=log):
        done = state.games(config_id, opponent)
        log(f"{config_id} vs {opponent} (control): {done}/{app_cfg.ladder.control_games} valid games so far")
        await play_set(config_id, opponent, app_cfg, done, games=app_cfg.ladder.control_games)
    for opponent in fixed_placement_opponents(config_id, agents):
        done = state.games(config_id, opponent)
        log(f"{config_id} vs {opponent}: {done}/{app_cfg.ladder.games_per_set} valid games so far")
        await play_set(config_id, opponent, app_cfg, done)

    state = version_state(app_cfg)
    rival = closest_rated_llm(config_id, agents, state.ratings, exclude=fixed_placement_opponents(config_id, agents))
    if rival is None:
        log("No other ranked LLM yet, so placement ends after the fixed opponents.")
        return state
    done = state.games(config_id, rival)
    log(f"Closest-rated LLM: {rival} ({state.ratings[rival].rating:.0f}). {done}/{app_cfg.ladder.games_per_set} played so far")
    await play_set(config_id, rival, app_cfg, done)
    return version_state(app_cfg)


async def fill(app_cfg: AppConfig, budget: int, free_only: bool = True, log: Callable[[str], None] = print) -> int:
    """Spends up to `budget` games on the pairs whose ratings are least separated. Returns games played."""
    played = 0
    while played < budget:
        state = version_state(app_cfg)
        pairs = fill_pairs(state, app_cfg.agents, free_only)
        if not pairs:
            log("No overlapping pairs to play.")
            break
        a, b = pairs[0]
        games = min(app_cfg.ladder.games_per_set, budget - played)
        log(f"Top-up: {a} vs {b} ({games} games)")
        played += await play_set(a, b, app_cfg, already_played=0, games=games)
    return played


def describe_void_matches(state: LadderState, max_autopilot: float) -> List[Tuple[str, str]]:
    return [(m.match_id, reason) for m in state.matches if (reason := void_reason(m, max_autopilot))]


def relay_opponents(app_cfg: AppConfig, config_id: str, state: LadderState) -> List[str]:
    """Whom a relayed model meets: those it has played least, nearest its rating first, among the active models and
    control bots, never a local model (the GPU belongs to the round robin running beside it). 14 Oct: by rating alone
    the second relay set met GPT-6.1 Sol again."""
    mine = state.ratings.get(config_id)
    ids = [k for k in round_robin_ids(app_cfg) if k != config_id and not local_servers.local_agents([app_cfg.agents[k]])]
    rated = [k for k in ids if state.ratings.get(k) and state.ratings[k].rating is not None]
    gap = (lambda k: abs(state.ratings[k].rating - mine.rating)) if mine and mine.rating is not None else (lambda k: 0)
    return sorted(rated, key=lambda k: (state.games(config_id, k), gap(k)))


async def relay_sets(app_cfg: AppConfig, config_id: str, games: int, opponents: Optional[List[str]] = None,
                     log: Callable[[str], None] = print) -> int:
    """Plays `games` more games of a model answered by hand through its chat app (llm.relay), one at a time, a set
    of up to ladder.games_per_set per opponent (its drafts in turn). Its caps don't apply (these are extra games,
    tagged as relayed), nor the stall guard (a person takes minutes a turn). Returns games played."""
    from rotomarena.llm import relay

    relay.relayed.add(config_id)
    # exhibition games: written under <runs>/exhibitions/, which the ladder never reads (load_matches looks one level
    # down), so a game answered by hand through a chat app is never rated (c5's relayed games, in runs/, stay as c5
    # rated them)
    order = opponents or relay_opponents(app_cfg, config_id, version_state(app_cfg))  # from the ladder's own games
    app_cfg = app_cfg.model_copy(deep=True)
    app_cfg.telemetry.output_dir = Path(app_cfg.telemetry.output_dir) / "exhibitions"
    app_cfg.ladder.parallel_games = 1
    app_cfg.ladder.stall_minutes = 7 * 24 * 60
    app_cfg.local_llm.manage = False  # leaves the round robin's local servers alone
    played = 0
    for opponent in order:
        if played >= games:
            break
        size = min(app_cfg.ladder.games_per_set, games - played)
        app_cfg.ladder.cap_exempt_pairs.append([config_id, opponent])
        log(f"relay: {config_id} vs {opponent}, {size} game(s)")
        played += await play_set(config_id, opponent, app_cfg, 0, games=size)
    return played


def check_run_cost(app_cfg: AppConfig, state: LadderState, config_id: str) -> Optional[float]:
    """A model's cost per game in its check run (its bot mirrors), at list price where recorded, else as billed;
    0 for a local model or a free endpoint; None before its check run has a game."""
    agent = app_cfg.agents[config_id]
    if agent.provider == "local" or (agent.model or "").endswith(":free"):
        return 0.0
    bots = set((app_cfg.ruleset.schedule.bot_mirrors if app_cfg.ruleset.schedule else {}))
    per_game = []
    for m in state.matches:
        if m.match_kind != "mirror" or not {p.config_id for p in m.players} & bots:
            continue
        me = next((p for p in m.players if p.config_id == config_id), None)
        if me is None:
            continue
        used = [b.llm_metrics for b in m.breadcrumbs if b.agent_name == me.username and b.llm_metrics]
        listed = [u.get("list_cost_usd") for u in used]
        per_game.append(sum(listed) if used and None not in listed else sum(u.get("cost_usd", 0.0) for u in used))
    return sum(per_game) / len(per_game) if per_game else None


async def two_ladders_run(app_cfg: AppConfig, log: Callable[[str], None] = print) -> None:
    """c6's run (ruleset.schedule): wave after wave of the sets schedule.plan_wave asks for, each wave planned from
    the ratings the last one left, until no model has games left to play. A wave's sets play in two streams, as the
    round robin's: those with a local model (one GPU), and the rest; a set with a batched player and no local one
    plays on its own beside them and may outlast its wave (carried): the next wave is planned and played without its
    two players while its projected cost stays reserved against the cap. A model that becomes unavailable sits out
    the rest of the run (the same command resumes). A halt stops everything at once, carried sets too."""
    from rotomarena.gate import admit, billed, budget, credit_funded, load_run, rulings, spend, state_rules
    from rotomarena.rulesets import RulesChanged, run_problems
    from rotomarena.schedule import held, plan_wave

    if app_cfg.ruleset.gameplay_only:
        rp = run_problems(app_cfg)
        if rp:
            raise RulesChanged(f"version {app_cfg.ruleset.version!r} run configuration problems: " + "; ".join(rp))

    resting: set = set()
    # Sets playing now, by a key of their own: their projected cost, not yet in the spend (carried sets across waves)
    reserved: Dict[int, float] = {}
    keys = itertools.count()
    # 11 Dec: the first gpt-6.1-sol batch (3 requests) took 529 minutes, and the wave waited on it: the two streams
    # finished wave 1 by 13:45 and everything idled until 18:42. Batched sets now carry over into later waves.
    carried: Dict[asyncio.Task, Any] = {}  # task: its PlannedSet
    progress = False  # since the last plan: a game played, a model rested, a carried set started or ended
    halt_reason: Optional[str] = None  # budget pause/cap hit: stop starting new sets and drain in-flight sets cleanly
    funded = credit_funded(app_cfg)
    drafts = load_drafts(app_cfg.drafts_dir, version=app_cfg.ruleset.version, fmt=app_cfg.ruleset.format)

    def set_cost(state: LadderState, s) -> float:
        """What a set is expected to cost the maintainer: each paying player's billed cost per game so far (its
        estimate before its first game) times the set's games."""
        total = 0.0
        for x in (s.a, s.b):
            agent = app_cfg.agents[x]
            if x in funded or not agent.is_model:
                continue
            games = billed(state.matches, x)
            per_game = sum(games) / len(games) if games else (estimated_cost_per_game(agent, app_cfg) or 0.0)
            total += per_game * s.games
        return total

    async def stream(sets) -> None:
        nonlocal progress, halt_reason
        for s in sets:
            if halt_reason is not None:
                return
            if {s.a, s.b} & resting:
                continue
            now = version_state(app_cfg, rate=False)
            spent = spend(app_cfg, now, drafts, load_run(app_cfg))
            # checked and reserved with no await between, so sets starting at once can't pass the cap together
            cost = set_cost(now, s)
            cap, pause = budget(app_cfg)
            if cost > 0 and pause is not None and pause < cap and spent + sum(reserved.values()) + cost > pause:
                halt_reason = (f"paused for a look at ${pause:.2f} (ladder.budget): ${spent:.2f} spent and "
                               f"${sum(reserved.values()):.2f} playing, and {s.a} vs {s.b} would bring it past; "
                               f"raise pause_at_usd to continue")
                if reserved:
                    log(f"  budget pause reached; letting {len(reserved)} in-flight set(s) finish before halting")
                return
            if cost > 0 and spent + sum(reserved.values()) + cost > cap:
                halt_reason = (f"the cap: ${spent:.2f} spent and ${sum(reserved.values()):.2f} playing, and "
                               f"{s.a} vs {s.b} would bring it past ${cap:.2f}")
                if reserved:
                    log(f"  budget cap reached; letting {len(reserved)} in-flight set(s) finish before halting")
                return
            key = next(keys)
            reserved[key] = cost
            done = now.games(s.a, s.b, s.kind)
            log(f"  {s.why}: {s.a} vs {s.b}, {s.kind}, {s.games} game(s)")
            try:
                played = await play_set(s.a, s.b, app_cfg, done, games=done + s.games, match_kind=s.kind)
                if played:
                    progress = True
                else:  # 11 Dec: c5's registry caps clipped c6's sets to nothing, and the same sets were planned again
                    log(f"  {s.a} vs {s.b}: planned {s.games} game(s), played none")
            except ModelUnavailable as e:
                resting.update(e.config_ids)
                progress = True
                log(f"  {', '.join(e.config_ids)} sit(s) out the rest of this run: {str(e)[:200]}")
            except local_servers.ServerStartFailed as e:
                resting.update(x.name for x in local_servers.local_agents([app_cfg.agents[s.a], app_cfg.agents[s.b]]))
                progress = True
                log(f"  a local server didn't start: {str(e)[:200]}")
            finally:
                reserved.pop(key, None)

    async def until_one_ends(tasks) -> None:
        """Waits until one of the tasks ends (pass only tasks still running); raises the first failure among those
        ended (a carried set's included) and forgets the carried sets that ended, so `carried` holds running ones."""
        nonlocal progress
        ended, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in ended:
            if not t.cancelled() and t.exception() is not None:
                raise t.exception()
        for t in [t for t in carried if t.done()]:
            s = carried.pop(t)
            progress = True
            log(f"  carried set ended: {s.a} vs {s.b}, {s.kind}")

    wave_no = 0
    streams: List[asyncio.Task] = []
    try:
        while True:
            state = version_state(app_cfg)
            run = load_run(app_cfg)
            roster = app_cfg.ruleset.schedule.roster or []
            ids = round_robin_ids(app_cfg, log)  # once a wave: it reads every draft and game
            playable = [k for k in roster if k in ids]
            contestants = [k for k in playable if k not in resting and k not in run["not_run"]]
            costs = {k: check_run_cost(app_cfg, state, k) for k in contestants}
            waiting = held(app_cfg, contestants, costs)
            # a model sitting out for now is passed over, not waited for (it is asked again next run)
            run = admit(app_cfg, state, drafts, costs, log, held=set(waiting) | resting, playable=playable)
            contestants = [k for k in contestants if k not in run["not_run"]]
            playing = frozenset(x for s in carried.values() for x in (s.a, s.b))
            wave = plan_wave(app_cfg, state, contestants, costs, admitted=set(run["admitted"]),
                             held=frozenset(waiting), playing=playing)
            progress = False
            if not wave:
                if carried:  # their players' games may still decide what comes next
                    log(f"{time.strftime('%Y-%m-%d %H:%M')} two ladders: waiting for {len(carried)} carried set(s): "
                        + ", ".join(f"{s.a} vs {s.b}" for s in carried.values()))
                    await until_one_ends(list(carried))
                    continue
                # 12 Dec: c6 ended "no model has games left to play" with nine models stopped at their check runs,
                # and the driver published it as the run's end. A run ends only when every model is decided.
                gone = withdrawals(load_matches(app_cfg.telemetry.output_dir, app_cfg.ruleset.version),
                                   state_rules(app_cfg), rulings(app_cfg))
                cost_paused = set(run.get("cost_paused") or [])
                undecided = [k for k in playable if k not in run["admitted"] and k not in run["not_run"]
                             and k not in waiting and k not in cost_paused]
                paused = [k for k, why in gone.items() if why.startswith("paused")]
                from rotomarena.gate import check_run_done
                capped = [k for k in undecided if check_run_done(app_cfg, state, k)]
                stuck = [k for k in undecided if k not in capped]
                if undecided or resting or paused:
                    raise RunHalted("no game left to plan, but not every model is decided: "
                                    + "; ".join(part for part in (
                                        f"waiting on the cap (lift ladder.budget's cap_usd) {', '.join(capped)}"
                                        if capped else "",
                                        f"undecided {', '.join(stuck)}" if stuck else "",
                                        f"sitting out {', '.join(sorted(resting))}" if resting else "",
                                        f"paused for a ruling (ladder.served_names) {', '.join(paused)}" if paused else "")
                                        if part))
                notes = []
                if waiting:
                    notes.append(f"held until the hold is lifted: {', '.join(waiting)}")
                if cost_paused:
                    notes.append(f"paused on per_entrant_usd (played games stay rated): {', '.join(sorted(cost_paused))}")
                log("two ladders: no model has games left to play"
                    + (f" ({'; '.join(notes)})" if notes else ""))
                return
            wave_no += 1
            log(f"{time.strftime('%Y-%m-%d %H:%M')} wave {wave_no}: {len(wave)} sets"
                + (f" ({len(carried)} carried set(s) still playing)" if carried else ""))
            # A set with a batched player waits minutes to hours a turn on OpenRouter's Batch API (c5: a game's median
            # 1.5-3 h): each plays on its own beside the two streams and may outlast the wave. A wave gives a model at
            # most one set and never plans a carried set's players, so these sets share no player. One with a local
            # player stays on the GPU stream: starting its server would stop the one the GPU stream is using
            # (local_servers.prepare).
            version = app_cfg.ruleset.version
            gpu = [s for s in wave if local_servers.local_agents([app_cfg.agents[s.a], app_cfg.agents[s.b]])]
            batched = [s for s in wave if s not in gpu and any(app_cfg.agents[x].batch.get(version) for x in (s.a, s.b))]
            api = [s for s in wave if s not in gpu and s not in batched]
            for s in batched:
                carried[asyncio.create_task(stream([s]))] = s
                progress = True
            streams = [asyncio.create_task(stream(gpu)), asyncio.create_task(stream(api))]
            while not all(t.done() for t in streams):  # the wave ends with its two streams, not its carried sets
                # only what still plays: an ended stream handed back to asyncio.wait returns at once, every time
                await until_one_ends([t for t in streams if not t.done()] + list(carried))
            for t in streams:
                if t.exception() is not None:
                    raise t.exception()
            if halt_reason is not None:
                while carried:
                    log(f"{time.strftime('%Y-%m-%d %H:%M')} pausing: waiting for {len(carried)} carried set(s) to finish: "
                        + ", ".join(f"{s.a} vs {s.b}" for s in carried.values()))
                    await until_one_ends(list(carried))
                raise RunHalted(halt_reason)
            if not progress:
                if carried:
                    await until_one_ends(list(carried))
                    continue
                raise RunHalted(f"wave {wave_no} played no game and changed nothing: the schedule would plan the same "
                                f"sets again ({', '.join(f'{s.a} vs {s.b}' for s in wave)})")
    finally:  # a halt (or any failure) stops everything at once, the carried sets too, as the wave's task group did
        pending = [t for t in streams + list(carried) if not t.done()]
        for t in pending:
            t.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        for t in streams + list(carried):  # a second set that halted too: its failure is the same story, read it
            if t.done() and not t.cancelled():
                t.exception()

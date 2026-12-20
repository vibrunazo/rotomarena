"""c6's schedule: who plays whom next, in waves, from the games played so far (docs/plan-epoch-verified.md, WS 2.2).

Every contestant first plays its check run: its mirror games against the three control bots (ScheduleConfig.
bot_mirrors), whatever it costs. Its price tier then comes from the check run's cost per game at list price, and
sets its game counts per kind (ScheduleConfig.free / paid / very_expensive):
- own-team games: the free tier a round robin among itself (free_round_robin_games a pair; slow models by
  neighbours instead), the paid tiers one game against each bridge, then neighbour sets (the closest-rated on the
  own-team ladder it has played least);
- mirror games against models, in pairs of two (one on each side's draft): the closest-rated on the mirror ladder.
A wave gives each model at most one set; the plan is made again after every wave, from the new ratings. Counts are
totals: games a model played as someone else's opponent count toward its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

from rotomarena.config import AppConfig, ScheduleConfig, TierCounts
from rotomarena.rating import Rating


@dataclass
class PlannedSet:
    a: str  # the model whose schedule asks for the set
    b: str
    kind: str  # "own_team" or "mirror"
    games: int  # games to add
    why: str  # "check run", "bridge", "round robin", "own-team neighbours", "mirror neighbours"


def tier_of(cost_per_game: Optional[float], schedule: ScheduleConfig) -> Optional[str]:
    """free, paid or very expensive, from the check run's cost per game at list price; None while it isn't known."""
    if cost_per_game is None:
        return None
    if cost_per_game == 0:
        return "free"
    return "very expensive" if cost_per_game >= schedule.tier_edge_usd else "paid"


def tier_counts(tier: str, schedule: ScheduleConfig) -> TierCounts:
    return getattr(schedule, tier.replace(" ", "_"))


def own_team_target(tier: str, schedule: ScheduleConfig, slow: bool) -> int:
    """A model's own-team games outside the free round robin: bridges plus neighbour sets."""
    counts = tier_counts(tier, schedule)
    if tier == "free" and not slow:
        return 0  # the round robin decides
    return counts.own_bridge_games + counts.own_neighbour_sets * schedule.games_per_set


def target_override(app_cfg: AppConfig, config_id: str, kind: str) -> Optional[int]:
    """Optional per-model game-count target for `kind` ('own_team' or 'mirror') from ladder.game_targets."""
    per_ver = (app_cfg.ladder.game_targets or {}).get(app_cfg.ruleset.version) or {}
    entry = per_ver.get(config_id) or {}
    val = entry.get(kind)
    return int(val) if val is not None else None


def held(app_cfg: AppConfig, contestants: List[str], costs: Dict[str, Optional[float]]) -> List[str]:
    """The contestants held back (LadderConfig.hold for the version played): those listed in hold.models or whose
    tier, by their check run's cost per game or, before it, by the hold's estimate, is a held tier."""
    hold = app_cfg.ladder.hold.get(app_cfg.ruleset.version)
    schedule = app_cfg.ruleset.schedule
    if not hold or not schedule:
        return []
    held_models = set(hold.models or [])
    out = []
    for x in contestants:
        if x in held_models:
            out.append(x)
            continue
        cost = costs.get(x) if costs.get(x) is not None else hold.estimates.get(x)
        if tier_of(cost, schedule) in hold.tiers:
            out.append(x)
    return out


def plan_wave(app_cfg: AppConfig, state, contestants: List[str], costs: Dict[str, Optional[float]],
              admitted: Optional[set] = None, held: frozenset = frozenset(),
              playing: frozenset = frozenset()) -> List[PlannedSet]:
    """The next wave of sets: at most one per model (the control bots play any number at once). `admitted`: the models
    the gate has let past their check run (gate.admit); None lets every model through (tests, s1-c5). `held`: models
    held back (schedule.held): never planned and never anyone's partner, while the games they already played still
    count toward everyone's totals; lifted, they play exactly their tier's games. `playing`: the players of sets an
    earlier wave started that are still going (a batched set): busy, as if planned this wave, so they are never
    planned or chosen, but a short one is still waited for, never replaced; their games count once played (the
    control bots, never anyone's partner here, may be among them).

    Exact counts: a paid or very expensive model that isn't a bridge plays exactly its tier's games of each kind. It is
    only ever paired while it is short of that kind's count, and its own-team count is kept as its bridge games (one
    against each bridge) plus its neighbour games, so a set never lands on a bridge game still to come. When a model
    is short and no short partner is left in the run, the overflow goes to a free model (its counts are "at least";
    it costs nothing), and to a bridge only when no free model can take it. A short partner who is busy this wave is waited for, never
    replaced by a full one. The bridges play one own-team game against every other paid and very expensive model,
    no neighbour sets of their own, and take the overflow: theirs are the only paid counts that aren't fixed
    (ScheduleConfig.bridges)."""
    schedule = app_cfg.ruleset.schedule
    bots = [b for b in schedule.bot_mirrors if b in app_cfg.agents]
    bridges = [b for b in (schedule.bridges or []) if b in contestants]
    games = state.games
    # Whom a model's games are counted against: every model it has rated games with, not only those still in the run
    # (13 Dec review: a withdrawn or resting opponent's games dropped out of the counts, so ten c6 models were 34 games
    # short on paper and would have been planned past their tier's counts); the bots' mirrors are counted apart
    pairs = getattr(state, "kind_games", None) or getattr(state, "counts", None) or {}  # a LadderState, or _Counts
    counted = sorted(({x for pair, _ in pairs for x in pair} | set(contestants)) - set(bots))
    busy: set = set(playing)
    wave: List[PlannedSet] = []
    ladders = state.ladders
    own_r: Dict[str, Rating] = ladders.own_team if ladders else {}
    mirror_r: Dict[str, Rating] = ladders.mirror if ladders else {}

    def tier(y: str) -> Optional[str]:
        return tier_of(costs.get(y), schedule)

    def checked(x: str) -> bool:
        return all(games(x, bot, "mirror") >= schedule.bot_mirrors[bot] for bot in bots)

    def kind_games(x: str, kind: str, among: List[str]) -> int:
        return sum(games(x, y, kind) for y in among if y != x)

    def neighbour_games(y: str) -> int:
        """Own-team games past its bridge games: one game against each bridge is a bridge game, the rest count."""
        return kind_games(y, "own_team", counted) - sum(min(games(y, b, "own_team"), 1) for b in bridges if b != y)

    def full(y: str, kind: str) -> bool:
        """Whether y has its tier's (or custom ladder.game_targets) count of this kind (counts are totals)."""
        override = target_override(app_cfg, y, kind)
        if override is not None:
            return kind_games(y, kind, counted) >= override
        t = tier(y)
        if t is None:
            return False
        counts = tier_counts(t, schedule)
        if kind == "mirror":
            return kind_games(y, "mirror", counted) >= counts.mirror_model_pairs * 2
        if t == "free" and y not in schedule.slow_models:
            return all(games(y, z, "own_team") >= schedule.free_round_robin_games for z in contestants
                       if z != y and tier(z) == "free" and z not in schedule.slow_models)
        return neighbour_games(y) >= counts.own_neighbour_sets * schedule.games_per_set

    def in_run(y: str) -> bool:
        """Not held, and admitted or still in its check run (it may yet be admitted: it is waited for)."""
        return y not in held and (admitted is None or y in admitted or not checked(y))

    def nearest(x: str, ratings: Dict[str, Rating], pool: List[str], kind: str) -> Optional[str]:
        """The closest-rated opponent in `pool`, fewest games against x first; unrated ones after the rated."""
        mine = ratings.get(x)
        def key(y: str):
            theirs = ratings.get(y)
            gap = (abs(theirs.rating - mine.rating) if mine and mine.rating is not None and theirs
                   and theirs.rating is not None else float("inf"))
            return (games(x, y, kind), gap, y)
        return min(pool, key=key) if pool else None

    def capped_at_target(y: str, kind: str) -> bool:
        """True when y has an explicit ladder.game_targets cap and has already reached it."""
        ov = target_override(app_cfg, y, kind)
        return ov is not None and kind_games(y, kind, counted) >= ov

    def partner(x: str, kind: str, ready: List[str], allowed) -> Optional[str]:
        """A short partner (waited for while busy); else, when none is left in the run, an absorber.
        In a gameplay-only long-lived version (c8+), once all existing models have finished their initial run
        (wanted is empty), pair against the rating-nearest ready non-held opponent that isn't capped by an explicit
        game_targets override — so late-added models face real rating peers instead of only free local models."""
        ratings = own_r if kind == "own_team" else mirror_r
        wanted = [y for y in contestants if y != x and in_run(y) and allowed(y) and not full(y, kind)
                  and not (kind == "own_team" and y in bridges)]
        if wanted:
            return nearest(x, ratings, [y for y in wanted if y in ready], kind)
        if app_cfg.ruleset.gameplay_only:
            eligible = [y for y in ready if allowed(y) and not capped_at_target(y, kind)]
            return nearest(x, ratings, eligible, kind)
        free = [y for y in contestants if y != x and in_run(y) and allowed(y) and tier(y) == "free"
                and not capped_at_target(y, kind)]
        if free:  # a free model takes the overflow (waited for while busy): a bridge only when none can
            return nearest(x, ratings, [y for y in free if y in ready], kind)
        br = [y for y in bridges if y in ready and allowed(y) and not capped_at_target(y, kind)]
        return nearest(x, ratings, br, kind)

    def set_size(x: str, y: str, kind: str, default_n: int) -> int:
        """Cap a set so neither side with an explicit game_targets override is overshot."""
        n = default_n
        for side in (x, y):
            ov = target_override(app_cfg, side, kind)
            if ov is not None:
                rem = max(0, ov - kind_games(side, kind, counted))
                n = min(n, rem)
        return n

    for x in contestants:
        if x in busy or x in held:
            continue
        # 1. The check run: its bot mirrors, PokéChamp first (full-length games)
        missing = [(bot, schedule.bot_mirrors[bot] - games(x, bot, "mirror")) for bot in bots
                   if games(x, bot, "mirror") < schedule.bot_mirrors[bot]]
        if missing:
            bot, left = missing[0]
            wave.append(PlannedSet(x, bot, "mirror", min(left, schedule.games_per_set), "check run"))
            busy.add(x)
            continue
        t = tier(x)
        if t is None or (admitted is not None and x not in admitted):
            continue
        counts = tier_counts(t, schedule)
        slow = x in schedule.slow_models
        ready = [y for y in contestants if y != x and y not in busy and y not in held and checked(y)
                 and (admitted is None or y in admitted)]
        # 2. Own-team: custom override, or the free round robin; else one game against each bridge, then neighbour sets
        own_override = target_override(app_cfg, x, "own_team")
        if own_override is not None:
            ready_bridges = [b for b in bridges if t != "free" and b in ready and games(x, b, "own_team") < 1
                             and not capped_at_target(b, "own_team")]
            if ready_bridges and kind_games(x, "own_team", counted) < own_override:
                wave.append(PlannedSet(x, ready_bridges[0], "own_team", 1, "bridge"))
                busy |= {x, ready_bridges[0]}
                continue
            rem = own_override - kind_games(x, "own_team", counted)
            if rem > 0:
                y = partner(x, "own_team", ready, lambda y: True)
                if y:
                    n = set_size(x, y, "own_team", min(rem, schedule.games_per_set))
                    if n > 0:
                        wave.append(PlannedSet(x, y, "own_team", n, "own-team neighbours"))
                        busy |= {x, y}
                        continue
        elif t == "free" and not slow:
            peers = [y for y in ready if tier(y) == "free" and y not in schedule.slow_models
                     and not full(y, "own_team")
                     and games(x, y, "own_team") < schedule.free_round_robin_games]
            if peers:
                y = nearest(x, own_r, peers, "own_team")
                n = set_size(x, y, "own_team", schedule.free_round_robin_games - games(x, y, "own_team"))
                if n > 0:
                    wave.append(PlannedSet(x, y, "own_team", n, "round robin"))
                    busy |= {x, y}
                    continue
        elif x in bridges:
            duty = [y for y in ready if tier(y) not in (None, "free") and not full(y, "own_team")
                    and games(x, y, "own_team") < 1]
            if duty:
                y = nearest(x, own_r, duty, "own_team")
                wave.append(PlannedSet(y, x, "own_team", 1, "bridge"))
                busy |= {x, y}
                continue
        else:
            ready_bridges = [b for b in bridges if t != "free" and b in ready and games(x, b, "own_team") < 1
                             and not capped_at_target(b, "own_team")]
            if ready_bridges:
                wave.append(PlannedSet(x, ready_bridges[0], "own_team", 1, "bridge"))
                busy |= {x, ready_bridges[0]}
                continue
            if neighbour_games(x) < counts.own_neighbour_sets * schedule.games_per_set:
                y = partner(x, "own_team", ready, lambda y: True)
                if y:
                    n = set_size(x, y, "own_team", schedule.games_per_set)
                    if n > 0:
                        wave.append(PlannedSet(x, y, "own_team", n, "own-team neighbours"))
                        busy |= {x, y}
                        continue
        # 3. Mirror pairs against models: two games each, one on each side's draft, one pair per opponent
        mirror_override = target_override(app_cfg, x, "mirror")
        mirror_want = mirror_override if mirror_override is not None else counts.mirror_model_pairs * 2
        if kind_games(x, "mirror", counted) < mirror_want:
            y = partner(x, "mirror", ready, lambda y: games(x, y, "mirror") == 0)
            if y is None and (mirror_override is not None or app_cfg.ruleset.gameplay_only):
                y = partner(x, "mirror", ready, lambda y: True)
            if y:
                n = set_size(x, y, "mirror", 2)
                if n > 0:
                    wave.append(PlannedSet(x, y, "mirror", n, "mirror neighbours"))
                    busy |= {x, y}
    return wave


def exact_counts(app_cfg: AppConfig, roster: List[str], costs: Dict[str, Optional[float]],
                 plan: Dict[str, Dict[str, int]]) -> List[str]:
    """What breaks the fixed counts in a simulated plan: every paid and very expensive model outside the bridges at
    exactly its tier's games of each kind, every free one at least its own; empty when the plan holds."""
    schedule = app_cfg.ruleset.schedule
    bots = sum(n for b, n in schedule.bot_mirrors.items() if b in app_cfg.agents)
    problems = []
    for x in roster:
        t = tier_of(costs.get(x), schedule)
        counts = tier_counts(t, schedule)
        p = plan[x]
        m_ov = target_override(app_cfg, x, "mirror")
        o_ov = target_override(app_cfg, x, "own_team")
        mirror_want = m_ov if m_ov is not None else counts.mirror_model_pairs * 2
        if p["bots"] != bots:
            problems.append(f"{x}: {p['bots']} bot mirrors, not {bots}")
        if t == "free":
            if p["mirror"] < mirror_want:
                problems.append(f"{x}: {p['mirror']} mirror games against models, short of {mirror_want}")
            if o_ov is not None and p["own_team"] < o_ov:
                problems.append(f"{x}: {p['own_team']} own-team games, short of {o_ov}")
            continue
        if x in (schedule.bridges or []) and o_ov is None and m_ov is None:
            continue
        own_want = o_ov if o_ov is not None else own_team_target(t, schedule, False)
        if (p["own_team"], p["mirror"]) != (own_want, mirror_want):
            problems.append(f"{x} ({t}): {p['own_team']} own-team and {p['mirror']} mirror games, "
                            f"not {own_want} and {mirror_want}")
    return problems


class _Counts:
    """A ladder state for simulation: games per (pair, kind), no ratings (neighbours by fewest games)."""

    def __init__(self):
        self.counts: Dict = {}
        self.ladders = None

    def games(self, a, b, kind=None):
        return self.counts.get((frozenset((a, b)), kind), 0)

    def add(self, a, b, kind, n):
        key = (frozenset((a, b)), kind)
        self.counts[key] = self.counts.get(key, 0) + n


def projected_plan(app_cfg: AppConfig, state, contestants: List[str], costs: Dict[str, Optional[float]],
                   not_run=(), held=()) -> List[Dict]:
    """The rest of a run as the run monitor shows it: every (pair, kind) with its games done and planned, from the
    games played so far and plan_wave run to the end (models still in their check run counted as if admitted; Not
    run models left out; held models play nothing). Pairs with games done come first, in the order they were played."""
    ids = [k for k in contestants if k not in not_run]
    bots = [b for b in app_cfg.ruleset.schedule.bot_mirrors if b in app_cfg.agents]
    sim = _Counts()
    for (pair, kind), n in getattr(state, "kind_games", {}).items():
        if kind:
            sim.counts[(pair, kind)] = n
    done = dict(sim.counts)
    order: List = list(done)
    for _ in range(10_000):
        wave = plan_wave(app_cfg, sim, ids, costs, held=frozenset(held))
        if not wave:
            break
        for st in wave:
            key = (frozenset((st.a, st.b)), st.kind)
            if key not in order:
                order.append(key)
            sim.add(st.a, st.b, st.kind, st.games)
    out = []
    for key in order:
        pair, kind = key
        if not set(pair) & set(ids) or not set(pair) <= set(ids) | set(bots):
            continue
        a, b = sorted(pair, key=lambda x: (x in bots, ids.index(x) if x in ids else 0))
        out.append({"index": len(out) + 1, "a": a, "b": b, "kind": kind, "done": done.get(key, 0),
                    "planned": sim.counts.get(key, 0), "skipped": False})
    return out


def simulate(app_cfg: AppConfig, roster: List[str], costs: Dict[str, Optional[float]], held=(),
             state=None) -> Dict[str, Dict[str, int]]:
    """Every model's planned games per kind ({id: {"own_team", "mirror", "bots"}}) when the whole roster plays its
    schedule to the end: plan_wave run on games alone, every model admitted. Games a model plays as another's
    opponent (a bridge's, say) count, as in a real run. `held`: models held back (they play nothing); `state`: a
    simulated state to go on from (a _Counts, e.g. the end of a run with a hold, to see the hold lifted)."""
    state = state if state is not None else _Counts()
    for _ in range(10_000):
        wave = plan_wave(app_cfg, state, roster, costs, held=frozenset(held))
        if not wave:
            break
        for s in wave:
            state.add(s.a, s.b, s.kind, s.games)
    bots = [b for b in app_cfg.ruleset.schedule.bot_mirrors if b in app_cfg.agents]
    out = {}
    for x in roster:
        out[x] = {"bots": sum(state.games(x, b, "mirror") for b in bots),
                  "own_team": sum(state.games(x, y, "own_team") for y in roster if y != x),
                  "mirror": sum(state.games(x, y, "mirror") for y in roster if y != x)}
    return out

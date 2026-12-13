"""c6's schedule (schedule.plan_wave): the check run first, then each tier's game counts per kind."""

from types import SimpleNamespace

from rotomarena.config import AgentConfig, AppConfig, RulesetConfig, ScheduleConfig
from rotomarena.schedule import plan_wave, tier_of


class Games:
    """A fake ladder state: rated games per (pair, kind)."""

    def __init__(self):
        self.counts = {}
        self.ladders = None

    def add(self, a, b, kind, n):
        key = (frozenset((a, b)), kind)
        self.counts[key] = self.counts.get(key, 0) + n

    def games(self, a, b, kind=None):
        return self.counts.get((frozenset((a, b)), kind), 0)


def config(models, bridges=None):
    cfg = AppConfig(ruleset=RulesetConfig(version="c6x", schedule=ScheduleConfig(bridges=bridges)))
    for m in models:
        cfg.agents[m] = AgentConfig(name=m, type="direct_llm", provider="openrouter", model=f"x/{m}")
    for bot, kind in (("pokechamp", "pokechamp"), ("max_damage", "max_damage"), ("random_ai", "random")):
        cfg.agents[bot] = AgentConfig(name=bot, type=kind, role="control")
    return cfg


def checked(state, *models):
    for m in models:
        for bot, n in {"pokechamp": 6, "max_damage": 2, "random_ai": 2}.items():
            state.add(m, bot, "mirror", n)


def play(cfg, state, models, costs, waves=200):
    """Plays every planned set in full, wave after wave, until nothing is left; returns how many waves it took."""
    for n in range(waves):
        wave = plan_wave(cfg, state, models, costs)
        if not wave:
            return n
        for s in wave:
            state.add(s.a, s.b, s.kind, s.games)
    raise AssertionError("the schedule never ended")


def test_the_tier_is_the_check_runs_list_price_per_game():
    schedule = ScheduleConfig()
    assert [tier_of(c, schedule) for c in (None, 0.0, 0.05, 0.2, 0.4)] == [None, "free", "paid", "very expensive", "very expensive"]


def test_the_check_run_comes_first_pokechamp_first_whatever_the_model_costs():
    cfg, state = config(["a"]), Games()
    wave = plan_wave(cfg, state, ["a"], {"a": 9.99})
    assert [(s.b, s.kind, s.games, s.why) for s in wave] == [("pokechamp", "mirror", 3, "check run")]
    play(cfg, state, ["a"], {"a": None})  # its cost isn't known until the check run: only the check run plays
    assert [state.games("a", b, "mirror") for b in ("pokechamp", "max_damage", "random_ai")] == [6, 2, 2]


def test_a_paid_model_plays_its_bridges_then_neighbours_to_42_games():
    models = ["a", "b1", "b2", "b3", "n1", "n2", "n3", "n4"]
    cfg, state = config(models, bridges=["b1", "b2", "b3"]), Games()
    checked(state, *models)
    costs = {m: 0.05 for m in models}
    first = plan_wave(cfg, state, ["a"] + models[1:], costs)
    assert first[0].why == "bridge" and first[0].games == 1
    play(cfg, state, models, costs)
    own = sum(state.games("a", y, "own_team") for y in models if y != "a")
    mirror = sum(state.games("a", y, "mirror") for y in models if y != "a")
    assert [state.games("a", b, "own_team") for b in ("b1", "b2", "b3")] == [1, 1, 1]
    assert (own, mirror) == (24, 8)  # 3 bridges + 7 sets of 3; 4 pairs of two; plus 10 bot mirrors: 42


def test_a_very_expensive_model_plays_30():
    models = ["x", "b1", "b2", "b3", "n1"]
    cfg, state = config(models, bridges=["b1", "b2", "b3"]), Games()
    checked(state, *models)
    costs = {m: 0.05 for m in models}
    costs["x"] = 0.30
    while (wave := [s for s in plan_wave(cfg, state, models, costs) if s.a == "x"]):
        for s in wave:
            state.add(s.a, s.b, s.kind, s.games)
    own = sum(state.games("x", y, "own_team") for y in models if y != "x")
    mirror = sum(state.games("x", y, "mirror") for y in models if y != "x")
    assert (own, mirror) == (18, 2)  # 3 bridges + 5 sets of 3; one pair of two; plus its 10 bot mirrors: 30


def test_the_free_tier_plays_a_round_robin_at_three_a_pair():
    models = ["f1", "f2", "f3"]
    cfg, state = config(models), Games()
    checked(state, *models)
    play(cfg, state, models, {m: 0.0 for m in models})
    assert all(state.games(a, b, "own_team") == 3 for a, b in (("f1", "f2"), ("f1", "f3"), ("f2", "f3")))


def test_a_wave_gives_each_model_one_set_at_most():
    models = ["a", "b", "c", "d"]
    cfg, state = config(models), Games()
    checked(state, *models)
    wave = plan_wave(cfg, state, models, {m: 0.05 for m in models})
    seen = [x for s in wave for x in (s.a, s.b)]
    assert len(seen) == len(set(seen))


def test_a_very_expensive_model_isnt_pulled_past_its_games_as_anyones_neighbour():
    models = ["x", "b1", "b2", "b3"] + [f"n{i}" for i in range(8)]
    cfg, state = config(models, bridges=["b1", "b2", "b3"]), Games()
    checked(state, *models)
    costs = {m: 0.05 for m in models}
    costs["x"] = 0.30
    play(cfg, state, models, costs)
    own = sum(state.games("x", y, "own_team") for y in models if y != "x")
    mirror = sum(state.games("x", y, "mirror") for y in models if y != "x")
    assert (own, mirror) == (18, 2)  # exactly: never pulled past its count as anyone's neighbour
    for m in models[4:]:  # every paid model that isn't a bridge: exactly 24 and 8
        assert (sum(state.games(m, y, "own_team") for y in models if y != m),
                sum(state.games(m, y, "mirror") for y in models if y != m)) == (24, 8)
    for b in ("b1", "b2", "b3"):  # a bridge: one game against every other paid model, no neighbour sets of its
        # own; with no free model in the run it takes the overflow (here 8 x 7 + 5 sets: one set is left over)
        assert all(state.games(b, y, "own_team") >= 1 for y in models if y != b)


def test_a_short_partner_busy_this_wave_is_waited_for_not_replaced_by_a_full_one():
    models = ["a", "b", "c", "d", "f"]
    cfg, state = config(models), Games()
    checked(state, *models)
    costs = {**{m: 0.05 for m in "abcd"}, "f": 0.0}
    state.add("a", "f", "own_team", 21)  # a has all its neighbour games; b, c and d none
    wave = plan_wave(cfg, state, ["c", "b", "d", "a", "f"], costs)
    own = [(s.a, s.b) for s in wave if s.kind == "own_team"]
    assert own == [("c", "b")]  # d's short partners are busy: it waits (a mirror pair meanwhile), a isn't pulled


def test_a_model_left_short_overflows_onto_a_free_model_never_a_full_paid_one():
    models = ["a", "b", "f"]
    cfg, state = config(models), Games()
    checked(state, *models)
    costs = {"a": 0.05, "b": 0.05, "f": 0.0}
    state.add("b", "f", "own_team", 21)  # b is full
    state.add("a", "f", "own_team", 18)  # a needs one more set, and no short partner is left
    wave = [s for s in plan_wave(cfg, state, ["a", "b", "f"], costs) if s.kind == "own_team"]
    assert [(s.a, s.b, s.games) for s in wave] == [("a", "f", 3)]


def test_the_simulated_roster_holds_every_fixed_count():
    from rotomarena.schedule import exact_counts, simulate

    paid = [f"p{i}" for i in range(13)]
    expensive = ["x1", "x2", "x3"]
    free = ["f1", "f2", "f3", "f4", "f5"]
    models = ["b1", "b2", "b3"] + paid + expensive + free
    cfg = config(models, bridges=["b1", "b2", "b3"])
    costs = {**{m: 0.05 for m in models}, **{m: 0.30 for m in expensive}, **{m: 0.0 for m in free}}
    plan = simulate(cfg, models, costs)
    assert exact_counts(cfg, models, costs, plan) == []
    assert all(plan[b]["own_team"] == len(paid) + len(expensive) + 2 for b in ("b1", "b2", "b3"))  # bridge duty
    for odd in (paid[:12], paid[:11]):  # an odd or even number of open slots: still exact
        roster = ["b1", "b2", "b3"] + odd + expensive + free
        assert exact_counts(cfg, roster, costs, simulate(cfg, roster, costs)) == []


def test_the_run_monitor_projects_a_scheduled_run_with_the_same_planner():
    from rotomarena.schedule import projected_plan

    models = ["b1", "b2", "b3", "p1", "p2", "x", "f1", "f2"]
    cfg, state = config(models, bridges=["b1", "b2", "b3"]), Games()
    state.kind_games = {}
    costs = {**{m: 0.05 for m in models}, "x": 0.30, "f1": 0.0, "f2": 0.0}
    plan = projected_plan(cfg, state, models, costs, not_run={"x": "Not run (cost)"})
    assert all("x" not in (p["a"], p["b"]) for p in plan)
    per = {m: sum(p["planned"] for p in plan if m in (p["a"], p["b"])) for m in ("p1", "p2")}
    assert per == {"p1": 42, "p2": 42}  # 10 bot mirrors, 24 own-team, 8 mirror: its tier's exact count


def hold_config(models, bridges, held_tiers=("very expensive",), estimates=None):
    from rotomarena.config import HoldConfig

    cfg = config(models, bridges=bridges)
    cfg.ladder.hold = {"c6x": HoldConfig(tiers=list(held_tiers), estimates=estimates or {})}
    return cfg


def test_a_held_tier_plays_nothing_and_everyone_else_plays_exactly_their_tiers_counts():
    from rotomarena.schedule import _Counts, exact_counts, held, simulate

    paid = [f"p{i}" for i in range(9)]
    expensive = ["x1", "x2", "x3"]
    free = ["f1", "f2", "f3", "f4"]
    models = ["b1", "b2", "b3"] + paid + free + expensive
    costs = {**{m: 0.05 for m in models}, **{m: 0.30 for m in expensive}, **{m: 0.0 for m in free}}
    cfg = hold_config(models, ["b1", "b2", "b3"])
    waiting = held(cfg, models, costs)
    assert waiting == expensive
    state = _Counts()
    plan = simulate(cfg, models, costs, held=waiting, state=state)
    assert all(sum(plan[x].values()) == 0 for x in expensive)  # no check run, no game
    playing = [m for m in models if m not in expensive]
    assert exact_counts(cfg, playing, costs, plan) == []
    # lifted afterwards, from where the run stopped: each held model plays exactly its tier's games, and no paid
    # model outside the bridges is pulled past its own
    lifted = simulate(cfg, models, costs, state=state)
    assert exact_counts(cfg, models, costs, lifted) == []
    assert all((lifted[x]["bots"], lifted[x]["own_team"], lifted[x]["mirror"]) == (10, 18, 2) for x in expensive)
    assert all(lifted[p] == plan[p] for p in paid)


def test_a_held_model_is_known_by_its_estimate_before_its_check_run_and_by_its_check_run_after():
    from rotomarena.schedule import held

    cfg = hold_config(["a", "b", "c"], None, estimates={"a": 0.26, "b": 0.12})
    assert held(cfg, ["a", "b", "c"], {}) == ["a"]  # c has no estimate: it plays its check run
    assert held(cfg, ["a", "b", "c"], {"a": 0.15, "b": 0.25, "c": 0.30}) == ["b", "c"]  # the check run decides
    cfg.ladder.hold = {}
    assert held(cfg, ["a", "b", "c"], {"b": 0.25}) == []


def test_the_gate_passes_over_a_held_model_without_deciding_it(tmp_path):
    from rotomarena.gate import admit

    models = ["p1", "x1", "p2"]
    cfg, state = config(models), Games()
    cfg.ruleset.schedule.roster = models
    cfg.rulesets_dir = str(tmp_path)
    checked(state, *models)
    state.matches = []
    run = admit(cfg, state, {}, {"p1": 0.05, "x1": 0.30, "p2": 0.05}, log=lambda *_: None, held=["x1"])
    assert run["admitted"] == ["p1", "p2"] and "x1" not in run["not_run"]


def test_admission_passes_over_a_model_that_can_never_play(tmp_path):
    """12 Dec: Ling 3.1 Flash (DNF, no legal team) could never play its check run, admission waited for it in the
    roster's order, and the nine models after it stopped at their check runs."""
    from rotomarena.gate import admit

    models = ["p1", "dnf", "p2"]
    cfg, state = config(models), Games()
    cfg.ruleset.schedule.roster = models
    cfg.rulesets_dir = str(tmp_path)
    checked(state, "p1", "p2")
    state.matches = []
    costs = {"p1": 0.05, "p2": 0.05}
    run = admit(cfg, state, {}, costs, log=lambda *_: None)
    assert run["admitted"] == ["p1"]  # without `playable`, the old order: p2 waits behind dnf
    run = admit(cfg, state, {}, costs, log=lambda *_: None, playable=["p1", "p2"])
    assert run["admitted"] == ["p1", "p2"] and "dnf" not in run["not_run"]


def test_on_the_live_run_every_roster_model_past_its_check_run_is_decided(monkeypatch):
    """The real roster, drafts and games: admission, as the run calls it, leaves no model that finished its check
    run undecided (neither admitted nor Not run) unless it is held."""
    from rotomarena import gate
    from rotomarena.ladder import check_run_cost, round_robin_ids, version_state
    from rotomarena.schedule import held
    from rotomarena.teams.draft import load_drafts

    cfg = AppConfig.load("config.yaml")
    if not cfg.ruleset.schedule:
        return
    state = version_state(cfg, rate=False)
    if not state.matches:
        return  # no games of the version on this machine
    monkeypatch.setattr(gate, "save_run", lambda *a, **kw: None)
    roster = cfg.ruleset.schedule.roster
    playable = [k for k in roster if k in round_robin_ids(cfg)]
    run = gate.load_run(cfg)
    costs = {k: check_run_cost(cfg, state, k) for k in playable if k not in run["not_run"]}
    waiting = held(cfg, list(costs), costs)
    drafts = load_drafts(cfg.drafts_dir, version=cfg.ruleset.version, fmt=cfg.ruleset.format)
    run = gate.admit(cfg, state, drafts, costs, log=lambda *_: None, held=waiting, playable=playable)
    gone = gate.withdrawals(state.matches, gate.state_rules(cfg))
    undecided = [k for k in roster if gate.check_run_done(cfg, state, k) and k not in run["admitted"]
                 and k not in run["not_run"] and k not in gone and k not in waiting]
    assert undecided == []


def test_sets_with_a_batched_player_play_at_once_beside_the_streams(monkeypatch):
    """two_ladders_run: a set with a batched player doesn't hold up the API stream; such sets run concurrently."""
    import asyncio
    from types import SimpleNamespace

    from rotomarena import gate, ladder, schedule
    from rotomarena.config import AgentConfig, AppConfig, ScheduleConfig
    from rotomarena.schedule import PlannedSet

    cfg = AppConfig()
    cfg.ruleset.version = "v"
    cfg.ruleset.schedule = ScheduleConfig(roster=["a", "b", "c", "d"], bridges=[], credit_funded={})
    cfg.agents = {k: AgentConfig(name=k, type="direct_llm", provider="openrouter", model=f"openai/{k}",
                                 batch={"v": k in ("a", "c")}) for k in "abcd"}
    waves = [[PlannedSet("a", "b", "own_team", 1, "x"), PlannedSet("c", "d", "own_team", 1, "x")], []]
    state = SimpleNamespace(matches=[], games=lambda *a: 0)
    monkeypatch.setattr(ladder, "version_state", lambda *a, **kw: state)
    monkeypatch.setattr(ladder, "round_robin_ids", lambda *a, **kw: list("abcd"))
    monkeypatch.setattr(ladder, "check_run_cost", lambda *a: 0.01)
    monkeypatch.setattr(ladder, "load_drafts", lambda *a, **kw: {})
    monkeypatch.setattr(gate, "load_run", lambda *a: {"not_run": [], "admitted": list("abcd")})
    monkeypatch.setattr(gate, "admit", lambda *a, **kw: {"not_run": [], "admitted": list("abcd")})
    monkeypatch.setattr(gate, "spend", lambda *a: 0.0)
    monkeypatch.setattr(gate, "billed", lambda *a: [])
    monkeypatch.setattr(gate, "credit_funded", lambda *a: {})
    monkeypatch.setattr(schedule, "held", lambda *a: [])
    monkeypatch.setattr(schedule, "plan_wave", lambda *a, **kw: waves.pop(0) if waves else [])
    playing, most = set(), []

    async def play_set(a, b, *args, **kw):
        playing.add(a)
        most.append(len(playing))
        await asyncio.sleep(0.01)
        playing.discard(a)
        return 1

    monkeypatch.setattr(ladder, "play_set", play_set)
    asyncio.run(ladder.two_ladders_run(cfg, log=lambda m: None))
    assert max(most) == 2  # both batched sets at once, neither waiting on the other


def test_sets_playing_at_once_reserve_their_cost_against_the_cap(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    import pytest

    from rotomarena import gate, ladder, schedule
    from rotomarena.config import AgentConfig, AppConfig, ScheduleConfig
    from rotomarena.schedule import PlannedSet

    cfg = AppConfig()
    cfg.ruleset.version = "v"
    cfg.ruleset.schedule = ScheduleConfig(roster=list("abcd"), bridges=[], credit_funded={}, cap_usd=0.3)
    cfg.agents = {k: AgentConfig(name=k, type="direct_llm", provider="openrouter", model=f"openai/{k}",
                                 batch={"v": k in ("a", "c")}) for k in "abcd"}
    waves = [[PlannedSet("a", "b", "own_team", 1, "x"), PlannedSet("c", "d", "own_team", 1, "x")], []]
    state = SimpleNamespace(matches=[], games=lambda *a: 0)
    monkeypatch.setattr(ladder, "version_state", lambda *a, **kw: state)
    monkeypatch.setattr(ladder, "round_robin_ids", lambda *a, **kw: list("abcd"))
    monkeypatch.setattr(ladder, "check_run_cost", lambda *a: 0.1)
    monkeypatch.setattr(ladder, "load_drafts", lambda *a, **kw: {})
    monkeypatch.setattr(gate, "load_run", lambda *a: {"not_run": [], "admitted": list("abcd")})
    monkeypatch.setattr(gate, "admit", lambda *a, **kw: {"not_run": [], "admitted": list("abcd")})
    monkeypatch.setattr(gate, "spend", lambda *a: 0.0)
    monkeypatch.setattr(gate, "billed", lambda *a: [0.1])  # 0.1 a game for each paying side: 0.2 a set
    monkeypatch.setattr(gate, "credit_funded", lambda *a: {})
    monkeypatch.setattr(schedule, "held", lambda *a: [])
    monkeypatch.setattr(schedule, "plan_wave", lambda *a, **kw: waves.pop(0) if waves else [])
    started = []

    async def play_set(a, b, *args, **kw):
        started.append(a)
        await asyncio.sleep(0.01)
        return 1

    monkeypatch.setattr(ladder, "play_set", play_set)
    with pytest.raises(ladder.RunHalted, match="the cap"):
        asyncio.run(ladder.two_ladders_run(cfg, log=lambda m: None))
    assert len(started) == 1  # the second set saw the first's 0.2 reserved: 0.4 would pass 0.3


def _mock_run(monkeypatch, models, batched, plan):
    """two_ladders_run with everything but its scheduling mocked: `plan(playing)` gives each wave."""
    from types import SimpleNamespace

    from rotomarena import gate, ladder, schedule
    from rotomarena.config import AgentConfig, AppConfig, ScheduleConfig

    cfg = AppConfig()
    cfg.ruleset.version = "v"
    cfg.ruleset.schedule = ScheduleConfig(roster=list(models), bridges=[], credit_funded={})
    cfg.agents = {k: AgentConfig(name=k, type="direct_llm", provider="openrouter", model=f"openai/{k}",
                                 batch={"v": k in batched}) for k in models}
    state = SimpleNamespace(matches=[], games=lambda *a: 0)
    monkeypatch.setattr(ladder, "version_state", lambda *a, **kw: state)
    monkeypatch.setattr(ladder, "round_robin_ids", lambda *a, **kw: list(models))
    monkeypatch.setattr(ladder, "check_run_cost", lambda *a: 0.01)
    monkeypatch.setattr(ladder, "load_drafts", lambda *a, **kw: {})
    monkeypatch.setattr(gate, "load_run", lambda *a: {"not_run": [], "admitted": list(models)})
    monkeypatch.setattr(gate, "admit", lambda *a, **kw: {"not_run": [], "admitted": list(models)})
    monkeypatch.setattr(gate, "spend", lambda *a: 0.0)
    monkeypatch.setattr(gate, "billed", lambda *a: [])
    monkeypatch.setattr(gate, "credit_funded", lambda *a: {})
    monkeypatch.setattr(schedule, "held", lambda *a: [])
    monkeypatch.setattr(schedule, "plan_wave", lambda *a, playing=frozenset(), **kw: plan(playing))
    return cfg


def test_a_batched_set_carries_over_and_the_next_wave_plays_without_its_players(monkeypatch):
    """11 Dec: a wave waited 5 hours for one gpt-6.1-sol batch while the two streams idled. Now the next wave is
    planned while the batched set plays, its players left out, and the run ends only when it ends."""
    import asyncio

    from rotomarena import ladder
    from rotomarena.schedule import PlannedSet

    seen, log = [], []

    def plan(playing):
        seen.append(set(playing))
        if len(seen) == 1:
            return [PlannedSet("s", "a", "mirror", 2, "x"), PlannedSet("c", "d", "own_team", 3, "x")]
        if len(seen) == 2:
            return [PlannedSet("c", "e", "own_team", 3, "x")]
        return []

    cfg = _mock_run(monkeypatch, "sacde", {"s"}, plan)

    async def play_set(a, b, *args, **kw):
        log.append(("start", a, b))
        await asyncio.sleep(0.2 if a == "s" else 0.01)
        log.append(("end", a, b))
        return 1

    monkeypatch.setattr(ladder, "play_set", play_set)
    asyncio.run(ladder.two_ladders_run(cfg, log=lambda m: None))
    assert seen[1] == {"s", "a"}  # wave 2 planned with the batched set still playing
    assert log.index(("start", "c", "e")) < log.index(("end", "s", "a"))  # and played before it ended
    assert log[-1] == ("end", "s", "a") and seen[-1] == set()  # the run ended only after it, replanned without it


def test_a_wave_waits_on_the_stream_still_playing_without_spinning(monkeypatch):
    """One stream ends hours before the other (here the GPU one, empty, at once): the wave must wait only on what
    still plays. Handing the ended stream back to asyncio.wait returns at once every time and pegs a core."""
    import asyncio

    from rotomarena import ladder
    from rotomarena.schedule import PlannedSet

    waves = [[PlannedSet("a", "b", "own_team", 3, "x")]]
    cfg = _mock_run(monkeypatch, "ab", set(), lambda playing: waves.pop(0) if waves else [])

    async def play_set(*args, **kw):
        for _ in range(5):
            await asyncio.sleep(0.02)
        return 3

    calls = []
    real_wait = asyncio.wait

    async def counting_wait(*args, **kw):
        calls.append(1)
        return await real_wait(*args, **kw)

    monkeypatch.setattr(ladder, "play_set", play_set)
    monkeypatch.setattr(asyncio, "wait", counting_wait)
    asyncio.run(ladder.two_ladders_run(cfg, log=lambda m: None))
    assert len(calls) <= 3


def test_a_wave_that_plays_nothing_halts_the_run_instead_of_repeating(monkeypatch):
    """11 Dec: c5's registry caps clipped c6's sets to no game, and the same wave was planned again and again."""
    import asyncio

    import pytest

    from rotomarena import ladder
    from rotomarena.schedule import PlannedSet

    cfg = _mock_run(monkeypatch, "ab", set(), lambda playing: [PlannedSet("a", "b", "own_team", 3, "x")])

    async def play_set(*args, **kw):
        return 0

    monkeypatch.setattr(ladder, "play_set", play_set)
    with pytest.raises(ladder.RunHalted, match="played no game"):
        asyncio.run(ladder.two_ladders_run(cfg, log=lambda m: None))


def test_carried_sets_keep_every_fixed_count_whatever_waves_they_land_in():
    """The real planner with batched models whose sets take several waves: their players are left out while they
    play (plan_wave's `playing`), and every count still comes out exact."""
    from rotomarena.schedule import exact_counts

    paid = [f"p{i}" for i in range(13)]
    expensive = ["x1", "x2", "x3"]
    free = ["f1", "f2", "f3", "f4", "f5"]
    models = ["b1", "b2", "b3"] + paid + expensive + free
    cfg = config(models, bridges=["b1", "b2", "b3"])
    costs = {**{m: 0.05 for m in models}, **{m: 0.30 for m in expensive}, **{m: 0.0 for m in free}}
    slow = {"x1": 5, "p0": 3}  # waves a set of theirs takes to finish
    state = Games()
    carried = []  # [waves left, PlannedSet]
    late = 0
    for _ in range(2000):
        playing = frozenset(x for _, s in carried for x in (s.a, s.b))
        wave = plan_wave(cfg, state, models, costs, playing=playing)
        assert not {x for s in wave for x in (s.a, s.b)} & (playing - set(cfg.ruleset.schedule.bot_mirrors))
        if not wave and not carried:
            break
        for s in wave:
            n = max(slow.get(s.a, 0), slow.get(s.b, 0))
            if n:
                carried.append([n, s])
            else:
                state.add(s.a, s.b, s.kind, s.games)
        for c in carried:
            c[0] -= 1
        for c in [c for c in carried if c[0] <= 0]:
            carried.remove(c)
            state.add(c[1].a, c[1].b, c[1].kind, c[1].games)
            late += 1
    else:
        raise AssertionError("the schedule never ended")
    assert late > 10
    plan = {x: {"bots": sum(state.games(x, b, "mirror") for b in cfg.ruleset.schedule.bot_mirrors),
                "own_team": sum(state.games(x, y, "own_team") for y in models if y != x),
                "mirror": sum(state.games(x, y, "mirror") for y in models if y != x)} for x in models}
    assert exact_counts(cfg, models, costs, plan) == []


def test_no_roster_model_of_the_played_schedule_is_stopped_by_a_registry_game_cap():
    """11 Dec: c5's per-model caps (max_games 8, or 0) were still read under c6, so its API models stopped at 8
    games or never played, with nothing in the log. The real registry: a scheduled version has no game cap."""
    from rotomarena.config import AppConfig
    from rotomarena.ladder import game_cap

    cfg = AppConfig.load("config.yaml")
    if not cfg.ruleset.schedule:
        return
    capped = [k for k in cfg.ruleset.schedule.roster if game_cap(cfg, cfg.agents[k]) is not None]
    assert capped == []

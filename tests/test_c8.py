"""c8's gameplay-only freeze, early 40-decision DNF, cost-decoupled ratings, per-model holds & variable game counts,
and symmetric PokéChamp mirror sheets."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from rotomarena import rulesets
from rotomarena.config import (AgentConfig, AppConfig, BudgetConfig, HoldConfig, LadderConfig, PriceTier,
                               RulesetConfig, ScheduleConfig)
from rotomarena.gate import admit, tier_games, unrated_models
from rotomarena.results import withdrawals
from rotomarena.rulesets import (GAMEPLAY_RULES_CODE, RulesChanged, current_rules, draft_rules_hash, freeze_problems,
                                 register, run_problems, same_rules)
from rotomarena.schedule import exact_counts, held, plan_wave, simulate
from rotomarena.search.opponent_model import known_opponent, sample_opponent_actions, snapshot_team_sheet
from rotomarena.search.simulator import estimate_best_hit, simulate_turn_outcome
from rotomarena.telemetry.breadcrumbs import MatchPlayer, MatchTelemetry, TurnBreadcrumb

ROOT = Path(__file__).resolve().parents[1]

GAMEPLAY_ONLY = {
    "version": "c8x", "frozen": True, "layered": True, "gameplay_only": True, "pokechamp_mirror_sheet": True,
    "infra_void_turns": 2, "infra_void_share": 0.10, "fault_rate_threshold": 0.10, "fault_rate_min_decisions": 40,
    "served_reference_games": 10,
}


def c8_cfg(tmp_path):
    cfg = AppConfig(rulesets_dir=tmp_path / "rulesets", drafts_dir=tmp_path / "drafts")
    cfg.ruleset = RulesetConfig(
        version="c8x", team_mode="draft", pick=3, profile="ladder", reasoning="medium",
        frozen=True, layered=True, gameplay_only=True, pokechamp_mirror_sheet=True,
        thinking_budget=4096, max_output_tokens=8192, draft_max_output_tokens=16384,
        local_ctx=20480, local_draft_ctx=24576, served_reference_games=10,
        infra_void_turns=2, infra_void_share=0.10, fault_rate_threshold=0.10, fault_rate_min_decisions=40,
        decision_draft_sampling="species_sample",
        provider_routing={"a": ["Anthropic"]},
        schedule=ScheduleConfig(roster=["a", "b", "loc"], bridges=["a"], credit_funded={"a": "Anthropic"}),
    )
    cfg.agents = {
        "a": AgentConfig(name="a", type="direct_llm", provider="openrouter", model="anthropic/a"),
        "b": AgentConfig(name="b", type="direct_llm", provider="openrouter", model="openai/b", batch={"c8x": True}),
        "loc": AgentConfig(name="loc", type="direct_llm", provider="local", model="bonsai", port=8080, max_parallel_games=2),
        "c": AgentConfig(name="c", type="direct_llm", provider="openrouter", model="anthropic/c"),
    }
    return cfg


def test_gameplay_only_excludes_schedule_pricing_slots_and_batch_from_frozen_rules(tmp_path, monkeypatch):
    monkeypatch.setattr(rulesets, "showdown_install", lambda d: {"showdown_commit": None, "showdown_changes": None})
    monkeypatch.setattr("rotomarena.teams.draft.format_rules", lambda cfg: {})
    assert "llm/batch.py" not in GAMEPLAY_RULES_CODE
    cfg = c8_cfg(tmp_path)
    rules = current_rules(cfg)
    for omitted in ("schedule", "price_tiers", "provider_routing", "check_run_games", "teams"):
        assert omitted not in rules
    assert rules["gameplay_only"] is True and rules["pokechamp_mirror_sheet"] is True
    assert rules["served_reference_games"] == 10
    assert rules["per_model"]["a"]["provider_routing"] == ["Anthropic"]
    assert "batch" not in rules["per_model"]["b"]["battle_request"]
    assert "session_id" not in rules["per_model"]["b"]["battle_request"]
    assert "slots" not in rules["per_model"]["loc"]["local_server"]
    assert rules["per_model"]["loc"]["local_server"]["ctx"] == 20480

    stored = register(cfg)
    hash_a = draft_rules_hash(stored, "a")

    # Changing schedule counts, slow_models, roster order/removal, price_tiers, batching, local concurrency,
    # or adding a newly pinned model must NOT change frozen game_rules or existing models' drafts
    cfg.ruleset.schedule.games_per_set = 5
    cfg.ruleset.schedule.tier_edge_usd = 0.50
    cfg.ruleset.schedule.slow_models = ["b"]
    cfg.ruleset.schedule.roster = ["b", "loc", "c"]  # removed 'a', reordered, added 'c'
    cfg.ruleset.provider_routing["c"] = ["Anthropic"]
    cfg.ruleset.schedule.credit_funded["c"] = "Anthropic"
    cfg.price_tiers = [PriceTier(name="free")]
    cfg.ladder.parallel_games = 1
    cfg.agents["loc"] = cfg.agents["loc"].model_copy(update={"max_parallel_games": 1})
    cfg.agents["b"] = cfg.agents["b"].model_copy(update={"batch": {"c8x": False}})

    updated = register(cfg)
    assert set(updated["per_model"]) == {"a", "b", "loc", "c"}
    assert draft_rules_hash(updated, "a") == hash_a
    assert same_rules(stored, updated, ["a", "b"])
    # Unregistered participant must NOT pass same_rules (None == None bug fixed)
    assert not same_rules(stored, updated, ["a", "unregistered_ghost"])

    # Empty roster must NOT fall back to freezing every active agent
    cfg.ruleset.schedule.roster = []
    assert rulesets.per_model_settings(cfg) == {}

    # Changing a real gameplay rule or an existing model's frozen inference setting MUST still fail
    cfg.ruleset.schedule.roster = ["a", "b", "loc", "c"]
    cfg.ruleset.thinking_budget = 8192
    with pytest.raises(RulesChanged, match="game rules"):
        register(cfg)
    cfg.ruleset.thinking_budget = 4096
    cfg.ruleset.provider_routing["a"] = ["Bedrock"]
    cfg.ruleset.schedule.credit_funded = {}
    with pytest.raises(RulesChanged, match="per-model settings"):
        register(cfg)


def _fault_game(n, sources, rules=GAMEPLAY_ONLY):
    players = [
        MatchPlayer(config_id="a", display_name="A", agent_type="direct_llm", username="A", role="p1"),
        MatchPlayer(config_id="bot", display_name="Bot", agent_type="pokechamp", username="Bot", role="p2"),
    ]
    crumbs = [TurnBreadcrumb(turn=i + 1, agent_name="A", agent_type="direct_llm", decision_source=s,
                             attempt_metrics=[{"served_model": "x/a", "upstream": "U"}])
              for i, s in enumerate(sources)]
    return MatchTelemetry(match_id=f"match_20261219_{n:06d}_a_vs_bot_g1", ruleset=rules, players=players,
                          winner="Bot", total_turns=len(sources), breadcrumbs=crumbs)


def test_c8_fault_rate_dnf_triggers_as_soon_as_40_decisions_are_reached():
    three_faulty = [
        _fault_game(1, ("length",) * 6 + ("model",) * 9),
        _fault_game(2, ("length",) * 5 + ("model",) * 10),
        _fault_game(3, ("length",) * 5 + ("model",) * 10),
    ]
    assert withdrawals(three_faulty, GAMEPLAY_ONLY)["a"].startswith("DNF (fault rate): 16 of its 45")
    assert "(judged once, on its first 3 games)" in withdrawals(three_faulty, GAMEPLAY_ONLY)["a"]

    clean_then_bad = [_fault_game(i, ("model",) * 15) for i in range(1, 4)] + [_fault_game(4, ("length",) * 20)]
    assert "a" not in withdrawals(clean_then_bad, GAMEPLAY_ONLY)

    c7_rules = {**GAMEPLAY_ONLY, "gameplay_only": False, "check_run_games": 10}
    assert "a" not in withdrawals(three_faulty, c7_rules)


def test_c8_cost_caps_never_unrate_games_and_release_reservations_for_held_or_removed_models(tmp_path):
    from tests.test_c7 import cost_game
    from tests.test_gate import BOTS, State

    # Cost caps never unrate games in gameplay_only mode
    assert unrated_models(GAMEPLAY_ONLY, [], {"not_run": {"a": "Not run (cost)"}}) == {}

    cfg = AppConfig(
        ruleset=RulesetConfig(
            version="c8x", frozen=True, layered=True, gameplay_only=True,
            schedule=ScheduleConfig(roster=["a", "b"], credit_funded={}, per_entrant_usd=1.0),
        ),
        rulesets_dir=tmp_path,
    )
    cfg.ladder.budget["c8x"] = BudgetConfig(cap_usd=5.0, pause_at_usd=5.0)
    (tmp_path / "c8x.json").write_text(json.dumps({"rules": GAMEPLAY_ONLY}), encoding="utf-8")
    for m in ("a", "b"):
        cfg.agents[m] = AgentConfig(name=m, type="direct_llm", provider="openrouter", model=f"x/{m}")
    matches, n = [], 0
    for m, per_g in (("a", 0.05), ("b", 0.02)):
        for bot, k in BOTS.items():
            cfg.agents.setdefault(bot, AgentConfig(name=bot, type="random", role="control"))
            for _ in range(k):
                n += 1
                matches.append(cost_game(m, bot, per_g, n))
    state = State(matches)

    # 'a' projects $2.10 > $1.00 per_entrant_usd: paused softly (not stuck in not_run), 'b' ($0.84) still admitted!
    run = admit(cfg, state, {}, {"a": 0.05, "b": 0.02}, log=lambda m: None)
    assert run["admitted"] == ["b"] and run["not_run"] == {}
    assert len(run["run_changes"]) == 1

    # Raise per_entrant_usd -> 'a' is immediately admitted without permanent lockout, and run_changes logs the change
    cfg.ruleset.schedule.per_entrant_usd = 5.0
    run = admit(cfg, state, {}, {"a": 0.05, "b": 0.02}, log=lambda m: None)
    assert run["admitted"] == ["b", "a"]
    assert len(run["run_changes"]) == 2

    # Holding 'a' releases its $1.60 reservation so 'c' ($4.70 total without 'a' vs $6.30 with 'a') fits in $5.00
    cfg.agents["c"] = AgentConfig(name="c", type="direct_llm", provider="openrouter", model="x/c")
    cfg.ruleset.schedule.roster = ["a", "b", "c"]
    for bot, k in BOTS.items():
        for _ in range(k):
            n += 1
            matches.append(cost_game("c", bot, 0.08, n))
    cfg.ladder.budget["c8x"] = BudgetConfig(cap_usd=5.0, pause_at_usd=5.0)
    run_blocked = admit(cfg, State(matches), {}, {"a": 0.05, "b": 0.02, "c": 0.08}, log=lambda m: None)
    assert "c" not in run_blocked["admitted"]
    # Free model ($0.00) is STILL admitted even when cap is already exhausted (left < 0)
    cfg.agents["free_m"] = AgentConfig(name="free_m", type="direct_llm", provider="local", model="bonsai", port=8080)
    cfg.ruleset.schedule.roster = ["a", "b", "c", "free_m"]
    for bot, k in BOTS.items():
        for _ in range(k):
            n += 1
            matches.append(cost_game("free_m", bot, 0.0, n))
    cfg.ladder.budget["c8x"] = BudgetConfig(cap_usd=0.01, pause_at_usd=0.01)
    run_free = admit(cfg, State(matches), {}, {"a": 0.05, "b": 0.02, "c": 0.08, "free_m": 0.0},
                     held={"a", "b", "c"}, log=lambda m: None)
    assert "free_m" in run_free["admitted"]

    # Bridge tier_games counts ONLY non-free roster models (no phantom reservations for free models)
    cfg.ruleset.schedule.bridges = ["b"]
    assert tier_games("paid", cfg, slow=False, config_id="b") == 10 + 2 + 8  # bots(10) + non-free(a,c=2) + mirror(8)


def test_c8_run_problems_blocks_two_ladders_run_and_cost_paused_ends_cleanly(tmp_path, monkeypatch):
    import asyncio
    from rotomarena import gate, ladder
    from tests.test_schedule import _mock_run

    # run_problems catches unpinned credit_funded & unsupported batching at two_ladders_run start (not in freeze_problems)
    cfg = _mock_run(monkeypatch, "ab", set(), lambda playing: [])
    cfg.ruleset.gameplay_only = True
    cfg.ruleset.layered = True
    cfg.ruleset.thinking_budget = 4096
    cfg.ruleset.decision_draft_sampling = "species_sample"
    cfg.ruleset.schedule.credit_funded = {"a": "Anthropic"}  # NOT pinned in provider_routing!
    cfg.agents["b"] = cfg.agents["b"].model_copy(update={"model": "deepseek/b", "batch": {cfg.ruleset.version: True}})
    assert freeze_problems(cfg) == []  # gameplay freeze is clean
    rp = run_problems(cfg)
    assert any("provider_routing" in p for p in rp) and any("batched" in p for p in rp)
    with pytest.raises(RulesChanged, match="run configuration problems"):
        asyncio.run(ladder.two_ladders_run(cfg, log=lambda m: None))

    # Fix run problems; model 'b' paused on per_entrant_usd -> run finishes cleanly (no false cap_usd RunHalted!)
    cfg.ruleset.provider_routing = {"a": ["Anthropic"]}
    cfg.agents["b"] = cfg.agents["b"].model_copy(update={"batch": {}})
    cfg.ladder.budget[cfg.ruleset.version] = BudgetConfig(cap_usd=60, pause_at_usd=20)
    monkeypatch.setattr(gate, "admit", lambda *a, **kw: {"admitted": ["a"], "not_run": {}, "cost_paused": ["b"]})
    monkeypatch.setattr(ladder, "load_matches", lambda *a: [])
    monkeypatch.setattr(gate, "state_rules", lambda *a: {})
    logs = []
    asyncio.run(ladder.two_ladders_run(cfg, log=logs.append))
    assert any("paused on per_entrant_usd" in line and "b" in line for line in logs)


def test_per_model_holds_game_targets_validation_exact_counts_and_new_joiner_fallback():
    from tests.test_schedule import Games, checked, config

    # Validation catches bad keys, negative values, and odd mirror counts
    with pytest.raises(ValidationError, match="unknown kind"):
        LadderConfig(game_targets={"c8": {"a": {"mirrors": 4}}})
    with pytest.raises(ValidationError, match=">= 0"):
        LadderConfig(game_targets={"c8": {"a": {"own_team": -1}}})
    with pytest.raises(ValidationError, match="even"):
        LadderConfig(game_targets={"c8": {"a": {"mirror": 3}}})

    cfg = config(["f1", "p1", "p2", "b1"], bridges=["b1"])
    cfg.ruleset.gameplay_only = True
    ver = cfg.ruleset.version
    cfg.ladder.hold[ver] = HoldConfig(tiers=[], models=["p2"])
    assert held(cfg, ["f1", "p1", "p2", "b1"], {"f1": 0.0, "p1": 0.05, "p2": 0.05, "b1": 0.05}) == ["p2"]

    # Custom targets respected by tier_games, bridge duty, free round-robin, and exact_counts
    cfg.ladder.game_targets[ver] = {"p1": {"own_team": 6, "mirror": 4}}
    assert tier_games("paid", cfg, slow=False, config_id="p1") == 10 + 6 + 4
    state = Games()
    checked(state, "f1", "p1", "b1")
    state.add("p1", "f1", "own_team", 6)
    state.add("p1", "f1", "mirror", 4)
    # Bridge b1 must NOT pull full p1 past its 6 own_team target
    wave = plan_wave(cfg, state, ["f1", "p1", "b1"], {"f1": 0.0, "p1": 0.05, "b1": 0.05})
    assert not any("p1" in (s.a, s.b) for s in wave)

    # exact_counts accepts valid custom targets
    sim_roster = ["f1", "f2", "f3", "f4", "p1", "b1"]
    sim_costs = {"f1": 0.0, "f2": 0.0, "f3": 0.0, "f4": 0.0, "p1": 0.05, "b1": 0.05}
    sim_cfg = config(sim_roster, bridges=["b1"])
    sim_cfg.ladder.game_targets[sim_cfg.ruleset.version] = {"p1": {"own_team": 4, "mirror": 2}}
    plan = simulate(sim_cfg, sim_roster, sim_costs)
    assert exact_counts(sim_cfg, sim_roster, sim_costs, plan) == []

    # New joiner 'new_m' (rated 1900) in gameplay_only mode pairs with closest-rated completed paid rival ('top_rival'
    # at 1890) EVEN WHEN free models and bridges exist — never trapped playing weak free models!
    from rotomarena.rating import Rating

    join_cfg = config(["free_weak", "bridge1", "top_rival", "new_m"], bridges=["bridge1"])
    join_cfg.ruleset.gameplay_only = True
    jstate = Games()
    checked(jstate, "free_weak", "bridge1", "top_rival", "new_m")
    # Every existing model has completed its initial bootstrap (including bridge game)
    jstate.add("free_weak", "bridge1", "own_team", 24)
    jstate.add("free_weak", "bridge1", "mirror", 8)
    jstate.add("top_rival", "bridge1", "own_team", 1)
    jstate.add("top_rival", "retired_peer", "own_team", 23)
    jstate.add("top_rival", "retired_peer", "mirror", 8)
    jstate.add("new_m", "bridge1", "own_team", 1)  # bridge game already played
    jstate.ladders = SimpleNamespace(
        own_team={
            "free_weak": Rating("free_weak", 1200.0, 1100.0, 1300.0, 24, 5, 19, 0),
            "bridge1": Rating("bridge1", 1500.0, 1400.0, 1600.0, 24, 12, 12, 0),
            "top_rival": Rating("top_rival", 1890.0, 1800.0, 1980.0, 24, 20, 4, 0),
            "new_m": Rating("new_m", 1900.0, 1700.0, 2100.0, 1, 1, 0, 0),
        },
        mirror={
            "free_weak": Rating("free_weak", 1200.0, 1100.0, 1300.0, 18, 4, 14, 0),
            "bridge1": Rating("bridge1", 1500.0, 1400.0, 1600.0, 18, 9, 9, 0),
            "top_rival": Rating("top_rival", 1890.0, 1800.0, 1980.0, 18, 16, 2, 0),
            "new_m": Rating("new_m", 1900.0, 1750.0, 2050.0, 10, 10, 0, 0),
        },
    )
    jwave = plan_wave(
        join_cfg, jstate, ["free_weak", "bridge1", "top_rival", "new_m"],
        {"free_weak": 0.0, "bridge1": 0.02, "top_rival": 0.05, "new_m": 0.05},
    )
    assert any({s.a, s.b} == {"new_m", "top_rival"} and s.kind == "own_team" for s in jwave)

    # Positive game_targets cap on top_rival prevents it from being picked as an absorber once reached;
    # nearest() picks fewest-games-against-new_m first, so free_weak (0 games vs new_m) beats bridge1 (1 game).
    join_cfg.ladder.game_targets[join_cfg.ruleset.version] = {"top_rival": {"own_team": 24}}
    jwave_capped = plan_wave(
        join_cfg, jstate, ["free_weak", "bridge1", "top_rival", "new_m"],
        {"free_weak": 0.0, "bridge1": 0.02, "top_rival": 0.05, "new_m": 0.05},
    )
    assert not any("top_rival" in (s.a, s.b) for s in jwave_capped)
    assert any({s.a, s.b} == {"new_m", "free_weak"} and s.kind == "own_team" for s in jwave_capped)


def test_pokechamp_mirror_open_sheet_no_self_switch_mega_stats_and_consumed_items():
    from poke_env.battle import MoveCategory

    class FakeType:
        def __init__(self, name):
            self.name = name

    class FakeMove:
        def __init__(self, mid, power, mtype, cat=MoveCategory.PHYSICAL, priority=0):
            self.id = mid
            self.base_power = power
            self.type = FakeType(mtype)
            self.category = cat
            self.priority = priority
            self.status = None
            self.boosts = None
            self.side_condition = None
            self.heal = 0
            self.is_protect_move = False
            self.accuracy = 1.0
            self.flags = ()
            self.target = None

    eq = FakeMove("earthquake", 100, "GROUND")
    hydro = FakeMove("hydropump", 110, "WATER", MoveCategory.SPECIAL)
    ice = FakeMove("icebeam", 90, "ICE", MoveCategory.SPECIAL)

    my_rotom = SimpleNamespace(
        species="rotomwash", base_species="rotom", types=[FakeType("ELECTRIC"), FakeType("WATER")],
        moves={"hydropump": hydro, "icebeam": ice}, ability="levitate", possible_abilities=["levitate"],
        item="sitrusberry", stats={"hp": 157, "atk": 63, "def": 127, "spa": 125, "spd": 127, "spe": 138},
        max_hp=157, base_stats={"hp": 50, "atk": 65, "def": 107, "spa": 105, "spd": 107, "spe": 86},
        boosts={}, status=None, current_hp_fraction=1.0, fainted=False, level=50, tera_type=None, protect_counter=0,
    )
    my_garchomp = SimpleNamespace(
        species="garchomp", base_species="garchomp", types=[FakeType("DRAGON"), FakeType("GROUND")],
        moves={"earthquake": eq}, ability="roughskin", possible_abilities=["roughskin"],
        item="garchompite", stats={"hp": 183, "atk": 182, "def": 115, "spa": 90, "spd": 105, "spe": 169},
        max_hp=183, base_stats={"hp": 108, "atk": 130, "def": 95, "spa": 80, "spd": 85, "spe": 102},
        boosts={}, status=None, current_hp_fraction=1.0, fainted=False, level=50, tera_type=None, protect_counter=0,
    )
    sheet = snapshot_team_sheet([my_garchomp, my_rotom])

    # Opponent Rotom-Wash unrevealed, plus a bench Garchomp so switches are legal
    opp_rotom = SimpleNamespace(
        species="rotomwash", base_species="rotom", types=[FakeType("ELECTRIC"), FakeType("WATER")],
        moves={}, ability=None, possible_abilities=[], item="unknown_item", stats={}, max_hp=100,
        base_stats={"hp": 50, "atk": 65, "def": 107, "spa": 105, "spd": 107, "spe": 86},
        boosts={}, status=None, current_hp_fraction=1.0, fainted=False, level=50, tera_type=None, protect_counter=0,
    )
    opp_bench = SimpleNamespace(
        species="garchomp", base_species="garchomp", types=[FakeType("DRAGON"), FakeType("GROUND")],
        moves={}, ability=None, possible_abilities=[], item="unknown_item", stats={}, max_hp=100,
        base_stats={"hp": 108, "atk": 130, "def": 95, "spa": 80, "spd": 85, "spe": 102},
        boosts={}, status=None, current_hp_fraction=1.0, fainted=False, level=50, tera_type=None, protect_counter=0,
    )
    battle = SimpleNamespace(
        active_pokemon=my_garchomp, opponent_active_pokemon=opp_rotom,
        team={"p1: garchomp": my_garchomp, "p1: rotomwash": my_rotom},
        opponent_team={"p2: rotomwash": opp_rotom, "p2: garchomp": opp_bench},
        available_moves=[eq], available_switches=[my_rotom],
        side_conditions={}, opponent_side_conditions={},
    )

    # Unrevealed item fills from snapshot; consumed/knocked-off item (None) stays None
    wrapped = known_opponent(opp_rotom, battle.team.values(), sheet=sheet)
    assert set(wrapped.moves) == {"hydropump", "icebeam"}
    assert wrapped.ability == "levitate" and wrapped.stats["spe"] == 138 and wrapped.item == "sitrusberry"
    opp_rotom.item = None
    assert known_opponent(opp_rotom, battle.team.values(), sheet=sheet).item is None

    # No fake self-switch for active rotomwash!
    open_acts = sample_opponent_actions(battle, top_k=5, open_sheet=True, mirror_sheet=sheet)
    assert ("SWITCH", "rotomwash") not in [(a, t) for a, t, _ in open_acts]
    assert "icebeam" in [t for _, t, _ in open_acts] and "hydropump" in [t for _, t, _ in open_acts]

    # Mega Evolution keeps species == 'garchomp' (poke-env store_species=False) but updates base_stats -> _same_form False!
    opp_mega_chomp = SimpleNamespace(
        species="garchomp", base_species="garchomp", types=[FakeType("DRAGON"), FakeType("GROUND")],
        moves={}, ability="sandforce", possible_abilities=["sandforce"], item="garchompite", stats={}, max_hp=100,
        base_stats={"hp": 108, "atk": 170, "def": 115, "spa": 120, "spd": 95, "spe": 92},
        boosts={}, status=None, current_hp_fraction=1.0, fainted=False, level=50, tera_type=None, protect_counter=0,
    )
    mega_wrapped = known_opponent(opp_mega_chomp, battle.team.values(), sheet=sheet)
    assert mega_wrapped.ability == "sandforce"
    assert mega_wrapped.stats == {}  # does NOT inherit unevolved Garchomp's 169 Spe!
    assert "earthquake" in mega_wrapped.moves  # still knows its moves!

    # estimate_best_hit must NOT invent hypothetical STAB attacks when all known moves deal 0 (Ground vs Levitate)
    assert estimate_best_hit(my_garchomp, wrapped) == 0.0

    # Open-sheet Earthquake into Levitate Rotom-Wash scores worse than blind
    score_open = simulate_turn_outcome(battle, "MOVE", "earthquake", False, "MOVE", "icebeam",
                                       open_sheet=True, mirror_sheet=sheet)
    score_blind = simulate_turn_outcome(battle, "MOVE", "earthquake", False, "MOVE", "attack_electric", open_sheet=False)
    assert score_open < score_blind


def test_tracked_c8_config_is_ready_and_clean():
    cfg = AppConfig.load(ROOT / "config.yaml")
    assert cfg.play == "c8" and cfg.ruleset.version == "c8"
    assert cfg.ruleset.gameplay_only is True and cfg.ruleset.pokechamp_mirror_sheet is True
    assert cfg.ruleset.served_reference_games == 10
    assert freeze_problems(cfg) == [] and run_problems(cfg) == []
    roster = cfg.ruleset.schedule.roster
    assert "drex_v2_0" not in roster and "ling_3_1_flash" not in roster and "deepseek_v4_pro" not in roster
    assert {"gemini_decision_2", "deepseek_v4_1_flash_1214", "muse_glimmer_1_5_30b"} <= set(roster)
    assert "muse_glimmer_1_5_30b" in cfg.ruleset.schedule.slow_models
    assert "muse_glimmer_1_5_30b" in cfg.ladder.play_last
    c7_board = next(b for b in cfg.benchmarks if b.id == "champions-bss-own-teams-c7")
    assert c7_board.archived is True and c7_board.versions == ["c7"]
    main_board = next(b for b in cfg.benchmarks if b.id == "champions-bss-own-teams")
    assert main_board.archived is False and main_board.versions == ["c8"]


def test_estimated_cost_uses_hold_estimates_batch_discount_and_realistic_bss_tokens(monkeypatch):
    from rotomarena import costs

    monkeypatch.setattr(costs, "openrouter_prices", lambda: {
        "openai/gpt-6.2-sol": {"prompt": 2e-6, "completion": 10e-6},
        "openai/gpt-6.1-sol": {"prompt": 2e-6, "completion": 10e-6},
        "meta/muse-spark-1.3": {"prompt": 1.25e-6, "completion": 4.25e-6},
    })
    cfg = AppConfig.load(ROOT / "config.yaml")
    # Uses hold.estimates (0.11) x 0.5 batch discount = $0.055/game (not $1.13!)
    assert costs.estimated_cost_per_game(cfg.agents["gpt_6_2_sol"], cfg) == pytest.approx(0.055)
    # Unestimated batched BSS model: 15 * (2200*2e-6 + 800*10e-6) * 0.5 = $0.093/game
    assert costs.estimated_cost_per_game(cfg.agents["gpt_6_1_sol"], cfg) == pytest.approx(0.093)
    # Unestimated direct BSS model: 15 * (2200*1.25e-6 + 800*4.25e-6) = $0.09225/game
    assert costs.estimated_cost_per_game(cfg.agents["muse_spark_1_3"], cfg) == pytest.approx(0.09225)


def test_budget_pause_drains_inflight_carried_sets_before_halting(monkeypatch):
    import asyncio
    from rotomarena import gate, ladder
    from rotomarena.schedule import PlannedSet
    from tests.test_schedule import _mock_run

    cfg = _mock_run(monkeypatch, "abc", {"a"}, lambda playing: (
        [] if playing else [
            PlannedSet("a", "b", "own_team", 3, "batched"),
            PlannedSet("c", "b", "own_team", 3, "api"),
        ]
    ))
    cfg.ruleset.layered = True
    cfg.ruleset.gameplay_only = True
    cfg.ladder.budget[cfg.ruleset.version] = BudgetConfig(cap_usd=60, pause_at_usd=10)
    # First set (carried batch 'a vs b') costs $0.30 (fits under $10 from $9.60); second set ('c vs b') costs $0.30 -> trips pause!
    monkeypatch.setattr(gate, "spend", lambda *a: 9.60)
    monkeypatch.setattr(gate, "billed", lambda matches, cid: [0.05])
    carried_finished = False
    api_started = False

    async def fake_play(a, b, app_cfg, start, games, match_kind="own_team"):
        nonlocal carried_finished, api_started
        if a == "a":
            await asyncio.sleep(0.05)  # stays in flight while 'c vs b' hits pause_at_usd
            carried_finished = True
            return 3
        api_started = True
        return 3

    monkeypatch.setattr(ladder, "play_set", fake_play)
    with pytest.raises(ladder.RunHalted, match="paused for a look at \\$10.00"):
        asyncio.run(ladder.two_ladders_run(cfg, log=lambda m: None))
    assert carried_finished is True  # in-flight batch finished cleanly instead of being cancelled
    assert api_started is False  # over-budget set was never started

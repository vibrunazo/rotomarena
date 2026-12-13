"""c7's layered freeze and the c6 run faults it must not repeat (13 Dec): served model names instead of hosts, a
pause instead of a final stop; the fault rate judged once; the game rules frozen whole and each model's own settings
model by model, with joins; the budget as a liftable cap and a pause point; spend and withdrawals over every game;
planner counts against every rated opponent; admission passing over models sitting out; a run that ends with models
undecided halts instead of ending."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from rotomarena.config import (AgentConfig, AppConfig, BudgetConfig, ChangeRuling, NameRuling, RulesetConfig,
                               ScheduleConfig, ServedNamesConfig, TelemetryConfig)
from rotomarena.results import served_name_change, withdrawals
from rotomarena.rulesets import RulesChanged, draft_rules_hash, register, same_rules
from rotomarena.telemetry.breadcrumbs import MatchPlayer, MatchTelemetry, TurnBreadcrumb

LAYERED = {"version": "c7x", "frozen": True, "layered": True, "infra_void_turns": 2, "infra_void_share": 0.10,
           "fault_rate_threshold": 0.10, "fault_rate_min_decisions": 40, "check_run_games": 2}


def game(n, sources=("model",) * 10, served="x/a", upstream="U", rules=LAYERED, opponent="b"):
    players = [MatchPlayer(config_id="a", display_name="A", agent_type="direct_llm", username="A", role="p1"),
               MatchPlayer(config_id=opponent, display_name=opponent, agent_type="direct_llm", username=opponent,
                           role="p2")]
    crumbs = [TurnBreadcrumb(turn=i + 1, agent_name="A", agent_type="direct_llm", decision_source=s,
                             attempt_metrics=[{"served_model": served, "upstream": upstream}])
              for i, s in enumerate(sources)]
    crumbs += [TurnBreadcrumb(turn=i + 1, agent_name=opponent, agent_type="direct_llm") for i in range(len(sources))]
    return MatchTelemetry(match_id=f"match_20261214_{n:06d}_a_vs_{opponent}_g1", ruleset=rules, players=players,
                          winner=opponent, total_turns=len(sources), breadcrumbs=crumbs)


# --- the served-model test -------------------------------------------------------------------------------------------

def test_a_new_host_with_the_same_name_is_not_a_change():
    """12 Dec: seven c6 models were stopped for good because OpenRouter served them from a host their first ten games
    hadn't used, under the same model name. c7 records hosts and doesn't judge them."""
    games = [game(1, upstream="P"), game(2, upstream="P"), game(3, upstream="Q"), game(4, upstream="R")]
    assert served_name_change(games, "a", check_run=2) is None
    assert "a" not in withdrawals(games, LAYERED)


def test_a_new_served_name_pauses_the_model_until_the_maintainer_rules():
    games = [game(1), game(2), game(3, served="x/a-v2")]
    why = withdrawals(games, LAYERED)["a"]
    assert why.startswith("paused: served model changed?") and "x/a-v2" in why
    # ruled the same model: it plays on
    assert "a" not in withdrawals(games, LAYERED, ServedNamesConfig(accepted={"a": [NameRuling(name="x/a-v2", date="2026-12-14", evidence="listing")]}))
    # ruled a change from that game on: incomplete, and only its games from there on are unrated
    from rotomarena.gate import unrated_models
    ruling = ServedNamesConfig(changed={"a": ChangeRuling(match_id=games[2].match_id, date="2026-12-14",
                                                          evidence="the provider's changelog")})
    assert withdrawals(games, LAYERED, ruling)["a"].startswith("incomplete: served model changed")
    assert unrated_models(LAYERED, games, {}, ruling)["a"][1] == games[2].match_id


def test_a_pinned_model_answered_by_another_host_is_paused():
    rules = {**LAYERED, "per_model": {"a": {"provider_routing": ["Anthropic"]}}}
    games = [game(1, upstream="Anthropic", rules=rules), game(2, upstream="Amazon Bedrock", rules=rules)]
    assert "outside its pinned providers" in withdrawals(games, rules)["a"]
    assert withdrawals(games, rules)["a"].startswith("paused")


# --- the fault rate, judged once -------------------------------------------------------------------------------------

def test_the_fault_rate_is_judged_once_on_the_first_games_with_enough_decisions():
    """Fable, 13 Dec: re-judged after every game, a model at a true 6% fault rate was withdrawn about 15% of the time."""
    clean = [game(n) for n in range(1, 5)]  # 40 decisions, no fault: judged and passed
    faulty_later = clean + [game(n, ("invalid",) * 10) for n in range(5, 8)]
    assert "a" not in withdrawals(faulty_later, LAYERED)
    faulty_first = [game(n, ("invalid",) * 2 + ("model",) * 8) for n in range(1, 5)] + [game(n) for n in range(5, 9)]
    assert withdrawals(faulty_first, LAYERED)["a"].startswith("DNF (fault rate): 8 of its 40")
    assert "a" not in withdrawals(clean[:3], LAYERED)  # 30 decisions: not judged yet


def test_void_games_are_left_out_of_both_judgments():
    void = game(1, ("api_error", "timeout") + ("invalid",) * 8, served="x/other")
    games = [void] + [game(n) for n in range(2, 7)]
    assert "a" not in withdrawals(games, LAYERED)  # its faults and its served name don't count: the game is void


# --- the layered freeze ----------------------------------------------------------------------------------------------

def test_a_model_joins_later_and_no_stored_entry_or_game_rule_can_change(tmp_path):
    stored = {**LAYERED, "prompt_code": "p1", "per_model": {"a": {"model": "x/a"}}}
    path = tmp_path / "c7x.json"
    record = {"version": "c7x", "rules": json.loads(json.dumps(stored))}
    path.write_text(json.dumps(record), encoding="utf-8")
    from rotomarena.rulesets import _register_layered

    joined = _register_layered(record, {**stored, "per_model": {"a": {"model": "x/a"}, "b": {"model": "x/b"}}}, path)
    assert set(joined["per_model"]) == {"a", "b"} and "b" in json.loads(path.read_text(encoding="utf-8"))["joined"]
    with pytest.raises(RulesChanged, match="per-model settings"):
        _register_layered(record, {**stored, "per_model": {"a": {"model": "x/a-2"}}}, path)
    with pytest.raises(RulesChanged, match="game rules"):
        _register_layered(record, {**stored, "prompt_code": "p2"}, path)


def test_a_game_is_judged_on_its_own_players_entries_and_a_join_changes_no_draft():
    early = {**LAYERED, "per_model": {"a": {"model": "x/a"}, "b": {"model": "x/b"}}}
    later = {**LAYERED, "per_model": {**early["per_model"], "c": {"model": "x/c"}}}
    assert same_rules(early, later, ["a", "b"])  # a game recorded before c joined still counts
    assert not same_rules({**early, "prompt_code": "other"}, later, ["a", "b"])
    assert draft_rules_hash(early, "a") == draft_rules_hash(later, "a")
    assert draft_rules_hash(later, "a") != draft_rules_hash(later, "c")


def test_the_roster_and_the_cap_are_run_settings_outside_the_frozen_rules(tmp_path, monkeypatch):
    from rotomarena import rulesets

    monkeypatch.setattr(rulesets, "showdown_install", lambda d: {"showdown_commit": None, "showdown_changes": None})
    monkeypatch.setattr("rotomarena.teams.draft.format_rules", lambda cfg: {})
    cfg = AppConfig(rulesets_dir=tmp_path / "rulesets", drafts_dir=tmp_path / "drafts")
    cfg.ruleset.version, cfg.ruleset.frozen, cfg.ruleset.layered, cfg.ruleset.thinking_budget = "c7x", True, True, 4096
    cfg.ruleset.decision_draft_sampling = "argmax"
    cfg.ruleset.schedule = ScheduleConfig(roster=["m"], bridges=["m"], credit_funded={}, cap_usd=60)
    cfg.agents = {"m": AgentConfig(name="m", type="direct_llm", provider="openrouter", model="x/m"),
                  "n": AgentConfig(name="n", type="direct_llm", provider="openrouter", model="x/n")}
    rules = rulesets.current_rules(cfg)
    assert "roster" not in rules["schedule"] and "cap_usd" not in rules["schedule"] and rules["rules_code"]
    register(cfg)
    cfg.ruleset.schedule.roster, cfg.ruleset.schedule.cap_usd = ["m", "n"], 200  # a model joins, the cap is lifted
    assert set(register(cfg)["per_model"]) == {"m", "n"}
    cfg.ruleset.schedule.roster = ["n", "m"]  # moved: the roster only grows at its end
    with pytest.raises(RulesChanged, match="only grow"):
        register(cfg)
    cfg.ruleset.schedule.roster = ["m"]  # removed
    with pytest.raises(RulesChanged, match="only grow"):
        register(cfg)
    cfg.ruleset.schedule.roster = ["m", "n"]
    cfg.ruleset.schedule.games_per_set = 4  # a game rule
    with pytest.raises(RulesChanged, match="game rules"):
        register(cfg)


def test_the_answer_reading_and_scoring_code_is_in_the_layered_fingerprint():
    from rotomarena.rulesets import PROMPT_CODE, RULES_CODE

    assert set(PROMPT_CODE) < set(RULES_CODE)
    assert {"llm/client.py", "results.py", "rating.py"} <= set(RULES_CODE)


# --- money -----------------------------------------------------------------------------------------------------------

def cost_game(model, bot, cost, n):
    players = [MatchPlayer(config_id=model, display_name=model, agent_type="direct_llm", username=model, role="p1"),
               MatchPlayer(config_id=bot, display_name=bot, agent_type="random", username=bot, role="p2")]
    crumbs = [TurnBreadcrumb(turn=i + 1, agent_name=model, agent_type="direct_llm", decision_source="model",
                             llm_metrics={"cost_usd": cost / 10}) for i in range(10)]
    return MatchTelemetry(match_id=f"match_20261214_{n:06d}_{model}_vs_{bot}_g1", ruleset={"version": "c7x"},
                          match_kind="mirror", players=players, winner=bot, total_turns=10, breadcrumbs=crumbs)


def test_an_unrated_models_games_still_count_in_the_spend(tmp_path):
    """13 Dec review: spend read only rated games, so a DNF's or a not-run model's games dropped out of the cap."""
    from rotomarena.gate import spend

    cfg = AppConfig(rulesets_dir=tmp_path)
    cfg.ruleset.schedule = ScheduleConfig(roster=["a"], credit_funded={})
    rated, unrated = cost_game("a", "random_ai", 0.5, 1), cost_game("a", "random_ai", 0.25, 2)
    state = SimpleNamespace(matches=[rated], excluded=[(unrated, "excluded_withdrawn", "DNF")])
    assert abs(spend(cfg, state, {}, {"probes": []}) - 0.75) < 1e-9


def layered_gate(tmp_path, roster, cost, cap):
    from tests.test_gate import BOTS, State

    cfg = AppConfig(ruleset=RulesetConfig(version="c7x", frozen=True, layered=True, schedule=ScheduleConfig(
        roster=roster, credit_funded={})), rulesets_dir=tmp_path)
    cfg.ladder.budget["c7x"] = BudgetConfig(cap_usd=cap, pause_at_usd=cap)
    (tmp_path / "c7x.json").write_text(json.dumps({"rules": {"version": "c7x", "frozen": True, "layered": True}}),
                                       encoding="utf-8")
    for m in roster:
        cfg.agents[m] = AgentConfig(name=m, type="direct_llm", provider="openrouter", model=f"x/{m}")
    matches, n = [], 0
    for m in roster:
        for bot, k in BOTS.items():
            cfg.agents.setdefault(bot, AgentConfig(name=bot, type="random", role="control"))
            for _ in range(k if cost.get(m) is not None else 0):
                n += 1
                matches.append(cost_game(m, bot, cost[m], n))
    return cfg, State(matches)


def test_a_layered_version_lets_a_model_that_doesnt_fit_the_cap_wait_instead_of_turning_it_away(tmp_path):
    from rotomarena.gate import admit

    cfg, state = layered_gate(tmp_path, ["a", "b"], {"a": 0.05, "b": 0.05}, cap=3.0)
    run = admit(cfg, state, {}, {"a": 0.05, "b": 0.05}, log=lambda m: None)
    assert run["admitted"] == ["a"] and run["not_run"] == {}  # b waits: the cap can be lifted
    cfg.ladder.budget["c7x"].cap_usd = 10.0
    assert admit(cfg, state, {}, {"a": 0.05, "b": 0.05}, log=lambda m: None)["admitted"] == ["a", "b"]


def test_a_model_sitting_out_in_its_check_run_doesnt_hold_up_admission(tmp_path):
    """A model resting in the middle of its check run (a provider limit) is passed over; the models after it are
    decided."""
    from rotomarena.gate import admit

    cfg, state = layered_gate(tmp_path, ["a", "b"], {"b": 0.05}, cap=60.0)  # a has played no check-run game
    assert admit(cfg, state, {}, {"b": 0.05}, log=lambda m: None)["admitted"] == []  # waited for
    assert admit(cfg, state, {}, {"b": 0.05}, log=lambda m: None, held={"a"})["admitted"] == ["b"]


def test_a_model_withdrawn_for_faults_in_its_check_run_doesnt_hold_up_admission(tmp_path):
    """Fable, 13 Dec: a model withdrawn for faults has its games unrated, so its check run looks unplayed; the run
    leaves it out of who can play (round_robin_ids), and admission passes over what can't play."""
    from rotomarena.gate import admit

    cfg, state = layered_gate(tmp_path, ["a", "b"], {"b": 0.05}, cap=60.0)
    assert admit(cfg, state, {}, {"b": 0.05}, log=lambda m: None, playable=["b"])["admitted"] == ["b"]


# --- the planner -----------------------------------------------------------------------------------------------------

def test_games_against_a_model_that_left_the_run_still_count_toward_the_tiers_counts():
    """13 Dec review: ten c6 models had 34 games against withdrawn opponents left out of their counts, so a resumed
    run would have planned them past their tier's games."""
    from tests.test_schedule import Games, checked, config
    from rotomarena.schedule import plan_wave

    cfg = config(["p", "q", "gone"], bridges=[])
    state = Games()
    checked(state, "p", "q", "gone")
    state.add("p", "gone", "mirror", 8)  # p's mirror pairs are all played, against a model no longer in the run
    wave = plan_wave(cfg, state, ["p", "q"], {"p": 0.05, "q": 0.05, "gone": 0.05})
    assert not any({"p"} <= {s.a, s.b} and s.kind == "mirror" for s in wave)


# --- the run loop ----------------------------------------------------------------------------------------------------

def test_the_run_pauses_at_the_pause_point_and_says_how_to_go_on(monkeypatch):
    from rotomarena import gate, ladder
    from rotomarena.schedule import PlannedSet
    from tests.test_schedule import _mock_run

    cfg = _mock_run(monkeypatch, "ab", set(), lambda playing: [PlannedSet("a", "b", "own_team", 3, "x")])
    cfg.ruleset.layered = True
    cfg.ladder.budget["v"] = BudgetConfig(cap_usd=60, pause_at_usd=20)
    monkeypatch.setattr(gate, "spend", lambda *a: 19.99)
    monkeypatch.setattr(gate, "billed", lambda *a: [0.05])

    async def play_set(*args, **kw):
        raise AssertionError("no set starts past the pause point")

    monkeypatch.setattr(ladder, "play_set", play_set)
    with pytest.raises(ladder.RunHalted, match="paused for a look at \\$20.00.*raise pause_at_usd"):
        asyncio.run(ladder.two_ladders_run(cfg, log=lambda m: None))


def test_a_run_with_no_set_left_and_models_undecided_halts_instead_of_ending(monkeypatch):
    """12 Dec: c6 ended "no model has games left to play" with nine models at their check runs, and the driver
    published it as the run's end."""
    from rotomarena import gate, ladder
    from tests.test_schedule import _mock_run

    cfg = _mock_run(monkeypatch, "ab", set(), lambda playing: [])
    monkeypatch.setattr(gate, "admit", lambda *a, **kw: {"not_run": {}, "admitted": ["a"]})
    monkeypatch.setattr(ladder, "load_matches", lambda *a: [])
    monkeypatch.setattr(gate, "state_rules", lambda *a: {})
    with pytest.raises(ladder.RunHalted, match="not every model is decided: .* b"):
        asyncio.run(ladder.two_ladders_run(cfg, log=lambda m: None))


def test_the_driver_publishes_only_a_run_that_ended():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "src/rotomarena/dashboard/driver.py").read_text(encoding="utf-8")
    assert "if proc.returncode == 0:\n        publish(final=True)" in text


def test_the_export_writes_every_served_name_ruling_as_its_own_row():
    from rotomarena.export.site import served_rulings

    cfg = AppConfig()
    cfg.ladder.served_names["c7"] = ServedNamesConfig(
        accepted={"a": [NameRuling(name="x/a-v2", date="2026-12-14", evidence="OpenRouter's model page")]},
        changed={"b": ChangeRuling(match_id="match_x", date="2026-12-15", evidence="the provider's changelog")})
    rows = served_rulings(cfg)
    assert {r["ruling"] for r in rows} == {"same model", "changed"}
    assert all(r["date"] and r["evidence"] and r["version"] == "c7" for r in rows)

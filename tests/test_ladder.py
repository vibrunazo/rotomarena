"""Tests for match outcomes, Bradley-Terry ratings, ladder planning and the site export."""

import json
import random
from types import SimpleNamespace

import pytest

from rotomarena.config import AgentConfig, AppConfig, LadderConfig, TelemetryConfig
from rotomarena.export.site import export_site, parse_choice, public_log, scrub
from rotomarena.ladder import RunHalted, check_halt, closest_rated_llm, fill_pairs, fixed_placement_opponents
from rotomarena.rating import Rating, compute_ratings
from rotomarena.results import Outcome, outcome, void_reason
from rotomarena.telemetry.breadcrumbs import MatchPlayer, MatchTelemetry, TurnBreadcrumb


def make_match(match_id, p1, p2, winner, p1_sources=("model",) * 4, p2_sources=("model",) * 4, season="s1"):
    players = [
        MatchPlayer(role="p1", config_id=p1, display_name=p1.title(), username=p1.title(), agent_type="direct_llm",
                    team="Balance"),
        MatchPlayer(role="p2", config_id=p2, display_name=p2.title(), username=p2.title(), agent_type="direct_llm",
                    team="Rain"),
    ]
    crumbs = [
        TurnBreadcrumb(turn=i + 1, agent_name=pl.display_name, agent_type="direct_llm", decision_source=src,
                       chosen_action="/choose move earthquake", active_pokemon="greattusk",
                       reasoning="Earthquake is 4x super effective." if src == "model" else "[API ERROR] sk-live-123456789",
                       llm_metrics={"total_tokens": 1000 if pl.role == "p1" else 3000})
        for pl, sources in ((players[0], p1_sources), (players[1], p2_sources))
        for i, src in enumerate(sources)
    ]
    winner_name = {p1: p1.title(), p2: p2.title()}.get(winner)
    return MatchTelemetry(match_id=match_id, ruleset={"version": season}, players=players,
                          winner=winner_name, total_turns=len(p1_sources), breadcrumbs=crumbs)


def test_outcome_and_void_rules():
    assert outcome(make_match("m1", "alpha", "beta", "beta")).score_p1 == 0.0
    assert outcome(make_match("m2", "alpha", "beta", None)).score_p1 == 0.5
    assert void_reason(make_match("m3", "alpha", "alpha", "alpha"), 0.5) == "self-play"
    lazy = make_match("m4", "alpha", "beta", "alpha", p1_sources=("api_error",) * 3 + ("model",))
    assert "alpha was on autopilot for 75%" in void_reason(lazy, 0.5)
    assert void_reason(make_match("m5", "alpha", "beta", "alpha"), 0.5) is None


def test_ratings_recover_known_strengths_and_anchor():
    random.seed(7)
    true = {"heuristic": 1500, "strong": 1750, "weak": 1300, "even": 1500}
    outcomes = []
    for _ in range(3000):
        a, b = random.sample(list(true), 2)
        p = 1 / (1 + 10 ** ((true[b] - true[a]) / 400))
        outcomes.append(Outcome("m", a, b, 1.0 if random.random() < p else 0.0))
    ratings = compute_ratings(outcomes, "heuristic", bootstrap_samples=200)
    assert ratings["heuristic"].rating == 1500.0
    for pid, value in true.items():
        assert abs(ratings[pid].rating - value) < 60
        assert ratings[pid].ci_low <= ratings[pid].rating <= ratings[pid].ci_high
    assert ratings["strong"].rating > ratings["even"].rating > ratings["weak"].rating


def test_isolated_players_are_unranked_and_small_samples_stay_finite():
    outcomes = [Outcome("m", "heuristic", "rookie", 0.0)] * 4 + [Outcome("m", "island", "volcano", 1.0)]
    ratings = compute_ratings(outcomes, "heuristic", bootstrap_samples=100)
    assert not ratings["island"].ranked and ratings["island"].wins == 1
    rookie = ratings["rookie"]
    assert 1500 < rookie.rating < 2500
    assert rookie.ci_low < rookie.rating  # four straight wins still leave a wide interval


def test_placement_plan_and_closest_rival():
    agents = {
        "heuristic": AgentConfig(name="heuristic", type="heuristic", role="anchor"),
        "pokechamp": AgentConfig(name="pokechamp", type="pokechamp", role="anchor"),
        "nemotron": AgentConfig(name="nemotron", type="direct_llm", role="sparring"),
        "gemma": AgentConfig(name="gemma", type="direct_llm", role="sparring"),
        "qwen": AgentConfig(name="qwen", type="direct_llm"),
        "granite": AgentConfig(name="granite", type="direct_llm"),
        "newbie": AgentConfig(name="newbie", type="direct_llm"),
    }
    assert fixed_placement_opponents("newbie", agents) == ["heuristic", "pokechamp", "nemotron"]
    assert fixed_placement_opponents("nemotron", agents) == ["heuristic", "pokechamp", "gemma"]
    ratings = {
        "newbie": Rating("newbie", 1610, 1400, 1800, 12, 7, 5, 0),
        "qwen": Rating("qwen", 1500, 1400, 1600, 16, 8, 8, 0),
        "granite": Rating("granite", 1650, 1550, 1750, 16, 10, 6, 0),
        "nemotron": Rating("nemotron", 1600, 1500, 1700, 16, 9, 7, 0),
    }
    assert closest_rated_llm("newbie", agents, ratings, exclude=["nemotron"]) == "granite"


def test_fill_prefers_overlapping_free_neighbours(tmp_path):
    agents = {
        "heuristic": AgentConfig(name="heuristic", type="heuristic", role="anchor"),
        "local_a": AgentConfig(name="local_a", type="direct_llm", provider="local", model="a"),
        "local_b": AgentConfig(name="local_b", type="direct_llm", provider="local", model="b"),
        "paid": AgentConfig(name="paid", type="direct_llm", provider="openrouter", model="lab/paid-model"),
    }
    from rotomarena.ladder import LadderState
    state = LadderState([], [], {
        "heuristic": Rating("heuristic", 1500, 1500, 1500, 8, 4, 4, 0),
        "local_a": Rating("local_a", 1600, 1450, 1750, 8, 5, 3, 0),
        "local_b": Rating("local_b", 1650, 1500, 1800, 8, 5, 3, 0),
        "paid": Rating("paid", 1700, 1600, 1800, 8, 6, 2, 0),
    }, {})
    assert fill_pairs(state, agents)[0] == ("local_b", "local_a")
    assert all("paid" not in pair for pair in fill_pairs(state, agents))
    assert any("paid" in pair for pair in fill_pairs(state, agents, free_only=False))


def test_parse_choice_and_scrub():
    assert parse_choice("/choose move terablast terastallize") == {"kind": "move", "target": "terablast", "tera": True, "mega": False}
    assert parse_choice("/choose move earthquake mega") == {"kind": "move", "target": "earthquake", "tera": False, "mega": True}
    assert parse_choice("/choose switch kingambit")["kind"] == "switch"
    assert scrub({"a": ["Incorrect API key provided: sk-or-v1-abcdef123456"]}) == {"a": ["Incorrect API key provided: [redacted]"]}


def test_export_site_writes_the_season_and_the_archive(tmp_path):
    runs = tmp_path / "runs"
    matches = [
        make_match("match_20261006_100000_a_vs_b_g1", "heuristic", "qwen", "qwen"),
        make_match("match_20261006_100100_a_vs_b_g2", "qwen", "heuristic", "qwen"),
        make_match("match_20261006_100200_a_vs_b_g3", "heuristic", "granite", "heuristic"),
        make_match("match_20261006_100300_a_vs_b_g4", "granite", "qwen", "granite",
                   p1_sources=("api_error",) * 4),  # void: granite never answered
        make_match("match_20260830_120000_old_g1", "muse_spark", "deepseek", "muse_spark",
                   p1_sources=("api_error",) * 4, season="v0"),
    ]
    for m in matches:
        m.save_json(runs / m.match_id / "breadcrumbs.json")
    app_cfg = AppConfig(telemetry=TelemetryConfig(output_dir=runs))
    app_cfg.ladder.bootstrap_samples = 50
    app_cfg.ladder.anchor = "heuristic"
    app_cfg.agents["qwen"] = AgentConfig(name="qwen", type="direct_llm", provider="local", model="qwen3.8-27b",
                                         model_key="qwen/qwen3.8-27b")

    (tmp_path / "data" / "matches").mkdir(parents=True)
    (tmp_path / "data" / "matches" / "match_gone.json").write_text("{}", encoding="utf-8")  # no game made it
    counts = export_site(app_cfg, tmp_path / "data")
    assert counts == {"models": 3, "matches": 4, "rated": 3, "void": 1, "excluded": 0, "retracted": 1,
                      "orphans": 1, "orphan_files": ["matches/match_gone.json"]}
    assert (tmp_path / "data" / "matches" / "match_gone.json").exists()  # reported, never deleted

    data = tmp_path / "data"
    models = {m["config_id"]: m for m in json.loads((data / "models.json").read_text(encoding="utf-8"))}
    assert models["heuristic"]["rating"] == 1500.0
    assert models["qwen"]["games"] == 2 and models["qwen"]["signature_move"] == "earthquake"
    # stats come from rated games only: granite's one rated game was answered; its void game is counted apart
    assert models["granite"]["autopilot_rate"] == 0 and models["granite"]["void_games"] == 1
    ledger = {r["id"]: r for r in json.loads((data / "outcomes.json").read_text(encoding="utf-8"))}
    assert len(ledger) == 5 and ledger["match_20261006_100300_a_vs_b_g4"]["status"] == "void"
    assert ledger["match_20260830_120000_old_g1"]["status"] == "retracted"
    assert sum(r["status"] == "rated" for r in ledger.values()) == 3
    findings = {f["id"]: f for f in json.loads((data / "findings.json").read_text(encoding="utf-8"))}
    # muse_spark won a pilot game without answering once (granite did too, in a void game of a current version,
    # which the finding leaves out: it is about the retracted pilot)
    assert {w["config_id"] for w in findings["zero-token-wins"]["wins"]} == {"muse_spark"}
    void = json.loads((data / "matches" / "match_20261006_100300_a_vs_b_g4.json").read_text(encoding="utf-8"))
    assert "autopilot" in void["void_reason"]
    assert "sk-live" not in (data / "retracted" / "match_20260830_120000_old_g1.json").read_text(encoding="utf-8")
    meta = json.loads((data / "meta.json").read_text(encoding="utf-8"))
    assert meta["retracted_matches"] == 1 and meta["game"] == "pokemon" and meta["formats"] == ["gen9ou"]
    # the cross-game identity: set in the registry for local models, absent for bots
    assert models["qwen"]["model_key"] == "qwen/qwen3.8-27b" and models["heuristic"]["model_key"] is None
    assert void["game"] == "pokemon" and {p["config_id"]: p["model_key"] for p in void["players"]}["qwen"] == "qwen/qwen3.8-27b"


def _fake_gen(monkeypatch, running, settings="reasoning auto budget 2048"):
    from rotomarena import local_servers

    calls = []
    monkeypatch.setattr(local_servers, "_status", lambda cfg: {port: (model, settings) for port, model in running.items()})
    monkeypatch.setattr(local_servers, "catalog_sizes",
                        lambda cfg: {"bonsai": 7.2, "minicpm5-2b": 2.7, "qwen3.8-27b": 16.5, "ornith": 21.7})
    monkeypatch.setattr(local_servers, "catalog_moe", lambda cfg: {"ornith"})
    monkeypatch.setattr(local_servers, "_gen", lambda cfg, *args: calls.append(args) or type("R", (), {"returncode": 0})())
    return local_servers, calls


BONSAI = AgentConfig(name="bonsai_2_27b", type="direct_llm", provider="local", model="bonsai", port=8080)
MINICPM = AgentConfig(name="minicpm", type="direct_llm", provider="local", model="minicpm5-2b", port=8086)
QWEN = AgentConfig(name="qwen", type="direct_llm", provider="local", model="qwen3.8-27b", port=8081)


def test_a_pair_that_fits_stays_loaded_smallest_first(monkeypatch):
    local_servers, calls = _fake_gen(monkeypatch, {8083: "granite-4.2-30b"})
    local_servers.prepare([BONSAI, MINICPM], AppConfig(), log=lambda msg: None)
    serves = [c for c in calls if c[0] == "serve"]
    assert calls[0] == ("stop", "--port", "8083")
    assert [c[2] for c in serves] == ["minicpm5-2b", "bonsai"]
    first = list(serves[0])
    assert first[first.index("--ctx") + 1] == "8192" and first[first.index("--slots") + 1] == "4"  # one per parallel game
    assert first[first.index("--reasoning-budget") + 1] == "2048"  # half the ladder's 4096-token cap
    assert not local_servers.swapping()


def test_a_server_started_with_another_thinking_budget_is_restarted(monkeypatch):
    local_servers, calls = _fake_gen(monkeypatch, {8080: "bonsai"}, settings="reasoning auto budget 1024")
    local_servers.prepare([BONSAI], AppConfig(), log=lambda msg: None)
    assert calls[0] == ("stop", "--port", "8080") and [c[2] for c in calls if c[0] == "serve"] == ["bonsai"]

    calls.clear()
    local_servers, calls = _fake_gen(monkeypatch, {8080: "bonsai"})  # same rules: kept as it is
    local_servers.prepare([BONSAI], AppConfig(), log=lambda msg: None)
    assert [c for c in calls if c[0] == "serve"] == []


def test_a_mixture_of_experts_model_shares_the_gpu_instead_of_swapping(monkeypatch):
    ornith = AgentConfig(name="ornith", type="direct_llm", provider="local", model="ornith", port=8084)
    local_servers, calls = _fake_gen(monkeypatch, {})
    local_servers.prepare([ornith, BONSAI], AppConfig(), log=lambda msg: None)
    assert not local_servers.swapping()
    assert [c[2] for c in calls if c[0] == "serve"] == ["bonsai", "ornith"]  # the smaller first, Ornith fitted around it


def test_a_pair_too_big_for_the_gpu_swaps_per_request(monkeypatch):
    import asyncio

    local_servers, calls = _fake_gen(monkeypatch, {8080: "bonsai"})
    local_servers.prepare([QWEN, BONSAI], AppConfig(), log=lambda msg: None)
    assert local_servers.swapping()
    assert [c for c in calls if c[0] == "serve"] == []  # nothing loaded until someone asks

    calls.clear()

    async def two_lanes_ask_at_once():
        await asyncio.gather(local_servers.ensure_loaded(8081), local_servers.ensure_loaded(8081))

    asyncio.run(two_lanes_ask_at_once())  # one load, not two
    asyncio.run(local_servers.ensure_loaded(8081))  # already loaded: no-op
    asyncio.run(local_servers.ensure_loaded(8080))
    assert [c[:3] for c in calls] == [("serve", "--model", "qwen3.8-27b"), ("stop", "--port", "8081"),
                                      ("serve", "--model", "bonsai")]
    local_servers.prepare([BONSAI], AppConfig(), log=lambda msg: None)
    assert not local_servers.swapping()


def test_local_model_port_sets_the_endpoint():
    from rotomarena.agents.factory import create_agent_instance

    app_cfg = AppConfig.default_config()
    agent = create_agent_instance(app_cfg.agents["bonsai_2_27b"], app_cfg, start_listening=False)
    assert agent.llm_client.config.base_url == "http://127.0.0.1:8080/v1"


def test_public_log_keeps_the_battle_and_drops_the_room():
    log = [
        "|j|☆Bonsai 2 27B",
        "|player|p1|Bonsai 2 27B|1|",
        "|player|p2|Random AI|2|",
        "|j| somespectator",
        "|c|☆Bonsai 2 27B|Move locked in",
        '|html|<div class="message-error">You must be registered to chat</div>',
        "|move|p1a: Ting-Lu|Earthquake|p2a: Ribombee",
        "|l| somespectator",
        "|win|Bonsai 2 27B",
    ]
    assert public_log(log) == [log[0], log[1], log[2], log[6], log[8]]


def test_run_halts_on_a_provider_limit_or_two_void_games_in_a_row():
    void = make_match("m1", "alpha", "beta", "beta", p1_sources=("api_error",) * 4)
    fine = make_match("m2", "alpha", "beta", "beta")
    healthy = SimpleNamespace(provider_limit=None)
    check_halt("alpha vs beta", [healthy], [void, fine], 0.5)  # one void game is bad luck
    check_halt("alpha vs beta", [healthy], [void, fine, void], 0.5)
    with pytest.raises(RunHalted, match="two void games in a row"):
        check_halt("alpha vs beta", [healthy], [fine, void, void], 0.5)
    with pytest.raises(RunHalted, match="alpha vs beta: provider limit reached: HTTP 402"):
        check_halt("alpha vs beta", [SimpleNamespace(provider_limit="HTTP 402",
                                                     identity=SimpleNamespace(config_id="alpha")), healthy], [], 0.5)


def test_parallel_rounds_keep_the_set_schedule():
    from rotomarena.ladder import rounds

    assert rounds(0, 4, 4) == [[0, 1, 2, 3]]
    assert rounds(1, 3, 4) == [[1, 2, 3]]  # resuming after one game
    assert rounds(0, 4, 3) == [[0, 1, 2], [3]]
    assert rounds(0, 3, 1) == [[0], [1], [2]]  # parallel_games: 1 plays one game at a time


def test_a_rate_limited_api_plays_fewer_games_at_once():
    from rotomarena.ladder import lane_count

    app_cfg = AppConfig()
    nemotron = AgentConfig(name="nemotron", type="direct_llm")
    gemma = AgentConfig(name="gemma", type="direct_llm", max_parallel_games=1)
    assert lane_count(nemotron, AgentConfig(name="pokechamp", type="pokechamp"), app_cfg, remaining=4) == 4
    assert lane_count(nemotron, gemma, app_cfg, remaining=4) == 1
    assert lane_count(nemotron, nemotron, app_cfg, remaining=3) == 3


def test_round_robin_pairs_every_model_once_in_balanced_rounds():
    from rotomarena.ladder import round_robin_pairs

    ids = [f"m{i}" for i in range(10)]
    pairs = round_robin_pairs(ids)
    assert len(pairs) == 45 and len({frozenset(p) for p in pairs}) == 45
    for r in range(9):  # each round of 5 games has every model exactly once
        assert sorted(x for p in pairs[r * 5:(r + 1) * 5] for x in p) == sorted(ids)
    assert len(round_robin_pairs(["a", "b", "c"])) == 3  # odd counts sit one out per round



def test_quick_pairs_play_first_and_connect_to_the_anchor_early():
    from rotomarena.ladder import quick_pairs_first, round_robin_pairs

    agents = {"anchor": AgentConfig(name="anchor", type="direct_llm", provider="local", port=8080),
              "local": AgentConfig(name="local", type="direct_llm", provider="local", port=8081),
              "local2": AgentConfig(name="local2", type="direct_llm", provider="local", port=8082),
              "api": AgentConfig(name="api", type="direct_llm", provider="openrouter"),
              "jev": AgentConfig(name="jev", type="decision", provider="openrouter")}
    app_cfg = AppConfig(agents=agents, ladder=LadderConfig(anchor="anchor"))
    pairs = round_robin_pairs(list(agents))
    order = [frozenset(p) for p in quick_pairs_first(pairs, app_cfg)]
    assert set(order[:2]) == {frozenset({"anchor", "api"}), frozenset({"anchor", "jev"})}
    assert order[2] == frozenset({"api", "jev"})
    assert set(order[-3:]) == {frozenset({"local", "local2"}), frozenset({"anchor", "local"}), frozenset({"anchor", "local2"})}
    assert order[-1] == frozenset({"local", "local2"}) and set(order) == {frozenset(p) for p in pairs}


def test_own_teams_keep_each_players_team_and_alternate_sides():
    import asyncio
    from types import SimpleNamespace
    from rotomarena.matchmaker.runner import MatchRunner

    calls = []
    runner = MatchRunner()

    async def fake_battle(challenger, opponent, teams, game, match_kind=None):
        calls.append((challenger.agent_name, tuple(t.name for t in teams)))
        assert match_kind == "own_team"

    runner.run_single_battle = fake_battle
    team = lambda n: SimpleNamespace(name=n, to_showdown_packed=lambda: n)
    a = SimpleNamespace(agent_name="A", update_team=lambda t: None)
    b = SimpleNamespace(agent_name="B", update_team=lambda t: None)
    for g in range(4):
        asyncio.run(runner.run_game(a, b, team("A's team"), team("B's team"), g, own_teams=True, match_kind="own_team"))
    assert [c[0] for c in calls] == ["A", "B", "A", "B"]
    assert all(dict(zip((c[0], "A" if c[0] == "B" else "B"), c[1]))["A"] == "A's team" for c in calls)


def test_a_version_stores_its_rules_and_refuses_changed_ones(tmp_path):
    from rotomarena.rulesets import RulesChanged, register, same_rules, stored_rules

    cfg = AppConfig()
    rules = register(cfg, rulesets_dir=tmp_path)  # first run stores them
    assert stored_rules(cfg.ruleset.version, tmp_path) == rules and "battle_prompt" in rules and rules["format"] == "gen9ou"
    assert register(cfg, rulesets_dir=tmp_path) == rules  # same rules: fine
    cfg.ruleset.max_output_tokens = 1024
    with pytest.raises(RulesChanged, match="max_output_tokens"):
        register(cfg, rulesets_dir=tmp_path)
    # games are judged on what they recorded: older games lack the prompt fingerprints
    assert same_rules({"version": "s1", "max_output_tokens": 4096}, rules)
    assert not same_rules({"version": "s1", "max_output_tokens": 1024}, rules)


def test_thinking_budget_replaces_the_effort_level():
    from rotomarena.llm.client import LLMClient

    client = LLMClient.from_provider_name("openrouter")
    assert client._reasoning_kwargs("medium")["extra_body"]["reasoning"] == {"effort": "medium"}
    assert client._reasoning_kwargs("medium", 1024)["extra_body"]["reasoning"] == {"max_tokens": 1024}
    assert client._reasoning_kwargs("off", 1024)["extra_body"]["reasoning"] == {"enabled": False}


def test_capped_models_stop_at_their_game_limit(tmp_path):
    from rotomarena.ladder import games_left, games_played

    runs = tmp_path / "runs"
    for i, season in enumerate(["s1", "s4", "s4", "c1"]):  # the cap counts the version being played
        m = make_match(f"match_2026100{i}_x_g1", "haiku", "bonsai", "haiku", season=season)
        m.save_json(runs / m.match_id / "breadcrumbs.json")
    from rotomarena.config import RulesetConfig
    app_cfg = AppConfig(telemetry=TelemetryConfig(output_dir=runs), ruleset=RulesetConfig(version="s4"))
    haiku = AgentConfig(name="haiku", type="direct_llm", max_games=8)
    assert games_played(app_cfg, "haiku") == 2 and games_left(app_cfg, haiku) == 6
    champ = AppConfig(telemetry=TelemetryConfig(output_dir=runs), ruleset=RulesetConfig(version="c1"))
    assert games_left(champ, haiku) == 7  # a new benchmark gets its own budget
    assert games_left(app_cfg, AgentConfig(name="bonsai", type="direct_llm")) > 1000  # uncapped
    hand = make_match("match_20261009_x_g1", "haiku", "bonsai", "haiku", season="s4")
    hand.voided = "played before a prompt fix"  # voided by hand: our decision, not the model's games
    hand.save_json(runs / hand.match_id / "breadcrumbs.json")
    assert games_played(app_cfg, "haiku") == 2


def test_a_cap_exempt_pair_plays_past_the_game_cap(tmp_path):
    from rotomarena.config import LadderConfig
    from rotomarena.ladder import cap_exempt

    app_cfg = AppConfig(ladder=LadderConfig(cap_exempt_pairs=[["luna", "luna_decisions"]]))
    assert cap_exempt(app_cfg, "luna_decisions", "luna") and not cap_exempt(app_cfg, "luna", "haiku")


def test_slow_models_play_last_even_the_anchor():
    from rotomarena.ladder import quick_pairs_first, round_robin_pairs

    agents = {"anchor": AgentConfig(name="anchor", type="direct_llm", provider="local", port=8080),
              "fast": AgentConfig(name="fast", type="direct_llm", provider="local", port=8081),
              "api": AgentConfig(name="api", type="direct_llm", provider="openrouter"),
              "jev": AgentConfig(name="jev", type="decision", provider="openrouter")}
    app_cfg = AppConfig(agents=agents, ladder=LadderConfig(anchor="anchor", play_last=["anchor"]))
    order = [frozenset(p) for p in quick_pairs_first(round_robin_pairs(list(agents)), app_cfg)]
    assert all("anchor" in p for p in order[-3:]) and not any("anchor" in p for p in order[:3])
    assert order[0] == frozenset({"api", "jev"})


def test_a_set_with_no_decisions_stalls():
    import asyncio
    from types import SimpleNamespace

    import pytest

    from rotomarena.ladder import RunStalled, stall_guard

    stuck = [SimpleNamespace(breadcrumbs_recorder=SimpleNamespace(breadcrumbs=[1, 2]))]
    with pytest.raises(RunStalled):
        asyncio.run(stall_guard(stuck, minutes=0.0005, label="a vs b", poll=0.01))


def test_local_and_api_pairs_play_in_two_streams_at_once(monkeypatch):
    import asyncio

    from rotomarena import ladder

    agents = {"gemma": AgentConfig(name="gemma", type="direct_llm", provider="local", port=8080),
              "api": AgentConfig(name="api", type="direct_llm", provider="openrouter", max_games=3),
              "jev": AgentConfig(name="jev", type="decision", provider="openrouter")}
    app_cfg = AppConfig(agents=agents, ladder=LadderConfig(anchor="gemma"))
    played, started, finished = {}, [], []
    api_played = None

    class State:
        ratings = {}

        def games(self, a, b):
            return played.get(frozenset((a, b)), 0)

    async def fake_set(a, b, cfg, done, games=None):
        started.append((a, b, games))
        if "gemma" not in (a, b):  # the API stream
            api_played.set()
        else:  # a local pair waits for an api pair: played one after the other, this would time out
            await asyncio.wait_for(api_played.wait(), timeout=1)
        played[frozenset((a, b))] = games
        finished.append((a, b))
        return games - done

    monkeypatch.setattr(ladder, "version_state", lambda cfg, rate=True: State())
    monkeypatch.setattr(ladder, "games_played", lambda cfg, x: sum(n for pair, n in played.items() if x in pair))
    monkeypatch.setattr(ladder, "round_robin_ids", lambda cfg, log=print: list(agents))
    monkeypatch.setattr(ladder, "play_set", fake_set)
    # api's cap can't cover both its pairs: strongest_opponents would drop one up front; this checks the streams'
    # own guard (games promised by the other stream), which still matters when games go void
    monkeypatch.setattr(ladder, "strongest_opponents", lambda pairs, *args, **kwargs: pairs)

    async def run():
        nonlocal api_played
        api_played = asyncio.Event()
        await ladder.round_robin(app_cfg, games_per_pair=2, log=lambda m: None)

    asyncio.run(run())
    api = [s for s in started if "gemma" not in s[:2]]
    assert api  # it played while the local pairs waited for it (else wait_for above times out)
    # api's cap of 3 games: the pairs it plays at once never promise more than that between them
    assert sum(s[2] for s in started if "api" in s[:2]) <= 3


def test_a_halt_in_one_stream_reaches_the_caller_as_itself(monkeypatch):
    import asyncio

    from rotomarena import ladder

    agents = {"gemma": AgentConfig(name="gemma", type="direct_llm", provider="local", port=8080),
              "api": AgentConfig(name="api", type="direct_llm", provider="openrouter")}
    app_cfg = AppConfig(agents=agents, ladder=LadderConfig(anchor="gemma"))

    async def halting(*args, **kwargs):
        raise RunHalted("two void games in a row")

    monkeypatch.setattr(ladder, "version_state", lambda cfg, rate=True: SimpleNamespace(games=lambda a, b: 0, outcomes=[]))
    monkeypatch.setattr(ladder, "round_robin_ids", lambda cfg, log=print: list(agents))
    monkeypatch.setattr(ladder, "play_set", halting)
    with pytest.raises(RunHalted):
        asyncio.run(ladder.round_robin(app_cfg, games_per_pair=2, log=lambda m: None))


def test_a_best_of_three_plays_a_deciding_game_only_at_one_all():
    from rotomarena.ladder import cap_exempt, pair_target

    app_cfg = AppConfig(ladder=LadderConfig(best_of_three={"s1": [["luna", "haiku"]]}))

    def state(*scores):
        return SimpleNamespace(outcomes=[Outcome(f"m{i}", "luna", "haiku", s) for i, s in enumerate(scores)])

    assert pair_target(app_cfg, state(), "haiku", "luna", 2) == 2
    assert pair_target(app_cfg, state(1, 0), "haiku", "luna", 2) == 3
    assert pair_target(app_cfg, state(1, 1), "haiku", "luna", 2) == 2  # 2-0: decided
    assert pair_target(app_cfg, state(1, 0), "luna", "gemma", 2) == 2
    assert cap_exempt(app_cfg, "haiku", "luna")
    assert AgentConfig(name="haiku", type="direct_llm", max_games=8, extra_games={"s1": 3}).cap("s1") == 11
    assert AgentConfig(name="haiku", type="direct_llm", max_games=8, extra_games={"s1": 3}).cap("s4") == 8


def test_a_local_decision_model_gets_its_server_like_a_local_llm():
    from rotomarena import local_servers

    drex = AgentConfig(name="drex", type="decision", provider="local", model="drex-v1.5", port=8090)
    jev = AgentConfig(name="jev", type="decision", provider="openrouter", model="typesafe/jev-1.13")
    assert local_servers.local_agents([drex, jev]) == [drex]


def test_a_model_playing_one_game_keeps_its_plain_showdown_name():
    from rotomarena.ladder import release_lane, take_lane

    assert take_lane("luna") == 1  # its only game: no number
    assert take_lane("luna") == 2 and take_lane("haiku") == 1  # a second game at once is numbered, others aren't
    release_lane("luna", 1)
    assert take_lane("luna") == 1  # the plain name is free again
    for config_id, lane in (("luna", 1), ("luna", 2), ("haiku", 1)):
        release_lane(config_id, lane)


def test_an_unavailable_model_sits_out_and_is_tried_again_while_the_others_play_on(monkeypatch, tmp_path):
    import asyncio

    from rotomarena import ladder

    agents = {k: AgentConfig(name=k, type="direct_llm", provider="openrouter") for k in ("gemma", "luna", "haiku")}
    app_cfg = AppConfig(agents=agents, ladder=LadderConfig(anchor="luna", rest_minutes=0.001, max_rests=2),
                        telemetry=TelemetryConfig(output_dir=str(tmp_path)))
    played, tries, logs = [], [], []

    async def fake_set(a, b, cfg, done, games=None):
        if "gemma" in (a, b):
            tries.append({a, b})
            raise ladder.ModelUnavailable("gemma vs x: provider limit reached: 429", ["gemma"])
        played.append({a, b})
        return games

    def state(cfg, rate=True):
        return SimpleNamespace(games=lambda a, b: 3 * played.count({a, b}), outcomes=[])

    monkeypatch.setattr(ladder, "version_state", state)
    monkeypatch.setattr(ladder, "round_robin_ids", lambda cfg, log=print: list(agents))
    monkeypatch.setattr(ladder, "play_set", fake_set)
    asyncio.run(ladder.round_robin(app_cfg, games_per_pair=3, log=logs.append))
    assert played == [{"luna", "haiku"}]  # the others played on
    assert len(tries) == 3  # the first failure and two tries after its rests, then it waits for the next run
    assert any("gemma sits out" in m for m in logs) and any("still unavailable after 2 rests" in m for m in logs)


def test_a_model_whose_games_keep_going_void_is_the_one_that_sits_out():
    from rotomarena.ladder import ModelUnavailable

    void = make_match("m1", "alpha", "beta", "beta", p1_sources=("api_error",) * 4)
    void2 = make_match("m2", "alpha", "beta", "beta", p1_sources=("api_error",) * 4)
    with pytest.raises(ModelUnavailable) as caught:
        check_halt("alpha vs beta", [SimpleNamespace(provider_limit=None)], [void, void2], 0.5)
    assert caught.value.config_ids == ["alpha"]


def test_changing_one_models_rules_retires_only_its_games():
    from rotomarena.config import RulesetConfig
    from rotomarena.rulesets import same_rules, settings_current

    def game(p1, p2, exceptions):
        m = make_match(f"{p1}-{p2}", p1, p2, p1)
        m.ruleset = {"version": "c9", "thinking_budget": 2048, "thinking_exceptions": exceptions}
        return m

    muse_game = game("muse", "luna", {"muse": "minimal"})
    other_game = game("gemma", "luna", {"muse": "minimal"})
    stored = {"version": "c9", "thinking_budget": 2048, "thinking_exceptions": {"muse": "minimal"}}
    assert same_rules(muse_game.ruleset, {**stored, "thinking_exceptions": {}})  # not part of the version's rules
    before = AppConfig(rulesets={"c9": RulesetConfig(thinking_budget=2048, thinking_exceptions={"muse": "minimal"})})
    after = AppConfig(rulesets={"c9": RulesetConfig(thinking_budget=2048)})  # Muse's exception dropped
    assert settings_current(muse_game, before) and settings_current(other_game, before)
    assert not settings_current(muse_game, after)  # Muse's games are replayed
    assert settings_current(other_game, after)  # everyone else's stand


def test_a_capped_model_spends_its_cap_on_the_strongest_opponents():
    from rotomarena.ladder import LadderState, round_robin_pairs, strongest_opponents
    agents = {k: AgentConfig(name=k, type="direct_llm", provider="openrouter", model=f"lab/{k}")
              for k in ("weak", "mid", "strong", "new")}
    agents["opus"] = AgentConfig(name="opus", type="direct_llm", provider="openrouter", model="lab/opus", max_games=6)
    app_cfg = AppConfig(agents=agents)
    state = LadderState([], [], {
        "weak": Rating("weak", 1300, 1200, 1400, 9, 2, 7, 0),
        "mid": Rating("mid", 1500, 1400, 1600, 9, 4, 5, 0),
        "strong": Rating("strong", 1700, 1600, 1800, 9, 7, 2, 0),
    }, {})
    pairs = strongest_opponents(round_robin_pairs(list(agents)), app_cfg, state, 3, log=lambda msg: None)
    opus_opponents = {a if b == "opus" else b for a, b in pairs if "opus" in (a, b)}
    assert opus_opponents == {"strong", "mid"}  # the top of the ladder; unrated newcomers last
    assert len(pairs) == 10 - 2


def test_an_opponents_list_limits_whom_a_model_meets():
    from rotomarena.config import RulesetConfig
    from rotomarena.ladder import chosen_opponents, round_robin_pairs
    agents = {k: AgentConfig(name=k, type="direct_llm", provider="openrouter", model=f"lab/{k}") for k in "abcd"}
    agents["a"].opponents = {"v1": ["b"]}
    app_cfg = AppConfig(agents=agents, ruleset=RulesetConfig(version="v1"))
    pairs = chosen_opponents(round_robin_pairs(list(agents)), app_cfg)
    assert {frozenset(p) for p in pairs if "a" in p} == {frozenset("ab")}
    assert len(pairs) == 4  # b-c, b-d, c-d and a-b


def test_several_drafts_are_played_in_turn():
    from rotomarena.teams.draft import draft_cost, draft_count, playable_team

    record = {"team": "first", "attempts": [{"cost_usd": 0.01}],
              "more": [{"team": "second", "attempts": [{"cost_usd": 0.02}]}, {"team": "third", "attempts": []}]}
    assert [playable_team(record, g) for g in range(4)] == ["first", "second", "third", "first"]
    assert draft_count(record) == 3 and abs(draft_cost(record) - 0.03) < 1e-9
    assert playable_team({"team": "only"}, 5) == "only"  # one draft: every game


def test_an_exported_match_leaves_out_fields_its_game_did_not_record(tmp_path):
    from rotomarena.export.site import match_record

    old = MatchTelemetry(match_id="match_20261001_120000_A_vs_B_g1", players=[
        MatchPlayer(config_id="a", display_name="A", agent_type="random", username="A", role="p1"),
        MatchPlayer(config_id="b", display_name="B", agent_type="random", username="B", role="p2",
                    draft_owner="b", draft_index=2, team_hash="f" * 64)])
    players = match_record(old, tmp_path, AppConfig())["players"]
    assert not {"draft_owner", "draft_index", "team_hash"} & set(players[0])  # absent, not null
    assert (players[1]["draft_owner"], players[1]["draft_index"]) == ("b", 2)
    assert "provider" in players[0]  # fields every game recorded keep their nulls, as before


def test_board_stats_price_batched_games_and_never_price_a_bot():
    from rotomarena.export.site import model_stats

    bot = make_match("m1", "chimps", "m", "m")
    for b in bot.breadcrumbs:
        b.llm_metrics = None if b.agent_name == "Chimps" else {"completion_tokens": 100, "cost_usd": 0.01}
    batched = make_match("m2", "m", "chimps", "m")
    batched.tags = ["batch:m"]
    for b in batched.breadcrumbs:
        b.llm_metrics = None if b.agent_name == "Chimps" else {"completion_tokens": 300, "cost_usd": 0.005}
    assert model_stats("chimps", [bot, batched])["cost_per_game_usd"] is None  # no figure, not "free"
    m = model_stats("m", [bot, batched])
    assert m["tokens_per_turn"] == 200  # batched turns count
    assert m["cost_per_game_usd"] == 0.03 and m["direct_cost_per_game_usd"] == 0.04 and m["batched_games"] == 1
    assert m["quantization"] == "provider-served" or m["quantization"] is None


def test_a_simulator_game_exports_its_seed_and_input_log(tmp_path):
    from rotomarena.export.site import match_record

    m = make_match("match_20261001_120000_A_vs_B_g1", "a", "b", "a")
    (tmp_path / m.match_id).mkdir()
    (tmp_path / m.match_id / "battle_log.json").write_text(json.dumps({"match_id": m.match_id, "metadata": {
        "seed": "sodium,abc", "input_log": [">start {}", ">p1 move 1"]}, "raw_logs": []}), encoding="utf-8")
    record = match_record(m, tmp_path, AppConfig())
    assert record["seed"] == "sodium,abc" and record["input_log"] == [">start {}", ">p1 move 1"]
    assert "seed" not in match_record(make_match("match_x_g1", "a", "b", "a"), tmp_path, AppConfig())  # none kept


def test_games_on_a_free_endpoint_a_model_has_left_do_not_price_it():
    from rotomarena.export.site import model_stats

    free, paid = make_match("m1", "g", "x", "g"), make_match("m2", "g", "x", "g")
    for game, model, cost in ((free, "google/gemma-4-31b-it:free", 0.0), (paid, "google/gemma-4-31b-it", 0.02)):
        for b in game.breadcrumbs:
            b.llm_metrics = {"model": model, "cost_usd": cost / 4, "completion_tokens": 10}
    registry = AgentConfig(name="g", type="direct_llm", provider="openrouter", model="google/gemma-4-31b-it")
    assert model_stats("g", [free, paid], registry)["cost_per_game_usd"] == 0.02  # not (0 + 0.02) / 2


def test_a_model_batched_in_every_game_is_tiered_at_list_price():
    from rotomarena.export.site import model_stats

    games = [make_match(f"m{i}", "claude", "x", "claude") for i in range(2)]
    for g in games:
        g.tags = ["batch:claude"]
        for b in g.breadcrumbs:
            b.llm_metrics = {"cost_usd": 0.0375, "list_cost_usd": 0.075, "completion_tokens": 10}
    m = model_stats("claude", games)
    assert m["cost_per_game_usd"] == 0.15 and m["list_cost_per_game_usd"] == 0.3  # billed, and at its own prices
    assert m["direct_cost_per_game_usd"] is None


def test_every_model_meets_every_control_bot_whatever_it_costs():
    from rotomarena.ladder import control_opponents

    agents = {"chimps": AgentConfig(name="chimps", type="random", role="control"),
              "dear": AgentConfig(name="dear", type="direct_llm", provider="openrouter", model="x/very-dear")}
    assert control_opponents("dear", AppConfig(agents=agents)) == ["chimps"]

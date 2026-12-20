"""The freeze (c6): the wider fingerprint, exact rules, no amendments, per-model rules frozen, the pre-registration;
and what counts: spoiled games rated, infra-only voids, withdrawals (fault rate, a changed served model), relayed
games never rated; the speed line and the strict bring answer."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from rotomarena import rulesets
from rotomarena.config import AgentConfig, AppConfig, TelemetryConfig
from rotomarena.results import served_model_change, void_reason, withdrawals
from rotomarena.rulesets import RulesChanged, current_rules, register, same_rules
from rotomarena.server.manager import clone_commands
from rotomarena.telemetry.breadcrumbs import MatchPlayer, MatchTelemetry, TurnBreadcrumb

FROZEN = {"version": "c6x", "frozen": True, "infra_void_turns": 2, "infra_void_share": 0.10,
          "fault_rate_threshold": 0.10, "fault_rate_min_decisions": 40}


def frozen_cfg(tmp_path):
    from rotomarena.config import ScheduleConfig

    cfg = AppConfig(rulesets_dir=tmp_path / "rulesets", drafts_dir=tmp_path / "drafts")
    cfg.ruleset.version, cfg.ruleset.frozen, cfg.ruleset.thinking_budget = "c6x", True, 4096
    cfg.ruleset.schedule = ScheduleConfig(roster=["m"], bridges=["m"], credit_funded={})
    cfg.ruleset.decision_draft_sampling = "argmax"
    cfg.agents = {"m": AgentConfig(name="m", type="direct_llm", provider="openrouter", model="x/m")}
    return cfg


def test_a_frozen_version_records_the_code_showdown_and_every_per_model_setting(tmp_path, monkeypatch):
    monkeypatch.setattr(rulesets, "showdown_install", lambda d: {"showdown_commit": None, "showdown_changes": None})
    monkeypatch.setattr(rulesets, "DEX_DIR", tmp_path)
    cfg = frozen_cfg(tmp_path)
    cfg.ruleset.provider_routing = {"m": ["Pinned"]}
    rules = current_rules(cfg)
    assert rules["frozen"] and len(rules["prompt_code"]) == 64 and rules["per_model"]["m"]["provider_routing"] == ["Pinned"]
    assert rules["per_model"]["m"]["battle_request"]["thinking"] == {"reasoning": {"max_tokens": 4096}}
    assert rules["per_model"]["m"]["battle_request"]["session_id"] == "per game and player"
    assert rules["per_model"]["m"]["draft_request"]["session_id"] == "per draft"
    cfg.agents["m"] = cfg.agents["m"].model_copy(update={"batch": {"c6x": True}})  # batched: no session_id
    assert rulesets.per_model_settings(cfg)["m"]["battle_request"]["session_id"] is None
    cfg.agents["m"] = cfg.agents["m"].model_copy(update={"batch": {}})
    assert rules["engine"] == cfg.server.engine and "price_tiers" in rules
    register(cfg)
    assert (tmp_path / "rulesets" / "c6x.json").exists()  # the scratch folder, not data/rulesets
    cfg.ruleset.provider_routing = {}  # a per-model change is a change of the frozen rules
    with pytest.raises(RulesChanged, match="per_model"):
        register(cfg)


def test_changing_prompt_writing_code_changes_the_rules(tmp_path, monkeypatch):
    package = tmp_path / "pkg"
    for name in rulesets.PROMPT_CODE:
        (package / name).parent.mkdir(parents=True, exist_ok=True)
        (package / name).write_text("text = 'a retry message'\n", encoding="utf-8")
    monkeypatch.setattr(rulesets, "_PACKAGE", package)
    before = rulesets.prompt_code_hash()
    (package / "teams/repair_team.js").write_text("text = 'another filler'\n", encoding="utf-8")
    assert rulesets.prompt_code_hash() != before


def test_a_frozen_version_takes_no_amendment_and_rates_only_exact_rules(tmp_path, monkeypatch):
    monkeypatch.setattr(rulesets, "showdown_install", lambda d: {"showdown_commit": None, "showdown_changes": None})
    monkeypatch.setattr(rulesets, "DEX_DIR", tmp_path)
    cfg = frozen_cfg(tmp_path)
    stored = register(cfg)
    path = tmp_path / "rulesets" / "c6x.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**record, "amendments": [{"rule": "thinking_budget"}]}), encoding="utf-8")
    with pytest.raises(RulesChanged, match="no amendment"):
        register(cfg)
    assert same_rules(dict(stored), stored)
    assert not same_rules({k: v for k, v in stored.items() if k != "prompt_code"}, stored)  # a missing key: refused
    # the archived regime is unchanged: a game judged on the rules it did record
    old = {"version": "c5", "max_output_tokens": 8192, "battle_prompt": "x"}
    assert same_rules({"version": "c5", "max_output_tokens": 8192}, old)


def test_frozen_dex_texts_must_come_from_the_installed_showdown(tmp_path, monkeypatch):
    monkeypatch.setattr(rulesets, "showdown_install", lambda d: {"showdown_commit": "aaa", "showdown_changes": None})
    monkeypatch.setattr(rulesets, "DEX_DIR", tmp_path)
    (tmp_path / "gen9.json").write_text(json.dumps({"showdown_commit": "bbb"}), encoding="utf-8")
    cfg = frozen_cfg(tmp_path)
    cfg.ruleset.battle_state = 2
    with pytest.raises(RulesChanged, match="dump it again"):
        current_rules(cfg)


def test_showdown_is_fetched_at_its_pinned_commit():
    pinned = clone_commands("ps", "bb179fbf")
    assert ["git", "-C", "ps", "fetch", "--depth", "1", "origin", "bb179fbf"] in pinned
    assert ["git", "-C", "ps", "checkout", "--detach", "bb179fbf"] in pinned
    assert pinned[-1][:4] == ["git", "-C", "ps", "apply"] and pinned[-1][4].endswith("showdown.patch")
    assert clone_commands("ps", None)[0][:4] == ["git", "clone", "--depth", "1"]


def game(sources_a, rules, served=None, upstream=None, tags=(), match_id="match_20261201_000000_a_vs_b_g1"):
    players = [MatchPlayer(config_id="a", display_name="A", agent_type="direct_llm", username="A", role="p1"),
               MatchPlayer(config_id="b", display_name="B", agent_type="direct_llm", username="B", role="p2")]
    crumbs = [TurnBreadcrumb(turn=i + 1, agent_name="A", agent_type="direct_llm", decision_source=s,
                             attempt_metrics=[{"served_model": served or "x/a", "upstream": upstream or "U"}])
              for i, s in enumerate(sources_a)]
    crumbs += [TurnBreadcrumb(turn=i + 1, agent_name="B", agent_type="direct_llm") for i in range(len(sources_a))]
    return MatchTelemetry(match_id=match_id, ruleset=rules, players=players, winner="B", total_turns=len(sources_a),
                          breadcrumbs=crumbs, tags=list(tags))


def test_from_c6_a_spoiled_game_counts_and_only_infrastructure_voids():
    spoiled = ["invalid"] * 6 + ["model"] * 4  # 60% default moves, all the model's own
    assert void_reason(game(spoiled, FROZEN), 0.5) is None
    one_failure = ["api_error"] + ["model"] * 8  # one failed turn in nine is not enough
    assert void_reason(game(one_failure, FROZEN), 0.5) is None
    many = ["model"] * 30 + ["api_error", "timeout"]  # two, but under 10% of its decisions
    assert void_reason(game(many, FROZEN), 0.5) is None
    two = ["api_error", "timeout"] + ["model"] * 8
    assert "2 of its 10 decisions failed for the infrastructure" in void_reason(game(two, FROZEN), 0.5)
    # an archived version still voids on autopilot, by the rules its games recorded
    assert "autopilot for 60%" in void_reason(game(spoiled, {"version": "c5"}), 0.5)


def test_a_game_that_outgrows_a_model_s_context_is_void_and_counted_apart():
    from rotomarena.results import CONTEXT_VOID
    long = ["model"] * 70 + ["context"] * 9  # past its context from turn 71: void, never a fault (WS 2.3)
    reason = void_reason(game(long, FROZEN), 0.5)
    assert reason and CONTEXT_VOID in reason and "9 of its 79" in reason
    mixed = ["model"] * 8 + ["api_error", "context"]  # infrastructure, but not the context alone
    reason = void_reason(game(mixed, FROZEN), 0.5)
    assert "failed for the infrastructure" in reason and CONTEXT_VOID not in reason
    assert withdrawals([game(long, FROZEN)], FROZEN).get("a", "").startswith("DNF") is False


def test_withdrawals_fault_rate_and_a_changed_served_model():
    many = [game(["invalid"] * 2 + ["model"] * 8, FROZEN, match_id=f"match_2026120{i}_000000_a_vs_b_g1")
            for i in range(1, 6)]  # 50 decisions, 20% faults
    assert withdrawals(many, FROZEN)["a"].startswith("DNF (fault rate): 10 of its 50")
    few = many[:3]  # 30 decisions: not judged yet
    assert "a" not in withdrawals(few, FROZEN)
    assert withdrawals(many, {"version": "c5"}) == {}  # nothing before c6
    swapped = [game(["model"] * 10, FROZEN, served="x/a-2026-11", match_id="match_20261201_000000_a_vs_b_g1"),
               game(["model"] * 10, FROZEN, served="x/a-2026-12", match_id="match_20261202_000000_a_vs_b_g1")]
    assert "U: x/a-2026-12, not among its check-run games' U: x/a-2026-11" in served_model_change(swapped, "a")
    two_upstreams = [game(["model"] * 10, FROZEN, served="x/a-v1", upstream="P", match_id="match_20261201_000000_a_vs_b_g1"),
                     game(["model"] * 10, FROZEN, served="x/a", upstream="Q", match_id="match_20261202_000000_a_vs_b_g1"),
                     game(["model"] * 10, FROZEN, served="x/a", upstream="Q", match_id="match_20261203_000000_a_vs_b_g1")]
    assert served_model_change(two_upstreams, "a", check_run=2) is None  # both pairs were in its check run
    assert withdrawals(swapped, FROZEN)["a"].startswith("incomplete: served model changed")
    off_pin = [game(["model"] * 10, FROZEN, upstream="Other")]
    assert "outside its pinned providers" in served_model_change(off_pin, "a", ["Pinned"])


def test_a_frozen_version_never_rates_a_relayed_game(tmp_path):
    from rotomarena.ladder import versions_state

    runs = tmp_path / "runs"
    for rules, version in ((FROZEN, "c6x"), ({"version": "c5"}, "c5")):
        rules = {**rules, "version": version}
        g = game(["model"] * 10, rules, tags=["relay:gemini:a"], match_id=f"match_20261201_000000_{version}_g1")
        g.save_json(runs / g.match_id / "breadcrumbs.json")
        (tmp_path / "rulesets").mkdir(exist_ok=True)
        (tmp_path / "rulesets" / f"{version}.json").write_text(json.dumps({"rules": rules}), encoding="utf-8")
    cfg = AppConfig(telemetry=TelemetryConfig(output_dir=runs), rulesets_dir=tmp_path / "rulesets")
    frozen, archived = versions_state(cfg, ["c6x"], rate=False), versions_state(cfg, ["c5"], rate=False)
    assert not frozen.matches and "exhibition" in frozen.excluded[0][2]
    assert len(archived.matches) == 1  # c5's relayed games stay as c5 rated them


def mon(species, spe, base, item=None, ability=None, level=50):
    return SimpleNamespace(species=species, stats={"spe": spe}, base_stats={"spe": base}, level=level, fainted=False,
                           boosts={}, status=None, item=item, ability=ability)


def battle(mine, theirs, **kw):
    state = dict(active_pokemon=mine, opponent_active_pokemon=theirs, fields={}, weather={}, side_conditions={},
                 opponent_side_conditions={}, team={"x": mine}, can_mega_evolve=False)
    return SimpleNamespace(**{**state, **kw})


def test_the_speed_line_counts_what_the_player_knows():
    from rotomarena.llm.prompts import speed_line

    me = mon("Garchomp", 154, 102, item="choicescarf")
    unknown = mon("Dragapult", 0, 142, item="unknown_item")
    line = speed_line(battle(me, unknown))
    assert "your Garchomp 231 (Choice Scarf)" in line  # our own item is known
    assert "possible range)" in line  # theirs isn't revealed: no scarf assumed
    scarfed = mon("Dragapult", 0, 142, item="choicescarf")
    assert "Choice Scarf): " in speed_line(battle(me, scarfed)).split("vs opposing")[1]  # revealed: counted
    tailwind = battle(mon("Garchomp", 154, 102), unknown,
                      opponent_side_conditions={type("Condition", (), {"name": "TAILWIND"})(): 1})
    assert "Tailwind" in speed_line(tailwind).split("vs opposing")[1]


def test_in_a_mirror_the_opponents_set_is_known_from_our_own_team():
    from rotomarena.llm.prompts import speed_line

    me = mon("Garchomp", 154, 102)
    twin = mon("Dragapult", 194, 142, item="choicescarf")
    theirs = mon("Dragapult", 0, 142, item="unknown_item")
    b = battle(me, theirs)
    b.team = {"garchomp": me, "dragapult": twin}
    assert "Choice Scarf" not in speed_line(b).split("vs opposing")[1]
    mirrored = speed_line(b, mirror=True)
    assert "Dragapult 291 (the same set as yours, Choice Scarf)" in mirrored and "it moves first" in mirrored


def test_a_bring_answer_is_read_strictly():
    from unittest.mock import AsyncMock, MagicMock

    from rotomarena.agents.direct_llm import DirectLLMPlayer
    from rotomarena.llm.schemas import ActionDecision, LLMUsageMetrics
    from rotomarena.telemetry.breadcrumbs import BreadcrumbsRecorder

    members = [SimpleNamespace(species=s) for s in ("Garchomp", "Gholdengo", "Kingambit", "Dragonite", "Primarina", "Lucario")]
    cut = ActionDecision(parse_error="x", raw_response="<thought>t</thought><decision>BRING: Lucario, Drago",
                         metrics=LLMUsageMetrics(finish_reason="length"))
    client = MagicMock()
    client.generate_cot_decision = AsyncMock(return_value=cut)
    player = DirectLLMPlayer(player_name="T", llm_client=client, start_listening=False)
    player.pick, player.battle_state = 3, 3
    recorder = BreadcrumbsRecorder("m")
    player.set_recorder(recorder)
    b = SimpleNamespace(team={m.species: m for m in members}, battle_tag="t", turn=0, available_moves=[],
                        available_switches=[], active_pokemon=None, opponent_active_pokemon=None, player_role="p1",
                        opponent_team={}, teampreview_opponent_team=set())
    import rotomarena.agents.direct_llm as d
    d.format_team_preview = lambda *a, **k: "state"
    message = asyncio.run(player.bring_preview(b, members))
    crumb = recorder.breadcrumbs[-1]
    assert message == "/team 123" and crumb.decision_source == "length"  # no partial pick of Lucario
    partial = ActionDecision(raw_response="<decision>BRING: Lucario, Nobody</decision>", metrics=LLMUsageMetrics())
    client.generate_cot_decision = AsyncMock(return_value=partial)
    assert asyncio.run(player.bring_preview(b, members)) == "/team 123"  # invalid: the default, not Lucario + order
    assert recorder.breadcrumbs[-1].decision_source == "invalid"


def test_the_preregistration_hashes_the_rules_and_every_draft(tmp_path, monkeypatch):
    monkeypatch.setattr(rulesets, "showdown_install", lambda d: {"showdown_commit": "bb1", "showdown_changes": None})
    monkeypatch.setattr(rulesets, "DEX_DIR", tmp_path)
    cfg = frozen_cfg(tmp_path)
    stored = register(cfg)
    folder = tmp_path / "drafts" / cfg.ruleset.format / "c6x"
    folder.mkdir(parents=True)
    team = "Garchomp @ Leftovers\nAbility: Rough Skin\nJolly Nature\n- Earthquake\n"
    (folder / "m.json").write_text(json.dumps({"team": team, "draft_index": 1, "rules_hash": rulesets.rules_hash(stored),
                                               "more": [{"team": team, "draft_index": 2, "playable": False}]}), encoding="utf-8")
    record = rulesets.preregistration(cfg)
    assert record["rules_hash"] == rulesets.rules_hash(stored) and record["showdown_commit"] == "bb1"
    drafts = record["models"]["m"]["drafts"]
    assert [d["played"] for d in drafts] == [True, False] and len(drafts[0]["team_hash"]) == 64
    with pytest.raises(RulesChanged, match="no stored frozen rules"):
        rulesets.preregistration(AppConfig(rulesets_dir=tmp_path / "none"))


def test_the_batch_heartbeat_follows_the_runs_folder(tmp_path):
    from rotomarena.llm.batch import BatchQueue

    assert BatchQueue("k", heartbeat=tmp_path / "live" / "heartbeat").heartbeat == tmp_path / "live" / "heartbeat"


def test_the_speed_line_gives_the_megas_speed_when_it_can_mega_evolve():
    from rotomarena.llm.prompts import speed_line

    b = battle(mon("Garchomp", 154, 102, item="garchompite"), mon("Lucario", 0, 90, item="unknown_item"),
               can_mega_evolve=True)
    assert "if you Mega Evolve, Garchomp-Mega about 144" in speed_line(b)  # base Speed 92: slower than Garchomp
    assert "Mega Evolve" not in speed_line(battle(mon("Garchomp", 154, 102, item="garchompite"), mon("Lucario", 0, 90)))


def test_a_version_cant_be_frozen_until_its_rules_are_one_rule_and_the_users_values_are_set(tmp_path, monkeypatch):
    from rotomarena.rulesets import freeze_problems

    cfg = frozen_cfg(tmp_path)
    assert freeze_problems(cfg) == []
    cfg.ruleset.thinking_exceptions = {"m": "high"}
    cfg.ruleset.schedule.bridges = None
    cfg.agents["m"].batch = {"c6x": True}  # x/m: not Anthropic or OpenAI
    problems = " | ".join(freeze_problems(cfg))
    assert "thinking exception set by hand" in problems and "schedule.bridges" in problems and "batched" in problems
    with pytest.raises(RulesChanged, match="can't be frozen yet"):
        current_rules(cfg)


def test_effort_models_get_the_battle_budgets_effort_in_drafts_too():
    cfg = AppConfig()
    cfg.ruleset.thinking_budget, cfg.ruleset.max_output_tokens = 4096, 8192
    cfg.ruleset.draft_max_output_tokens, cfg.ruleset.effort_models = 16384, ["openai/"]
    gpt = AgentConfig(name="g", type="direct_llm", provider="openrouter", model="openai/gpt-6.1-sol")
    claude = AgentConfig(name="c", type="direct_llm", provider="openrouter", model="anthropic/claude-opus-5.5")
    assert gpt.thinking(cfg.ruleset) == ("medium", None)  # 50% of the battle cap, drafts included
    assert claude.thinking(cfg.ruleset)[1] == 4096


def test_the_tracked_c6_entry_is_still_the_frozen_c6():
    """c6 was frozen on 8 Dec by its first draft (data/rulesets/c6.json) and archived on 13 Dec: every non-bot rule,
    prompt hash, and model entry still matches stored c6, while c8's open-sheet upgrade to search/simulator.py and
    PokéChamp changes the control bots' code hashes so c6 refuses to play new games under the upgraded bot."""
    from rotomarena.rulesets import freeze_problems, stored_rules

    root = Path(__file__).resolve().parents[1]
    tracked = AppConfig.load(root / "config.yaml")
    cfg = tracked.playing("c6")
    assert cfg.ruleset.frozen and freeze_problems(cfg) == []
    stored = stored_rules("c6", root / "data" / "rulesets")
    if stored is None:
        pytest.skip("data/rulesets/c6.json is not in this checkout")
    cur = current_rules(cfg)
    assert {k: v for k, v in cur.items() if k != "per_model"} == {k: v for k, v in stored.items() if k != "per_model"}
    changed_pm = {k for k in set(cur["per_model"]) | set(stored["per_model"])
                  if cur["per_model"].get(k) != stored["per_model"].get(k)}
    # pokechamp/max_damage: c8 open-sheet upgrade; muse_spark_1_3: OpenRouter retired -contributor slug (20 Dec)
    assert changed_pm <= {"pokechamp", "max_damage", "muse_spark_1_3"}
    if changed_pm:
        assert not same_rules(cur, stored)  # freeze guard refuses to mix upgraded bot code into archived c6


def test_setting_or_lifting_a_hold_changes_no_fingerprint():
    from rotomarena.config import HoldConfig
    from rotomarena.rulesets import current_rules

    tracked = AppConfig.load(Path(__file__).resolve().parents[1] / "config.yaml")
    assert tracked.ladder.hold.get("c6")  # c6's very expensive tier is held (7 Dec)

    def rules():  # c6 can't freeze yet (the user's values): its rules as they'd be stored, unfrozen
        cfg = tracked.playing("c6")
        cfg.ruleset = cfg.ruleset.model_copy(update={"frozen": False})
        return current_rules(cfg)

    held_rules = rules()
    assert "schedule" in held_rules and "hold" not in str(held_rules.get("schedule"))
    tracked.ladder.hold = {}
    assert rules() == held_rules
    tracked.ladder.hold = {"c6": HoldConfig(tiers=["paid", "very expensive"], estimates={"glm_5_3": 0.5})}
    assert rules() == held_rules


def test_a_local_model_s_frozen_entry_records_its_catalog_entry_and_the_launcher(tmp_path):
    from rotomarena import local_servers
    from rotomarena.config import AgentConfig
    tools = tmp_path / "tools" / "llm" / "llamacpp"
    tools.mkdir(parents=True)
    (tools / "models.json").write_text('{"drex-v1.5": {"label": "Drex", "file": "drex.gguf", "runtime": "drex", '
                                       '"decision": true, "size_gb": 9.5}}', encoding="utf-8")
    (tools / "launcher.py").write_bytes(b"-ub ctx\r\n")
    cfg = AppConfig()
    cfg.local_llm.gen = str(tmp_path / "gen.py")
    agent = AgentConfig(name="drex_v1_5", type="decision", provider="local", model="drex-v1.5", port=8090)
    built = local_servers.server_build(cfg, agent)
    assert built["catalog"] == {"file": "drex.gguf", "runtime": "drex", "decision": True}  # label and size left out
    (tools / "launcher.py").write_bytes(b"-ub ctx\n")
    assert local_servers.server_build(cfg, agent)["launcher"] == built["launcher"]  # line endings don't count
    (tools / "launcher.py").write_bytes(b"-ub 2048\n")
    assert local_servers.server_build(cfg, agent)["launcher"] != built["launcher"]


def test_a_batched_bridge_refuses_the_freeze():
    from rotomarena.rulesets import freeze_problems
    root = Path(__file__).resolve().parents[1]
    cfg = AppConfig.load(root / "config.yaml").playing("c6")
    bridge = cfg.ruleset.schedule.bridges[0]
    cfg.agents[bridge] = cfg.agents[bridge].model_copy(update={"batch": {"c6": True}})
    assert any("batched bridge" in p for p in freeze_problems(cfg))


def test_every_roster_model_is_frozen_and_nothing_else_but_the_bots(tmp_path):
    """8 Dec: three roster models were `active: false` and a freeze would have stored c6 without their settings."""
    from rotomarena.rulesets import freeze_problems, per_model_settings
    cfg = frozen_cfg(tmp_path)
    cfg.agents["other"] = AgentConfig(name="other", type="direct_llm", provider="openrouter", model="x/other")
    cfg.agents["pokechamp"] = AgentConfig(name="pokechamp", type="pokechamp", role="control")
    assert set(per_model_settings(cfg)) == {"m", "pokechamp"}  # the roster and the schedule's bots, no one else
    cfg.agents["m"] = cfg.agents["m"].model_copy(update={"active": False})
    assert "m" in per_model_settings(cfg)  # frozen whatever the flag says...
    assert any("not active" in p for p in freeze_problems(cfg))  # ...but the freeze refuses: the run would skip it
    cfg.agents["m"] = cfg.agents["m"].model_copy(update={"active": True})
    cfg.ruleset.schedule = cfg.ruleset.schedule.model_copy(update={"roster": ["m", "ghost"]})
    assert any("not in the registry: ghost" in p for p in freeze_problems(cfg))
    cfg.agents["ghost"] = AgentConfig(name="ghost", type="heuristic")  # not a model: nothing to freeze
    assert any("no per-model settings to freeze: ghost" in p for p in freeze_problems(cfg))


def test_a_credit_funded_model_must_be_pinned_to_its_funder(tmp_path):
    from rotomarena.rulesets import freeze_problems, per_model_settings
    cfg = frozen_cfg(tmp_path)
    cfg.ruleset.schedule = cfg.ruleset.schedule.model_copy(update={"credit_funded": {"m": "Anthropic"}})
    assert any("not pinned to its funder" in p for p in freeze_problems(cfg))
    cfg.ruleset.provider_routing = {"m": ["Anthropic"]}
    assert not any("pinned" in p for p in freeze_problems(cfg))
    assert per_model_settings(cfg)["m"]["provider_routing"] == ["Anthropic"]


def test_a_batched_model_drafts_directly_and_its_frozen_draft_request_says_so(tmp_path):
    from rotomarena.agents.factory import llm_client_for
    from rotomarena.rulesets import per_model_settings
    cfg = frozen_cfg(tmp_path)
    cfg.agents["m"] = cfg.agents["m"].model_copy(update={"model": "openai/m", "batch": {"c6x": True}})
    assert llm_client_for(cfg.agents["m"], cfg).batch is not None  # battles: batched
    assert llm_client_for(cfg.agents["m"], cfg, drafting=True).batch is None  # drafts: each step answered directly
    entry = per_model_settings(cfg)["m"]
    assert entry["battle_request"]["batch"] and entry["battle_request"]["session_id"] is None
    assert entry["draft_request"]["batch"] is False and entry["draft_request"]["session_id"] == "per draft"

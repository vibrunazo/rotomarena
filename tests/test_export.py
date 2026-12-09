"""The site export: one board per benchmark, the outcomes ledger, the reasoning traces' own files, and the site's own
schemas keeping every exported key."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from rotomarena.config import AgentConfig, AppConfig, BenchmarkConfig, TelemetryConfig
from rotomarena.export.site import export_site

from .test_ladder import make_match

SITE = Path(__file__).resolve().parents[1] / "site"


def test_no_board_pools_benchmarks():
    cfg = AppConfig(benchmarks=[
        BenchmarkConfig(id="a", title="A", category="Pokémon", versions=["s4"]),
        BenchmarkConfig(id="b", title="B", category="StarCraft", versions=["x1"]),
        BenchmarkConfig(id="old", title="Old", category="Pokémon", versions=["s1", "s2"], archived=True),
    ])
    assert [b.id for b in cfg.boards()] == ["a", "b", "old"]  # no Overall, no category boards


def _export(tmp_path):
    runs = tmp_path / "runs"
    games = [make_match("match_20261006_100000_a_vs_b_g1", "heuristic", "qwen", "qwen"),
             make_match("match_20261006_100100_a_vs_b_g2", "qwen", "heuristic", "qwen")]
    games[0].breadcrumbs[0].hidden_reasoning = "Earthquake first, then think about Heatran."
    for m in games:
        m.save_json(runs / m.match_id / "breadcrumbs.json")
    cfg = AppConfig(telemetry=TelemetryConfig(output_dir=runs))
    cfg.ladder.bootstrap_samples = 20
    cfg.ladder.anchor = "heuristic"
    export_site(cfg, tmp_path / "data")
    return tmp_path / "data"


def test_reasoning_traces_get_a_file_of_their_own(tmp_path):
    data = _export(tmp_path)
    record = json.loads((data / "matches" / "match_20261006_100000_a_vs_b_g1.json").read_text(encoding="utf-8"))
    assert all("hidden_reasoning" not in d for d in record["decisions"])
    traces = json.loads((data / "reasoning" / "match_20261006_100000_a_vs_b_g1.json").read_text(encoding="utf-8"))
    assert traces == {"0": "Earthquake first, then think about Heatran."}  # by decision number
    assert not (data / "reasoning" / "match_20261006_100100_a_vs_b_g2.json").exists()  # no traces, no file


@pytest.mark.skipif(not shutil.which("node") or not (SITE / "node_modules" / "astro").exists(),
                    reason="needs Node and the site's packages (cd site && pnpm install)")
def test_the_site_schemas_keep_every_exported_key(tmp_path):
    data = _export(tmp_path)
    (data / "drafts.json").write_text("[]", encoding="utf-8")
    result = subprocess.run(["node", "scripts/check-data.mts", str(data)], cwd=SITE, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


ROOT = Path(__file__).resolve().parents[1]


def _audit(data):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "verify_audit.py"), str(data)],
                          capture_output=True, text=True)


def test_the_audit_passes_on_an_export_and_catches_a_missing_trace_file(tmp_path):
    data = _export(tmp_path)
    result = _audit(data)
    assert result.returncode == 0, result.stdout + result.stderr
    (data / "reasoning" / "match_20261006_100000_a_vs_b_g1.json").unlink()  # a game's traces gone
    result = _audit(data)
    assert result.returncode == 1 and "1 reasoning traces counted, 0 in its reasoning file" in result.stdout


def test_the_audit_catches_a_ledger_that_disagrees_with_a_match_file(tmp_path):
    data = _export(tmp_path)
    ledger = json.loads((data / "outcomes.json").read_text(encoding="utf-8"))
    ledger[0]["status"] = "void"
    (data / "outcomes.json").write_text(json.dumps(ledger), encoding="utf-8")
    result = _audit(data)
    assert result.returncode == 1 and "in the ledger" in result.stdout


def test_a_two_ladder_version_end_to_end_through_ladder_export_and_audit(tmp_path):
    """A synthetic c6: own-team and mirror games, all three bots, a game a model spoiled (rated), one with two
    infrastructure failures (void) and one relayed by hand (excluded), through versions_state, export and audit."""
    import random as _random
    from rotomarena.config import BenchmarkConfig
    from rotomarena.telemetry.breadcrumbs import MatchPlayer, MatchTelemetry, TurnBreadcrumb

    rules = {"version": "c6x", "frozen": True, "infra_void_turns": 2, "infra_void_share": 0.10,
             "team_mode": "draft", "format": "gen9championsrotomarenabssregmb",
             # m1 thinks far past the budget (judged here from 50 attempts with a count, not c6's 100)
             "thinking_tag": {"line_tokens": 6144, "share": 0.2, "min_attempts": 50, "cap_tokens": 8192}}
    (tmp_path / "rulesets").mkdir()
    (tmp_path / "rulesets" / "c6x.json").write_text(json.dumps({"version": "c6x", "rules": rules}), encoding="utf-8")
    types = {"m1": "direct_llm", "m2": "direct_llm", "gpt": "direct_llm", "pokechamp": "pokechamp",
             "max_damage": "max_damage", "random_ai": "random"}
    rng, n = _random.Random(3), [0]

    def game(a, b, kind, winner, sources_a=("model",) * 10, tags=()):
        n[0] += 1
        players = [MatchPlayer(config_id=x, display_name=x, agent_type=types[x], username=x, role=r,
                               draft_owner=a, draft_index=1) for x, r in ((a, "p1"), (b, "p2"))]
        def tries(x, i):  # language models' attempts: m1 thinks 7,000 tokens (one attempt over the cap), others 1,500
            if types[x] != "direct_llm":
                return []
            return [{"reasoning_tokens": (9000 if i == 0 and n[0] == 1 else 7000) if x == "m1" else 1500,
                     "upstream": "Up", "finish_reason": "stop", "thinking_sent": {"reasoning": {"max_tokens": 4096}}}]
        crumbs = [TurnBreadcrumb(turn=i + 1, agent_name=a, agent_type=types[a], decision_source=s,
                                 attempt_metrics=tries(a, i)) for i, s in enumerate(sources_a)]
        crumbs += [TurnBreadcrumb(turn=i + 1, agent_name=b, agent_type=types[b], attempt_metrics=tries(b, i))
                   for i in range(len(sources_a))]
        m = MatchTelemetry(match_id=f"match_20261210_{n[0]:06d}_{a}_vs_{b}_g1", ruleset=rules, match_kind=kind,
                           players=players, winner=winner, total_turns=10, breadcrumbs=crumbs, tags=list(tags))
        m.save_json(tmp_path / "runs" / m.match_id / "breadcrumbs.json")

    for a, b in (("m1", "m2"), ("m1", "gpt"), ("m2", "gpt")):
        for _ in range(4):
            game(a, b, "own_team", rng.choice((a, b)))
    for model in ("m1", "m2", "gpt"):
        for bot in ("pokechamp", "max_damage", "random_ai"):
            for _ in range(3):
                game(model, bot, "mirror", rng.choice((model, bot)))
    game("m1", "m2", "mirror", "m2")
    game("m2", "m1", "mirror", "m1")
    game("m1", "gpt", "own_team", "gpt", sources_a=("invalid",) * 6 + ("model",) * 4)  # spoiled: rated
    game("m2", "gpt", "own_team", "gpt", sources_a=("api_error", "timeout") + ("model",) * 8)  # infrastructure: void
    game("m1", "m2", "own_team", "m1", tags=["relay:gemini:m1"])  # relayed by hand: excluded

    cfg = AppConfig(telemetry=TelemetryConfig(output_dir=tmp_path / "runs"), rulesets_dir=tmp_path / "rulesets",
                    drafts_dir=tmp_path / "drafts",
                    benchmarks=[BenchmarkConfig(id="c6x-board", title="c6x", category="Pokémon", versions=["c6x"],
                                                anchor="gpt")])
    cfg.ladder.bootstrap_samples = 50
    for x, t in types.items():
        cfg.agents[x] = AgentConfig(name=x, type=t, role="control" if t not in ("direct_llm",) else "contestant",
                                    provider="openrouter" if t == "direct_llm" else None, model=f"x/{x}" if t == "direct_llm" else None)
    export_site(cfg, tmp_path / "data")
    data = tmp_path / "data"
    ledger = {r["id"]: r for r in json.loads((data / "outcomes.json").read_text(encoding="utf-8"))}
    status = {r["id"].split("_", 3)[3]: r["status"] for r in ledger.values()}
    assert list(status.values()).count("void") == 1 and list(status.values()).count("excluded_rules") == 1
    models = {m["config_id"]: m["boards"]["c6x-board"] for m in json.loads((data / "models.json").read_text(encoding="utf-8"))}
    assert "main" not in models["pokechamp"] and "own_team" not in models["pokechamp"] and models["pokechamp"]["mirror"]
    m1 = models["m1"]
    assert abs(m1["main"]["rating"] - (m1["own_team"]["rating"] + m1["mirror"]["rating"]) / 2) <= 0.1
    assert models["gpt"]["main"]["rating"] == 1500 and models["gpt"]["mirror"]["rating"] == 1500  # both anchored
    assert "llm_only" in m1 and (m1["games_own"], m1["games_mirror"]) == (9, 11)
    assert m1["drafts"][0]["draft"] == 1 and "own_minus_mirror" in m1  # WS 2.4's description of its drafts
    assert abs(sum(models[k]["own_minus_mirror"]["value"] for k in ("m1", "m2", "gpt"))) <= 0.2  # centred on the field
    tag = m1["thinking_tag"]  # the thinking tag, its exploratory refit without m1, and the board's list
    assert tag["state"] == "tagged" and tag["provisional"] is False and tag["asked"] == "4,096-token budget"
    assert tag["above_cap"][0]["reasoning_tokens"] == 9000 and models["m2"]["thinking_tag"]["state"] == "not tagged"
    assert "untagged_refit" not in m1 and models["m2"]["untagged_refit"]["main"] is not None
    assert "thinking_tag" not in models["pokechamp"]
    meta = json.loads((data / "meta.json").read_text(encoding="utf-8"))
    assert meta["leaderboards"][0]["thinking_tagged"] == ["m1"]
    result = _audit(data)
    assert result.returncode == 0 and "thinking tag on m1; exploratory refit without them checked" in result.stdout, result.stdout
    if shutil.which("node") and (SITE / "node_modules" / "astro").exists():  # the site's schemas keep the tag's keys
        checked = subprocess.run(["node", "scripts/check-data.mts", str(data)], cwd=SITE, capture_output=True, text=True)
        assert checked.returncode == 0, checked.stdout + checked.stderr
    rows = json.loads((data / "models.json").read_text(encoding="utf-8"))
    for row in rows:
        if row["config_id"] == "m2":
            row["boards"]["c6x-board"]["untagged_refit"]["main"] += 5  # a refit that doesn't come out of the games
            row["boards"]["c6x-board"]["thinking_tag"]["at_or_over"] += 1
    (data / "models.json").write_text(json.dumps(rows), encoding="utf-8")
    result = _audit(data)
    assert result.returncode == 1 and "m2: thinking tag" in result.stdout and "exploratory refit" in result.stdout


def test_a_held_model_is_listed_not_yet_run_apart_from_not_run_cost(tmp_path):
    import json as _json
    from types import SimpleNamespace

    from rotomarena.config import AgentConfig, AppConfig, HoldConfig, RulesetConfig, ScheduleConfig
    from rotomarena.export.site import _board_exclusions

    roster = ["p1", "x1", "astra"]
    cfg = AppConfig(ruleset=RulesetConfig(version="c6x", schedule=ScheduleConfig(roster=roster)))
    cfg.rulesets["c6x"] = cfg.ruleset
    for m in roster:
        cfg.agents[m] = AgentConfig(name=m, type="direct_llm", provider="openrouter", model=f"x/{m}")
    cfg.rulesets_dir, cfg.drafts_dir = tmp_path, tmp_path / "drafts"
    rules = {"frozen": True, "team_mode": "draft", "format": "gen9x",
             "schedule": {"roster": roster, "not_run_before": {"astra": "Not run (cost): $10/$50"}}}
    (tmp_path / "c6x.json").write_text(_json.dumps({"version": "c6x", "rules": rules}), encoding="utf-8")
    cfg.ladder.hold = {"c6x": HoldConfig(tiers=["very expensive"], estimates={"x1": 0.30})}
    board = SimpleNamespace(id="main", versions=["c6x"])
    why = {x["config_id"]: x["why"] for x in _board_exclusions(cfg, board, {"p1": {"main": {}}})["exclusions"]}
    assert why["x1"].startswith("Not yet run") and why["astra"].startswith("Not run (cost)") and "p1" not in why
    cfg.ladder.hold = {}  # lifted: it is no longer listed as waiting
    why = {x["config_id"]: x["why"] for x in _board_exclusions(cfg, board, {"p1": {"main": {}}})["exclusions"]}
    assert not why.get("x1", "").startswith("Not yet run")


def test_a_roster_model_with_no_draft_at_all_is_not_run_for_the_infrastructure_not_dnf(tmp_path, monkeypatch):
    """9 Dec: Drex 1.5's server didn't start during the drafts. A model with no draft record never answered: the
    harness or its provider failed, so it is listed as not run, never as DNF (no legal team)."""
    import json as _json
    from types import SimpleNamespace

    from rotomarena.config import AgentConfig, AppConfig, RulesetConfig, ScheduleConfig
    from rotomarena.export import site

    roster = ["drafted", "short", "never"]
    cfg = AppConfig(ruleset=RulesetConfig(version="c6x", schedule=ScheduleConfig(roster=roster)))
    cfg.rulesets["c6x"] = cfg.ruleset
    for m in roster:
        cfg.agents[m] = AgentConfig(name=m, type="direct_llm", provider="openrouter", model=f"x/{m}")
    cfg.rulesets_dir, cfg.drafts_dir = tmp_path, tmp_path / "drafts"
    rules = {"frozen": True, "team_mode": "draft", "format": "gen9x", "min_legal_drafts": 3,
             "schedule": {"roster": roster}}
    (tmp_path / "c6x.json").write_text(_json.dumps({"version": "c6x", "rules": rules}), encoding="utf-8")
    six = {"team": "t", "more": [{"team": "t"}] * 5}
    two = {"team": "t", "more": [{"team": "t"}, {"team": "t", "playable": False}]}
    monkeypatch.setattr(site, "_board_drafts", lambda c, versions: {"drafted": [six], "short": [two]})
    board = SimpleNamespace(id="main", versions=["c6x"])
    why = {x["config_id"]: x["why"] for x in site._board_exclusions(cfg, board, {})["exclusions"]}
    assert why["never"] == "Not run: no draft could be made: its server or provider was unavailable"
    assert why["short"].startswith("DNF (no legal team)") and "drafted" not in why

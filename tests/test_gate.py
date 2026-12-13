"""c6's check-run gate and budget (gate.py): admission in the published order, Not run (cost) against the per-entrant
ceiling and what is left of the cap, credit-funded models outside both, DNF models' games published and unrated."""

import json

from rotomarena.config import AgentConfig, AppConfig, RulesetConfig, ScheduleConfig, TelemetryConfig
from rotomarena.gate import admit, load_run, spend
from rotomarena.telemetry.breadcrumbs import MatchPlayer, MatchTelemetry, TurnBreadcrumb

BOTS = {"pokechamp": 6, "max_damage": 2, "random_ai": 2}


def game(model, bot, cost, n, sources=("model",) * 10, rules=None):
    players = [MatchPlayer(config_id=model, display_name=model, agent_type="direct_llm", username=model, role="p1"),
               MatchPlayer(config_id=bot, display_name=bot, agent_type="random", username=bot, role="p2")]
    crumbs = [TurnBreadcrumb(turn=i + 1, agent_name=model, agent_type="direct_llm", decision_source=s,
                             llm_metrics={"cost_usd": cost / len(sources)}) for i, s in enumerate(sources)]
    return MatchTelemetry(match_id=f"match_20261210_{n:06d}_{model}_vs_{bot}_g1", ruleset=rules or {"version": "c6x"},
                          match_kind="mirror", players=players, winner=bot, total_turns=10, breadcrumbs=crumbs)


class State:
    def __init__(self, matches, excluded=()):
        self.matches = matches
        self.excluded = list(excluded)  # (match, status, why), as LadderState

    def games(self, a, b, kind=None):
        return sum(1 for m in self.matches if {p.config_id for p in m.players} == {a, b} and (kind is None or m.match_kind == kind))


def setup(tmp_path, roster, cost, funded=None, cap=60.0):
    cfg = AppConfig(ruleset=RulesetConfig(version="c6x", schedule=ScheduleConfig(
        roster=roster, credit_funded=funded or {}, cap_usd=cap)), rulesets_dir=tmp_path)
    (tmp_path / "c6x.json").write_text(json.dumps({"rules": {"version": "c6x", "frozen": True}}), encoding="utf-8")
    for m in roster:
        cfg.agents[m] = AgentConfig(name=m, type="direct_llm", provider="openrouter", model=f"x/{m}")
    for bot in BOTS:
        cfg.agents[bot] = AgentConfig(name=bot, type="random", role="control")
    matches, n = [], 0
    for m in roster:
        for bot, k in BOTS.items():
            for _ in range(k if cost.get(m) is not None else 0):
                n += 1
                matches.append(game(m, bot, cost[m], n))
    return cfg, State(matches)


def test_models_are_admitted_in_the_published_order_and_one_that_doesnt_fit_is_not_run(tmp_path):
    cfg, state = setup(tmp_path, ["cheap", "dear", "later"], {"cheap": 0.05, "dear": 0.40, "later": 0.05})
    costs = {"cheap": 0.05, "dear": 0.40, "later": 0.05}
    run = admit(cfg, state, {}, costs, log=lambda m: None)
    assert run["admitted"] == ["cheap", "later"]
    assert run["not_run"]["dear"].startswith("Not run (cost): projected $12.00")  # 30 games x $0.40, over $10
    assert load_run(cfg)["admitted"] == run["admitted"]  # kept in the run file


def test_a_later_model_waits_for_an_earlier_one_still_in_its_check_run(tmp_path):
    cfg, state = setup(tmp_path, ["first", "second"], {"first": None, "second": 0.05})
    run = admit(cfg, state, {}, {"second": 0.05}, log=lambda m: None)
    assert run["admitted"] == [] and run["not_run"] == {}


def test_admitted_models_keep_their_projected_spend_reserved(tmp_path):
    cfg, state = setup(tmp_path, ["a", "b"], {"a": 0.19, "b": 0.19}, cap=12.0)
    run = admit(cfg, state, {}, {"a": 0.19, "b": 0.19}, log=lambda m: None)
    assert run["admitted"] == ["a"] and "b" in run["not_run"]  # a reserves 42 x $0.19 of the $12; b no longer fits


def test_a_credit_funded_model_skips_the_cost_test_and_is_outside_the_cap(tmp_path):
    cfg, state = setup(tmp_path, ["claude", "a"], {"claude": 0.40, "a": 0.05}, funded={"claude": "Anthropic"}, cap=3.0)
    run = admit(cfg, state, {}, {"claude": 0.40, "a": 0.05}, log=lambda m: None)
    assert run["admitted"] == ["claude", "a"]
    assert abs(spend(cfg, state, {}, load_run(cfg)) - 10 * 0.05) < 1e-9  # its $4 of games aren't the cap's


def test_a_dnf_models_games_are_published_and_left_out_of_the_fit(tmp_path):
    from rotomarena.ladder import versions_state

    rules = {"version": "c6x", "frozen": True, "fault_rate_threshold": 0.10, "fault_rate_min_decisions": 40}
    (tmp_path / "rulesets").mkdir()
    (tmp_path / "rulesets" / "c6x.json").write_text(json.dumps({"rules": rules}), encoding="utf-8")
    for n in range(5):  # 50 decisions, 30% of them its own faults
        g = game("bad", "random_ai", 0.0, n, sources=("invalid",) * 3 + ("model",) * 7, rules=rules)
        g.save_json(tmp_path / "runs" / g.match_id / "breadcrumbs.json")
    cfg = AppConfig(telemetry=TelemetryConfig(output_dir=tmp_path / "runs"), rulesets_dir=tmp_path / "rulesets")
    state = versions_state(cfg, ["c6x"], rate=False)
    assert not state.matches and len(state.excluded) == 5
    assert all(status == "excluded_withdrawn" and why.startswith("DNF (fault rate)") for _, status, why in state.excluded)

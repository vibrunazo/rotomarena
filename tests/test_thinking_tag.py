"""c6's thinking tag (thinking_tag.py): its states and boundaries on synthetic attempts, and that it feeds nothing
but the export and its exploratory refit."""

import json

from rotomarena.config import AgentConfig, AppConfig, BenchmarkConfig, TelemetryConfig
from rotomarena.thinking_tag import battle_attempts, thinking_tag, thinking_tags
from rotomarena.telemetry.breadcrumbs import MatchPlayer, MatchTelemetry, TurnBreadcrumb

SETTINGS = {"line_tokens": 6144, "share": 0.20, "min_attempts": 100, "cap_tokens": 8192}


def attempts(*groups):
    """(how many, reasoning tokens or None, upstream) groups as attempt records."""
    return [{"reasoning_tokens": tokens, "upstream": upstream, "finish_reason": "stop",
             "thinking_sent": {"reasoning": {"max_tokens": 4096}}}
            for n, tokens, upstream in groups for _ in range(n)]


def state(*groups, provider=None):
    return thinking_tag(attempts(*groups), SETTINGS, provider)


def test_exactly_20_percent_at_exactly_6144_is_tagged():
    tag = state((20, 6144, "A"), (80, 1000, "A"))
    assert tag["state"] == "tagged" and (tag["at_or_over"], tag["attempts"], tag["no_count"]) == (20, 100, 0)
    assert tag["share"] == 0.2 and tag["asked"] == "4,096-token budget"
    assert state((20, 6143, "A"), (80, 1000, "A"))["state"] == "not tagged"  # one token under the line
    assert state((19, 6144, "A"), (81, 1000, "A"))["state"] == "not tagged"  # 19%


def test_100_attempts_with_a_count_are_needed():
    assert state((99, 7000, "A"))["state"] == "too few turns"
    assert state((100, 7000, "A"))["state"] == "tagged"
    # 99 counted and 50 missing: still too few, whatever the share
    assert state((99, 7000, "A"), (50, None, "A"))["state"] == "too few turns"


def test_missing_counts_are_not_zeros():
    assert state((120, None, ""))["state"] == "not reported"
    local = state((120, None, ""), provider="local")
    assert local["state"] == "not reported" and local["note"] == "server-side budget, usage not reported"
    assert local["asked"] == "server-side budget"
    # a reported 0 is a count: an API that thought nothing is judged, not "not reported"
    assert state((120, 0, "A"))["state"] == "not tagged"
    # 19 over, 2 unknown of 102: the missing two could tip it either way
    assert state((19, 7000, "A"), (81, 1000, "A"), (2, None, "A"))["state"] == "insufficient telemetry"
    # 19 over, 1 unknown of 120: even if it were over, (19+1)/120 is under 20%
    assert state((19, 7000, "A"), (100, 1000, "A"), (1, None, "A"))["state"] == "not tagged"
    # 25 over of 110 with 5 unknown: tagged whatever the missing ones were
    assert state((25, 7000, "A"), (80, 1000, "A"), (5, None, "A"))["state"] == "tagged"


def test_per_upstream_figures_and_the_above_cap_list():
    tag = state((30, 9000, "Fast"), (70, 1000, "Slow"), (5, 8192, "Fast"))
    ups = {u["upstream"]: u for u in tag["upstreams"]}
    assert (ups["Fast"]["attempts"], ups["Fast"]["at_or_over"], ups["Fast"]["share"]) == (35, 35, 1.0)
    assert (ups["Slow"]["attempts"], ups["Slow"]["at_or_over"]) == (70, 0)
    # above the cap means more than 8,192: the 30 at 9,000 are listed, the 5 at exactly 8,192 are not
    assert len(tag["above_cap"]) == 30 and {r["upstream"] for r in tag["above_cap"]} == {"Fast"}
    assert tag["above_cap"][0]["reasoning_tokens"] == 9000 and tag["above_cap"][0]["finish_reason"] == "stop"


def test_effort_models_are_held_to_the_same_line():
    effort = [{**a, "thinking_sent": {"reasoning": {"effort": "medium"}}} for a in attempts((25, 6500, "A"), (75, 1000, "A"))]
    tag = thinking_tag(effort, SETTINGS)
    assert tag["state"] == "tagged" and tag["asked"] == "medium effort"


def _match(match_id, turns, kind="own_team", rules=None):
    """m1 against m2; `turns`: m1's turns as (decision_source, [reasoning tokens of each attempt])."""
    players = [MatchPlayer(config_id=x, display_name=x, agent_type="direct_llm", username=x, role=r, provider="openrouter")
               for x, r in (("m1", "p1"), ("m2", "p2"))]
    crumbs = [TurnBreadcrumb(turn=i + 1, agent_name="m1", agent_type="direct_llm", decision_source=src,
                             attempt_metrics=[{"reasoning_tokens": t, "upstream": "A", "finish_reason": "stop"} for t in tries])
              for i, (src, tries) in enumerate(turns)]
    crumbs += [TurnBreadcrumb(turn=i + 1, agent_name="m2", agent_type="direct_llm",
                              attempt_metrics=[{"reasoning_tokens": 500, "upstream": "B"}]) for i in range(len(turns))]
    return MatchTelemetry(match_id=match_id, ruleset=rules or {"version": "c6x"}, match_kind=kind, players=players,
                          winner="m1", total_turns=len(turns), breadcrumbs=crumbs)


def test_each_attempt_counts_once_and_forced_turns_do_not_count():
    # a turn answered on its second try: two attempts of 4,000 each, never summed to 8,000
    m = _match("g1", [("model", [4000, 4000]), ("forced", []), ("forced", [9000]), ("invalid", [7000, 7000])])
    got = battle_attempts([m], "m1")
    assert [a["reasoning_tokens"] for a in got] == [4000, 4000, 7000, 7000]
    tag = thinking_tag(got, {**SETTINGS, "min_attempts": 4})
    assert (tag["attempts"], tag["at_or_over"], tag["state"]) == (4, 2, "tagged")


def test_versions_before_c6_get_no_tag():
    m = _match("g1", [("model", [9000])] * 120)
    assert thinking_tags([m], None) == {}
    assert thinking_tags([m], SETTINGS)["m1"]["state"] == "tagged"


def _c6(tmp_path, tag_settings, draft_reasoning=None):
    """A synthetic c6 board where m1 thinks far past the budget, gpt anchors."""
    import random

    rules = {"version": "c6x", "frozen": True, "team_mode": "draft", "format": "gen9championsrotomarenabssregmb"}
    if tag_settings:
        rules["thinking_tag"] = tag_settings
    (tmp_path / "rulesets").mkdir(parents=True, exist_ok=True)
    (tmp_path / "rulesets" / "c6x.json").write_text(json.dumps({"version": "c6x", "rules": rules}), encoding="utf-8")
    rng, n = random.Random(5), 0
    for a, b in (("m1", "m2"), ("m1", "gpt"), ("m2", "gpt")):
        for kind in ("own_team", "mirror"):
            for _ in range(4):
                n += 1
                players = [MatchPlayer(config_id=x, display_name=x, agent_type="direct_llm", username=x, role=r,
                                       provider="openrouter") for x, r in ((a, "p1"), (b, "p2"))]
                crumbs = [TurnBreadcrumb(turn=t + 1, agent_name=x, agent_type="direct_llm",
                                         attempt_metrics=[{"reasoning_tokens": 7000 if x == "m1" else 2000, "upstream": "A"}])
                          for x in (a, b) for t in range(10)]
                m = MatchTelemetry(match_id=f"match_20261210_{n:06d}_{a}_vs_{b}_g1", ruleset=rules, match_kind=kind,
                                   players=players, winner=rng.choice((a, b)), total_turns=10, breadcrumbs=crumbs)
                m.save_json(tmp_path / "runs" / m.match_id / "breadcrumbs.json")
    if draft_reasoning is not None:  # a draft whose attempts thought far past the line: never counted
        path = tmp_path / "drafts" / rules["format"] / "c6x" / "m2.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"attempts": [{"reasoning_tokens": draft_reasoning}] * 200}), encoding="utf-8")
    cfg = AppConfig(telemetry=TelemetryConfig(output_dir=tmp_path / "runs"), rulesets_dir=tmp_path / "rulesets",
                    drafts_dir=tmp_path / "drafts",
                    benchmarks=[BenchmarkConfig(id="c6x-board", title="c6x", category="Pokémon", versions=["c6x"],
                                                anchor="gpt")])
    cfg.ladder.bootstrap_samples = 30
    for x in ("m1", "m2", "gpt"):
        cfg.agents[x] = AgentConfig(name=x, type="direct_llm", provider="openrouter", model=f"x/{x}")
    return cfg


def test_the_tag_feeds_no_rating(tmp_path):
    """A tagged model's ratings are the same with the tag's settings removed; only the exploratory refit differs."""
    from rotomarena.ladder import versions_state

    settings = {**SETTINGS, "min_attempts": 50}
    with_tag = versions_state(_c6(tmp_path / "a", settings, draft_reasoning=16000), ["c6x"], anchor="gpt")
    without = versions_state(_c6(tmp_path / "b", None), ["c6x"], anchor="gpt")
    assert with_tag.thinking_tags["m1"]["state"] == "tagged" and without.thinking_tags == {}
    assert with_tag.thinking_tags["m2"]["state"] == "not tagged"  # its draft's 16,000-token attempts don't count
    for kind in ("main", "own_team", "mirror"):
        assert ({k: (r.rating, r.ci_low, r.ci_high, r.games) for k, r in getattr(with_tag.ladders, kind).items()}
                == {k: (r.rating, r.ci_low, r.ci_high, r.games) for k, r in getattr(without.ladders, kind).items()})
    assert with_tag.outcomes == without.outcomes
    assert "m1" not in with_tag.untagged.main and with_tag.untagged.main["gpt"].rating == 1500
    assert without.untagged is None


def test_the_tag_feeds_no_schedule_or_gate(tmp_path):
    """A tagged model's schedule and withdrawals are the same with the tag's settings removed: the next wave planned
    from the games played, the whole simulated run, the gate's projected games, and withdrawals."""
    from rotomarena.gate import tier_games
    from rotomarena.ladder import versions_state
    from rotomarena.results import withdrawals
    from rotomarena.rulesets import stored_rules
    from rotomarena.schedule import plan_wave, simulate

    settings = {**SETTINGS, "min_attempts": 50}
    tagged_cfg = _c6(tmp_path / "a", settings)
    with_tag = versions_state(tagged_cfg, ["c6x"], anchor="gpt")
    without = versions_state(_c6(tmp_path / "b", None), ["c6x"], anchor="gpt")
    assert with_tag.thinking_tags["m1"]["state"] == "tagged"
    c6 = AppConfig.load("config.yaml").playing("c6").ruleset
    roster = ["m1", "m2", "gpt"]
    tagged_cfg.rulesets["c6"] = c6.model_copy(update={"schedule": c6.schedule.model_copy(
        update={"roster": roster, "bridges": [], "credit_funded": {}, "bot_mirrors": {}})})
    playing = tagged_cfg.playing("c6")
    bare = playing.model_copy(deep=True)
    bare.ruleset.thinking_tag = None
    costs = {"m1": 0.05, "m2": 0.05, "gpt": 0.0}
    wave = plan_wave(playing, with_tag, roster, costs)
    assert wave and wave == plan_wave(bare, without, roster, costs)  # games left to plan, the same ones
    assert simulate(playing, roster, costs) == simulate(bare, roster, costs)
    for tier in ("free", "paid", "very expensive"):
        assert tier_games(tier, playing, False) == tier_games(tier, bare, False)
    rules = stored_rules("c6x", tmp_path / "a" / "rulesets")
    assert withdrawals(with_tag.matches, rules) == withdrawals(without.matches, {k: v for k, v in rules.items() if k != "thinking_tag"})


def test_the_tag_settings_are_frozen_with_the_rules():
    """current_rules() records the four numbers (c6 itself refuses to freeze until the user's values are set, so it
    is read here unfrozen: the freeze adds keys, it doesn't drop this one)."""
    from rotomarena.rulesets import current_rules

    cfg = AppConfig.load("config.yaml").playing("c6")
    assert cfg.ruleset.thinking_tag.model_dump() == SETTINGS
    unfrozen = cfg.model_copy(deep=True)
    unfrozen.ruleset.frozen = None
    assert current_rules(unfrozen)["thinking_tag"] == SETTINGS
    assert "thinking_tag" not in current_rules(AppConfig.load("config.yaml").playing("c5"))


def test_the_tag_is_provisional_while_the_run_has_games_left_for_the_model(monkeypatch, tmp_path):
    """games_left: the run monitor's projection; a model with planned games left keeps a provisional tag."""
    import rotomarena.ladder as ladder
    from rotomarena.export.site import games_left
    from rotomarena.ladder import LadderState

    cfg = AppConfig.load("config.yaml")
    cfg.telemetry.output_dir = tmp_path / "runs"
    cfg.rulesets_dir = tmp_path / "rulesets"
    free = [k for k, a in cfg.agents.items() if a.is_model and a.active and a.provider == "local"][:3]
    c6 = cfg.rulesets["c6"]
    c6.schedule = c6.schedule.model_copy(update={"roster": free, "bridges": [], "credit_funded": {}})
    monkeypatch.setattr(ladder, "round_robin_ids", lambda app_cfg, log=None: list(free))
    state = LadderState([], [], {}, {}, versions=["c6"])
    assert set(free) <= games_left(cfg, state)  # nothing played: every one of them has games left
    assert games_left(cfg, LadderState([], [], {}, {}, versions=["c5"])) == set()  # no schedule: never provisional

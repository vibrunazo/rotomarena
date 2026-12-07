"""Draft rotation (c6): each game of a kind takes the model's least used draft (against the same opponent group
first), ties broken by a digest stable across processes; bots borrow the model's draft; a model-against-model
mirror plays each side's draft in turn, the owner apart from the side."""

import json
import subprocess
import sys

from rotomarena.config import AgentConfig, AppConfig, RulesetConfig, TelemetryConfig
from rotomarena.ladder import mirror_owner, plan_drafts, plan_teams
from rotomarena.telemetry.breadcrumbs import MatchPlayer, MatchTelemetry

FORMAT = "gen9championsrotomarenabssregmb"
SPECIES = ["Garchomp", "Gholdengo", "Kingambit", "Dragonite", "Primarina", "Lucario"]


def setup(tmp_path, models=("a", "b")):
    cfg = AppConfig(ruleset=RulesetConfig(version="c6x", team_mode="draft", format=FORMAT),
                    drafts_dir=tmp_path / "drafts", telemetry=TelemetryConfig(output_dir=tmp_path / "runs"))
    folder = tmp_path / "drafts" / FORMAT / "c6x"
    folder.mkdir(parents=True)
    for m in models:
        cfg.agents[m] = AgentConfig(name=m, type="direct_llm", provider="openrouter", model=f"x/{m}")
        drafts = [{"team": f"{SPECIES[i]} @ Leftovers\nAbility: Pressure\n- Protect\n", "draft_index": i + 1}
                  for i in range(6)]
        (folder / f"{m}.json").write_text(json.dumps({**drafts[0], "more": drafts[1:]}), encoding="utf-8")
    for bot, kind in (("pokechamp", "pokechamp"), ("max_damage", "max_damage"), ("random_ai", "random")):
        cfg.agents[bot] = AgentConfig(name=bot, type=kind, role="control")
    return cfg


def played(owner, other, kind, index, n):
    players = [MatchPlayer(config_id=owner, display_name=owner, agent_type="direct_llm", username=owner, role="p1",
                           draft_owner=owner, draft_index=index),
               MatchPlayer(config_id=other, display_name=other, agent_type="x", username=other, role="p2")]
    return MatchTelemetry(match_id=f"m{n}", match_kind=kind, players=players)


def test_a_bot_mirror_plays_the_models_draft_and_an_own_team_game_each_sides_own(tmp_path):
    cfg = setup(tmp_path)
    teams = plan_teams(cfg.agents["pokechamp"], cfg.agents["a"], cfg, [0], "mirror")[0]
    assert teams[0] is teams[1] and teams[0].draft_owner == "a"
    a, b = plan_teams(cfg.agents["a"], cfg.agents["b"], cfg, [0], "own_team")[0]
    assert (a.draft_owner, b.draft_owner) == ("a", "b")


def test_pokechamp_covers_all_six_drafts_and_the_other_bots_four(tmp_path):
    cfg = setup(tmp_path)
    assert sorted(plan_drafts(cfg, "a", "pokechamp", "mirror", list(range(6)), []).values()) == [1, 2, 3, 4, 5, 6]
    history = []
    for n, bot in enumerate(["max_damage", "max_damage", "random_ai", "random_ai"]):
        index = plan_drafts(cfg, "a", bot, "mirror", [n], history)[n]
        history.append(played("a", bot, "mirror", index, n))
    assert len({m.players[0].draft_index for m in history}) == 4  # four different drafts between them


def test_every_draft_is_used_within_one_of_equally_per_kind(tmp_path):
    cfg = setup(tmp_path)
    history = []
    for n in range(14):
        index = plan_drafts(cfg, "a", "b", "own_team", [n], history)[n]
        history.append(played("a", "b", "own_team", index, n))
    uses = [sum(1 for m in history if m.players[0].draft_index == i) for i in range(1, 7)]
    assert max(uses) - min(uses) <= 1


def test_the_tie_break_is_the_same_in_another_process(tmp_path):
    cfg = setup(tmp_path)
    here = plan_drafts(cfg, "a", "b", "own_team", [0, 1, 2], [])
    code = ("import json,sys; from pathlib import Path; sys.path.insert(0, 'tests'); "
            "from test_rotation import setup; from rotomarena.ladder import plan_drafts; "
            f"cfg = setup(Path(r'{tmp_path / 'other'}')); print(json.dumps(plan_drafts(cfg, 'a', 'b', 'own_team', [0, 1, 2], [])))")
    other = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                           env={**__import__("os").environ, "PYTHONHASHSEED": "12345"})
    assert {int(k): v for k, v in json.loads(other.stdout).items()} == here


def test_a_model_mirror_plays_each_sides_draft_in_turn_apart_from_the_side():
    owners = [mirror_owner("a", "b", g) for g in range(4)]
    assert owners.count("a") == 2 and owners[0] != owners[1]
    # sides alternate with the game number too (series_schedule); over pairs the owner isn't always the challenger
    pairs = [("a", "b"), ("c", "d"), ("e", "f"), ("g", "h"), ("i", "j"), ("k", "l")]
    assert len({mirror_owner(x, y, 0) == x for x, y in pairs}) == 2

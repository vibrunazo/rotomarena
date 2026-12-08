"""Drafting (c6): the prompts, reading an answer (extraction, the two normalisations, the diagnostics), the least
broken team kept, empty replies, repair and which drafts are played, the species options and decision drafts."""

import asyncio
import random
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from rotomarena.config import AgentConfig, AppConfig
from rotomarena.llm.client import Completion
from rotomarena.llm.decisions import Choice
from rotomarena.llm.schemas import LLMUsageMetrics
from rotomarena.teams import draft
from rotomarena.teams.draft import (
    diagnose, extract_team, normalise_team, playable_drafts, playable_team, prompts_for, stat_point_problems,
    system_prompt,
)
from rotomarena.teams.draft_decisions import drawn
from rotomarena.teams.loader import parse_smogon_team

CHAMPIONS = "gen9championsrotomarenabssregmb"
NATURES = ["Adamant", "Bashful", "Bold", "Brave", "Calm", "Careful", "Docile", "Gentle", "Hardy", "Hasty", "Impish",
           "Jolly", "Lax", "Lonely", "Mild", "Modest", "Naive", "Naughty", "Quiet", "Quirky", "Rash", "Relaxed",
           "Sassy", "Serious", "Timid"]
SIX = ["Garchomp", "Gholdengo", "Kingambit", "Dragonite", "Primarina", "Lucario"]
RULES = {"id": CHAMPIONS, "format": "[Gen 9 Champions] RotomArena BSS Reg M-B", "species": SIX + ["Pikachu"],
         "base": {}, "clauses": ["Item Clause: no two Pokémon may hold the same item"],
         "banned": {"abilities": [], "moves": [], "items": []}, "items": [], "held_items": ["Leftovers", "Life Orb"],
         "megas": {"Garchomp": [{"forme": "Garchomp-Mega", "stone": "Garchompite", "types": ["Dragon", "Ground"]}]},
         "natures": [{"name": n} for n in NATURES]}
SHOWDOWN = Path(__file__).resolve().parents[1] / "server" / "pokemon-showdown" / "dist"
needs_showdown = pytest.mark.skipif(not SHOWDOWN.exists() or not shutil.which("node"),
                                    reason="needs Node and the local Showdown install (rotomarena server setup)")


def team(names, nature="Jolly Nature", sep="\n\n"):
    return sep.join(f"{n} @ Leftovers\nAbility: Pressure\nEVs: 32 Atk / 2 Def / 32 Spe\n{nature}\n- Protect" for n in names)


def test_step_1_states_every_build_rule_and_marks_the_megas():
    text = system_prompt(RULES)
    for rule in ("Mega Evolution", "no Terastallization", "Stat Points", "at most 32 in one stat and 66 in total",
                 "Leftovers, Life Orb", "Garchomp [Mega: Garchompite -> Garchomp-Mega, Dragon/Ground]"):
        assert rule in text
    assert "Banned items" not in text and "LEGAL POKÉMON" in text  # the item pool in its place; the list its own heading
    assert "mirror games" in text and "You will play this team yourself, against other players" not in text
    assert "base species names only" in prompts_for(CHAMPIONS)["pick"]


def test_step_2_explains_stat_points_lists_the_natures_and_shows_two_sets_in_one_block():
    build = prompts_for(CHAMPIONS)["build"]
    assert "CHAMPIONS STAT POINTS" in build and "not a quarter" in build and "EVs: 32 Atk / 2 Def / 32 Spe" in build
    assert "{natures}" in build and build.count("\n<team>\n") == 1 and build.count("</team>") == 1
    example = build.split("\n<team>\n")[1].split("</team>")[0]
    assert example.count("Ability:") == 2 and "\n\nSecond Pokémon" in example and "\nJolly Nature\n" in example


def test_the_last_team_block_is_read_after_the_thought_is_removed():
    answer = ("<thought>I could write <team>Pikachu</team> but no.</thought>\n<team>\nfirst\n</team>\n"
              "<team>\nsecond\n</team>")
    assert extract_team(answer) == ("second", 2)
    assert extract_team("<thought>x</thought> no team") == (None, 0)


def test_the_two_normalisations_and_no_others():
    raw = team(["Garchomp", "Gholdengo"], nature="Jolly", sep="\n")
    fixed, done = normalise_team(raw, NATURES)
    assert fixed == team(["Garchomp", "Gholdengo"])
    assert done == {"blank_line": ["Gholdengo"], "nature": ["Jolly", "Jolly"]}
    other = "Garchomp @ Leftovers\nAbility: Pressure\nEVs: 40 Atk\nNature: Jolly\n- Protect"
    assert normalise_team(other, NATURES) == (other, {})  # "Nature: Jolly" and over-limit Stat Points are left alone


def test_diagnostics_come_first_and_name_what_was_wrong():
    over = "Garchomp @ Choice Band\nAbility: Pressure\nEVs: 40 Atk / 30 Def\nJolly Nature\n- Protect"
    showdown = ["Garchomp's item Choice Band does not exist in Gen 9.",
                "Garchomp has more than 32 Stat Points in Attack.", "Kingambit can't learn Fly."]
    options = {"Garchomp": {"name": "Garchomp", "megas": [{"stone": "Garchompite"}]}}
    out = diagnose(over, 2, {"blank_line": ["Garchomp"], "nature": ["Jolly"]}, showdown, RULES, options)
    assert out[0].startswith("Your answer had 2 <team> blocks")
    assert "blank line" in out[1] and '"Jolly Nature"' in out[2]
    assert "40 in Atk, 70 in total" in out[3]
    assert not any("more than 32 Stat Points" in p for p in out)  # Showdown's own line left out once (d) fires
    assert any(p.startswith("Choice Band is not an item in Pokémon Champions") and "Garchompite" in p for p in out)
    assert out[-1] == "Kingambit can't learn Fly."
    stone = diagnose(team(["Lucario"]), 1, {}, ["Lucario's item Garchompite does not exist in Gen 9."], RULES, options)
    assert stone == ["Garchompite is not Lucario's Mega Stone; Lucario has no Mega Evolution in this format."]
    assert stat_point_problems(team(["Garchomp"])) == []


def test_the_loader_reads_natures_as_showdown_does():
    assert parse_smogon_team(team(["Garchomp"])).members[0].nature == "Jolly"
    assert parse_smogon_team(team(["Garchomp"], nature="Nature: Jolly")).members[0].nature == "Serious"  # none, as Showdown
    assert parse_smogon_team(team(["Garchomp"])).members[0].evs["atk"] == 32


class Model:
    """A scripted model: each call returns the next (text, finish_reason)."""

    def __init__(self, replies):
        self.replies, self.calls = list(replies), []
        self.default_model, self.provider_name = "test/model", "openrouter"

    async def generate_completion(self, messages, **kwargs):
        self.calls.append(messages)
        text, finish = self.replies.pop(0)
        return Completion(text, "", LLMUsageMetrics(finish_reason=finish, total_tokens=10))


def _draft(monkeypatch, replies, validate):
    model = Model(replies)
    monkeypatch.setattr(draft, "format_rules", lambda cfg, fmt=None: RULES)
    monkeypatch.setattr(draft, "llm_client_for", lambda agent, cfg, drafting=False: model)
    monkeypatch.setattr(draft, "species_options", lambda cfg, names, fmt=None: {n: {"name": n, "types": ["Normal"],
        "abilities": ["Pressure"], "moves": ["Protect"], "items": ["Leftovers"], "megas": []} for n in names})
    monkeypatch.setattr(draft, "validate_team", lambda cfg, text, fmt=None: validate(text))
    monkeypatch.setattr(draft, "repair_team", lambda cfg, text, seed, fmt=None: {
        "team": text.strip(), "changes": ["Garchomp: move Fly replaced by Protect"], "problems": [], "replaced": 0, "fixes": 1})
    cfg = AppConfig()
    cfg.ruleset.format = CHAMPIONS
    agent = AgentConfig(name="m", type="direct_llm", provider="openrouter", model="test/model")
    return asyncio.run(draft.draft_team(agent, cfg, attempts=3, log=lambda m: None)), model


PICKS = "<pokemon>\n" + "\n".join(SIX) + "\n</pokemon>"


def test_the_least_broken_team_is_kept_across_a_cut_off(monkeypatch):
    good = "<team>\n" + team(SIX) + "\n</team>"
    worse = "<team>\n" + team(SIX[:5]) + "\n</team>"
    record, model = _draft(monkeypatch, [(PICKS, "stop"), (good, "stop"), ("<thought>long", "length"), (worse, "stop")],
                           validate=lambda text: ["Garchomp can't learn Fly."])
    assert [len(a["problems"]) for a in record["attempts"]] == [1, 1, 2]
    retry_after_cut = model.calls[3][-2]["content"]  # the answer sent back after the cut-off: the best one, not the cut
    assert retry_after_cut == good and "cut off" in model.calls[3][-1]["content"]
    assert record["team"] == team(SIX) and record["repair_fixes"] == 1 and record["playable"]  # item/move fixes: played


def test_empty_replies_are_asked_again_without_using_an_attempt(monkeypatch):
    good = "<team>\n" + team(SIX, nature="Jolly", sep="\n") + "\n</team>"
    record, model = _draft(monkeypatch, [(PICKS, "stop"), ("", "stop"), ("  ", "stop"), (good, "stop")],
                           validate=lambda text: [])
    assert len(record["attempts"]) == 1 and len(record["empty_retries"]) == 2
    attempt = record["attempts"][0]
    assert attempt["normalised"] and attempt["raw_team"].count("\nJolly\n") == 6 and record["normalised"]
    assert record["team"] == team(SIX) and record["playable"] and not record["repaired"]


def test_a_draft_with_a_replaced_pokemon_or_still_illegal_is_not_played():
    def rec(**kw):
        r = {"team": "x", "picks": {"legal": True, "repairs": []}, "repairs": [], **kw}
        draft.finish(r)
        return r
    assert rec()["playable"]
    assert not rec(repairs=["Mewtwo replaced by Ninetales"], repaired_pokemon=1)["playable"]
    assert not rec(repairs=["x"], repaired_pokemon=0, still_illegal=["bad"])["playable"]
    assert not rec(picks={"legal": False, "repairs": ["empty slot filled with Heracross"]})["playable"]
    record = {"team": "A", "playable": True, "more": [{"team": "B", "playable": False}, {"team": "C", "playable": True}]}
    assert [playable_team(record, g) for g in range(4)] == ["A", "C", "A", "C"] and len(playable_drafts(record)) == 2
    assert playable_team({"team": "old", "more": [{"team": "older"}]}, 1) == "older"  # c5 drafts: every one played


def test_a_draft_whose_sets_were_never_written_is_not_played(monkeypatch):
    # every set attempt cut off: repair fills six stubs, which aren't the model's sets (7 Dec)
    record, model = _draft(monkeypatch, [(PICKS, "stop")] + [("<thought>long", "length")] * 3, validate=lambda text: [])
    assert len(record["attempts"]) == 3 and record["stub_pokemon"] == 6
    assert record["replaced_pokemon"] == 6 and not record["playable"]


def test_a_draft_answer_cut_by_the_server_s_context_keeps_no_draft(monkeypatch):
    # WS 2.3: the harness's limit, not the model's: no draft is kept and none counts against the model
    with pytest.raises(draft.DraftUnavailable, match="server's context"):
        _draft(monkeypatch, [(PICKS, "stop"), ("<thought>long", "context")], validate=lambda text: [])


def test_the_sets_are_not_asked_once_a_pick_was_replaced(monkeypatch):
    bad = "<pokemon>\nMewtwo\n</pokemon>"
    record, model = _draft(monkeypatch, [(bad, "stop")] * 3, validate=lambda text: [])
    assert len(model.calls) == 3 and record["attempts"] == [] and "not playable" in record["sets_skipped"]
    assert record["picks"]["repairs"] and not record["playable"]


def test_drafting_stops_once_the_minimum_can_no_longer_be_reached():
    ok, bad = {"playable": True}, {"playable": False}
    assert draft.drafts_not_attempted([], 6, 3) is None
    assert draft.drafts_not_attempted([bad, bad, bad], 6, 3) is None  # three left can still make three
    assert draft.drafts_not_attempted([bad, bad, ok, bad], 6, 3) is None  # one so far and two left
    stop = draft.drafts_not_attempted([bad, bad, ok, bad, bad], 6, 3)
    assert stop["drafts"] == 1 and "4 of its first 5" in stop["why"]
    assert draft.drafts_not_attempted([bad] * 5, 6, None) is None  # no minimum (c5 and before): all are drafted


def test_fewer_legal_drafts_than_the_minimum_is_dnf(monkeypatch):
    from rotomarena import ladder

    cfg = AppConfig()
    cfg.ruleset.team_mode, cfg.ruleset.min_legal_drafts = "draft", 3
    cfg.agents = {"a": AgentConfig(name="a", type="direct_llm", provider="openrouter", model="x"),
                  "b": AgentConfig(name="b", type="direct_llm", provider="openrouter", model="y")}
    three = {"team": "t", "more": [{"team": "t"}, {"team": "t"}]}
    two = {"team": "t", "more": [{"team": "t"}, {"team": "t", "playable": False}]}
    monkeypatch.setattr(ladder, "load_drafts", lambda *a, **kw: {"a": three, "b": two})
    said = []
    assert ladder.round_robin_ids(cfg, log=said.append) == ["a"] and "DNF (no legal team)" in said[0]
    # a drafting stopped early leaves fewer records: the same DNF, so it plays nothing and is nobody's partner
    stopped = {"team": "t", "playable": False, "more": [{"team": "t", "playable": False}, {"team": "t"},
                                                        {"team": "t", "playable": False}],
               "not_attempted": {"drafts": 2, "why": "x"}}
    monkeypatch.setattr(ladder, "load_drafts", lambda *a, **kw: {"a": three, "b": stopped})
    assert ladder.round_robin_ids(cfg) == ["a"]


def test_decision_drafts_draw_from_their_probabilities_reproducibly():
    choice = Choice("a", {"a": 0.6, "b": 0.3, "c": 0.1})
    assert drawn(choice, random.Random(1), sample=False, temperature=1.0) == "a"  # argmax: the model's pick
    first = [drawn(choice, random.Random(7), True, 1.0) for _ in range(5)]
    assert first == [drawn(choice, random.Random(7), True, 1.0) for _ in range(5)]  # seeded: the same draft again
    cold = [drawn(choice, random.Random(s), True, 0.05) for s in range(50)]
    assert cold.count("a") >= 48  # a low temperature stays near argmax


def test_decision_options_are_shuffled_by_a_fixed_seed_before_chunking():
    from rotomarena.llm.decisions import DecisionClient, Question

    seen = []

    async def post(state, questions):
        seen.append({name: list(q["criteria"]) for name, q in questions.items()})
        return {name: {"choice": next(iter(q["criteria"])), "probabilities": {}} for name, q in questions.items()}, \
            SimpleNamespace(add=lambda other: None)

    client = DecisionClient("http://x", None, "m")
    client._post = post
    options = {f"opt{i}": f"option {i}" for i in range(10)}
    asyncio.run(client.choose("s", {"q": Question("pick", options)}, shuffle="m:1"))
    asyncio.run(client.choose("s", {"q": Question("pick", options)}, shuffle="m:1"))
    asyncio.run(client.choose("s", {"q": Question("pick", options)}, shuffle="m:2"))
    assert seen[0] == seen[1] != seen[2] and seen[0]["q"] != list(options) and sorted(seen[0]["q"]) == sorted(options)


@needs_showdown
def test_species_options_offer_what_the_format_allows_and_nothing_else():
    cfg = AppConfig.load()
    o = draft.species_options(cfg, ["Greninja", "Pikachu", "Lucario"], CHAMPIONS)
    assert "Battle Bond" not in o["Greninja"]["abilities"] and "Flip Turn" in o["Greninja"]["moves"]
    assert "Absorb" not in o["Greninja"]["moves"]  # learnable on paper, not in Champions
    assert "Light Ball" in o["Pikachu"]["items"] and "Light Ball" not in o["Lucario"]["items"]
    assert [m["stone"] for m in o["Lucario"]["megas"]] == ["Lucarionite"]
    assert not any(i.endswith("ite") and i != "Lucarionite" for i in o["Lucario"]["items"])  # no other species' stone


@needs_showdown
def test_repair_keeps_what_valid_sets_hold_and_seeds_by_draft():
    cfg = AppConfig.load()
    answer = (team(["Garchomp"]).replace("Pressure", "Rough Skin") + "\n\nMewtwo @ Leftovers\nAbility: Pressure\n"
              "EVs: 32 SpA\nTimid Nature\n- Psychic\n\n" + team(["Kingambit"]).replace("Pressure", "Defiant") + "\n")
    one = draft.repair_team(cfg, answer, seed="m:1", fmt=CHAMPIONS)
    two = draft.repair_team(cfg, answer, seed="m:2", fmt=CHAMPIONS)
    assert "Garchomp @ Leftovers" in one["team"]  # the first valid holder keeps its item
    assert any(c.startswith("Kingambit: item Leftovers replaced") for c in one["changes"])
    assert one["replaced"] == 4 and one["problems"] == []  # Mewtwo, and three empty slots
    assert [c for c in one["changes"] if "filled" in c] != [c for c in two["changes"] if "filled" in c]


def test_a_legal_last_team_block_passes_whatever_came_before_it(monkeypatch):
    two = ("I will answer inside <team>...</team>.\n<team>\n" + team(SIX[:2]) + "\n</team>\n<team>\n" + team(SIX)
           + "\n</team>")
    record, model = _draft(monkeypatch, [(PICKS, "stop"), (two, "stop")], validate=lambda text: [])
    assert len(record["attempts"]) == 1 and record["attempts"][0]["problems"] == [] and record["playable"]

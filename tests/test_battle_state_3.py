"""Battle state 3 (c5): the plainly stated prompt, notes as the model's memory, the cache-friendly order."""

from rotomarena.llm.client import parse_decision
from rotomarena.llm.prompts import format_battle_state, system_prompt_for, user_template_for

from .mocks import MockBattle

CHAMPIONS = "gen9championsrotomarenabssregmb"


def test_the_c5_system_prompt_states_the_task_and_the_answer_format():
    prompt = system_prompt_for(CHAMPIONS, pick=3, attempts=2, state=3)
    assert "singles" in prompt and "level 50" in prompt and "[MEGA]" in prompt
    assert "ANSWER IN EXACTLY THIS FORM" in prompt and "<notes>" in prompt
    assert "grandmaster" not in prompt  # no persona
    assert "<notes>" in user_template_for(3) and "<notes>" not in user_template_for(2)
    # earlier versions keep their prompt exactly
    assert "grandmaster" in system_prompt_for(CHAMPIONS, pick=3, attempts=2, state=2)


def test_notes_are_read_as_the_thought():
    decision = parse_decision("<notes>Plan: sweep with Garchomp.</notes>\n<decision>MOVE: earthquake</decision>")
    assert decision.reasoning == "Plan: sweep with Garchomp." and decision.target == "earthquake"


def test_the_state_goes_from_what_never_changes_to_this_turn_and_shows_the_latest_notes():
    battle = MockBattle()
    battle._replay_data = [["", "turn", "1"], ["", "move", "p1a: Great Tusk", "Earthquake", "p2a: Heatran"]]
    battle.player_role = "p1"
    battle.teampreview_opponent_team = []
    notes = {0: "lead plan", 1: "turn one", 2: "turn two", 3: "turn three"}
    state = format_battle_state(battle, None, None, 3, notes, notes_shown=3)
    order = [state.index(h) for h in ("YOUR POKÉMON IN THIS BATTLE", "BATTLE LOG", "YOUR NOTES FROM EARLIER TURNS",
                                      "YOUR POKÉMON NOW", "LEGAL ACTIONS THIS TURN")]
    assert order == sorted(order)
    assert "turn one" in state and "turn three" in state and "lead plan" not in state  # the latest 3


def test_an_evasion_or_accuracy_boost_is_named_not_a_crash():
    from rotomarena.llm.prompts import _own_now_line
    from .mocks import create_test_pokemon

    mon = create_test_pokemon("garchomp", moves=["earthquake"])
    mon._boosts.update({"evasion": -1, "accuracy": 1, "atk": 2})
    line = _own_now_line(mon, "gen9championsrotomarenabssregmb", True)
    assert "Atk +2" in line and "Evasion -1" in line and "Accuracy +1" in line


def test_a_mirror_game_tells_the_player_whose_draft_both_sides_hold_and_shows_all_six():
    battle = MockBattle()
    battle._replay_data = []
    battle.player_role = "p1"
    battle.teampreview_opponent_team = []
    bot = format_battle_state(battle, None, 3, 3, {}, mirror={"opponent": "bot", "draft": "yours"})
    assert "Your opponent is a scripted bot, not a language model" in bot and "your own draft" in bot
    assert "brings its own choice of 3" in bot and "The six both sides hold (as built):" in bot
    model = format_battle_state(battle, None, 3, 3, {}, mirror={"opponent": "model", "draft": "theirs"})
    assert "another player holding the same six Pokémon as you, your opponent's draft" in model
    import re
    assert not re.search(r"\bbot\b", model.split("OPPONENT'S TEAM AT TEAM PREVIEW:")[1].split("BATTLE LOG")[0])
    plain = format_battle_state(battle, None, 3, 3, {})
    assert "same six" not in plain and "both sides hold" not in plain  # an own-team game: nothing


def test_the_runner_marks_a_game_as_a_mirror_only_when_it_is_one():
    import asyncio
    from types import SimpleNamespace
    from rotomarena.matchmaker.runner import MatchRunner

    runner = MatchRunner()

    async def fake_battle(challenger, opponent, teams, game, match_kind=None):
        return None

    runner.run_single_battle = fake_battle
    team = SimpleNamespace(name="t", draft_owner="llm", to_showdown_packed=lambda: "t")
    llm = SimpleNamespace(agent_name="L", identity=SimpleNamespace(config_id="llm", agent_type="direct_llm"),
                          update_team=lambda t: None, mirror=None)
    bot = SimpleNamespace(agent_name="B", identity=SimpleNamespace(config_id="bot", agent_type="random"),
                          update_team=lambda t: None, mirror=None)
    asyncio.run(runner.run_game(llm, bot, team, team, 0, own_teams=True, match_kind="mirror"))
    assert llm.mirror == {"opponent": "bot", "draft": "yours"} and bot.mirror == {"opponent": "model", "draft": "theirs"}
    asyncio.run(runner.run_game(llm, bot, team, team, 0, own_teams=True, match_kind="own_team"))
    assert llm.mirror is None and bot.mirror is None

"""Tests for Agent implementations and decision handling."""

import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock
from rotomarena.agents.heuristic import MaxDamagePlayer, HeuristicPlayer
from rotomarena.agents.direct_llm import DirectLLMPlayer
from rotomarena.llm.client import LLMClient, ProviderLimitError
from rotomarena.llm.schemas import ActionDecision, LLMUsageMetrics
from rotomarena.telemetry.breadcrumbs import BreadcrumbsRecorder
from .mocks import MockBattle


@pytest.mark.asyncio
async def test_heuristic_player_choice():
    player = HeuristicPlayer(player_name="TestHeuristic", start_listening=False)
    battle = MockBattle()
    order = await player.choose_move(battle)
    assert order is not None
    # Great Tusk against Heatran should select Earthquake
    assert "earthquake" in str(order.message).lower()


@pytest.mark.asyncio
async def test_max_damage_player_choice():
    player = MaxDamagePlayer(player_name="TestMaxDmg", start_listening=False)
    battle = MockBattle()
    order = await player.choose_move(battle)
    assert order is not None
    assert "earthquake" in str(order.message).lower()


def _llm_player(decision=None, side_effect=None):
    mock_llm = MagicMock(spec=LLMClient)
    mock_llm.generate_cot_decision = AsyncMock(return_value=decision, side_effect=side_effect)
    player = DirectLLMPlayer(player_name="TestLLM", llm_client=mock_llm, start_listening=False)
    recorder = BreadcrumbsRecorder("test_match")
    player.set_recorder(recorder)
    return player, recorder


@pytest.mark.asyncio
async def test_direct_llm_plays_a_legal_move():
    player, recorder = _llm_player(
        ActionDecision(
            action_type="MOVE",
            target="earthquake",
            reasoning="Earthquake hits 4x super effective against Heatran.",
            metrics=LLMUsageMetrics(prompt_tokens=100, completion_tokens=50, total_tokens=150, latency_ms=120.0),
        )
    )
    order = await player._async_choose_move(MockBattle())
    assert "earthquake" in str(order.message).lower()
    crumb = recorder.breadcrumbs[-1]
    assert crumb.decision_source == "model"
    assert crumb.llm_metrics["total_tokens"] == 150


@pytest.mark.asyncio
async def test_direct_llm_switches_by_exact_species_id():
    player, recorder = _llm_player(ActionDecision(action_type="SWITCH", target="kingambit"))
    order = await player._async_choose_move(MockBattle())
    assert "kingambit" in str(order.message).lower()
    assert recorder.breadcrumbs[-1].decision_source == "model"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "decision, side_effect, source",
    [
        (ActionDecision(action_type="MOVE", target="earth"), None, "invalid"),  # no partial matches
        (ActionDecision(action_type="MOVE", target="kingambit"), None, "invalid"),  # a switch named as a move
        (ActionDecision(parse_error="missing <decision>...</decision> block", raw_response="hmm"), None, "parse_error"),
        (None, RuntimeError("LLM request failed"), "api_error"),
    ],
)
async def test_direct_llm_failures_play_the_default_move(decision, side_effect, source):
    player, recorder = _llm_player(decision, side_effect)
    battle = MockBattle()
    order = await player._async_choose_move(battle)
    assert battle.available_moves[0].id in str(order.message).lower()
    assert recorder.breadcrumbs[-1].decision_source == source


@pytest.mark.asyncio
async def test_provider_limit_puts_the_rest_of_the_game_on_autopilot():
    player, recorder = _llm_player(None, ProviderLimitError("openrouter: HTTP 402: Insufficient credits"))
    for _ in range(3):
        await player._async_choose_move(MockBattle())
    assert isinstance(player.provider_limit, ProviderLimitError)
    assert player.llm_client.generate_cot_decision.await_count == 1  # later turns don't call the API
    assert [c.decision_source for c in recorder.breadcrumbs] == ["api_error"] * 3


@pytest.mark.asyncio
async def test_hung_turn_times_out_to_the_default_move():
    mock_llm = MagicMock(spec=LLMClient)

    async def _hanging_call(*args, **kwargs):
        await asyncio.sleep(5.0)
        return ActionDecision(action_type="MOVE", target="earthquake")

    mock_llm.generate_cot_decision = _hanging_call
    player = DirectLLMPlayer(player_name="SlowLLM", llm_client=mock_llm, turn_timeout=0.1, start_listening=False)
    recorder = BreadcrumbsRecorder("test_match")
    player.set_recorder(recorder)

    order = await player.choose_move(MockBattle())
    assert hasattr(order, "message")
    assert recorder.breadcrumbs[-1].decision_source == "timeout"


@pytest.mark.asyncio
async def test_model_picks_its_lead_and_the_rest_keep_their_order():
    player, recorder = _llm_player(ActionDecision(action_type="LEAD", target="kingambit", reasoning="Kingambit walls Heatran."))
    battle = MockBattle()
    battle.teampreview_opponent_team = [battle.opponent_active_pokemon]
    assert await player.teampreview(battle) == "/team 21"
    crumb = recorder.breadcrumbs[-1]
    assert crumb.decision_source == "model" and crumb.chosen_action == "/team 21 lead=kingambit"
    prompt = player.llm_client.generate_cot_decision.call_args.kwargs["battle_state_str"]
    assert "LEAD: greattusk" in prompt and "heatran" in prompt


@pytest.mark.asyncio
async def test_bad_lead_falls_back_to_team_order():
    player, recorder = _llm_player(ActionDecision(action_type="LEAD", target="pikachu"))
    battle = MockBattle()
    assert await player.teampreview(battle) == "/team 12"
    assert recorder.breadcrumbs[-1].decision_source == "invalid"


@pytest.mark.asyncio
async def test_lead_during_a_turn_is_invalid():
    player, recorder = _llm_player(ActionDecision(action_type="LEAD", target="kingambit"))
    battle = MockBattle()
    order = await player._async_choose_move(battle)
    assert battle.available_moves[0].id in str(order.message).lower()
    assert recorder.breadcrumbs[-1].decision_source == "invalid"


@pytest.mark.asyncio
async def test_team_member_named_with_the_wrong_keyword_still_leads():
    player, recorder = _llm_player(ActionDecision(action_type="MOVE", target="kingambit"))
    assert await player.teampreview(MockBattle()) == "/team 21"
    assert recorder.breadcrumbs[-1].decision_source == "model"


def test_a_bring_n_format_sends_only_the_chosen_pokemon_in_order():
    from types import SimpleNamespace

    from rotomarena.agents.base import BaseBenchmarkPlayer

    battle = SimpleNamespace(team={f"p1: Mon{i}": SimpleNamespace(species=f"mon{i}") for i in range(6)}, battle_tag="b-1")
    bring3 = SimpleNamespace(pick=3, brought={})
    assert BaseBenchmarkPlayer.bring_order(bring3, battle, [5, 2, 3]) == "/team 634"
    assert bring3.brought["b-1"] == ["mon5", "mon2", "mon3"]  # the player keeps what it brought, for the bench
    assert BaseBenchmarkPlayer.bring_order(bring3, battle, [4]) == "/team 512"  # missing picks follow the team order
    assert BaseBenchmarkPlayer.bring_order(SimpleNamespace(pick=None, brought={}), battle, [2]) == "/team 312456"


def test_the_battle_prompt_names_the_format_and_keeps_gen9ou_unchanged():
    from rotomarena.llm.prompts import SYSTEM_PROMPT_DIRECT_COT, system_prompt_for

    assert system_prompt_for("gen9ou") is SYSTEM_PROMPT_DIRECT_COT
    champions = system_prompt_for("gen9championsrotomarenarandombss", pick=3)
    assert "Pokémon Champions singles" in champions and "BRING: <3 species" in champions and "Gen 9 OU" not in champions



def test_the_bench_and_the_opponents_still_to_come_follow_what_was_brought():
    from types import SimpleNamespace

    from rotomarena.llm.prompts import bench_of, unseen_line

    a, b, c, d = (SimpleNamespace(species=s) for s in ("garchomp", "gholdengo", "kingambit", "palafin"))
    battle = SimpleNamespace(team={"1": a, "2": b, "3": c, "4": d}, active_pokemon=a)
    assert bench_of(battle, ["garchomp", "gholdengo", "kingambit"]) == [b, c]  # Palafin stayed home
    assert bench_of(battle) == [b, c, d]
    preview = ["incineroar", "dragonite", "rotomwash", "scizor", "gholdengo", "primarina"]
    assert unseen_line(preview, {"incineroar"}, 3).startswith("The opponent brought 3 of the 6") and "2 more are still" in unseen_line(preview, {"incineroar"}, 3)
    assert "all have been seen" in unseen_line(preview, {"incineroar", "dragonite", "scizor"}, 3)
    assert unseen_line(preview, {"incineroar"}).startswith("Not yet seen in battle")


@pytest.mark.asyncio
async def test_a_failed_answer_gets_a_second_try_told_what_was_wrong():
    bad = ActionDecision(action_type="MOVE", target="fly", raw_response="<decision>MOVE: fly</decision>",
                         metrics=LLMUsageMetrics(prompt_tokens=100, cost_usd=0.001))
    good = ActionDecision(action_type="MOVE", target="earthquake", reasoning="Ground beats Heatran.",
                          raw_response="Ground beats Heatran.\n<decision>MOVE: earthquake</decision>",
                          metrics=LLMUsageMetrics(prompt_tokens=120, cost_usd=0.002))
    player, recorder = _llm_player(side_effect=[bad, good])
    player.answer_attempts = 2
    order = await player._async_choose_move(MockBattle())
    assert "earthquake" in str(order.message).lower()
    retry = player.llm_client.generate_cot_decision.call_args_list[1].kwargs["retry"]
    assert retry[0] == "<decision>MOVE: fly</decision>" and "'MOVE: fly' is not a legal action" in retry[1]
    crumb = recorder.breadcrumbs[-1]
    assert crumb.decision_source == "model" and crumb.attempts == 2 and crumb.first_try.startswith("'MOVE: fly'")
    assert crumb.answer == "Ground beats Heatran.\n<decision>MOVE: earthquake</decision>"  # as written, the last try
    assert crumb.llm_metrics["prompt_tokens"] == 220 and abs(crumb.llm_metrics["cost_usd"] - 0.003) < 1e-9


@pytest.mark.asyncio
async def test_with_one_try_a_failed_answer_plays_the_default_move():
    empty = ActionDecision(parse_error="missing <decision>...</decision> block", raw_response="")
    player, recorder = _llm_player(side_effect=[empty, empty])
    order = await player._async_choose_move(MockBattle())  # answer_attempts defaults to 1 (versions before c4)
    assert player.llm_client.generate_cot_decision.call_count == 1
    assert recorder.breadcrumbs[-1].decision_source == "parse_error" and recorder.breadcrumbs[-1].attempts == 1
    assert order is not None


def test_full_turn_events_say_why_a_turn_went_the_way_it_did():
    from rotomarena.llm.prompts import _format_event

    fail = ["", "-fail", "p1a: Kingambit"]
    boost = ["", "-boost", "p2a: Annihilape", "atk", "2", "[from] ability: Defiant"]
    assert _format_event(fail, "p1") is None  # versions before c4 left it out
    assert _format_event(fail, "p1", full=True) == "Your Kingambit's move failed"
    assert _format_event(boost, "p1") == "Opposing Annihilape: atk +2"
    assert _format_event(boost, "p1", full=True) == "Opposing Annihilape: atk +2 [from] ability: Defiant"
    assert _format_event(["", "cant", "p2a: Garchomp", "par"], "p1", full=True) == "Opposing Garchomp couldn't move (paralysis)"
    assert _format_event(["", "-activate", "p2a: Toxapex", "move: Protect"], "p1", full=True) == "Opposing Toxapex: Protect activated"
    assert _format_event(["", "-mega", "p1a: Garchomp", "Garchomp", "Garchompite"], "p1", full=True) == "Your Garchomp Mega Evolved"


def test_battle_state_2_shows_what_showdown_shows_a_player():
    from rotomarena.llm.prompts import format_battle_state, stat_range, system_prompt_for

    battle = MockBattle()
    battle.format, battle.can_tera, battle.can_mega_evolve = "gen9championsrotomarenabssregmb", False, False
    text = format_battle_state(battle, state=2)
    assert "Mega Evolution available: No" in text and "Terastallization" not in text
    assert "Stats at level" in text and "Base Stats" not in text
    assert "MOVE: earthquake | Ground, Physical, power 100" in text and "4x super effective on heatran" in text
    assert "Speed: your greattusk" in text
    low, high = stat_range(battle.opponent_active_pokemon, "spe")
    assert low < high
    old = MockBattle()
    assert "Terastallization available" in format_battle_state(old) and "Base Stats" in format_battle_state(old)
    prompt = system_prompt_for("gen9championsrotomarenabssregmb", 3, attempts=2, state=2)
    assert "MOVE: drainpunch" in prompt and "one more try" in prompt and "Great Tusk" not in prompt
    assert system_prompt_for("gen9championsrotomarenabssregmb", 3) != prompt  # c1-c3 keep theirs


@pytest.mark.asyncio
async def test_a_decision_model_is_not_asked_when_only_recharge_is_legal():
    from poke_env.battle import Move
    from rotomarena.agents.decision import DecisionPlayer
    from rotomarena.llm.prompts import move_priority

    client = MagicMock()
    client.choose = AsyncMock()
    player = DecisionPlayer(client, player_name="TestDecision", start_listening=False, battle_state=3)
    recorder = BreadcrumbsRecorder("test_match")
    player.set_recorder(recorder)
    battle = MockBattle()
    battle.can_tera = False
    battle.available_moves = [Move("recharge", gen=9)]  # after Hyper Beam; it has no priority in the dex
    battle.available_switches = []
    order = await player.choose_move(battle)
    assert "recharge" in str(order.message).lower() or "move 1" in str(order.message).lower()
    client.choose.assert_not_called()
    assert recorder.breadcrumbs[-1].decision_source == "forced"
    assert move_priority(Move("recharge", gen=9)) == 0 and move_priority(Move("quickattack", gen=9)) == 1


@pytest.mark.asyncio
async def test_each_try_is_recorded_and_a_cut_off_failure_is_a_length_turn():
    cut = ActionDecision(parse_error="answer cut off at the 8192-token budget (missing <decision>...</decision> block)",
                         raw_response="<thought>Long", metrics=LLMUsageMetrics(
                             completion_tokens=8192, finish_reason="length", upstream="A", served_model="m-1"))
    player, recorder = _llm_player(side_effect=[cut, cut])
    player.answer_attempts = 2
    await player._async_choose_move(MockBattle())
    crumb = recorder.breadcrumbs[-1]
    assert crumb.decision_source == "length" and crumb.attempts == 2
    assert [a["finish_reason"] for a in crumb.attempt_metrics] == ["length", "length"]
    assert all(a["problem"].startswith("answer cut off") and a["served_model"] == "m-1" for a in crumb.attempt_metrics)


@pytest.mark.asyncio
async def test_a_second_try_that_succeeds_keeps_the_first_tries_record():
    bad = ActionDecision(action_type="MOVE", target="fly", raw_response="<decision>MOVE: fly</decision>",
                         metrics=LLMUsageMetrics(finish_reason="stop", upstream="A"))
    good = ActionDecision(action_type="MOVE", target="earthquake", raw_response="<decision>MOVE: earthquake</decision>",
                          metrics=LLMUsageMetrics(finish_reason="stop", upstream="B"))
    player, recorder = _llm_player(side_effect=[bad, good])
    player.answer_attempts = 2
    await player._async_choose_move(MockBattle())
    crumb = recorder.breadcrumbs[-1]
    assert crumb.decision_source == "model"
    assert [(a["upstream"], a["problem"] is None) for a in crumb.attempt_metrics] == [("A", False), ("B", True)]


@pytest.mark.asyncio
async def test_an_api_error_on_the_second_try_keeps_the_first_tries_record():
    bad = ActionDecision(action_type="MOVE", target="fly", raw_response="<decision>MOVE: fly</decision>",
                         metrics=LLMUsageMetrics(finish_reason="stop", upstream="A"))
    player, recorder = _llm_player(side_effect=[bad, RuntimeError("upstream 502")])
    player.answer_attempts = 2
    await player._async_choose_move(MockBattle())
    crumb = recorder.breadcrumbs[-1]
    assert crumb.decision_source == "api_error" and [a["upstream"] for a in crumb.attempt_metrics] == ["A"]


@pytest.mark.asyncio
async def test_a_turn_past_the_context_is_infrastructure_not_a_fault():
    """WS 2.3: a model is never charged for the harness's context limit, refused (HTTP 400) or cut at its end."""
    from rotomarena.llm.client import ContextExceeded
    from rotomarena.results import INFRA_SOURCES, MODEL_SOURCES

    player, recorder = _llm_player(None, ContextExceeded("the prompt outgrew the server's context"))
    await player._async_choose_move(MockBattle())
    cut = ActionDecision(parse_error="missing <decision>...</decision> block", raw_response="thinking",
                         metrics=LLMUsageMetrics(prompt_tokens=1230, completion_tokens=818, finish_reason="context"))
    player2, recorder2 = _llm_player(cut)
    await player2._async_choose_move(MockBattle())
    assert player2.llm_client.generate_cot_decision.await_count == 1  # no second try: the same prompt would be cut too
    for crumb in (recorder.breadcrumbs[-1], recorder2.breadcrumbs[-1]):
        assert crumb.decision_source == "context"
    assert "context" in INFRA_SOURCES and "context" not in MODEL_SOURCES


@pytest.mark.asyncio
async def test_every_request_of_a_game_carries_the_player_s_session():
    player, recorder = _llm_player(ActionDecision(action_type="MOVE", target="earthquake"))
    battle = MockBattle()
    await player._async_choose_move(battle)
    assert player.llm_client.generate_cot_decision.await_args.kwargs["session_id"] == f"{battle.battle_tag}:{player.username}"

import asyncio

from rotomarena.config import AgentConfig, AppConfig
from rotomarena.llm.decisions import MAX_OPTIONS, DecisionClient, Question, Usage, _chunks


def _client(answer_for, **agent):
    """A client whose requests are answered by answer_for(question) -> chosen option; records each request."""
    client = DecisionClient.for_agent(AgentConfig(name="jev", type="decision", model="typesafe/jev-1.13", **agent),
                                      AppConfig())
    sent = []

    async def post(state, questions):
        sent.append(questions)
        answers = {}
        for name, q in questions.items():
            pick = answer_for(q)
            answers[name] = {"type": "choice", "choice": pick,
                             "probabilities": {k: (1.0 if k == pick else 0.0) for k in q["criteria"]}}
        return answers, Usage(requests=1, input_tokens=100, cost_usd=0.001)

    client._post = post
    return client, sent


def test_the_decisions_endpoint_sits_next_to_the_openai_one():
    client, _ = _client(lambda q: None)
    assert client.url == "https://openrouter.ai/api/alpha/decisions"


def test_a_local_decision_model_gets_its_port_and_its_settings():
    client, sent = _client(lambda q: sorted(q["criteria"])[0], provider="local", port=8091,
                           decision_request={"model": "multilingual", "max_len": 8192}, decision_max_options=24)
    assert client.url == "http://127.0.0.1:8091/v1/systemone" and client.api_key is None
    assert client.extra == {"model": "multilingual", "max_len": 8192}
    asyncio.run(client.choose("state", {"pick": Question("Which?", {f"mon{i}": "" for i in range(100)})}))
    assert len(sent[0]) == 5 and all(len(q["criteria"]) <= 24 for q in sent[0].values())


def test_long_option_lists_are_split_then_decided_in_a_final():
    assert [len(c) for c in _chunks({str(i): "" for i in range(826)})] == [207, 207, 207, 205]
    options = {f"mon{i}": f"mon{i}" for i in range(600)}
    client, sent = _client(lambda q: "mon450" if "mon450" in q["criteria"] else sorted(q["criteria"])[0])
    answers, usage = asyncio.run(client.choose("state", {"pick": Question("Which?", options),
                                                         "small": Question("Which?", {"a": "", "b": ""})}))
    assert answers["pick"].choice == "mon450" and answers["small"].choice == "a"
    assert len(sent) == 2 and len(sent[0]) == 4  # three chunks and the small question, then the final
    assert all(len(q["criteria"]) <= MAX_OPTIONS for q in sent[0].values())
    assert usage.requests == 2 and abs(usage.cost_usd - 0.002) < 1e-9


def test_turn_options_are_the_legal_actions_an_llm_sees():
    from types import SimpleNamespace

    from rotomarena.agents.decision import turn_options

    move = SimpleNamespace(id="earthquake")
    mon = SimpleNamespace(species="corviknight")
    battle = SimpleNamespace(available_moves=[move], available_switches=[mon], can_tera=True, can_mega_evolve=False)
    assert list(turn_options(battle)) == ["MOVE: earthquake", "MOVE: earthquake [TERA]", "SWITCH: corviknight"]
    assert turn_options(battle)["MOVE: earthquake [TERA]"] == (move, "tera")
    champions = SimpleNamespace(available_moves=[move], available_switches=[], can_tera=False, can_mega_evolve=True)
    assert turn_options(champions)["MOVE: earthquake [MEGA]"] == (move, "mega")


def test_a_question_with_one_option_is_not_sent():
    client, sent = _client(lambda q: sorted(q["criteria"])[0])
    answers, usage = asyncio.run(client.choose("state", {"ability": Question("Which?", {"Good as Gold": ""})}))
    assert answers["ability"].choice == "Good as Gold" and sent == [] and usage.requests == 0



def test_a_local_decision_model_loads_its_server_before_asking(monkeypatch):
    # Drex next to Ling 3.0 Tiny: the pair doesn't fit the GPU, so whichever model's turn it is gets loaded.
    # The decision client skipped that, and every one of Drex's requests was refused (15 void games in c4).
    from rotomarena import local_servers

    loaded, asked = [], []

    async def ensure_loaded(port):
        loaded.append(port)

    async def request(self, body, headers):
        asked.append(loaded[:])
        return {"answers": {"move": {"choice": "a", "probabilities": {"a": 1.0}}}}, 200

    monkeypatch.setattr(local_servers, "ensure_loaded", ensure_loaded)
    monkeypatch.setattr(DecisionClient, "_request", request)
    agent = AgentConfig(name="drex", type="decision", provider="local", model="drex-v1.5", port=8090)
    client = DecisionClient.for_agent(agent, AppConfig())
    asyncio.run(client._post({}, {"move": {"options": {"a": "x"}}}))
    assert asked == [[8090]]  # loaded first, then asked


def test_a_decision_records_the_model_asked_for_the_one_served_and_each_request():
    from rotomarena.llm.decisions import Usage

    a = Usage(requests=1, input_tokens=100, model="vendor/decider", served_model="vendor/decider-2026-11",
              records=[{"served_model": "vendor/decider-2026-11", "problem": None}])
    b = Usage(requests=1, input_tokens=50, model="vendor/decider", served_model="vendor/decider-2026-11",
              records=[{"served_model": "vendor/decider-2026-11", "problem": None}])
    a.add(b)
    m = a.metrics("openrouter")
    assert m.model == "vendor/decider" and m.served_model == "vendor/decider-2026-11" and m.prompt_tokens == 150
    assert len(a.records) == 2  # a chunked question's two requests, each its own record


def _answering(monkeypatch, data, status=200):
    async def request(self, body, headers):
        return data, status

    monkeypatch.setattr(DecisionClient, "_request", request)


ANSWER = {"answers": {"move": {"choice": "a", "probabilities": {"a": 1.0}}}}


def test_a_state_cut_or_refused_for_its_length_is_the_harness_s_limit(monkeypatch):
    """WS 2.3: Laya says what it cut (usage.truncated); its server refuses a huge state (413); llama.cpp (Drex) one past
    its context (400); an API that says nothing is judged by its input against the documented limit."""
    import pytest

    from rotomarena.llm.client import ContextExceeded

    laya = DecisionClient("http://x", None, "laya", "local", input_limit=8192)
    cases = [
        ({**ANSWER, "usage": {"input_tokens": 8192, "state_tokens": 10893, "state_tokens_dropped": 2719, "truncated": True}}, 200, laya),
        ({"detail": "state too large (51399 > 50000 chars)"}, 413, laya),
        ({"error": {"message": "request (21000 tokens) exceeds the available context size (20480 tokens)",
                    "type": "exceed_context_size_error"}}, 400, DecisionClient("http://x", None, "drex-v1.5", "local",
                                                                              input_limit=20480)),
        ({**ANSWER, "usage": {"input_tokens": 32768}}, 200, DecisionClient("http://x", "k", "microsoft/decision-1",
                                                                           input_limit=32768)),
    ]
    for data, status, client in cases:
        _answering(monkeypatch, data, status)
        with pytest.raises(ContextExceeded):
            asyncio.run(client._post("state", {"move": {"options": {"a": "x"}}}))
    # Laya scanning a long head in several windows reads more than max_len, cutting nothing: that is no limit reached
    _answering(monkeypatch, {**ANSWER, "usage": {"input_tokens": 11158, "state_tokens": 900, "state_tokens_dropped": 0,
                                                 "truncated": False}})
    answers, used = asyncio.run(laya._post("state", {"move": {"options": {"a": "x"}}}))
    assert used.records[0]["problem"] is None and used.records[0]["input_limit"] == 8192


def test_a_decision_model_past_its_input_plays_an_infrastructure_turn(monkeypatch):
    from unittest.mock import MagicMock

    from rotomarena.agents.decision import DecisionPlayer
    from rotomarena.llm.client import ContextExceeded
    from rotomarena.telemetry.breadcrumbs import BreadcrumbsRecorder
    from .mocks import MockBattle

    client = MagicMock(spec=DecisionClient)
    client.provider_name = "local"

    async def choose(*a, **kw):
        error = ContextExceeded("laya: the state was cut to fit the model's input")
        error.records = [{"problem": "the state was cut to fit the model's input", "state_tokens_dropped": 12}]
        raise error

    client.choose = choose
    player = DecisionPlayer(client=client, player_name="Laya", start_listening=False)
    recorder = BreadcrumbsRecorder("m")
    player.set_recorder(recorder)
    asyncio.run(player._async_choose_move(MockBattle()))
    crumb = recorder.breadcrumbs[-1]
    assert crumb.decision_source == "context" and crumb.attempt_metrics[0]["state_tokens_dropped"] == 12

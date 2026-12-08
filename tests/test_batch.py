"""OpenRouter Batch API queue: requests of games playing at once share a batch; each gets its own answer and share
of the cost."""

import asyncio

import pytest

from rotomarena.llm import batch as batch_mod
from rotomarena.llm.batch import BatchFailed, BatchQueue


def _completion(text, prompt=1000, completion=200):
    return {"id": "gen", "object": "chat.completion", "created": 0, "model": "m", "service_tier": "batch",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion}}


def test_requests_share_a_batch_and_get_their_own_answers(monkeypatch):
    sent = []

    async def run(self, payload):
        sent.append(payload)
        return {"status": "completed", "usage": {"cost": 0.03},
                "results": [{"custom_id": r["custom_id"], "response": {"status_code": 200,
                             "body": _completion(r["body"]["messages"][0]["content"].upper())}}
                            for r in payload["requests"]][:2]}  # the third goes unanswered

    monkeypatch.setattr(BatchQueue, "_run", run)
    monkeypatch.setattr(batch_mod.pricing, "list_cost", lambda model, p, c, *rest: p * 1e-6 + c * 5e-6)
    queue = BatchQueue("key", flush_seconds=0.01)

    async def ask(text):
        return await queue.submit({"model": "anthropic/claude-sonnet-5.5", "messages": [{"role": "user", "content": text}],
                                   "temperature": 0.7,
                                   "extra_body": {"reasoning": {"effort": "medium"}, "provider": {"only": ["Anthropic"]}}})

    async def main():
        return await asyncio.gather(ask("one"), ask("two"), ask("three"), return_exceptions=True)

    one, two, three = asyncio.run(main())
    assert len(sent) == 1 and len(sent[0]["requests"]) == 3  # one batch for the three
    assert list(sent[0])[:4] == ["endpoint", "model", "provider", "completion_window"]  # before requests
    assert sent[0]["requests"][0]["body"]["reasoning"] == {"effort": "medium"}
    assert "temperature" not in sent[0]["requests"][0]["body"]  # Claude thinks only without it in a batch
    assert one.choices[0].message.content == "ONE" and two.choices[0].message.content == "TWO"
    assert abs(one.usage.model_extra["cost"] - 0.015) < 1e-9  # half the batch's cost each, by tokens
    assert isinstance(three, BatchFailed)


def test_a_failed_batch_fails_the_model_s_waiting_and_later_turns_at_once(monkeypatch):
    """The circuit breaker: one batch ends expired, so a batch of the same model still waiting fails now, and a turn
    asked afterwards fails without a batch being sent."""
    sent = []
    release = asyncio.Event()

    async def run(self, payload):
        sent.append(payload.get("provider"))
        if payload.get("provider"):  # the slow batch: would wait for hours
            await release.wait()
            return {"status": "completed", "results": []}
        return {"status": "expired", "results": []}

    monkeypatch.setattr(BatchQueue, "_run", run)
    queue = BatchQueue("key", flush_seconds=0.01, log=lambda m: None)

    def ask(provider=None):
        extra = {"provider": {"only": [provider]}} if provider else {}
        return queue.submit({"model": "openai/gpt-6.1-sol", "messages": [{"role": "user", "content": "x"}],
                             "extra_body": extra})

    async def main():
        slow = asyncio.create_task(ask("OpenAI"))
        await asyncio.sleep(0.05)
        expired = await asyncio.gather(ask(), return_exceptions=True)
        # the slow batch's turn failed with the breaker, before its batch came back
        done, _ = await asyncio.wait({slow}, timeout=1)
        later = await asyncio.gather(ask(), return_exceptions=True)
        release.set()
        return expired[0], slow, done, later[0]

    expired, slow, done, later = asyncio.run(main())
    assert isinstance(expired, BatchFailed)
    assert slow in done and isinstance(slow.exception(), BatchFailed) and "down" in str(slow.exception())
    assert isinstance(later, BatchFailed) and "down" in str(later) and len(sent) == 2  # no third batch sent


def test_the_batch_endpoint_erring_twice_running_takes_batching_down(monkeypatch):
    posts = []

    class Response:
        status = 502

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def json(self, content_type=None):
            return {"error": "bad gateway"}

    class Session:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def post(self, *a, **kw):
            posts.append(1)
            return Response()

    monkeypatch.setattr(batch_mod.aiohttp, "ClientSession", Session)
    queue = BatchQueue("key", flush_seconds=0.01, log=lambda m: None)

    async def ask():
        return await queue.submit({"model": "openai/gpt-6.2-sol", "messages": [{"role": "user", "content": "x"}]})

    async def main():
        return [(await asyncio.gather(ask(), return_exceptions=True))[0] for _ in range(3)]

    first, second, third = asyncio.run(main())
    assert all(isinstance(e, BatchFailed) for e in (first, second, third))
    assert "down" not in str(first) and "twice running" in str(second) and "down" in str(third)
    assert len(posts) == 2  # the third turn failed without a batch being sent

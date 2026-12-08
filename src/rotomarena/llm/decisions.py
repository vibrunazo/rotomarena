"""Decision models ("System One"): instead of writing text, they answer typed questions about a state with a
probability for every option (OpenRouter's Decisions API, POST /api/alpha/decisions). RotomArena only asks Choice
questions: which action this turn, which Pokémon, item or move."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import aiohttp

from rotomarena.config import AgentConfig, AppConfig
from rotomarena import local_servers
from rotomarena.llm.client import (
    _RATE_LIMIT_WAITS, ContextExceeded, ProviderLimitError, _is_quota, _local_gate, is_context_error,
)
from rotomarena.llm.schemas import LLMUsageMetrics

MAX_OPTIONS = 255  # per Choice question
DECISIONS_PATH = "/api/alpha/decisions"
LOCAL_DECISIONS_PATH = "/v1/systemone"


@dataclass
class Choice:
    """One answered Choice question: the pick and the probability of every option."""

    choice: str
    probabilities: Dict[str, float]
    confidence: Optional[float] = None

    def summary(self, top: int = 3) -> str:
        """'71% MOVE: earthquake, 18% SWITCH: Corviknight, 6% ...' (the top options)."""
        best = sorted(self.probabilities.items(), key=lambda kv: kv[1], reverse=True)[:top]
        return ", ".join(f"{p * 100:.0f}% {k}" for k, p in best)


@dataclass
class Usage:
    requests: int = 0
    input_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    model: str = ""  # the model id requested
    served_model: str = ""  # the model id the answer names
    # Each request's own record (a decision whose question was chunked takes two): the breadcrumb's attempt_metrics
    records: List[Dict[str, Any]] = field(default_factory=list)

    def add(self, other: "Usage") -> None:
        self.requests += other.requests
        self.input_tokens += other.input_tokens
        self.cost_usd += other.cost_usd
        self.latency_ms += other.latency_ms
        self.model = other.model or self.model
        self.served_model = other.served_model or self.served_model
        self.records += other.records

    def metrics(self, provider: str) -> LLMUsageMetrics:
        return LLMUsageMetrics(prompt_tokens=self.input_tokens, total_tokens=self.input_tokens,
                               latency_ms=self.latency_ms, finish_reason="decision", cost_usd=self.cost_usd,
                               model=self.model, served_model=self.served_model, provider=provider)


@dataclass
class Question:
    instructions: str
    options: Dict[str, str]  # {option key: what it means}


@dataclass
class _Plan:
    """A question split into chunks of at most MAX_OPTIONS (asked side by side), then a final among their picks."""

    question: Question
    chunks: List[Dict[str, str]] = field(default_factory=list)


class DecisionClient:
    """Asks a decision model Choice questions: through OpenRouter's Decisions API, or a local server's
    POST /v1/systemone (the same request; Drex and Laya serve it)."""

    def __init__(self, url: str, api_key: Optional[str], model: str, provider_name: str = "openrouter",
                 extra: Optional[Dict[str, Any]] = None, max_options: int = MAX_OPTIONS, port: Optional[int] = None,
                 input_limit: Optional[int] = None):
        self.url = url
        # The most input the model takes as the harness serves it (Laya's max_len, a llama.cpp slot's context, the
        # provider's documented context length): recorded with every decision, and a request reaching it counts as
        # the harness's limit (ContextExceeded), never as the model's answer. None when unknown.
        self.input_limit = input_limit
        self.port = port  # a local server's: its requests take the GPU's turn and, when swapping, load it first
        self.api_key = api_key
        self.model = model
        self.provider_name = provider_name
        self.extra = extra or {}  # sent with every request (a local server's settings)
        self.max_options = max_options

    @classmethod
    def for_agent(cls, agent: AgentConfig, app_cfg: AppConfig) -> "DecisionClient":
        provider = agent.provider or "openrouter"
        if agent.port:  # a local server (gen llm serve) on its own port
            url, api_key = f"http://127.0.0.1:{agent.port}{LOCAL_DECISIONS_PATH}", None
        else:
            root = app_cfg.providers[provider].base_url.rstrip("/")
            url = (root[: -len("/api/v1")] if root.endswith("/api/v1") else root) + DECISIONS_PATH
            api_key = app_cfg.providers[provider].get_api_key()
        if agent.port:
            limit = (agent.decision_request.get("max_len")  # Laya: it reports what it cut (usage.truncated)
                     or local_servers.serve_settings(app_cfg, agent)["ctx"])  # Drex on llama.cpp: refuses past it
        else:
            limit = documented_input_limit(agent.model or "", app_cfg.providers[provider].base_url)
        return cls(url, api_key, agent.model, provider, agent.decision_request,
                   agent.decision_max_options or MAX_OPTIONS, port=agent.port, input_limit=limit)

    async def _request(self, body: Dict[str, Any], headers: Dict[str, str]) -> Tuple[Any, int]:
        async with aiohttp.ClientSession() as session:
            async with session.post(self.url, json=body, headers=headers, timeout=aiohttp.ClientTimeout(total=120)) as r:
                return await r.json(content_type=None), r.status

    async def _post(self, state: Any, questions: Dict[str, Dict[str, Any]]) -> Tuple[Dict[str, Any], Usage]:
        body = {"model": self.model, **self.extra, "state": state, "questions": questions}
        headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {})}
        waits = list(_RATE_LIMIT_WAITS)
        errors = 0
        while True:
            start = time.perf_counter()
            try:
                if self.port:
                    # As the LLM client does: one local model generates at a time, and a pair that doesn't fit the
                    # GPU together loads whichever model's turn it is. Without this, Drex's server was never
                    # loaded next to Ling 3.0 Tiny: every request refused, 15 of c4's games void (11 Oct).
                    async with _local_gate().use(self.port):
                        await local_servers.ensure_loaded(self.port)
                        start = time.perf_counter()  # latency excludes the wait and the load
                        data, status = await self._request(body, headers)
                else:
                    data, status = await self._request(body, headers)
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                if self.port:
                    local_servers.forget(self.port)  # reload it next time instead of assuming it is up
                errors += 1
                if errors >= 3:
                    raise RuntimeError(f"decision request failed after 3 attempts: {e}") from e
                await asyncio.sleep(2 * errors)
                continue
            message = str((data or {}).get("error") or data)[:500] if status != 200 else ""
            if status == 413 or (status == 400 and is_context_error(message)):  # Laya's server refuses a state over its
                # size limit (413, "state too large"); llama.cpp (Drex) one past its context (400)
                raise ContextExceeded(f"{self.model}: the state outgrew the server's context: {message[:300]}")
            if status == 402 or (status == 429 and _is_quota(message)):
                raise ProviderLimitError(f"{status}: {message}")
            if status == 429:
                if not waits:
                    raise ProviderLimitError(f"rate limited for minutes: {message}")
                await asyncio.sleep(waits.pop(0))
                continue
            if status >= 500 or "answers" not in (data or {}):
                errors += 1
                if errors >= 3:
                    raise RuntimeError(f"decision request failed ({status}): {message or str(data)[:500]}")
                await asyncio.sleep(2 * errors)
                continue
            if os.environ.get("ROTOMARENA_DECISION_LOG"):  # opt-in: every request and answer (Laya's lessons)
                with open(os.environ["ROTOMARENA_DECISION_LOG"], "a", encoding="utf-8") as log:
                    log.write(json.dumps({"model": self.model, "state": state, "questions": questions,
                                          "answers": data["answers"]}, ensure_ascii=False) + "\n")
            usage = data.get("usage") or {}
            used = Usage(requests=1, input_tokens=int(usage.get("input_tokens") or 0),
                         cost_usd=float(usage.get("cost") or 0.0), latency_ms=(time.perf_counter() - start) * 1000,
                         model=self.model, served_model=str(data.get("model") or ""))
            # Laya cuts a state past its max_len and says so; an API that says nothing is judged by its input
            # against the documented limit (a state reaching it may have been cut without a word)
            truncated = int(usage.get("truncated") or 0)
            dropped = int(usage.get("state_tokens_dropped") or 0)
            # (Laya's input_tokens add up the windows it scanned, so its own report is the one that counts)
            reports = "truncated" in usage or "state_tokens_dropped" in usage
            at_limit = bool(not reports and self.input_limit and used.input_tokens >= self.input_limit)
            problem = ("the state was cut to fit the model's input" if truncated or dropped else
                       "the input reached the model's documented limit" if at_limit else None)
            used.records = [{"prompt_tokens": used.input_tokens, "cost_usd": used.cost_usd,
                             "latency_ms": used.latency_ms, "finish_reason": "context" if problem else "decision",
                             "model": self.model, "served_model": used.served_model,
                             "upstream": str(data.get("provider") or ""), "provider": self.provider_name,
                             "input_limit": self.input_limit, "truncated": truncated, "state_tokens_dropped": dropped,
                             "problem": problem}]
            if problem:
                error = ContextExceeded(f"{self.model}: {problem} ({used.input_tokens} tokens read, limit "
                                        f"{self.input_limit}, {dropped} dropped)")
                error.records = used.records
                raise error
            return data["answers"], used

    async def choose(self, state: Any, questions: Dict[str, Question],
                     shuffle: Optional[str] = None) -> Tuple[Dict[str, Choice], Usage]:
        """Answers every question (independent of each other) in one request, or two when a question has more
        than max_options options: its chunks are asked side by side, then a final among the chunks' picks.
        A question with one option has nothing to decide (and OpenAI's endpoint refuses it): it is answered here.
        `shuffle`: a seed; each question's options are put in an order fixed by it (a hash of the seed, the question
        and the option) before chunking, so which options share a chunk doesn't follow the list's alphabet."""
        if shuffle is not None:
            questions = {name: Question(q.instructions, dict(sorted(
                q.options.items(), key=lambda kv: hashlib.sha256(f"{shuffle}:{name}:{kv[0]}".encode()).hexdigest())))
                for name, q in questions.items()}
        out: Dict[str, Choice] = {name: Choice(next(iter(q.options)), {next(iter(q.options)): 1.0}, 1.0)
                                  for name, q in questions.items() if len(q.options) == 1}
        plans = {name: _Plan(q, _chunks(q.options, self.max_options)) for name, q in questions.items() if name not in out}
        if not plans:
            return out, Usage()
        first: Dict[str, Dict[str, Any]] = {}
        for name, plan in plans.items():
            for i, chunk in enumerate(plan.chunks):
                key = name if len(plan.chunks) == 1 else f"{name}__part{i + 1}"
                first[key] = _choice_question(plan.question.instructions, chunk)
        answers, usage = await self._post(state, first)

        finals: Dict[str, Dict[str, Any]] = {}
        for name, plan in plans.items():
            if len(plan.chunks) == 1:
                out[name] = _parse(answers[name], plan.question.options)
            else:
                picks = [_parse(answers[f"{name}__part{i + 1}"], chunk).choice for i, chunk in enumerate(plan.chunks)]
                finals[name] = _choice_question(plan.question.instructions,
                                                {k: plan.question.options[k] for k in picks})
        if finals:
            answers, more = await self._post(state, finals)
            usage.add(more)
            for name in finals:
                out[name] = _parse(answers[name], {k: "" for k in finals[name]["criteria"]})
        return out, usage


_LIMITS: Dict[str, Optional[int]] = {}


def documented_input_limit(model: str, base_url: str) -> Optional[int]:
    """The smallest context length OpenRouter documents across the model's endpoints (/models/<id>/endpoints),
    fetched once per process; None when it can't be read."""
    if model not in _LIMITS:
        import urllib.request

        try:
            url = base_url.rstrip("/") + f"/models/{model}/endpoints"
            with urllib.request.urlopen(url, timeout=20) as r:
                endpoints = (json.loads(r.read()).get("data") or {}).get("endpoints") or []
            lengths = [e["context_length"] for e in endpoints if e.get("context_length")]
            _LIMITS[model] = min(lengths) if lengths else None
        except Exception:
            _LIMITS[model] = None
    return _LIMITS[model]


def _chunks(options: Dict[str, str], max_options: int = MAX_OPTIONS) -> List[Dict[str, str]]:
    items = list(options.items())
    n = math.ceil(len(items) / max_options) or 1
    size = math.ceil(len(items) / n) or 1
    return [dict(items[i:i + size]) for i in range(0, len(items), size)]


def _choice_question(instructions: str, options: Dict[str, str]) -> Dict[str, Any]:
    return {"type": "choice", "instructions": instructions, "criteria": dict(options)}


def _parse(answer: Dict[str, Any], options: Dict[str, str]) -> Choice:
    choice = answer.get("choice")
    if choice not in options:
        raise RuntimeError(f"the decision model answered {choice!r}, not one of the options")
    probabilities = {k: float(v) for k, v in (answer.get("probabilities") or {}).items()}
    return Choice(choice=choice, probabilities=probabilities, confidence=answer.get("confidence"))

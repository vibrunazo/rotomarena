"""Starts and stops the Smooth Generator's local llama.cpp servers (`gen llm ...`) around each game."""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from rotomarena.config import AgentConfig, AppConfig


class ServerStartFailed(RuntimeError):
    """A local model's server didn't come up: the pair that needed it is skipped and played on the next run."""


def _gen(app_cfg: AppConfig, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, app_cfg.local_llm.gen, "llm", *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )


def running(app_cfg: AppConfig) -> Dict[int, str]:
    """{port: model alias} of the servers `gen llm status` reports as ready."""
    return {port: model for port, (model, _) in _status(app_cfg).items()}


def _status(app_cfg: AppConfig) -> Dict[int, Tuple[str, str]]:
    """{port: (model alias, "reasoning <mode> budget <n>")} of the ready servers."""
    out = _gen(app_cfg, "status").stdout
    return {int(port): (model, settings) for port, model, settings in re.findall(
        r"^port (\d+): (\S+) .*?(reasoning \S+ budget -?\d+)?, since .*: ready$", out, re.MULTILINE)}


def _reasoning_settings(app_cfg: AppConfig) -> str:
    """How `gen llm status` describes a server started for this ruleset (see _serve_args)."""
    if app_cfg.ruleset.reasoning == "off":
        return "reasoning off budget -1"
    return f"reasoning auto budget {app_cfg.ruleset.thinking_budget or app_cfg.ruleset.max_output_tokens // 2}"


def _catalog(app_cfg: AppConfig) -> Dict[str, Dict]:
    path = Path(app_cfg.local_llm.gen).parent / "tools" / "llm" / "llamacpp" / "models.json"
    try:
        models = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in models.items() if isinstance(v, dict)}


def server_build(app_cfg: AppConfig, agent: AgentConfig) -> Dict[str, Any]:
    """What decides how the Smooth Generator serves this model, frozen with a c6 version's per-model rules: its
    catalog entry (weights file, runtime, sampling, extra flags; the label, license and size left out) and the
    generator's launcher, which writes the server's command line (7 Dec: Drex's -ub was set there). The generator's
    own commit is not used: it changes with every unrelated tool it gains."""
    import hashlib

    entry = {k: v for k, v in (_catalog(app_cfg).get(agent.model or "") or {}).items()
             if k not in ("label", "license", "size_gb")}
    launcher = Path(app_cfg.local_llm.gen).parent / "tools" / "llm" / "llamacpp" / "launcher.py"
    try:
        code = hashlib.sha256(launcher.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    except OSError:
        code = None
    return {"catalog": entry, "launcher": code}


def catalog_sizes(app_cfg: AppConfig) -> Dict[str, float]:
    """Model file sizes (GB) from the generator's catalog, used to start the smaller model first."""
    return {k: v.get("size_gb", 0.0) for k, v in _catalog(app_cfg).items()}


def catalog_moe(app_cfg: AppConfig) -> set:
    """Mixture-of-experts models in the catalog ("moe": true): only a few billion weights work per token, so they
    can keep part of themselves in RAM next to another model and still run at tens of tok/s."""
    return {k for k, v in _catalog(app_cfg).items() if v.get("moe")}


def cpu_load() -> Optional[int]:
    """Current CPU load in percent (Windows), or None if it can't be read."""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average"],
            capture_output=True, text=True, timeout=20, check=False,
        ).stdout.strip()
        return int(float(out))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


@contextmanager
def session(app_cfg: AppConfig) -> Iterator[None]:
    """Stops every local server before and after a run. A server left from an interrupted run keeps generating
    the answer its dead client asked for (minutes at 1 tok/s), and the new run's requests queue behind it."""
    if app_cfg.local_llm.manage:
        _gen(app_cfg, "stop")
        load = cpu_load()
        if load is not None and load > 30:
            print(f"Warning: the CPU is already {load}% busy. Local models that don't fit in VRAM run partly on the "
                  "CPU and will be much slower (Qwen fell from 7 to 0.4 tok/s next to another heavy job).")
    try:
        yield
    finally:
        if app_cfg.local_llm.manage:
            _gen(app_cfg, "stop")


# Swap mode: {port: model} of a pair too big to share the GPU, and which of them is loaded right now.
_swap: Dict[int, str] = {}
_swap_cfg: Optional[AppConfig] = None
_loaded: Optional[int] = None


def swapping() -> bool:
    return bool(_swap)


_load_lock: Optional[asyncio.Lock] = None
_load_lock_loop: Optional[asyncio.AbstractEventLoop] = None


def _loading() -> asyncio.Lock:
    """One load at a time, per event loop (`ladder place-all` runs one loop per model)."""
    global _load_lock, _load_lock_loop
    loop = asyncio.get_running_loop()
    if _load_lock is None or _load_lock_loop is not loop:
        _load_lock, _load_lock_loop = asyncio.Lock(), loop
    return _load_lock


async def ensure_loaded(port: int) -> None:
    """In swap mode, makes the server on `port` the one that is loaded. Call it inside the local gate (only one
    model's requests run at a time); parallel requests for that model wait for a single load. The subprocess runs
    in a thread so the event loop (and the Showdown connections) keep going."""
    if port not in _swap or _loaded == port:
        return
    async with _loading():
        await _load(port)


async def _load(port: int) -> None:
    global _loaded
    if _loaded == port:
        return
    if _loaded is not None:
        await asyncio.to_thread(_gen, _swap_cfg, "stop", "--port", str(_loaded))
        _loaded = None
    await asyncio.to_thread(_serve, _swap_cfg, _swap[port], port)
    _loaded = port


def forget(port: int) -> None:
    """After a failed request: reload the server next time instead of assuming it is up."""
    global _loaded
    if _loaded == port:
        _loaded = None


def serve_settings(app_cfg: AppConfig, agent: Optional[AgentConfig]) -> Dict[str, Any]:
    """How an arena server is started under the ruleset being played (frozen with a c6 version's rules): context per
    slot, slots, and the thinking setting. One slot per game it plays at once: ladder.parallel_games, or fewer when
    the model has its own max_parallel_games (each slot's context costs GPU memory: Ornith 35B with four slots of
    12,288 tokens spilled out of VRAM and fell to 0.4 tok/s, 12 Oct). Thinking on (each request asks for it): at the
    budget llama.cpp tells the model to stop thinking, leaving the rest of the cap for the answer."""
    slots = app_cfg.ladder.parallel_games
    if agent and agent.max_parallel_games:
        slots = min(slots, agent.max_parallel_games)
    ctx = app_cfg.ruleset.local_ctx or app_cfg.local_llm.ctx  # c6: measured (ladder local-context)
    if app_cfg.local_llm.ctx_total:  # slots cut to fit the GPU
        slots = max(1, min(slots, app_cfg.local_llm.ctx_total // ctx))
    settings: Dict[str, Any] = {"ctx": ctx, "slots": slots}
    if app_cfg.ruleset.reasoning == "off":
        return {**settings, "reasoning": "off"}
    budget = app_cfg.ruleset.thinking_budget or app_cfg.ruleset.max_output_tokens // 2
    return {**settings, "reasoning": "auto", "reasoning_budget": budget}


RETRY_WAIT_SECONDS = 30.0


def _serve(app_cfg: AppConfig, model: str, port: int, log: Callable[[str], None] = print) -> None:
    """Starts an arena server, retrying once: a failed start is stopped, waited out RETRY_WAIT_SECONDS and tried
    again, both tries logged (9 Dec: Drex 1.5's server died twice in warmup with a CUDA error, then started every time
    with the same settings). ServerStartFailed, with both tries' output, when the second fails too."""
    import time

    tries = []
    for attempt in (1, 2):
        result = _gen(app_cfg, *_serve_args(app_cfg, model, port))
        if result.returncode == 0:
            if attempt == 2:
                log(f"Local server {model} on port {port} started on its second try")
            return
        output = f"{result.stdout}{result.stderr}"
        tries.append(f"try {attempt}:\n{output}")
        _gen(app_cfg, "stop", "--port", str(port))  # its leftovers
        if attempt == 1:
            last = (output.strip().splitlines() or [""])[-1]
            log(f"Local server {model} on port {port} failed to start ({last[:200]}); trying again in "
                f"{RETRY_WAIT_SECONDS:.0f} s")
            time.sleep(RETRY_WAIT_SECONDS)
    raise ServerStartFailed(f"gen llm serve --model {model} --port {port} failed twice:\n" + "\n".join(tries))


def _serve_args(app_cfg: AppConfig, model: str, port: int) -> List[str]:
    """`gen llm serve` arguments for an arena server under the ruleset being played (serve_settings)."""
    agent = next((a for a in app_cfg.agents.values() if a.port == port and a.provider == "local"), None)
    s = serve_settings(app_cfg, agent)
    args = ["serve", "--model", model, "--port", str(port), "--ctx", str(s["ctx"]), "--slots", str(s["slots"]),
            "--reasoning", s["reasoning"]]
    return args + (["--reasoning-budget", str(s["reasoning_budget"])] if "reasoning_budget" in s else [])


def stop(app_cfg: AppConfig, port: int) -> None:
    _gen(app_cfg, "stop", "--port", str(port))


def local_agents(agents: List[AgentConfig]) -> List[AgentConfig]:
    """Registry entries served by a local server (gen llm serve): LLMs and decision models alike."""
    return [a for a in agents if a.provider == "local" and a.port]


def prepare(players: List[AgentConfig], app_cfg: AppConfig, log: Callable[[str], None] = print) -> None:
    """Leaves exactly the servers these players need running: stops the rest (to free memory), then starts
    any that are missing or crashed, smallest model first, so it gets the VRAM and the bigger one fits around it."""
    global _swap, _swap_cfg, _loaded
    if not app_cfg.local_llm.manage:
        return
    needed = {a.port: a.model for a in local_agents(players)}
    sizes = catalog_sizes(app_cfg)
    # A server started under other rules (another thinking budget) counts as the wrong server: it is restarted.
    current = {port: model for port, (model, settings) in _status(app_cfg).items()
               if settings == _reasoning_settings(app_cfg)}
    for port, (model, settings) in _status(app_cfg).items():
        if port not in current:
            log(f"Stopping local server {model} on port {port} (started with other thinking settings: {settings or '?'})")
            _gen(app_cfg, "stop", "--port", str(port))
    # Two models that don't fit the GPU together take turns being loaded, unless the larger is a mixture-of-experts
    # model, which shares instead: measured on 9 Oct, Ornith ran 22-25 s a turn next to another model but 77 s
    # swapping (reloading 21.7 GB), and two Bonsai-Ornith games took over two hours each
    larger = max(needed.values(), key=lambda m: sizes.get(m, 99.0)) if needed else None
    if (len(needed) == 2 and sum(sizes.get(m, 99.0) for m in needed.values()) > app_cfg.local_llm.vram_budget_gb
            and larger not in catalog_moe(app_cfg)):
        for port, model in current.items():
            log(f"Stopping local server {model} on port {port}")
            _gen(app_cfg, "stop", "--port", str(port))
        if _swap != needed:
            log(f"{' and '.join(needed.values())} don't fit on the GPU together: loading whichever one's turn it is")
        _swap, _swap_cfg, _loaded = dict(needed), app_cfg, None
        return
    _swap, _swap_cfg, _loaded = {}, None, None
    for port, model in current.items():
        if needed.get(port) != model:
            log(f"Stopping local server {model} on port {port}")
            _gen(app_cfg, "stop", "--port", str(port))
    for port, model in sorted(needed.items(), key=lambda item: sizes.get(item[1], 0.0)):
        if current.get(port) == model:
            continue
        _gen(app_cfg, "stop", "--port", str(port))  # clears a crashed server's leftovers
        log(f"Starting local server {model} on port {port}")
        _serve(app_cfg, model, port, log)

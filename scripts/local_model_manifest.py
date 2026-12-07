"""Writes data/local_models.json: how every local model in the registry is served, so anyone can run the same
weights the same way without the private tool that starts our servers (local_llm.gen). Everything comes from where
the arena takes it: the registry (config.yaml), the version being played (thinking budget, slots, context) and the
Smooth Generator's llama.cpp catalog and pinned runtimes, read here and never changed. Nothing is typed by hand.
    uv run python scripts/local_model_manifest.py [--config config.yaml]
scripts/serve_local_llamacpp.ps1 starts a llama-server from it."""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path

from rotomarena.config import AppConfig

OUT = Path("data/local_models.json")
# llama-server flags the generator's launcher adds to every chat model (server_command): flash attention, the
# model's own chat template
CHAT_FLAGS = ["-fa", "on", "--jinja"]
BUDGET_MESSAGE = "Thinking budget reached. Stop thinking and give your final answer now."


def _runtimes(path: Path) -> dict:
    """The generator's pinned runtimes (RUNTIMES in its llamacpp/config.py), read as data, not run: every literal
    value of each runtime (releases, commits, download URLs); computed ones (paths on our machine) are left out."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    node = next(n.value for n in tree.body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "RUNTIMES" for t in n.targets))
    out = {}
    for key, value in zip(node.keys, node.values):
        fields = {}
        for k, v in zip(value.keys, value.values):
            try:
                fields[ast.literal_eval(k)] = ast.literal_eval(v)
            except ValueError:
                pass
        out[ast.literal_eval(key)] = fields
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()
    cfg = AppConfig.load(args.config)
    llamacpp = Path(cfg.local_llm.gen).parent / "tools" / "llm" / "llamacpp"
    catalog = json.loads((llamacpp / "models.json").read_text(encoding="utf-8"))
    runtimes = _runtimes(llamacpp / "config.py")

    rules = cfg.ruleset
    budget = rules.thinking_budget or rules.max_output_tokens // 2  # as local_servers._serve_args sets it
    models = []
    for cid, agent in cfg.agents.items():
        if agent.provider != "local":
            continue
        entry = catalog.get(agent.model) or {}
        runtime = dict(runtimes.get(entry.get("runtime"), {}))
        runtime.pop("folder", None), runtime.pop("setup", None)  # a folder and paths on our machine
        slots = min(cfg.ladder.parallel_games, agent.max_parallel_games or cfg.ladder.parallel_games)
        decision = bool(entry.get("decision"))
        ctx = cfg.local_llm.ctx
        extra = list(entry.get("extra_args", []))
        if entry.get("runtime") == "laya":
            flags = []  # not llama.cpp: the laya package's own server (python -m laya.serve), set by LAYA_* variables
        elif decision:  # launcher.server_command: Drex's decision head reads the last layer's states
            flags = ["-c", str(ctx * slots), "-np", str(slots), "--embedding", "--pooling", "none",
                     "-b", str(ctx), "-ub", "2048"] + extra
        else:
            if "--reasoning" in extra:  # the arena's thinking setting replaces the catalog's
                i = extra.index("--reasoning")
                del extra[i:i + 2]
            flags = (["-c", str(ctx * slots), "-np", str(slots)] + CHAT_FLAGS
                     + (["--cache-type-k", entry["cache_type"], "--cache-type-v", entry["cache_type"]]
                        if entry.get("cache_type") else [])
                     + [x for k, v in entry.get("sampling", {}).items() for x in (f"--{k.replace('_', '-')}", str(v))]
                     + (["--reasoning", "off"] if rules.reasoning == "off" else
                        ["--reasoning", "auto", "--reasoning-budget", str(budget), "--reasoning-budget-message", BUDGET_MESSAGE])
                     + extra)
        models.append({
            "config_id": cid, "display_name": agent.display_name, "type": agent.type, "active": agent.active,
            "catalog_key": agent.model, "port": agent.port, "quantization": agent.quantization,
            "repo": entry.get("repo"), "file": entry.get("file"), "checkpoint": entry.get("checkpoint"),
            "mmproj": entry.get("mmproj"), "license": entry.get("license"), "size_gb": entry.get("size_gb"),
            "runtime": {"name": entry.get("runtime"), **runtime},
            "server_flags": flags,
            # GPU offload: the catalog's fixed layer count when the model runs alone, else llama.cpp's --fit
            "gpu_layers": entry.get("gpu_layers"),
            # every request also sends its own temperature (the registry's), which overrides the server's default
            "temperature_sent": agent.temperature,
        })
    OUT.write_text(json.dumps({
        "version": rules.version,
        "note": ("How the arena served each local model under this version. server_flags follow the model path "
                 "(-m <file>), --host and --port; -c is the whole context (per-slot context x slots). The launcher "
                 "also offloads layers to the GPU: -ngl <gpu_layers> when the model runs alone and has a fixed count, "
                 "else --fit on --fit-target 1024 (3072 beside another server)."),
        "ctx_per_slot": cfg.local_llm.ctx, "thinking_budget": budget,
        "models": models,
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{OUT}: {len(models)} local models under {rules.version}")


if __name__ == "__main__":
    main()

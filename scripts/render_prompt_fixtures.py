"""Writes a fixture pack of rendered prompts for the version being played: what a model reads, exactly, one file per
draft step and per kind of battle turn, with a manifest of their sha256 hashes and the draft's options hash. Published
with a frozen version (c6) so anyone can see the prompts without running a game.

    uv run python scripts/render_prompt_fixtures.py --out <dir> [--config <config>] [--prompt-log <file.jsonl>]

Draft steps are rendered from the format's rules (the six picks: the first six legal Pokémon that can Mega Evolve,
then the first legal ones, to show the Mega lines). Battle turns need a battle: they come from a prompt log
(ROTOMARENA_PROMPT_LOG, written by any game), the first request of each kind found there: team preview (lead or
bring), a turn, and a second try."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from rotomarena.config import AppConfig
from rotomarena.teams.draft import format_rules, is_champions, options_text, prompts_for, species_options, system_prompt


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def render(messages) -> str:
    return "\n\n".join(f"=== {m['role']} ===\n{m['content'] if isinstance(m['content'], str) else ''.join(b['text'] for b in m['content'])}"
                       for m in messages)


def battle_kind(messages) -> str:
    user = next(m for m in messages if m["role"] == "user")["content"]
    text = user if isinstance(user, str) else "".join(b["text"] for b in user)
    kind = "bring" if "BRING:" in text else "lead" if "LEAD:" in text else "turn"
    return f"{kind}-second-try" if any(m["role"] == "assistant" for m in messages) else kind


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--prompt-log", default=None)
    args = parser.parse_args()
    cfg = AppConfig.load(args.config)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    files = {}

    rules = format_rules(cfg)
    prompts = prompts_for(rules["id"])
    megas = [s for s in rules["species"] if s in (rules.get("megas") or {})]
    six = (megas + [s for s in rules["species"] if s not in megas])[:6]
    options = species_options(cfg, six)
    shown = options_text(options, rules.get("held_items") if is_champions(rules["id"]) else None)
    natures = ", ".join(n["name"] for n in rules.get("natures", []))
    steps = {
        "draft-1-pick": [{"role": "system", "content": system_prompt(rules)}, {"role": "user", "content": prompts["pick"]}],
        "draft-2-build": [{"role": "system", "content": system_prompt(rules, with_species=False)},
                          {"role": "user", "content": f"Step 1 is done. Your six Pokémon: {', '.join(six)}.\n\n" +
                           prompts["build"].format(options=shown, items=", ".join(rules.get("items", [])), natures=natures)}],
        "draft-retry-pick": [{"role": "user", "content": prompts["retry_pick"]}],
        "draft-retry-build": [{"role": "user", "content": prompts["retry_build"]}],
    }
    if args.prompt_log:
        for line in Path(args.prompt_log).read_text(encoding="utf-8").splitlines():
            messages = json.loads(line)["messages"]
            steps.setdefault(f"battle-{battle_kind(messages)}", messages)
    for name, messages in steps.items():
        text = render(messages)
        (out / f"{name}.txt").write_text(text, encoding="utf-8")
        files[name] = _sha(text)
    (out / "manifest.json").write_text(json.dumps({
        "version": cfg.ruleset.version, "format": rules["id"], "draft_example_picks": six,
        "options_hash": _sha(shown), "files": files}, indent=2) + "\n", encoding="utf-8")
    print(f"{out}: {len(files)} prompts ({', '.join(files)})")


if __name__ == "__main__":
    main()

"""Replays a version's recorded draft answers through today's answer reading, offline: no model is called. For each
recorded attempt it reads the answer the new way (thought removed, the last <team> block, the two lossless
normalisations), validates the team with Showdown and builds the diagnostics, then compares with what the
attempt's own record says. The plan's pre-freeze check (docs/plan-epoch-verified.md, section 5).
    uv run python scripts/replay_draft_answers.py [version] [--format gen9championsrotomarenabssregmb]"""

from __future__ import annotations

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

from rotomarena.config import AppConfig
from rotomarena.teams.draft import (
    _THOUGHT, _id, _tag, check_picks, diagnose, extract_team, format_rules, normalise_team, species_options, team_species,
    _showdown_dir,
)

# Showdown's validator over many teams in one process: {"teams": [...]} on stdin -> [[problems], ...]
VALIDATE_MANY = r"""
const path = require('path');
const {Teams, TeamValidator} = require(path.join(process.cwd(), 'dist', 'sim'));
let input = '';
process.stdin.on('data', (d) => input += d).on('end', () => {
  const {format, teams} = JSON.parse(input);
  const validator = TeamValidator.get(format);
  process.stdout.write(JSON.stringify(teams.map((t) => {
    const sets = Teams.import(t);
    return sets ? (validator.validateTeam(sets) || []) : ['Unreadable team.'];
  })));
});
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("version", nargs="?", default="c5")
    parser.add_argument("--format", default="gen9championsrotomarenabssregmb")
    args = parser.parse_args()
    cfg = AppConfig.load()
    rules = format_rules(cfg, args.format)
    natures = [n["name"] for n in rules["natures"]]
    drafts = [d for f in sorted(Path(f"data/drafts/{args.format}/{args.version}").glob("*.json"))
              for top in [json.loads(f.read_text(encoding="utf-8"))] for d in [top] + list(top.get("more") or [])]

    # stage 1: picks, read with the thought removed first
    picks = Counter()
    for d in drafts:
        for a in d.get("picks", {}).get("attempts", []):
            if a.get("finish_reason") == "decision":
                continue
            picks["attempts"] += 1
            old_ok = not a.get("problems")
            new, problems = check_picks(_tag(_THOUGHT.sub("", a.get("answer") or ""), "pokemon"), rules)
            picks["legal before"] += old_ok
            picks["legal now"] += not problems
            picks["worse"] += old_ok and bool(problems)
            picks["better"] += (not old_ok) and not problems

    # stage 2: teams
    rows = []
    for d in drafts:
        for a in d.get("attempts", []):
            if a.get("finish_reason") == "decision":
                continue
            raw, blocks = extract_team(a.get("answer") or "")
            team, done = normalise_team(raw, natures) if raw else (None, {})
            rows.append({"draft": d, "attempt": a, "raw": raw, "team": team, "blocks": blocks, "done": done})
    script = Path("tmp") / "validate_many.js"
    script.parent.mkdir(exist_ok=True)
    script.write_text(VALIDATE_MANY, encoding="utf-8")
    judged = [r for r in rows if r["team"]]
    out = subprocess.run(["node", str(script.resolve())], cwd=_showdown_dir(cfg), capture_output=True, text=True,
                         encoding="utf-8", input=json.dumps({"format": args.format, "teams": [r["team"] for r in judged]}))
    for r, showdown in zip(judged, json.loads(out.stdout)):
        r["showdown"] = showdown
    fired, stats = Counter(), Counter()
    options_cache = {}
    for r in rows:
        a, d = r["attempt"], r["draft"]
        stats["attempts"] += 1
        stats["cut off (length)"] += a.get("finish_reason") == "length"
        stats["empty and stop"] += a.get("finish_reason") == "stop" and not (a.get("answer") or "").strip()
        old_ok = not a.get("problems")
        stats["legal before"] += old_ok
        if not r["team"]:
            stats["worse"] += old_ok
            continue
        picked = d.get("picks", {}).get("species") or []
        built = team_species(r["team"])
        six = all(_id(p) in {_id(s) for s in built} for p in picked) and len(built) == 6
        new_ok = six and not r["showdown"]
        stats["legal now"] += new_ok
        stats["better"] += new_ok and not old_ok
        stats["worse"] += old_ok and not new_ok
        stats["normalised"] += bool(r["done"])
        stats["legal only because normalised"] += new_ok and not old_ok and bool(r["done"])
        key = tuple(sorted(picked))
        if key not in options_cache:
            options_cache[key] = species_options(cfg, picked, args.format)
        problems = diagnose(r["team"], r["blocks"], r["done"], r["showdown"], rules, options_cache[key])
        fired["(a) several <team> blocks"] += r["blocks"] > 1
        fired["(b) sets run together"] += "blank_line" in r["done"]
        fired["(c) bare nature word"] += "nature" in r["done"]
        fired["(d) Stat Points over the limit"] += any("Stat Points are at most 32" in p for p in problems)
        fired["(e) rejected item named"] += any("is not an item in Pokémon Champions" in p or "Mega Stone" in p
                                                for p in problems)
        if old_ok and not new_ok:
            print(f"WORSE: {d['config_id']} draft {d.get('draft_index', '?')} attempt {a['attempt']}: {problems[:2]}")
    print(f"picks ({picks['attempts']} attempts): legal before {picks['legal before']}, now {picks['legal now']}, "
          f"better {picks['better']}, worse {picks['worse']}")
    print(f"sets ({stats['attempts']} attempts): " + ", ".join(f"{k} {v}" for k, v in stats.items() if k != "attempts"))
    print("diagnostics fired: " + ", ".join(f"{k} {v}" for k, v in fired.items()))


if __name__ == "__main__":
    main()

"""Teambuilding: a model drafts its own team from the format's rules, in two stages, refereed by Showdown.

Stage 1: the model gets the rules of the format (clauses, bans and the list of legal Pokémon) and picks six Pokémon.
Stage 2: it gets the abilities and learnable moves of those six, as the format allows them, and builds the full
sets. Both are rules, not strategy, the way a battle gives the legal moves: what a team is meant to do, and which
of the legal options serve it, stays the model's. Listing every Pokémon's moves at once would be about 150k tokens;
after the picks, it is a couple of thousand.

Each stage is checked (stage 1 against the list and Species Clause, stage 2 by Showdown's validator) and illegal
answers go back to the model with the exact problems, for a few attempts each. Every attempt is recorded and
published. A model that never gets there plays anyway, with its answer repaired by replacing only what was
rejected with deliberately middling choices (repair_team.js): a handicap for the mistake, not a punishment and not
an upgrade.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from rotomarena.agents.factory import llm_client_for
from rotomarena.config import AgentConfig, AppConfig
from rotomarena.llm.client import recover_answer

PROMPT_VERSION = "draft-4"  # draft-4 (c6): Champions prompts of their own; draft-2: retries carried every failed answer
EMPTY_RETRIES = 2  # an empty reply that ended normally ("stop") is asked again this often, using no attempt
ATTEMPTS = 5  # per stage
DRAFTS_DIR = Path("data/drafts")
_RULES_SCRIPT = Path(__file__).with_name("format_rules.js")
_OPTIONS_SCRIPT = Path(__file__).with_name("species_options.js")
_REPAIR_SCRIPT = Path(__file__).with_name("repair_team.js")

DRAFT_SYSTEM_PROMPT = """You are building a team for competitive Pokémon battles on Pokémon Showdown, in the format {format}. \
You will play this team yourself, against other players, in a series of rated battles. You build it in two steps: \
first you pick six Pokémon, then you get the abilities and moves each of them can have and build their sets.

RULES OF THE FORMAT
- Exactly 6 Pokémon, all level 100.
{clauses}
- Banned abilities: {abilities}
- Banned moves: {moves}
- Banned items: {items}
- Legal Pokémon (any other Pokémon is banned): {species}"""

PICK_PROMPT = """Step 1: pick your six Pokémon from the legal list.

ANSWER FORMAT
<thought>2-4 sentences: what the team is built to do.</thought>
<pokemon>
One Pokémon per line, six lines, names exactly as in the legal list.
</pokemon>"""

BUILD_PROMPT = """Step 2: build the sets. Here is what each of your six Pokémon can have in this format:

{options}

Each Pokémon needs an item, one of its abilities above, a Tera Type (any type), EVs (at most 252 in one stat and 510 \
in total), a nature, and up to 4 of its moves above. Use exactly these six Pokémon.

ANSWER FORMAT
<thought>2-4 sentences: how the sets serve the team's plan.</thought>
<team>
The six Pokémon in Showdown's export format, each like this:

Species @ Item
Ability: Ability Name
Tera Type: Type
EVs: 252 Atk / 4 SpD / 252 Spe
Jolly Nature
- Move One
- Move Two
- Move Three
- Move Four
</team>"""

RETRY_PICK = """Those picks were rejected:
{problems}

Pick again, in the same format, with all six Pokémon."""

RETRY_BUILD = """Pokémon Showdown rejected your team:
{problems}

Fix the team and answer again in the same format, with the whole team."""


def _showdown_dir(app_cfg: AppConfig) -> Path:
    from rotomarena.server.manager import install_custom_formats  # the validator needs RotomArena's formats too

    path = Path(app_cfg.server.server_dir).resolve()
    install_custom_formats(path)
    return path


def _node(app_cfg: AppConfig, script: Path, *args: str, stdin: str = "") -> Any:
    result = subprocess.run(["node", str(script.resolve()), *args], input=stdin, cwd=_showdown_dir(app_cfg),
                            capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(result.stdout)


def format_rules(app_cfg: AppConfig, fmt: Optional[str] = None) -> Dict[str, Any]:
    """The format's legal species (with their base species), clauses and bans, read from the local Showdown.
    `fmt` defaults to the format being played (ruleset.format), as in the helpers below."""
    return _node(app_cfg, _RULES_SCRIPT, fmt or app_cfg.ruleset.format)


def species_options(app_cfg: AppConfig, names: List[str], fmt: Optional[str] = None) -> Dict[str, Any]:
    """{species: {name, types, abilities, moves}}: what each Pokémon may have in the format."""
    return _node(app_cfg, _OPTIONS_SCRIPT, fmt or app_cfg.ruleset.format, *names)


def validate_team(app_cfg: AppConfig, team_text: str, fmt: Optional[str] = None) -> List[str]:
    """Showdown's validator messages for a team in export format; empty when the team is legal."""
    result = subprocess.run(["node", "pokemon-showdown", "validate-team", fmt or app_cfg.ruleset.format], input=team_text,
                            cwd=_showdown_dir(app_cfg), capture_output=True, text=True, encoding="utf-8")
    if result.returncode == 0:
        return []
    return [line.strip() for line in (result.stdout + result.stderr).splitlines() if line.strip()] or ["Invalid team."]


def repair_team(app_cfg: AppConfig, team_text: str, seed: str, fmt: Optional[str] = None) -> Dict[str, Any]:
    """{team, changes, problems}: the team made legal by replacing only what the validator rejects."""
    return _node(app_cfg, _REPAIR_SCRIPT, fmt or app_cfg.ruleset.format, seed, stdin=team_text or "")


# Pokémon Champions formats (Showdown's champions mods) build teams differently from Gen 9 OU: level 50, bring 3 of
# the 6, Stat Points instead of EVs, Item Clause and a short item list, Mega Evolution instead of Terastallization.
# Their prompts are written for them (c6, draft-4): step 1 already states every build rule and marks which legal
# Pokémon can Mega Evolve, so a model doesn't pick a team for rules it learns only in step 2 (c5's step 1 said none
# of this, and some models picked no Mega at all, "Megas aren't in Gen 9 anyway").
CHAMPIONS_SYSTEM_PROMPT = """You are building a team for competitive Pokémon battles on Pokémon Showdown, in the format \
{format}. You will play this team yourself in rated battles against other models' teams, and other players (models, \
and three scripted bots) will also play a copy of it in mirror games, where both sides hold this same team and every \
set is known. You build it in two steps: first you pick six Pokémon, then you get the abilities, items and moves each \
of them can have and build their sets.

RULES OF THE FORMAT
- Singles: one Pokémon on the field per side. Exactly 6 Pokémon, all level 50; at team preview you bring 3 of your 6 to \
each battle and choose which.
- Mega Evolution instead of Terastallization: a Pokémon holding its own Mega Stone can Mega Evolve, one Mega Evolution \
per battle. There is no Terastallization.
- Stat Points instead of EVs: at most 32 in one stat and 66 in total.
{clauses}
- Banned abilities: {abilities}
- Banned moves: {moves}
- Items any Pokémon may hold (no two of your Pokémon may hold the same item; any other item is illegal): {held_items}
- Mega Stones: a Pokémon marked [Mega] in the legal list can hold the stone named there; you equip it in step 2.

LEGAL POKÉMON (any other Pokémon is banned)
{species}"""

CHAMPIONS_PICK_PROMPT = """Step 1: pick your six Pokémon from the legal list. Pick base species names only (for example \
Lucario, not Mega Lucario); a Mega Stone is equipped in step 2.

ANSWER FORMAT
<thought>2-4 sentences: what the team is built to do.</thought>
<pokemon>
One Pokémon per line, six lines, names exactly as in the legal list.
</pokemon>"""

CHAMPIONS_BUILD_PROMPT = """Step 2: build the sets. Here is what each of your six Pokémon can have in this format:

{options}

CHAMPIONS STAT POINTS
Stat Points go on the EVs line. One Stat Point is one point of the stat, not a quarter of one as an EV is: at most 32 \
in one stat and 66 in all. For example: EVs: 32 Atk / 2 Def / 32 Spe, or EVs: 32 HP / 2 Atk / 32 SpD.

NATURES (write the name followed by "Nature", for example Jolly Nature): {natures}

Each Pokémon needs a held item (no two may hold the same item; a Pokémon's own Mega Stone, listed above, is its item), \
one of its abilities above, Stat Points, a nature, and up to 4 of its moves above. Use exactly these six Pokémon.

ANSWER FORMAT
<thought>2-4 sentences: how the sets serve the team's plan.</thought>
<team>
All six Pokémon inside this one <team> block, in Showdown's export format, with a blank line between Pokémon, like \
these two:

First Pokémon @ Its Mega Stone
Ability: Ability Name
EVs: 32 Atk / 2 Def / 32 Spe
Jolly Nature
- Move One
- Move Two
- Move Three
- Move Four

Second Pokémon @ Held Item
Ability: Ability Name
EVs: 32 HP / 2 Def / 32 SpD
Calm Nature
- Move One
- Move Two
- Move Three
- Move Four
</team>"""


def is_champions(fmt: str) -> bool:
    return fmt.startswith("gen9champions")


def prompts_for(fmt: str) -> Dict[str, str]:
    """The drafting prompts for a format: Gen 9 OU's, or Champions' own (draft-4)."""
    if is_champions(fmt):
        return {"system": CHAMPIONS_SYSTEM_PROMPT, "pick": CHAMPIONS_PICK_PROMPT, "build": CHAMPIONS_BUILD_PROMPT,
                "retry_pick": RETRY_PICK, "retry_build": RETRY_BUILD}
    return {"system": DRAFT_SYSTEM_PROMPT, "pick": PICK_PROMPT, "build": BUILD_PROMPT,
            "retry_pick": RETRY_PICK, "retry_build": RETRY_BUILD}


def _species_line(name: str, rules: Dict[str, Any]) -> str:
    """A legal Pokémon, marked with the Mega Evolutions its own stone gives it (Champions)."""
    megas = (rules.get("megas") or {}).get(name) or []
    return name + "".join(f" [Mega: {m['stone']} -> {m['forme']}, {'/'.join(m['types'])}]" for m in megas)


def system_prompt(rules: Dict[str, Any], with_species: bool = True) -> str:
    clause_lines = "\n".join(f"- {c.split(': ', 1)[0]}: {c.split(': ', 1)[1].replace('&eacute;', 'é')}" for c in rules["clauses"])
    banned = rules["banned"]
    champions = is_champions(rules["id"])
    listed = (("\n".join(_species_line(s, rules) for s in rules["species"]) if champions else ", ".join(rules["species"]))
              if with_species else "(you have already picked yours)")
    return prompts_for(rules["id"])["system"].format(
        format=rules["format"], clauses=clause_lines, abilities=", ".join(banned["abilities"]) or "none",
        moves=", ".join(banned["moves"]) or "none", items=", ".join(banned["items"]) or "none",
        held_items=", ".join(rules.get("held_items", [])), species=listed,
    )


_STATS = ("hp", "atk", "def", "spa", "spd", "spe")
_STAT_LABELS = {"hp": "HP", "atk": "Atk", "def": "Def", "spa": "SpA", "spd": "SpD", "spe": "Spe"}


def options_text(options: Dict[str, Any], held_items: Optional[List[str]] = None) -> str:
    """What each picked Pokémon may have: abilities, moves, and in Champions its Mega Evolutions (stone, types, base
    stats, ability) and any item only it may hold (Pikachu's Light Ball). `held_items`: the items anyone may hold."""
    blocks = []
    for o in options.values():
        if not o:
            continue
        lines = [f"{o['name']} ({'/'.join(o['types'])})", f"Abilities: {', '.join(o['abilities'])}"]
        for mega in o.get("megas", []):
            stats = "/".join(str(mega["baseStats"][k]) for k in _STATS)
            lines.append(f"Mega Evolution: holding {mega['stone']}, it becomes {mega['forme']} ({'/'.join(mega['types'])}; "
                         f"base stats {stats} HP/Atk/Def/SpA/SpD/Spe; ability {mega['ability']})")
        if held_items is not None:
            own = [i for i in o.get("items", []) if i not in held_items]
            if own:
                lines.append(f"Items only it may hold: {', '.join(own)}")
        lines.append(f"Moves: {', '.join(o['moves'])}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _tag(text: str, name: str) -> Optional[str]:
    m = re.search(rf"<{name}>(.*?)</{name}>", text or "", re.S | re.I)
    return m.group(1).strip() if m else None


def _id(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def check_picks(block: Optional[str], rules: Dict[str, Any], cut_off: bool = False) -> Tuple[List[str], List[str]]:
    """(the legal picks, in order, as named in the list; the problems). Lines may carry list markers or numbers."""
    if block is None:
        return [], ["No <pokemon>...</pokemon> block found" + (" (the answer was cut off at the token budget)." if cut_off else ".")]
    legal = {_id(s): s for s in rules["species"]}
    picks, problems, bases = [], [], {}
    for line in block.splitlines():
        name = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).split("@")[0].strip()
        if not name:
            continue
        species = legal.get(_id(name))
        if not species:
            problems.append(f"{name} is not a legal Pokémon in this format.")
            continue
        base = rules["base"].get(species, species)
        if base in bases:
            problems.append(f"{species} and {bases[base]} are the same species; Species Clause allows one.")
            continue
        bases[base] = species
        picks.append(species)
    if len(picks) + len(problems) != 6:
        problems.append(f"You listed {len(picks) + len(problems)} Pokémon; a team has exactly 6.")
    return picks, problems


def team_species(team_text: str) -> List[str]:
    """The species of a team in export format ("Landorus (Landorus-Therian) (M) @ ..." is Landorus-Therian)."""
    from rotomarena.teams.loader import parse_smogon_team
    try:
        return [m.species for m in parse_smogon_team(team_text).members]
    except Exception:
        return []


# Reading a team answer. Two lossless normalisations and no others (each attempt that needed one records
# normalised: true and its raw team): a blank line before every "Name @ Item" header that runs on from the set before,
# and a bare nature word read as "<word> Nature". Diagnostics name the format slips and the Champions rules a team
# broke, ahead of Showdown's own messages (some of which mislead: an item Champions lacks "does not exist in Gen 9").
_THOUGHT = re.compile(r"<thought>.*?</thought>", re.S | re.I)
_TEAM = re.compile(r"<team>(.*?)</team>", re.S | re.I)
_HEADER = re.compile(r"^(?!\s*-)(?!\s*(?:Ability|EVs|IVs|Level|Tera Type|Shiny|Happiness|Gigantamax)\s*:)[^:\n]+ @ \S")
_EVS_LINE = re.compile(r"^\s*EVs\s*:(.*)$", re.I | re.M)
_SET_ITEM = re.compile(r"^(.+?)'s item (.+?) does not exist")


def extract_team(answer: str) -> Tuple[Optional[str], int]:
    """(the team block, how many complete <team> blocks there were): the thought is removed first (a model that
    writes the format's tags in its thought doesn't fool the reader), and of several blocks the last is taken."""
    blocks = _TEAM.findall(_THOUGHT.sub("", answer or ""))
    return (blocks[-1].strip() if blocks else None), len(blocks)


def normalise_team(team: str, natures: List[str]) -> Tuple[str, Dict[str, List[str]]]:
    """(the team with the two lossless normalisations, {what was done: the lines it was done to})."""
    by_word = {n.lower(): n for n in natures}
    lines, done = [], {"blank_line": [], "nature": []}
    for line in team.replace("\r\n", "\n").split("\n"):
        word = line.strip()
        if word.lower() in by_word:  # "Jolly" -> "Jolly Nature"
            line = f"{by_word[word.lower()]} Nature"
            done["nature"].append(word)
        if _HEADER.match(line) and lines and lines[-1].strip():  # a set that runs on from the one before
            lines.append("")
            done["blank_line"].append(line.split("@")[0].strip())
        lines.append(line)
    return "\n".join(lines), {k: v for k, v in done.items() if v}


def stat_point_problems(team: str) -> List[str]:
    """Champions' Stat Points broken on an EVs line: more than 32 in a stat or 66 in all."""
    from rotomarena.teams.loader import parse_smogon_team
    problems = []
    try:
        members = parse_smogon_team(team).members
    except Exception:
        return []
    for m in members:
        over = [f"{v} in {_STAT_LABELS.get(k, k)}" for k, v in m.evs.items() if v > 32]
        total = sum(m.evs.values())
        if over or total > 66:
            problems.append(f"{m.species} has " + ", ".join(over + ([f"{total} in total"] if total > 66 else [])) +
                            ": Stat Points are at most 32 in one stat and 66 in all (one Stat Point is one point of "
                            "the stat, not a quarter of one as an EV is).")
    return problems


def diagnose(team: str, blocks: int, done: Dict[str, List[str]], showdown: List[str], rules: Dict[str, Any],
             options: Dict[str, Any]) -> List[str]:
    """The problems to send back, diagnostics first: (a) several <team> blocks, (b) sets run together, (c) bare nature
    words, (d) Stat Points over the limits (Showdown's own Stat Point and EV lines are then left out), (e) each
    rejected item named for what it is; then Showdown's remaining messages."""
    out = []
    if blocks > 1:
        out.append(f"Your answer had {blocks} <team> blocks; only the last was read. Put all six Pokémon in one block.")
    if done.get("blank_line"):
        out.append("Some sets ran together without a blank line between them (before " +
                   ", ".join(done["blank_line"]) + "); put a blank line between Pokémon.")
    if done.get("nature"):
        out.append("Write a nature as its name followed by \"Nature\" (\"Jolly Nature\"), not the name alone (" +
                   ", ".join(done["nature"]) + ").")
    stat_points = stat_point_problems(team) if is_champions(rules["id"]) else []
    out += stat_points
    held = set(rules.get("held_items") or [])
    for line in showdown:
        if stat_points and ("Stat Point" in line or " EVs" in line):
            continue
        m = _SET_ITEM.match(line)
        if m and is_champions(rules["id"]):
            holder, item = m.group(1).strip(), m.group(2).strip()
            own = (options.get(holder) or next((o for o in options.values() if o and o.get("name") == holder), None) or {})
            stones = [g["stone"] for g in own.get("megas", [])]
            if any(item == g["stone"] for o in options.values() if o for g in o.get("megas", [])) or item.endswith("ite"):
                out.append(f"{item} is not {holder}'s Mega Stone" + (f" (its own: {', '.join(stones)})." if stones else
                           f"; {holder} has no Mega Evolution in this format."))
            else:
                out.append(f"{item} is not an item in Pokémon Champions: {holder} must hold one of the format's items "
                           f"(listed in the rules)" + (f" or its own Mega Stone ({', '.join(stones)})" if stones else "") + ".")
            continue
        out.append(line)
    return out


def _git_commit() -> Optional[str]:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return None


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _attempt_record(attempt: int, completion, text: str, reasoning: str, extra: Dict[str, Any]) -> Dict[str, Any]:
    m = completion.metrics
    return {"attempt": attempt, "answer": text, "reasoning": reasoning, "thought": _tag(text, "thought"), **extra,
            "tokens": m.total_tokens, "prompt_tokens": m.prompt_tokens, "completion_tokens": m.completion_tokens,
            "reasoning_tokens": m.reasoning_tokens, "latency_ms": round(m.latency_ms),
            "cost_usd": m.cost_usd,
            "list_cost_usd": m.list_cost_usd, "finish_reason": m.finish_reason, "served_model": m.served_model,
            "upstream": m.upstream, "thinking_sent": m.thinking_sent, "temperature_sent": m.temperature_sent}


class DraftUnavailable(RuntimeError):
    """The provider failed: no draft is kept, since a repaired team would charge the model for an outage."""


def _least_broken(attempts: List[Dict[str, Any]], key: str) -> Optional[Dict[str, Any]]:
    """The attempt with the fewest problems among those that gave an answer to judge (a cut-off or empty reply never
    wins), the earliest on a tie."""
    judged = [a for a in attempts if a.get(key)]
    return min(judged, key=lambda a: len(a.get("problems") or [])) if judged else None


async def draft_team(agent: AgentConfig, app_cfg: AppConfig, attempts: int = ATTEMPTS,
                     log=print, keep_picks: Optional[Dict[str, Any]] = None, draft_index: int = 1) -> Dict[str, Any]:
    """Asks one model for its six picks, then for their sets, feeding back the problems at each stage. Each retry
    carries the stage's prompt and the least broken answer so far (with its problems), so retries fit a local
    model's context window; stage 2 leaves out the legal list, which only stage 1 needs. A reply cut off at the cap
    is retried at the same settings; an empty one that ended normally is asked again up to EMPTY_RETRIES times
    without using an attempt (each recorded). `draft_index` (1-based) seeds the repair's fallback choices."""
    rules = format_rules(app_cfg)
    client = llm_client_for(agent, app_cfg, drafting=True)  # never batched: its steps follow one another
    commit = _git_commit()
    record: Dict[str, Any] = {
        "config_id": agent.name, "model": client.default_model, "provider": client.provider_name,
        "model_key": agent.canonical_model_key(), "quantization": agent.quantization,
        "format": rules["id"], "prompt_version": PROMPT_VERSION, "ruleset_version": app_cfg.ruleset.version,
        "draft_index": draft_index, "repo_commit": commit,
        "drafted_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "picks": {"attempts": [], "legal": False, "species": [], "repairs": [], "empty_retries": []},
        "attempts": [], "empty_retries": [], "legal": False, "team": None, "thought": None, "repaired": False,
        "repairs": [], "normalised": False, "stub_pokemon": 0,
    }
    prompts = prompts_for(rules["id"])

    async def ask(messages: List[Dict[str, str]], attempt: int, marker: str, empties: List[Dict[str, Any]]):
        """(completion, answer, reasoning); raises DraftUnavailable when the provider fails."""
        for retry_empty in range(EMPTY_RETRIES + 1):
            try:
                completion = await client.generate_completion(
                    messages, max_tokens=app_cfg.ruleset.draft_max_output_tokens or app_cfg.ruleset.max_output_tokens,
                    reasoning=agent.thinking(app_cfg.ruleset)[0],
                    thinking_budget=agent.thinking(app_cfg.ruleset)[1],
                    # one upstream for the whole draft (LLMClient.sticky_routing)
                    session_id=f"draft:{app_cfg.ruleset.version}:{agent.name}:{draft_index}")
            except Exception as e:  # a request past the server's context too: the harness's limit (WS 2.3)
                raise DraftUnavailable(f"provider error at attempt {attempt}: {str(e)[:300]}") from e
            if completion.metrics.finish_reason == "context":  # cut by the server's context, not the model's cap:
                # no draft is kept, as for a provider error, and none counts against the model
                raise DraftUnavailable(f"attempt {attempt} was cut at the end of the server's context "
                                       f"({completion.metrics.prompt_tokens} prompt + "
                                       f"{completion.metrics.completion_tokens} written)")
            answer, reasoning = recover_answer(completion.text, completion.reasoning, marker)
            if answer.strip() or completion.metrics.finish_reason != "stop" or retry_empty == EMPTY_RETRIES:
                return completion, answer, reasoning
            empties.append(_attempt_record(attempt, completion, answer, reasoning, {"empty_retry": retry_empty + 1}))
            log(f"  empty reply (stop); asking again ({retry_empty + 1} of {EMPTY_RETRIES})")
        raise AssertionError("unreachable")

    def retry(answer: str, template: str, problems: List[str]) -> List[Dict[str, str]]:
        # an answer cut off while thinking is empty: some providers (Mistral) refuse an empty assistant message
        return [{"role": "assistant", "content": answer.strip() or "(empty reply: cut off at the token budget)"},
                {"role": "user", "content": template.format(problems="\n".join(f"- {p}" for p in problems))}]

    # Stage 1: six Pokémon from the legal list. `keep_picks` (an earlier draft's picks stage) skips it, for redoing
    # only the sets when the harness, not the model, spoiled them
    system = system_prompt(rules)
    base = [{"role": "system", "content": system}, {"role": "user", "content": prompts["pick"]}]
    record["picks"]["prompt_hash"] = _sha(system + prompts["pick"])
    picks: List[str] = []
    plan: Optional[str] = None
    last: List[Dict[str, str]] = []
    filled: Optional[Dict[str, Any]] = None
    if keep_picks:
        record["picks"] = json.loads(json.dumps(keep_picks))
        picks = list(keep_picks["species"])
        plan = next((a.get("thought") for a in reversed(keep_picks["attempts"]) if a.get("thought")), None)
        log(f"  picks kept from the earlier draft: {', '.join(picks)}")
    for attempt in range(1, attempts + 1 if not keep_picks else 1):
        completion, answer, reasoning = await ask(base + last, attempt, "<pokemon>", record["picks"]["empty_retries"])
        block = _tag(_THOUGHT.sub("", answer), "pokemon")
        picks, problems = check_picks(block, rules, completion.metrics.finish_reason == "length")
        record["picks"]["attempts"].append(_attempt_record(attempt, completion, answer, reasoning,
                                                           {"pokemon": picks, "problems": problems, "block": block is not None}))
        log(f"  picks {attempt}: " + (", ".join(picks) if not problems else f"{len(problems)} problem(s): {problems[0][:100]}"))
        plan = _tag(answer, "thought") or plan
        if not problems:
            record["picks"]["legal"] = True
            break
        best = _least_broken(record["picks"]["attempts"], "block") or record["picks"]["attempts"][-1]
        cut = [] if best is record["picks"]["attempts"][-1] else (
            ["Your last answer was cut off at the token cap or empty; here is your best one so far."]
            if completion.metrics.finish_reason == "length" or not answer.strip() else [])
        last = retry(best["answer"], prompts["retry_pick"], cut + best["problems"])
    if not record["picks"]["legal"]:  # the least broken picks, the rest filled with middling Pokémon
        best = _least_broken(record["picks"]["attempts"], "block")
        kept = best["pokemon"] if best else []
        stub = "\n\n".join(f"{p}\n- Protect" for p in kept) + "\n"
        filled = repair_team(app_cfg, stub, seed=f"{agent.name}:{draft_index}")
        picks = team_species(filled["team"])
        record["picks"]["repairs"] = [c for c in filled["changes"] if "replaced by" in c or "filled with" in c]
        log(f"  picks repaired: {', '.join(picks)}")
    record["picks"]["species"] = picks
    if record["picks"]["repairs"]:  # a Pokémon replaced: the draft can't be played whatever its sets, so none are asked
        record.update(team=filled["team"] if filled else None,
                      sets_skipped="its picks had a Pokémon replaced: the draft is not playable")
        log("  sets skipped: a pick was replaced, so the draft is not playable")
        finish(record)
        return record

    # Stage 2: the sets, given each pick's legal abilities, items and moves, in a fresh conversation without the list
    options = species_options(app_cfg, picks)
    shown = options_text(options, rules.get("held_items") if is_champions(rules["id"]) else None)
    intro = f"Step 1 is done. Your six Pokémon: {', '.join(picks)}." + (f" Your plan: {plan}" if plan else "")
    natures = [n["name"] for n in rules.get("natures", [])]
    system = system_prompt(rules, with_species=False)
    user = intro + "\n\n" + prompts["build"].format(options=shown, items=", ".join(rules.get("items", [])),
                                                    natures=", ".join(natures))
    base = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    record["options_hash"] = _sha(shown)  # what the model was told it could use, as given
    record["prompt_hash"] = _sha(system + user)
    last = []
    for attempt in range(1, attempts + 1):
        completion, answer, reasoning = await ask(base + last, attempt, "<team>", record["empty_retries"])
        raw, blocks = extract_team(answer)
        extra: Dict[str, Any] = {"team": raw, "blocks": blocks}
        if raw is None:
            problems = ["No <team>...</team> block found" + (" (the answer was cut off at the token budget)."
                                                             if completion.metrics.finish_reason == "length" else ".")]
        else:
            team, done = normalise_team(raw, natures)
            if done:
                extra.update(team=team, raw_team=raw, normalised=True, normalisations=done)
                record["normalised"] = True
            built = team_species(team)
            strays = [s for s in built if _id(s) not in {_id(p) for p in picks}]
            # Showdown accepts a team of fewer than six, so the six have to be checked here: Ling once closed
            # </team> after its first set and played with a lone Inteleon
            missing = [p for p in picks if _id(p) not in {_id(s) for s in built}]
            problems = ([f"{', '.join(strays)} {'is' if len(strays) == 1 else 'are'} not among the six Pokémon you "
                         f"picked ({', '.join(picks)})."] if strays else []) + \
                ([f"Your <team> block has {len(built)} Pokémon; it needs all six you picked, inside one <team>...</team> "
                  f"block. Missing: {', '.join(missing)}."] if missing else [])
            showdown = validate_team(app_cfg, team + "\n")
            extra["validator"] = showdown
            # the diagnostics explain a team that failed; a legal last block passes, whatever came before it
            problems += diagnose(team, blocks, done, showdown, rules, options) if (showdown or problems) else []
        record["attempts"].append(_attempt_record(attempt, completion, answer, reasoning, {**extra, "problems": problems}))
        log(f"  sets {attempt}: " + ("legal team" if not problems else f"{len(problems)} problem(s): {problems[0][:100]}"))
        if not problems:
            record.update(team=extra["team"], thought=_tag(answer, "thought"))
            break
        best = _least_broken(record["attempts"], "team") or record["attempts"][-1]
        cut = [] if best is record["attempts"][-1] else (
            ["Your last answer was cut off at the token cap or empty; here is your best team so far."]
            if completion.metrics.finish_reason == "length" or not answer.strip() else [])
        last = retry(best["answer"], prompts["retry_build"], cut + best["problems"])
    if record["team"] is None:  # the least broken team, repaired
        best = _least_broken(record["attempts"], "team")
        # with no team written at all, repair starts from stubs: those Pokémon's sets aren't the model's, so each
        # counts as replaced and the draft is neither played nor rated
        record["stub_pokemon"] = 0 if (best or {}).get("team") else len(picks)
        fixed = repair_team(app_cfg, ((best or {}).get("team") or "\n\n".join(f"{p}\n- Protect" for p in picks)) + "\n",
                            seed=f"{agent.name}:{draft_index}")
        record.update(team=fixed["team"], repairs=fixed["changes"], repaired_pokemon=fixed["replaced"],
                      repair_fixes=fixed["fixes"], still_illegal=fixed["problems"],
                      thought=(best or {}).get("thought") or next(
                          (a.get("thought") for a in reversed(record["attempts"]) if a.get("thought")), None))
        log(f"  sets repaired with {len(fixed['changes'])} change(s)" + (f"; still: {fixed['problems']}" if fixed["problems"] else ""))
    finish(record)
    return record


def finish(record: Dict[str, Any]) -> None:
    """Whether a draft is played, from what its repair did: a draft with a Pokémon replaced (in its picks or its
    sets, or a set the model never wrote, filled in from a stub) is not the model's own team and is neither played
    nor rated; one still illegal after repair is refused; item-, move- and stat-level fixes are allowed and flagged."""
    replaced = (len(record["picks"].get("repairs") or []) + (record.get("repaired_pokemon") or 0)
                + (record.get("stub_pokemon") or 0))
    record["repaired"] = not record["picks"]["legal"] or bool(record["repairs"])
    record["legal"] = not record["repaired"]
    record["replaced_pokemon"] = replaced
    record["refused"] = bool(record.get("still_illegal"))
    record["playable"] = replaced == 0 and not record["refused"]


def drafts_not_attempted(records: List[Dict[str, Any]], count: int, least: Optional[int]) -> Optional[Dict[str, Any]]:
    """Once a model's drafts so far can no longer reach `least` playable ones in `count` (ruleset.min_legal_drafts),
    the rest are not attempted: {drafts, why} for its first record; None while it still can."""
    done = len(records)
    own = sum(1 for r in records if r.get("playable", True))
    if not least or own + (count - done) >= least:
        return None
    return {"drafts": count - done, "why": f"{done - own} of its first {done} drafts were not its own legal team, so "
            f"it could no longer reach {least} (ruleset.min_legal_drafts)"}


def playable_drafts(record: Dict[str, Any]) -> List[Dict[str, Any]]:
    """A model's drafts that may be played, in order: every draft but those with a Pokémon replaced or still illegal
    after repair (`playable` false; drafts made before c6 have no such flag and all count)."""
    return [r for r in [record] + list(record.get("more") or []) if r.get("playable", True) and r.get("team")]


def playable_team(record: Dict[str, Any], index: int = 0) -> Optional[str]:
    """The team a model plays: with several drafts, the `index`-th of its playable ones, taken in turn."""
    drafts = playable_drafts(record)
    return drafts[index % len(drafts)]["team"] if drafts else None


def draft_count(record: Dict[str, Any]) -> int:
    """How many playable drafts a model has (fewer than ruleset.min_legal_drafts: "DNF (no legal team)")."""
    return len(playable_drafts(record))


def draft_cost(record: Dict[str, Any]) -> float:
    """What drafting cost this model under this version: every attempt of this draft, plus the drafts it replaced. A
    draft carried over from an earlier version (copied_from_version) was paid for there."""
    if record.get("copied_from_version"):
        return 0.0
    attempts = record.get("picks", {}).get("attempts", []) + record.get("attempts", [])
    more = sum(draft_cost(extra) for extra in record.get("more") or [])  # the other drafts of this version
    return sum(a.get("cost_usd") or 0 for a in attempts) + (record.get("earlier_drafts_cost_usd") or 0) + more


def save_draft(record: Dict[str, Any], drafts_dir: Path = DRAFTS_DIR) -> Path:
    """Drafts are kept per ruleset version: the version's rules (thinking budget included) shaped them. A redraft
    replaces the team but keeps a count and the cost of the drafts before it."""
    path = drafts_dir / record["format"] / record["ruleset_version"] / f"{record['config_id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        earlier = json.loads(path.read_text(encoding="utf-8"))
        record["earlier_drafts"] = (earlier.get("earlier_drafts") or 0) + 1
        record["earlier_drafts_cost_usd"] = round(draft_cost(earlier), 6)
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def load_drafts(drafts_dir: Path = DRAFTS_DIR, fmt: str = "gen9ou", version: str = "") -> Dict[str, Dict[str, Any]]:
    """{config id: draft record} for every model that drafted in this format under this ruleset version (older
    folders are named by draft version: draft-1 for s2, draft-2 and draft-3 from before drafts followed versions)."""
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted((drafts_dir / fmt / version).glob("*.json"))}

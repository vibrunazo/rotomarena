"""Benchmark versions: the exact rules a set of games was played under.

A benchmark (say "Champions BSS, own teams") has versions; each version id (ruleset.version) names one exact set of
rules: the ruleset settings, the battle format, fingerprints of the prompts and, from c6, of all the code that writes
prompt text, the Showdown commit and engine, the scoring settings and every per-model setting. The first run of a
version stores its rules in <rulesets_dir>/<version>.json; later runs refuse to start if the configuration no longer
matches (change a rule, and you start a new version), and the export only rates games whose recorded rules match.

Two regimes. s1 to c5: a game matches if every rule it recorded agrees with the stored ones (older games recorded
fewer rules), and per-model rules are judged game by game (settings_current). From c6 (ruleset.frozen) the rules are
frozen whole: a game counts only if it recorded exactly the stored rules, per-model ones included, nothing can be
changed or amended, and a changed setting needs a new version.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from rotomarena.config import AppConfig
from rotomarena.llm.client import LLMClient
from rotomarena.llm.prompts import DEX_DIR, dex_mod, system_prompt_for, user_template_for

RULESETS_DIR = Path("data/rulesets")  # the default; AppConfig.rulesets_dir is the one used
_PACKAGE = Path(__file__).resolve().parent
# The code that writes what a model reads, in battles and drafts: any change to it is a change of rules (c6). The
# battle state and its notes (prompts), the retry messages (agents), the draft prompts, diagnostics and options
# (teams) and the three Showdown helpers that list what is legal and repair a team.
PROMPT_CODE = ["llm/prompts.py", "agents/direct_llm.py", "agents/decision.py", "llm/decisions.py", "teams/draft.py",
               "teams/draft_decisions.py", "teams/format_rules.js", "teams/species_options.js",
               "teams/repair_team.js"]
# A layered version (c7) also hashes the code that reads an answer and sends a request (the client, the agent factory,
# the batch requests) and the code that judges and rates games (voids and withdrawals, the rating fit, the thinking
# tag): the advisers' finding of 13 Dec that c6 froze how a prompt is written but not how its answer is read or scored
RULES_CODE = PROMPT_CODE + ["llm/client.py", "llm/batch.py", "agents/factory.py", "results.py", "rating.py",
                            "thinking_tag.py"]
# A gameplay-only version (c8 onward) keeps batch transport outside frozen rules so polling/transport fixes
# never force a new version when gameplay is unchanged
GAMEPLAY_RULES_CODE = [f for f in RULES_CODE if f != "llm/batch.py"]
# A layered version's run settings: in the configuration, published with each run, outside the frozen rules
RUN_SETTINGS = ("roster", "cap_usd")
# A gameplay-only version (c8 onward) keeps all scheduling, pricing, and transport bookkeeping out of frozen rules:
# provider_routing stays per-model only, never top-level game_rules; schedule, price_tiers and check_run_games stay run settings
GAMEPLAY_ONLY_OMIT = ("schedule", "provider_routing", "check_run_games")


class RulesChanged(RuntimeError):
    """The configuration no longer matches the stored rules of this version."""


def _sha(*texts: str) -> str:
    return hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest()[:12]


def prompt_code_hash(files=PROMPT_CODE) -> str:
    """sha256 of the prompt-writing code (PROMPT_CODE, or RULES_CODE), line endings normalised."""
    digest = hashlib.sha256()
    for name in files:
        digest.update(name.encode("utf-8") + b"\0")
        digest.update((_PACKAGE / name).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def showdown_install(server_dir: Path) -> Dict[str, Optional[str]]:
    """The Showdown commit installed, and a hash of any local changes to it (None: none, or no git checkout)."""
    def git(*args: str) -> Optional[str]:
        try:
            return subprocess.run(["git", *args], cwd=server_dir, capture_output=True, text=True,
                                  encoding="utf-8", check=True).stdout
        except Exception:
            return None
    commit = (git("rev-parse", "HEAD") or "").strip() or None
    diff = git("diff", "HEAD") if commit else None
    return {"showdown_commit": commit, "showdown_changes": hashlib.sha256(diff.encode("utf-8")).hexdigest()
            if diff else None}


# Each control bot's code, hashed into a frozen version's per-model rules: a bot that plays differently is a new version
BOT_CODE = {"pokechamp": ["agents/pokechamp.py", "search/minimax.py", "search/simulator.py", "search/heuristics.py",
                          "search/opponent_model.py"],
            "max_damage": ["agents/heuristic.py", "search/simulator.py"],
            "random": ["agents/random.py"]}


def _code_hash(files) -> str:
    digest = hashlib.sha256()
    for name in ["agents/base.py", *files]:
        digest.update(name.encode("utf-8") + b"\0" + (_PACKAGE / name).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def per_model_settings(app_cfg: AppConfig) -> Dict[str, Dict[str, Any]]:
    """Every model's own settings under the version being played (frozen with the version from c6): its thinking
    exception and provider routing, whether it is batched, and a local model's server settings. With a schedule (c6)
    the roster's models, whatever their `active` flag, and the control bots its schedule plays; otherwise every
    active model and bot."""
    from rotomarena import local_servers

    rules = app_cfg.ruleset
    roster = set(rules.schedule.roster) if rules.schedule and rules.schedule.roster is not None else None
    bots = set(rules.schedule.bot_mirrors) if roster is not None else None
    out = {}
    for cid, agent in app_cfg.agents.items():
        if agent.role == "control" and agent.type in BOT_CODE and (cid in bots if bots is not None else agent.active):
            out[cid] = {"type": agent.type, "code": _code_hash(BOT_CODE[agent.type])}
            continue
        if agent.type not in ("direct_llm", "decision") or not (cid in roster if roster is not None else agent.active):
            continue
        entry: Dict[str, Any] = {"model": agent.model, "provider": agent.provider}
        if cid in rules.thinking_exceptions:
            entry["thinking_exception"] = rules.thinking_exceptions[cid]
        if cid in rules.provider_routing:
            entry["provider_routing"] = rules.provider_routing[cid]
        if agent.provider == "local" and agent.port:
            serve = local_servers.serve_settings(app_cfg, agent)
            if rules.gameplay_only:  # concurrency (slots) is a run-speed setting, not a gameplay rule
                serve = {k: v for k, v in serve.items() if k != "slots"}
            entry["local_server"] = {**serve, **local_servers.server_build(app_cfg, agent)}
        if agent.type == "decision":  # what it is sent with every question (Laya's input length, where a long game
            # outgrows it) and how many options it takes at once (more are asked in chunks)
            entry["decision_request"] = agent.decision_request
            entry["decision_max_options"] = agent.decision_max_options
        if agent.type == "direct_llm":  # what its battle and draft requests send, by the provider's own mapping
            reasoning, budget = agent.thinking(rules)
            client = LLMClient.from_provider_name(agent.provider or "openrouter", providers=app_cfg.providers,
                                                  model_override=agent.model)
            sent = client.thinking_fields(reasoning or "off", budget)
            # batched or not, and whether its requests carry a session_id (one upstream per game, or per draft; not
            # the id itself). Batching is for battles only: drafts go direct (llm_client_for, drafting)
            batched = bool(agent.batch.get(rules.version))
            if rules.gameplay_only:
                entry["battle_request"] = {"thinking": sent, "max_tokens": rules.max_output_tokens,
                                           "temperature": agent.temperature}
                entry["draft_request"] = {"thinking": sent,
                                          "max_tokens": rules.draft_max_output_tokens or rules.max_output_tokens,
                                          "temperature": agent.temperature}
            else:
                entry["battle_request"] = {"thinking": sent, "max_tokens": rules.max_output_tokens,
                                           "temperature": agent.temperature, "batch": batched,
                                           "session_id": "per game and player" if client.sticky_routing(batched) else None}
                entry["draft_request"] = {"thinking": sent, "max_tokens": rules.draft_max_output_tokens or rules.max_output_tokens,
                                          "temperature": agent.temperature, "batch": False,
                                          "session_id": "per draft" if client.sticky_routing(False) else None}
        out[cid] = entry
    return out


BATCH_PROVIDERS = ("anthropic/", "openai/", "google/", "amazon/")  # the providers whose batch API is a verified 50% discount


def run_problems(app_cfg: AppConfig) -> List[str]:
    """Operational checks on a scheduled run's configuration (separate from gameplay freeze_problems for c8+):
    batch provider whitelist, roster validity, unbatched bridges, and credit-funded provider pinning."""
    rules, problems = app_cfg.ruleset, []
    batched = [k for k, a in app_cfg.agents.items() if a.batch.get(rules.version)
               and not (a.model or "").startswith(BATCH_PROVIDERS)]
    if batched:
        problems.append(f"batched but not Anthropic, OpenAI, Google or Amazon: {', '.join(batched)}")
    schedule = rules.schedule
    if schedule is None:
        return problems + ["no schedule"]
    for name in ("roster", "bridges", "credit_funded"):
        if getattr(schedule, name) is None:
            problems.append(f"schedule.{name} isn't set (the user's choice)")
    slow = [b for b in schedule.bridges or [] if b in app_cfg.agents and app_cfg.agents[b].batch.get(rules.version)]
    if slow:
        problems.append(f"a batched bridge ({', '.join(slow)}): bridges play unbatched")
    unpinned = [k for k, funder in (schedule.credit_funded or {}).items()
                if (rules.provider_routing or {}).get(k) != [funder]]
    if unpinned:
        problems.append(f"credit-funded but not pinned to its funder in provider_routing: {', '.join(unpinned)}")
    unknown = [k for k in schedule.roster or [] if k not in app_cfg.agents]
    if unknown:
        problems.append(f"roster models not in the registry: {', '.join(unknown)}")
    inactive = [k for k in schedule.roster or [] if k in app_cfg.agents and not app_cfg.agents[k].active]
    if inactive:
        problems.append(f"roster models not active (the run would leave them out): {', '.join(inactive)}")
    covered = per_model_settings(app_cfg) if schedule.roster else {}
    missing = [k for k in schedule.roster or [] if k in app_cfg.agents and k not in covered]
    if missing:
        problems.append(f"roster models with no per-model settings to freeze: {', '.join(missing)}")
    return problems


def freeze_problems(app_cfg: AppConfig) -> List[str]:
    """Why a frozen version (c6 onward) can't be frozen yet: one thinking rule for every model (a budget, no
    exception set by hand, so no provider default either), and every gameplay value set. For c8 (gameplay_only),
    operational schedule/roster/credit/batch checks live in run_problems()."""
    rules, problems = app_cfg.ruleset, []
    if rules.thinking_exceptions:
        problems.append(f"a thinking exception set by hand ({', '.join(rules.thinking_exceptions)}): one rule for every model")
    if not rules.thinking_budget:
        problems.append("no thinking_budget: every model is sent one (no provider-default thinking)")
    schedule = rules.schedule
    if not rules.gameplay_only:
        problems.extend(run_problems(app_cfg))
    local_ids = (schedule.roster or []) if schedule and schedule.roster is not None else list(app_cfg.agents)
    local = [k for k in local_ids if k in app_cfg.agents and app_cfg.agents[k].provider == "local"]
    if local and not rules.local_ctx:
        problems.append("local models in the roster and no local_ctx: measure it first (ladder local-context on a "
                        "local 20-turn game)")
    if rules.decision_draft_sampling is None:
        problems.append("decision_draft_sampling isn't set (the user's choice, after the scratch test)")
    return problems


def current_rules(app_cfg: AppConfig) -> Dict[str, Any]:
    """Everything that decides how a game of this version is played, as recorded in every match."""
    # A rule left unset isn't recorded, so a new optional setting doesn't change the rules of earlier versions
    dumped = app_cfg.ruleset.model_dump()
    if app_cfg.ruleset.gameplay_only:
        for key in GAMEPLAY_ONLY_OMIT:
            dumped.pop(key, None)
        if app_cfg.ruleset.team_mode == "draft":
            dumped.pop("teams", None)
    elif app_cfg.ruleset.layered and dumped.get("schedule"):  # the roster and the cap are run settings (c7)
        dumped["schedule"] = {k: v for k, v in dumped["schedule"].items() if k not in RUN_SETTINGS}
    rules = {**{k: v for k, v in dumped.items() if v is not None and v != {}},
             # the battle prompt as this format uses it (Gen 9 OU's as written)
             "battle_prompt": _sha(system_prompt_for(app_cfg.ruleset.format, app_cfg.ruleset.pick,
                                                     app_cfg.ruleset.answer_attempts or 1, app_cfg.ruleset.battle_state or 1),
                                   user_template_for(app_cfg.ruleset.battle_state or 1))}
    if (app_cfg.ruleset.battle_state or 1) >= 2:  # the Showdown texts the state quotes
        rules["dex_text"] = _sha((DEX_DIR / f"{dex_mod(app_cfg.ruleset.format)}.json").read_text(encoding="utf-8"))
    from rotomarena.agents import decision  # imported here, like the drafts below
    rules["decision_prompt"] = _sha(decision.TURN_INSTRUCTIONS, decision.LEAD_INSTRUCTIONS)
    if app_cfg.ruleset.team_mode == "draft":
        from rotomarena.teams import draft, draft_decisions  # imported here: drafting imports the agent factory
        p = draft.prompts_for(app_cfg.ruleset.format)
        rules["draft_prompt"] = _sha(p["system"], p["pick"], p["build"], p["retry_pick"], p["retry_build"],
                                     draft.PROMPT_VERSION, str(draft.ATTEMPTS))
        rules["control_team"] = "opponent's"  # a control bot (Chimps at the Zoo) borrows its opponent's own team
        rules["decision_draft_prompt"] = _sha(
            draft_decisions.PICK_INSTRUCTIONS, draft_decisions.SET_INSTRUCTIONS, draft_decisions.MOVE_INSTRUCTIONS,
            json.dumps(draft_decisions.spreads_for(app_cfg.ruleset.format)), draft_decisions.DECISION_DRAFT_VERSION)
    if app_cfg.ruleset.frozen:
        problems = freeze_problems(app_cfg)
        if problems:
            raise RulesChanged(f"version {app_cfg.ruleset.version!r} can't be frozen yet: " + "; ".join(problems))
        # the format as Showdown resolves it (clauses, bans, legal species, items, Megas): RotomArena's own copy of
        # Champions (server/custom_formats.js) and Showdown's data alike
        from rotomarena.teams.draft import format_rules
        rules["format_rules"] = hashlib.sha256(json.dumps(format_rules(app_cfg), sort_keys=True).encode("utf-8")).hexdigest()
        rules.update(showdown_install(Path(app_cfg.server.server_dir)))
        dex = (json.loads((DEX_DIR / f"{dex_mod(app_cfg.ruleset.format)}.json").read_text(encoding="utf-8"))
               if (app_cfg.ruleset.battle_state or 1) >= 2 else None)  # the texts the battle state quotes
        if dex is not None and dex.get("showdown_commit") != rules["showdown_commit"]:
            raise RulesChanged(f"data/dex/ was dumped from Showdown {dex.get('showdown_commit')}, but "
                               f"{rules['showdown_commit']} is installed: dump it again (scripts/dump_dex_text.js)")
        rules["engine"] = app_cfg.server.engine
        rules["prompt_code"] = prompt_code_hash()
        if app_cfg.ruleset.layered:
            rules["rules_code"] = prompt_code_hash(GAMEPLAY_RULES_CODE if app_cfg.ruleset.gameplay_only else RULES_CODE)
        if not app_cfg.ruleset.gameplay_only:
            rules["price_tiers"] = [t.model_dump() for t in app_cfg.price_tiers]
        rules["per_model"] = per_model_settings(app_cfg)
    return rules


def rules_hash(rules: Dict[str, Any]) -> str:
    """sha256 of a version's rules (its stored file's "rules", keys sorted): what a draft records it was made under
    and what is published before a frozen version's first game."""
    return hashlib.sha256(json.dumps(rules, sort_keys=True).encode("utf-8")).hexdigest()


def model_view(rules: Dict[str, Any], config_id: str) -> Dict[str, Any]:
    """A layered version's rules as one model is bound by them: the game rules and its own per-model entry."""
    return {**{k: v for k, v in rules.items() if k != "per_model"},
            "per_model": {config_id: (rules.get("per_model") or {}).get(config_id)}}


def draft_rules_hash(rules: Dict[str, Any], config_id: str) -> str:
    """What a draft records it was made under: the whole rules' hash (c6), or the model's view of them (layered,
    so a model joining later changes no earlier model's drafts)."""
    return rules_hash(model_view(rules, config_id) if rules.get("layered") else rules)


def rules_file(version: str, rulesets_dir: Path = RULESETS_DIR) -> Path:
    return Path(rulesets_dir) / f"{version}.json"


def stored_record(version: str, rulesets_dir: Path = RULESETS_DIR) -> Optional[Dict[str, Any]]:
    path = rules_file(version, rulesets_dir)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def stored_rules(version: str, rulesets_dir: Path = RULESETS_DIR) -> Optional[Dict[str, Any]]:
    record = stored_record(version, rulesets_dir)
    return record["rules"] if record else None


# Rules about one model (its thinking exception, its provider routing). Before c6 a version's rules left them out:
# a game counted while each of its players' entries were still the ones configured (settings_current), so changing
# one model's entry retired and replayed only that model's games. From c6 they are frozen with the version.
PER_MODEL_RULES = ("thinking_exceptions", "provider_routing", "agent_versions")


def _version_rules(rules: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in rules.items() if k not in PER_MODEL_RULES}


def model_rules(rules: Dict[str, Any], config_id: str) -> Dict[str, Any]:
    """This model's entries in the per-model rules ({rule: its entry, or None})."""
    return {k: (rules.get(k) or {}).get(config_id) for k in PER_MODEL_RULES}


def settings_current(match: Any, app_cfg: AppConfig) -> bool:
    """Whether every player of this game played under the per-model rules its version configures now (s1-c5; a
    frozen version's per-model rules can't change, so its games always are)."""
    if (match.ruleset or {}).get("frozen"):
        return True
    ruleset = app_cfg.rulesets.get((match.ruleset or {}).get("version", ""))
    if ruleset is None:
        return True  # a version no longer configured: nothing to compare with
    now = ruleset.model_dump()
    return all(model_rules(match.ruleset or {}, p.config_id) == model_rules(now, p.config_id) for p in match.players)


def register(app_cfg: AppConfig, rulesets_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Stores this version's rules on its first run; raises RulesChanged if they no longer match. A frozen version
    (c6 onward) is compared whole, per-model rules included, and refuses a stored file that carries amendments."""
    rulesets_dir = Path(rulesets_dir or app_cfg.rulesets_dir)
    rules = current_rules(app_cfg)
    version = app_cfg.ruleset.version
    record = stored_record(version, rulesets_dir)
    if record is None:
        path = rules_file(version, rulesets_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {"version": version, "registered_at": datetime.datetime.now(datetime.timezone.utc)
                  .isoformat(timespec="seconds"), "rules": rules}
        if app_cfg.ruleset.layered and not app_cfg.ruleset.gameplay_only and app_cfg.ruleset.schedule:
            record["roster"] = list(app_cfg.ruleset.schedule.roster or [])
        path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        return rules
    stored = record["rules"]
    if stored.get("frozen"):
        if record.get("amendments"):
            raise RulesChanged(f"version {version!r} is frozen and takes no amendment: a rule change is a new version")
        if stored.get("layered"):
            schedule = app_cfg.ruleset.schedule
            roster = None if stored.get("gameplay_only") else (list(schedule.roster or []) if schedule else [])
            return _register_layered(record, rules, rules_file(version, rulesets_dir), roster)
    else:
        stored, rules = _version_rules(stored), _version_rules(rules)  # per-model rules change game by game
    changed = sorted(k for k in set(stored) | set(rules) if stored.get(k) != rules.get(k))
    if changed:
        raise RulesChanged(f"the rules of version {version!r} changed ({', '.join(changed)}): give the new rules a new "
                           f"ruleset.version, so its games are not rated together with the old ones")
    return rules


def _register_layered(record: Dict[str, Any], rules: Dict[str, Any], path: Path,
                      roster: Optional[List[str]] = None) -> Dict[str, Any]:
    """A layered version's check (c7): the game rules exactly as stored; each model's stored entry unchanged; a
    model with no stored entry joins (its entry stored now, with the date, never to change). The roster, a run
    setting, only grows: models are added at its end, none removed or moved (the record keeps it)."""
    stored = record["rules"]
    kept = record.get("roster")
    if roster is not None and kept is not None and roster[:len(kept)] != kept:
        raise RulesChanged(f"the roster of version {record['version']!r} may only grow at its end: it was "
                           f"{', '.join(kept)}")
    base = sorted(k for k in set(stored) | set(rules) if k != "per_model" and stored.get(k) != rules.get(k))
    if base:
        raise RulesChanged(f"the game rules of version {record['version']!r} changed ({', '.join(base)}): a rule "
                           f"change is a new version")
    entries, now = stored.get("per_model") or {}, rules.get("per_model") or {}
    changed = sorted(k for k in now if k in entries and entries[k] != now[k])
    if changed:
        raise RulesChanged(f"per-model settings of version {record['version']!r} changed ({', '.join(changed)}): a "
                           f"model's settings never change once stored")
    joining = sorted(k for k in now if k not in entries)
    if roster is not None and roster != kept:
        record["roster"] = roster
        if not joining:
            path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    if joining:
        stamp = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        stored["per_model"] = {**entries, **{k: now[k] for k in joining}}
        record["joined"] = {**record.get("joined", {}), **{k: stamp for k in joining}}
        path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return stored


def same_rules(recorded: Dict[str, Any], stored: Dict[str, Any], players: Optional[List[str]] = None) -> bool:
    """Whether a game was played under its version's stored rules. Frozen versions (c6 onward): exactly the stored
    rules, every key; a layered one (c7) the game rules exactly and its own players' per-model entries. s1-c5: every
    rule the game recorded agrees (games from before a rule was recorded, such as the prompt fingerprints, are judged
    on what they did record), per-model rules aside."""
    if stored.get("layered"):
        stored_pm = stored.get("per_model") or {}
        return (players is not None
                and all(p in stored_pm and model_view(recorded, p) == model_view(stored, p) for p in players)
                and {k: v for k, v in recorded.items() if k != "per_model"}
                == {k: v for k, v in stored.items() if k != "per_model"})
    if stored.get("frozen"):
        return recorded == stored
    return all(stored.get(k) == v for k, v in recorded.items() if k in stored and k not in PER_MODEL_RULES)


def _file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def preregistration(app_cfg: AppConfig) -> Dict[str, Any]:
    """What is published before a frozen version's first game: the hash of its stored rules file and of its rules,
    the repo commit, the Showdown commit, and for every model each draft: the hash of its team as Showdown receives
    it, the hash of its draft record, the rules it was made under, and whether it is played. Run after the drafts and
    before game one; it refuses a version that isn't frozen or has no stored rules."""
    from rotomarena.teams.draft import playable_drafts
    from rotomarena.teams.loader import parse_smogon_team, team_hash

    version = app_cfg.ruleset.version
    path = rules_file(version, app_cfg.rulesets_dir)
    stored = stored_rules(version, app_cfg.rulesets_dir)
    if not stored or not stored.get("frozen"):
        raise RulesChanged(f"version {version!r} has no stored frozen rules: register it first (ruleset.frozen)")
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], capture_output=True,
                                    text=True, check=True).stdout.strip())
    except Exception:
        commit, dirty = None, None
    drafts_dir = Path(app_cfg.drafts_dir) / app_cfg.ruleset.format / version
    models = {}
    for record_path in sorted(drafts_dir.glob("*.json")):
        record = json.loads(record_path.read_text(encoding="utf-8"))
        playable = {id(d) for d in playable_drafts(record)}
        models[record_path.stem] = {
            "record_sha256": _file_sha(record_path),
            **({"rules_view_hash": draft_rules_hash(stored, record_path.stem)} if stored.get("layered") else {}),
            "drafts": [{"draft_index": d.get("draft_index") or i, "team_hash": team_hash(parse_smogon_team(d["team"]))
                        if d.get("team") else None, "rules_hash": d.get("rules_hash"), "played": id(d) in playable,
                        "options_hash": d.get("options_hash")}
                       for i, d in enumerate([record] + list(record.get("more") or []), 1)],
        }
    game_rules = {k: v for k, v in stored.items() if k != "per_model"}
    return {"version": version, "rules_file_sha256": _file_sha(path), "rules_hash": rules_hash(stored),
            # layered (c7): the game rules apart, which no joining model changes, and each model's view (above)
            **({"game_rules_hash": rules_hash(game_rules)} if stored.get("layered") else {}),
            "repo_commit": commit, "repo_uncommitted_changes": dirty, "showdown_commit": stored.get("showdown_commit"),
            "prompt_code": stored.get("prompt_code"), "models": models}

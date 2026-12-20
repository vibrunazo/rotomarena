"""c6's check-run gate and budget (docs/plan-epoch-verified.md, WS 2.3).

A model's first games are its check run (its bot mirrors). Once it has fault_rate_min_decisions non-forced decisions,
a fault rate over fault_rate_threshold withdraws it, DNF (fault rate), its games published and unrated; the same
threshold holds for the whole run. When its check run is done, the cost test: its billed cost per game there times
its tier's game target, plus its drafts, against the per-entrant ceiling and against what is left of the cap, where
what is left is the cap minus the maintainer's spend so far and minus what the models already admitted are still
projected to spend (no admitted model is cut short). Models are decided in the roster's published order; one that
doesn't fit is "Not run (cost)", its games published and unrated. A credit-funded model skips the cost test and its
spend never counts toward the cap. Decisions are kept in <rulesets_dir>/<version>.run.json (with any probes'
spend), since what was left of the cap when a model's turn came can't be recomputed from its games later.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from rotomarena.config import AppConfig
from rotomarena.results import withdrawals
from rotomarena.schedule import own_team_target, tier_counts, tier_of


def run_file(app_cfg: AppConfig, version: Optional[str] = None) -> Path:
    return Path(app_cfg.rulesets_dir) / f"{version or app_cfg.ruleset.version}.run.json"


def load_run(app_cfg: AppConfig, version: Optional[str] = None) -> Dict[str, Any]:
    """{"admitted": [...], "not_run": {id: why}, "probes": [{"usd", "note"}]}: the run's decisions and probe spend."""
    path = run_file(app_cfg, version)
    run = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    out = {"admitted": run.get("admitted", []), "not_run": run.get("not_run", {}), "probes": run.get("probes", [])}
    if "run_changes" in run:
        out["run_changes"] = run["run_changes"]
    if "cost_paused" in run:
        out["cost_paused"] = run["cost_paused"]
    return out


def save_run(app_cfg: AppConfig, run: Dict[str, Any]) -> None:
    path = run_file(app_cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")


def credit_funded(app_cfg: AppConfig) -> Dict[str, str]:
    return (app_cfg.ruleset.schedule.credit_funded or {}) if app_cfg.ruleset.schedule else {}


def billed(matches, config_id: str) -> List[float]:
    """Its billed cost in each of these games (what was spent)."""
    out = []
    for m in matches:
        me = next((p for p in m.players if p.config_id == config_id), None)
        if me is not None:
            out.append(sum((b.llm_metrics or {}).get("cost_usd", 0.0) for b in m.breadcrumbs if b.agent_name == me.username))
    return out


def version_games(state) -> list:
    """Every game loaded for the version, rated or not: a game left unrated (a DNF's, a not-run model's, one under
    other rules) was still paid for, and a withdrawal is judged on every game (12 Dec review: spend and withdrawals
    read only the rated ones, so an unrated model's games dropped out of the cap)."""
    return list(state.matches) + [m for m, _, _ in getattr(state, "excluded", ())]


def spend(app_cfg: AppConfig, state, drafts: Dict[str, Dict[str, Any]], run: Dict[str, Any]) -> float:
    """The maintainer's own spend under the version: every game's billed cost (version_games) and every draft's
    cost for models not paid by credits, and the probes."""
    from rotomarena.teams.draft import draft_cost

    funded = credit_funded(app_cfg)
    matches = version_games(state)
    games = sum(c for cid in {p.config_id for m in matches for p in m.players} if cid not in funded
                for c in billed(matches, cid))
    return games + sum(draft_cost(d) for cid, d in drafts.items() if cid not in funded) + \
        sum(p.get("usd", 0.0) for p in run["probes"])


def budget(app_cfg: AppConfig) -> Tuple[float, Optional[float]]:
    """(cap, pause point) of the version played: a layered version's from ladder.budget (run settings, liftable);
    c6's frozen schedule.cap_usd, with no pause."""
    rules = app_cfg.ruleset
    if rules.layered:
        b = app_cfg.ladder.budget.get(rules.version)
        if b is None:
            raise ValueError(f"version {rules.version!r} is layered and has no ladder.budget entry")
        return b.cap_usd, b.pause_at_usd
    return rules.schedule.cap_usd, None


def rulings(app_cfg: AppConfig, version: Optional[str] = None):
    """The maintainer's rulings on a layered version's paused models (ladder.served_names), or None."""
    return app_cfg.ladder.served_names.get(version or app_cfg.ruleset.version)


def tier_games(tier: str, app_cfg: AppConfig, slow: bool, free_peers: int = 0, config_id: str = "") -> int:
    """A model's game count: its bot mirrors, own-team games and mirror pairs (the free round robin by its peers).
    Exact for a paid or very expensive model (schedule.plan_wave never pulls one past it). A bridge plays one own-team
    game against every other paid and very expensive model instead of neighbour sets: counted here as one against
    every other model of the roster, a bound (later models' tiers aren't known yet), and it takes overflow only when
    no free model can."""
    from rotomarena.schedule import target_override

    schedule = app_cfg.ruleset.schedule
    counts = tier_counts(tier, schedule)
    own_override = target_override(app_cfg, config_id, "own_team") if config_id else None
    mirror_override = target_override(app_cfg, config_id, "mirror") if config_id else None
    if own_override is not None:
        own = own_override
    elif config_id and config_id in (schedule.bridges or []):
        # Bridges play bridge duty only against non-free roster models (never against free local/:free models)
        own = len([
            m for m in (schedule.roster or []) if m != config_id
            and (ag := app_cfg.agents.get(m)) is not None
            and ag.provider != "local" and not (ag.model or "").endswith(":free")
        ])
    elif tier == "free" and not slow:
        own = free_peers * schedule.free_round_robin_games
    else:
        own = own_team_target(tier, schedule, slow)
    mirror = mirror_override if mirror_override is not None else counts.mirror_model_pairs * 2
    return sum(schedule.bot_mirrors.values()) + own + mirror


def check_run_done(app_cfg: AppConfig, state, config_id: str) -> bool:
    bots = app_cfg.ruleset.schedule.bot_mirrors
    return all(state.games(config_id, bot, "mirror") >= n for bot, n in bots.items() if bot in app_cfg.agents)


def _run_settings_snapshot(app_cfg: AppConfig) -> Dict[str, Any]:
    """Snapshot of all operational run settings for c8's audit log (outside frozen gameplay rules)."""
    version = app_cfg.ruleset.version
    schedule = app_cfg.ruleset.schedule
    hold = app_cfg.ladder.hold.get(version)
    bud = app_cfg.ladder.budget.get(version)
    batched = sorted(k for k, a in app_cfg.agents.items() if a.batch.get(version))
    return {
        "roster": list(schedule.roster or []) if schedule else [],
        "per_entrant_usd": schedule.per_entrant_usd if schedule else None,
        "tier_edge_usd": schedule.tier_edge_usd if schedule else None,
        "games_per_set": schedule.games_per_set if schedule else None,
        "bot_mirrors": dict(schedule.bot_mirrors or {}) if schedule else {},
        "bridges": list(schedule.bridges or []) if schedule else [],
        "slow_models": list(schedule.slow_models or []) if schedule else [],
        "credit_funded": dict(schedule.credit_funded or {}) if schedule else {},
        "not_run_before": dict(schedule.not_run_before or {}) if schedule else {},
        "hold": hold.model_dump() if hold else None,
        "budget": bud.model_dump() if bud else None,
        "game_targets": dict((app_cfg.ladder.game_targets or {}).get(version) or {}),
        "batched": batched,
    }


def _record_run_change(app_cfg: AppConfig, run: Dict[str, Any]) -> None:
    """Append a timestamped snapshot to run['run_changes'] whenever operational run settings change (c8+)."""
    import datetime

    snap = _run_settings_snapshot(app_cfg)
    history = run.setdefault("run_changes", [])
    if not history or history[-1].get("settings") != snap:
        history.append({
            "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "settings": snap,
        })


def admit(app_cfg: AppConfig, state, drafts: Dict[str, Dict[str, Any]], costs: Dict[str, Optional[float]],
          log=print, held=(), playable=None) -> Dict[str, Any]:
    """Decides, in the roster's order, each model whose check run is done: admitted, or Not run (cost). Stops at the
    first model still in its check run (a later one can't be admitted ahead of it). A held model (schedule.held, or
    one sitting out for now) is passed over, undecided, until it can play, and so is one outside `playable`
    (ladder.round_robin_ids: who can play at all; None: everyone). A layered version (c7) turns a model away only past
    the per-entrant ceiling: one that doesn't fit what is left of its liftable cap waits. A gameplay-only version (c8)
    treats per_entrant_usd as a soft scheduling pause too (never permanently locking a model out or unrating its
    games), releases budget reservations for removed or held models, and logs run-setting changes."""
    from rotomarena.teams.draft import draft_cost

    schedule = app_cfg.ruleset.schedule
    layered = bool(app_cfg.ruleset.layered)
    gameplay_only = bool(app_cfg.ruleset.gameplay_only)
    cap, _ = budget(app_cfg)
    run = load_run(app_cfg)
    if gameplay_only:
        _record_run_change(app_cfg, run)
    funded = credit_funded(app_cfg)
    spent = spend(app_cfg, state, drafts, run)
    gone = withdrawals(version_games(state), state_rules(app_cfg), rulings(app_cfg))
    active_roster = set(schedule.roster or [])
    held_set = set(held or ())
    cost_paused: List[str] = []

    def projected_left(cid: str) -> float:
        """What an admitted model's games still to play are projected to cost (its billed cost per game so far)."""
        games = billed(state.matches, cid)
        tier = tier_of(costs.get(cid), schedule) or "paid"
        target = tier_games(tier, app_cfg, cid in schedule.slow_models, config_id=cid)
        return max(target - len(games), 0) * (sum(games) / max(len(games), 1))

    for cid in schedule.roster or []:
        if cid in run["admitted"] or (not gameplay_only and cid in run["not_run"]) or cid in gone or cid in held_set:
            continue
        if playable is not None and cid not in playable:
            continue  # DNF (no legal team) or no team at all: no check run to wait for
        if not check_run_done(app_cfg, state, cid):
            break  # admission keeps the published order
        if cid in funded:
            run["admitted"].append(cid)
            log(f"admitted {cid} (credit-funded by {funded[cid]}: outside the cap)")
            continue
        games = billed(state.matches, cid)
        per_game = sum(games) / len(games) if games else 0.0
        tier = tier_of(costs.get(cid), schedule) or "paid"
        drafted = draft_cost(drafts.get(cid) or {})
        entry = per_game * tier_games(tier, app_cfg, cid in schedule.slow_models, config_id=cid) + drafted
        # the spend already holds its games so far and its drafts; removed or held models reserve no future spend in c8
        reserved = sum(
            projected_left(a) for a in run["admitted"]
            if a not in funded and a not in gone and (not gameplay_only or (a in active_roster and a not in held_set))
        )
        left = cap - spent - reserved
        to_come = entry - sum(games) - drafted
        if entry > schedule.per_entrant_usd and gameplay_only:
            cost_paused.append(cid)
            log(f"{cid} paused on cost: projected ${entry:.2f} exceeds ${schedule.per_entrant_usd:.2f} "
                f"per_entrant_usd (already-played games stay rated; raise per_entrant_usd or adjust game_targets to continue)")
            continue
        if entry > schedule.per_entrant_usd or (to_come > 0 and to_come > left and not layered):
            run["not_run"][cid] = (f"Not run (cost): projected ${entry:.2f} for its {tier} tier's games and drafts, "
                                   f"against the ${schedule.per_entrant_usd:.2f} per-entrant ceiling and ${left:.2f} "
                                   f"left of the ${cap:.2f} cap")
            log(f"{cid}: {run['not_run'][cid]}")
        elif to_come > 0 and to_come > left:
            log(f"{cid} waits: ${to_come:.2f} still to play, ${left:.2f} left of the ${cap:.2f} cap (ladder.budget; "
                f"admission resumes when it is lifted)")
            break
        else:
            run["admitted"].append(cid)
            log(f"admitted {cid}: projected ${entry:.2f} ({tier} tier)")
    if gameplay_only:
        run["cost_paused"] = cost_paused
    save_run(app_cfg, run)
    return run


def state_rules(app_cfg: AppConfig) -> Dict[str, Any]:
    from rotomarena.rulesets import stored_rules

    return stored_rules(app_cfg.ruleset.version, app_cfg.rulesets_dir) or {}


def unrated_models(rules: Dict[str, Any], matches, run: Dict[str, Any], rulings=None) -> Dict[str, Tuple[str, Optional[str]]]:
    """{config id: (why, from match id or None)} for models whose games a frozen version publishes unrated: DNF
    (fault rate) and (before c8) Not run (cost), every game; a layered version's confirmed served-model change, from
    the game the maintainer named on. In a gameplay-only version (c8+), cost caps only stop future games and NEVER
    unrate already-played games."""
    out: Dict[str, Tuple[str, Optional[str]]] = {}
    for cid, why in withdrawals(matches, rules, rulings).items():
        if why.startswith("DNF"):
            out[cid] = (why, None)
        elif rules.get("layered") and rulings is not None and cid in rulings.changed:
            out[cid] = (why, rulings.changed[cid].match_id)
    if not rules.get("gameplay_only"):
        out.update({cid: (why, None) for cid, why in run.get("not_run", {}).items()})
    return out

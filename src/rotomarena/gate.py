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
from typing import Any, Dict, List, Optional

from rotomarena.config import AppConfig
from rotomarena.results import withdrawals
from rotomarena.schedule import own_team_target, tier_counts, tier_of


def run_file(app_cfg: AppConfig, version: Optional[str] = None) -> Path:
    return Path(app_cfg.rulesets_dir) / f"{version or app_cfg.ruleset.version}.run.json"


def load_run(app_cfg: AppConfig, version: Optional[str] = None) -> Dict[str, Any]:
    """{"admitted": [...], "not_run": {id: why}, "probes": [{"usd", "note"}]}: the run's decisions and probe spend."""
    path = run_file(app_cfg, version)
    run = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {"admitted": run.get("admitted", []), "not_run": run.get("not_run", {}), "probes": run.get("probes", [])}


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


def spend(app_cfg: AppConfig, matches, drafts: Dict[str, Dict[str, Any]], run: Dict[str, Any]) -> float:
    """The maintainer's own spend under the version: every game's billed cost and every draft's cost for models not
    paid by credits, and the probes."""
    from rotomarena.teams.draft import draft_cost

    funded = credit_funded(app_cfg)
    games = sum(c for cid in {p.config_id for m in matches for p in m.players} if cid not in funded
                for c in billed(matches, cid))
    return games + sum(draft_cost(d) for cid, d in drafts.items() if cid not in funded) + \
        sum(p.get("usd", 0.0) for p in run["probes"])


def tier_games(tier: str, app_cfg: AppConfig, slow: bool, free_peers: int = 0, config_id: str = "") -> int:
    """A model's game count: its bot mirrors, own-team games and mirror pairs (the free round robin by its peers).
    Exact for a paid or very expensive model (schedule.plan_wave never pulls one past it). A bridge plays one own-team
    game against every other paid and very expensive model instead of neighbour sets: counted here as one against
    every other model of the roster, a bound (later models' tiers aren't known yet), and it takes overflow only when
    no free model can."""
    schedule = app_cfg.ruleset.schedule
    counts = tier_counts(tier, schedule)
    if config_id and config_id in (schedule.bridges or []):
        own = len([m for m in schedule.roster or [] if m != config_id])
    elif tier == "free" and not slow:
        own = free_peers * schedule.free_round_robin_games
    else:
        own = own_team_target(tier, schedule, slow)
    return sum(schedule.bot_mirrors.values()) + own + counts.mirror_model_pairs * 2


def check_run_done(app_cfg: AppConfig, state, config_id: str) -> bool:
    bots = app_cfg.ruleset.schedule.bot_mirrors
    return all(state.games(config_id, bot, "mirror") >= n for bot, n in bots.items() if bot in app_cfg.agents)


def admit(app_cfg: AppConfig, state, drafts: Dict[str, Dict[str, Any]], costs: Dict[str, Optional[float]],
          log=print, held=()) -> Dict[str, Any]:
    """Decides, in the roster's order, each model whose check run is done: admitted, or Not run (cost). Stops at the
    first model still in its check run (a later one can't be admitted ahead of it). A held model (schedule.held) is
    passed over, undecided, until the hold is lifted. Saves and returns the run."""
    from rotomarena.teams.draft import draft_cost

    schedule = app_cfg.ruleset.schedule
    run = load_run(app_cfg)
    funded = credit_funded(app_cfg)
    spent = spend(app_cfg, state.matches, drafts, run)
    gone = withdrawals(state.matches, state_rules(app_cfg))

    def projected_left(cid: str) -> float:
        per_game = sum(billed(state.matches, cid)) / max(len(billed(state.matches, cid)), 1)
        tier = tier_of(costs.get(cid), schedule) or "paid"
        target = tier_games(tier, app_cfg, cid in schedule.slow_models, config_id=cid)
        return max(target - len(billed(state.matches, cid)), 0) * per_game

    for cid in schedule.roster or []:
        if cid in run["admitted"] or cid in run["not_run"] or cid in gone or cid in held:
            continue
        if not check_run_done(app_cfg, state, cid):
            break  # admission keeps the published order
        if cid in funded:
            run["admitted"].append(cid)
            log(f"admitted {cid} (credit-funded by {funded[cid]}: outside the cap)")
            continue
        games = billed(state.matches, cid)
        per_game = sum(games) / len(games) if games else 0.0
        tier = tier_of(costs.get(cid), schedule) or "paid"
        entry = per_game * tier_games(tier, app_cfg, cid in schedule.slow_models, config_id=cid) + draft_cost(drafts.get(cid) or {})
        reserved = sum(projected_left(a) for a in run["admitted"] if a not in funded)
        left = schedule.cap_usd - spent - reserved
        if entry > schedule.per_entrant_usd or (entry - sum(games)) > left:
            run["not_run"][cid] = (f"Not run (cost): projected ${entry:.2f} for its {tier} tier's games and drafts, "
                                   f"against the ${schedule.per_entrant_usd:.2f} per-entrant ceiling and ${left:.2f} "
                                   f"left of the ${schedule.cap_usd:.2f} cap")
            log(f"{cid}: {run['not_run'][cid]}")
        else:
            run["admitted"].append(cid)
            log(f"admitted {cid}: projected ${entry:.2f} ({tier} tier)")
    save_run(app_cfg, run)
    return run


def state_rules(app_cfg: AppConfig) -> Dict[str, Any]:
    from rotomarena.rulesets import stored_rules

    return stored_rules(app_cfg.ruleset.version, app_cfg.rulesets_dir) or {}


def unrated_models(rules: Dict[str, Any], matches, run: Dict[str, Any]) -> Dict[str, str]:
    """{config id: why} for models whose games a frozen version publishes unrated: DNF (fault rate) and Not run
    (cost). A model withdrawn because its served model changed keeps its games rated."""
    out = {cid: why for cid, why in withdrawals(matches, rules).items() if why.startswith("DNF")}
    out.update(run.get("not_run", {}))
    return out

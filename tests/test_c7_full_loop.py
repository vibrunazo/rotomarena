"""The real run loop on the tracked c7 configuration, its games played by stand-ins (13 Dec, the advisers' rehearsal):
the real admission, planner, budget and pause, with a model that can never play mid-roster, a model paused for its
served name after its check run, and a model sitting out in the middle of its check run. Before freezing c7 and again
on its real drafts: the run must end with every model decided, or halt saying which aren't, never stall."""

import asyncio
import itertools
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from rotomarena.config import AppConfig, BudgetConfig
from rotomarena.telemetry.breadcrumbs import MatchPlayer, MatchTelemetry, TurnBreadcrumb

ROOT = Path(__file__).resolve().parents[1]


def tracked_c7():
    cfg = AppConfig.load(ROOT / "config.yaml").playing("c7")
    if not cfg.ruleset.layered:
        pytest.skip("c7 isn't the layered version in this checkout")
    return cfg


class Ledger:
    """Games as a LadderState shows them: rated matches, none excluded, counts per (pair, kind)."""

    def __init__(self):
        self.matches, self.excluded, self.ladders, self.outcomes = [], [], None, []
        self.kind_games = {}

    def games(self, a, b, kind=None):
        return self.kind_games.get((frozenset((a, b)), kind), 0)


def stand_in_game(cfg, n, a, b, kind, cost):
    players = [MatchPlayer(config_id=x, display_name=x, agent_type=cfg.agents[x].type, username=x, role=r)
               for x, r in ((a, "p1"), (b, "p2"))]
    crumbs = [TurnBreadcrumb(turn=1, agent_name=x, agent_type=cfg.agents[x].type, decision_source="model",
                             llm_metrics={"cost_usd": cost[x], "list_cost_usd": cost[x]}) for x in (a, b)]
    return MatchTelemetry(match_id=f"match_20261214_{n:06d}_{a}_vs_{b}_g1", ruleset={"version": "c7"},
                          match_kind=kind, players=players, winner=a, total_turns=1, breadcrumbs=crumbs)


def rehearse(monkeypatch, cfg, never=(), paused_after_check=(), rests_in_check=()):
    """Runs two_ladders_run to its end on stand-ins; returns (run decisions, ledger, log)."""
    from rotomarena import gate, ladder, schedule

    roster = cfg.ruleset.schedule.roster
    hold = cfg.ladder.hold.get("c7")
    estimates = hold.estimates if hold else {}
    cost = {k: (0.0 if (a.provider == "local" or (a.model or "").endswith(":free") or not a.is_model
                        or k in (cfg.ruleset.schedule.credit_funded or {}))
                else estimates.get(k, 0.03)) for k, a in cfg.agents.items()}
    ledger, decisions, log = Ledger(), {"admitted": [], "not_run": {}, "probes": []}, []
    serial = itertools.count(1)
    rested = set()
    bots = set(cfg.ruleset.schedule.bot_mirrors)

    def withdrawn():
        return {k: "paused: served model changed? (stand-in)" for k in paused_after_check
                if gate.check_run_done(cfg, ledger, k)}

    async def play_set(a, b, app_cfg, done, games, match_kind=None, **kw):
        for x in (a, b):
            if x in rests_in_check and x not in rested and 0 < sum(ledger.games(x, y, "mirror") for y in bots):
                rested.add(x)
                raise ladder.ModelUnavailable("a provider limit (stand-in)", [x])
        for _ in range(games - done):
            ledger.matches.append(stand_in_game(cfg, next(serial), a, b, match_kind, cost))
            key = (frozenset((a, b)), match_kind)
            ledger.kind_games[key] = ledger.kind_games.get(key, 0) + 1
        await asyncio.sleep(0)
        return games - done

    monkeypatch.setattr(ladder, "version_state", lambda *a, **kw: ledger)
    monkeypatch.setattr(ladder, "round_robin_ids", lambda *a, **kw: [k for k in roster if k not in never
                                                                     and k not in withdrawn()] + sorted(bots))
    monkeypatch.setattr(ladder, "load_drafts", lambda *a, **kw: {})
    monkeypatch.setattr(ladder, "play_set", play_set)
    monkeypatch.setattr(ladder, "load_matches", lambda *a, **kw: [])
    monkeypatch.setattr(ladder, "withdrawals", lambda *a, **kw: withdrawn())
    monkeypatch.setattr(gate, "withdrawals", lambda *a, **kw: withdrawn())
    monkeypatch.setattr(gate, "load_run", lambda *a, **kw: decisions)
    monkeypatch.setattr(gate, "save_run", lambda app_cfg, run: decisions.update(run))
    monkeypatch.setattr(gate, "state_rules", lambda *a: {})
    monkeypatch.setattr(ladder, "estimated_cost_per_game", lambda agent, app_cfg: cost.get(agent.name, 0.0))
    halted = None
    try:
        asyncio.run(ladder.two_ladders_run(cfg, log=log.append))
    except ladder.RunHalted as e:
        halted = str(e)
    return decisions, ledger, log, halted


def test_the_c7_run_decides_every_model_past_a_dnf_a_pause_and_a_rest(monkeypatch):
    cfg = tracked_c7()
    cfg.ladder.budget["c7"] = BudgetConfig(cap_usd=1000, pause_at_usd=1000)  # the whole schedule, no pause
    roster = cfg.ruleset.schedule.roster
    never, paused, rests = "ling_3_1_flash", "glm_5_3", "kimi_k3"  # mid-roster, as in c6
    decisions, ledger, log, halted = rehearse(monkeypatch, cfg, never=[never], paused_after_check=[paused],
                                              rests_in_check=[rests])
    from rotomarena.schedule import held

    waiting = set(held(cfg, roster, {}))
    after = roster[roster.index(never) + 1:]
    # every model after the one that can never play was decided, except those held, paused or sitting out
    undecided = [k for k in after if k not in decisions["admitted"] and k not in decisions["not_run"]
                 and k not in waiting and k not in (paused, rests)]
    assert undecided == []
    # and the run said why it didn't end cleanly: the paused and the resting model, nothing stalled
    assert halted and "not every model is decided" in halted and paused in halted and rests in halted


def test_the_c7_run_pauses_at_twenty_dollars(monkeypatch):
    cfg = tracked_c7()
    cfg.ladder.budget["c7"] = BudgetConfig(cap_usd=60, pause_at_usd=20)
    from rotomarena import gate

    spent = {"usd": 0.0}
    real_spend = gate.spend
    monkeypatch.setattr(gate, "spend", lambda *a, **kw: real_spend(*a, **kw) + spent["usd"])
    spent["usd"] = 19.95  # drafts and earlier games
    decisions, ledger, log, halted = rehearse(monkeypatch, cfg)
    assert halted and "paused for a look at $20.00" in halted


def test_a_c7_run_that_reaches_its_cap_halts_naming_who_waits_and_publishes_nothing(monkeypatch):
    """The cap, not the pause: admission stops at the first model that doesn't fit, and the run ends as a halt that
    names it (exit 3, so the driver publishes nothing), not as "no model has games left to play"."""
    cfg = tracked_c7()
    cfg.ladder.budget["c7"] = BudgetConfig(cap_usd=3, pause_at_usd=1000)
    decisions, ledger, log, halted = rehearse(monkeypatch, cfg)
    # either a set would pass the cap (the stream's check) or admission waits on it (the end's): a halt either way
    assert halted and ("waiting on the cap" in halted or halted.startswith("the cap:"))
    assert not any("no model has games left to play" in line for line in log)
    cfg.ladder.budget["c7"] = BudgetConfig(cap_usd=12, pause_at_usd=1000)  # room to play, not to admit everyone
    decisions, ledger, log, halted = rehearse(monkeypatch, cfg)
    # which model waits depends on the roster (it grows at its end); whoever it is, the halt names it, not Not run
    waiting = [m.group(1) for line in log if (m := re.search(r"\b([a-z0-9_]+) waits\b", line))]
    assert waiting, "admission never waited on the cap"
    assert halted and "waiting on the cap" in halted and waiting[0] in halted
    assert waiting[0] not in decisions["not_run"]

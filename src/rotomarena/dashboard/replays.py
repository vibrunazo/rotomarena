"""Games already played, for the run monitor: the Past games list and its filters, and each game's log and decisions
for the watch page (/replay/<match id>). They come from the match folders, so every game since the pilot is there."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from rotomarena.config import AppConfig
from rotomarena.export.site import public_log
from rotomarena.replay_names import rename_players, shown_names
from rotomarena.results import load_matches, void_reason
from rotomarena.telemetry.breadcrumbs import MatchTelemetry
from rotomarena.telemetry.replay_saver import flatten_logs

Game = Tuple[Path, MatchTelemetry]  # the folder that holds the match's folder, and its record


def _games(runs_dir: Path) -> List[Game]:
    """Every recorded game, newest first; relay exhibitions keep a folder of their own."""
    games = [(root, m) for root in (runs_dir, runs_dir / "exhibitions") for m in load_matches(root)]
    return sorted(games, key=lambda g: g[1].match_id, reverse=True)


def _version(match: MatchTelemetry) -> str:
    return match.ruleset.get("version") or "v0"  # the pilot's games recorded none


def _names(match: MatchTelemetry, app_cfg: AppConfig) -> Dict[str, str]:
    """{username: the name to show}: the registry's current one, else the one recorded (a model since removed)."""
    def shown(config_id: str, recorded: str) -> str:
        agent = app_cfg.agents.get(config_id)
        return agent.display_name if agent and agent.display_name else recorded

    return shown_names({p.username: shown(p.config_id, p.display_name) for p in match.players})


def _started(match_id: str) -> Optional[str]:
    m = re.match(r"match_(\d{4})(\d\d)(\d\d)_(\d\d)(\d\d)(\d\d)", match_id)
    return "{}-{}-{}T{}:{}:{}".format(*m.groups()) if m else None


def past_games(app_cfg: AppConfig, query: str = "", version: str = "", limit: int = 25) -> Dict[str, Any]:
    """The newest `limit` games of `version` (any when empty) whose players' names hold every word of `query`, how
    many match in all, and the versions there are games of (newest first)."""
    words = query.lower().split()
    versions: Dict[str, None] = {}
    found = []
    for root, match in _games(Path(app_cfg.telemetry.output_dir)):
        versions.setdefault(_version(match))
        if version and _version(match) != version:
            continue
        names = _names(match, app_cfg)
        players = [names.get(p.username, p.username) for p in match.players]
        if all(word in " ".join(players).lower() for word in words):
            found.append((root, match, players, names.get(match.winner, match.winner)))
    return {"total": len(found), "versions": list(versions), "games": [{
        "match_id": match.match_id, "version": _version(match), "kind": match.match_kind, "started": _started(match.match_id),
        "players": players, "winner": winner, "turns": match.total_turns,
        "minutes": round(match.duration_seconds / 60, 1), "void": void_reason(match, app_cfg.ladder.max_autopilot),
        "replay": (root / match.match_id / "battle_log.json").exists(),
    } for root, match, players, winner in found[:limit]]}


def replay(app_cfg: AppConfig, match_id: str) -> Optional[Dict[str, Any]]:
    """A game's title, log and decisions under the names shown, or None when there is no such game or it kept no log.
    The id is looked up among the recorded games, never used as a path: the monitor listens on the whole LAN."""
    game = next((g for g in _games(Path(app_cfg.telemetry.output_dir)) if g[1].match_id == match_id), None)
    if game is None:
        return None
    root, match = game
    try:
        saved = json.loads((root / match.match_id / "battle_log.json").read_text(encoding="utf-8"))
    except OSError:
        return None
    names = _names(match, app_cfg)
    # the simulator's games (from c5) keep the spectators' log; the server's, a player's view of the room
    lines = saved["metadata"].get("spectator_log") or public_log(flatten_logs(saved["raw_logs"]))
    decisions = [{  # as the run writes them to runs/live while a game plays
        "turn": b.turn, "player": names.get(b.agent_name, b.agent_name), "source": b.decision_source,
        "action": b.chosen_action, "thought": b.reasoning,
        "seconds": round(((b.llm_metrics or {}).get("latency_ms") or 0) / 1000, 1),
        "thinking_tokens": (b.llm_metrics or {}).get("reasoning_tokens") or 0,
    } for b in match.breadcrumbs]
    return {"title": " vs ".join(names.get(p.username, p.username) for p in match.players),
            "lines": rename_players(lines, names), "thoughts": decisions}

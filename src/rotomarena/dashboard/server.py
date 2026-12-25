"""The run monitor's web server: the page, /api/status (cached for a few seconds, since every page on the LAN
polls it), live battles: /watch/<room> plays a battle in Showdown's player and /api/battle/<room> hands it the new
log lines, and past ones: /api/matches lists them and /replay/<match id> plays one in the same page, with its
decisions from /api/replay/<match id>. Its buttons POST to /api/run/start, /api/run/stop and /api/monitor/stop."""

from __future__ import annotations

import asyncio
import html
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Tuple
from urllib.parse import parse_qs, unquote

from rotomarena.config import AppConfig
from rotomarena.dashboard.control import publish_now, relay_pid, start_relay, start_run, stop_relay, stop_run
from rotomarena.llm import relay as hand_relay
from rotomarena.dashboard.relay import relay
from rotomarena.dashboard.replays import past_games, replay
from rotomarena.dashboard.status import live_battles, sim_battle_lines, status
from rotomarena.replay_names import live_names, rename_players

PAGE = Path(__file__).with_name("page.html")
WATCH = Path(__file__).with_name("watch.html")
ROOM = re.compile(r"^battle-[a-z0-9]+-\d+$")
CACHE_SECONDS = 10


def _player_page(title: str, battle: str, lines: list) -> bytes:
    """The watch page for a live battle (its room) or a past one (its match id), with the log so far."""
    page = (WATCH.read_text(encoding="utf-8")
            .replace("__TITLE__", html.escape(title))
            .replace("__ROOM_JSON__", json.dumps(battle))
            .replace("__COUNT__", str(len(lines)))
            # Showdown's convention for a log inlined in <script>: "/" becomes "\/", so it can't close the tag
            .replace("__LOG__", "\n".join(lines).replace("/", "\\/")))
    return page.encode("utf-8")


def serve(config_file: str, host: str, port: int) -> None:
    lock = threading.Lock()
    cache: Dict[str, Tuple[float, bytes]] = {}
    app = AppConfig.load(config_file)
    battles = relay(app.server.websocket_url)
    live_dir = Path(app.telemetry.output_dir) / "live"

    def room_lines(room: str, start: int = 0) -> Tuple[list, bool, bool]:
        """(lines from `start`, ended, joined): a simulator battle's log file, else the server room's relay."""
        log = sim_battle_lines(live_dir, room)
        if log is None:
            return battles.lines(room, start)
        return log[start:], any(line.startswith("|win|") or line.rstrip() == "|tie" for line in log), True

    def names(room: str) -> Dict[str, str]:
        """{username: display name} for this battle's players (their lane numbers dropped), from its |player| lines."""
        lines, _, _ = room_lines(room)
        users = [l.split("|")[3] for l in lines if l.startswith("|player|") and len(l.split("|")) > 3 and l.split("|")[3]]
        return live_names(list(dict.fromkeys(users)), app)

    def thoughts(room: str, start: int) -> list:
        """The players' decisions in this battle so far (written by the run as it plays), from `start`."""
        try:
            rows = (live_dir / f"{room}.jsonl").read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        shown = names(room)
        for row in rows[start:]:
            try:
                decision = json.loads(row)
            except ValueError:
                break  # a line still being written: fetch it next time
            decision["player"] = shown.get(decision.get("player"), decision.get("player"))
            out.append(decision)
        return out

    def watch_page(room: str) -> bytes:
        lines, _, joined = room_lines(room)
        for _ in range(30):  # the first ask joins the room; wait for its log
            if joined:
                break
            time.sleep(0.1)
            lines, _, joined = room_lines(room)
        lines = rename_players(lines, names(room))
        players = {l.split("|")[2]: l.split("|")[3] for l in lines if l.startswith("|player|") and len(l.split("|")) > 3}
        title = " vs ".join(players.get(p, "?") for p in ("p1", "p2")) if players else room
        return _player_page(title, room, lines)

    def current() -> bytes:
        with lock:
            hit = cache.get("status")
            if hit and time.time() - hit[0] < CACHE_SECONDS:
                return hit[1]
            app_cfg = AppConfig.load(config_file)  # re-read: models join and leave between runs
            data: Dict[str, Any] = status(app_cfg)
            data["live"] = asyncio.run(live_battles(app_cfg))
            for battle in data["live"]:  # display names, not lane usernames ("Opus 5.5 6")
                shown = live_names([battle.get("p1") or "", battle.get("p2") or ""], app_cfg)
                battle["p1"], battle["p2"] = (shown.get(battle.get(k), battle.get(k)) for k in ("p1", "p2"))
            body = json.dumps(data).encode("utf-8")
            cache["status"] = (time.time(), body)
            return body

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 (http.server's naming)
            path = self.path.split("?")[0].rstrip("/")
            if path in ("", "/index.html"):
                self._send(200, "text/html; charset=utf-8", PAGE.read_bytes())
            elif path.startswith("/watch/") and ROOM.match(path[len("/watch/"):]):
                self._send(200, "text/html; charset=utf-8", watch_page(path[len("/watch/"):]))
            elif path.startswith("/api/battle/") and ROOM.match(path[len("/api/battle/"):]):
                query = self.path.partition("?")[2]
                start = int(m.group(1)) if (m := re.search(r"(?:^|&)from=(\d+)", query)) else 0
                tstart = int(m.group(1)) if (m := re.search(r"(?:^|&)tfrom=(\d+)", query)) else 0
                room = path[len("/api/battle/"):]
                lines, ended, _ = room_lines(room, start)
                lines = rename_players(lines, names(room))
                body = {"lines": lines, "ended": ended, "thoughts": thoughts(room, tstart)}
                self._send(200, "application/json", json.dumps(body).encode("utf-8"))
            elif path == "/api/matches":
                query = {k: v[0] for k, v in parse_qs(self.path.partition("?")[2]).items()}
                limit = int(query["limit"]) if query.get("limit", "").isdecimal() else 25
                body = past_games(AppConfig.load(config_file), query.get("q", ""), query.get("version", ""), limit)
                self._send(200, "application/json", json.dumps(body).encode("utf-8"))
            elif path.startswith(("/replay/", "/api/replay/")):
                match_id = unquote(path.partition("/replay/")[2])
                game = replay(AppConfig.load(config_file), match_id)
                if game is None:
                    self._send(404, "text/plain", b"no replay of that game")
                elif path.startswith("/api/"):
                    self._send(200, "application/json", json.dumps({"thoughts": game["thoughts"]}).encode("utf-8"))
                else:
                    self._send(200, "text/html; charset=utf-8", _player_page(game["title"], match_id, game["lines"]))
            elif path == "/api/relay":  # prompts of a model played by hand, waiting for their answers
                body = {"running": bool(relay_pid()), "pending": hand_relay.pending(),
                        "models": [k for k, a in AppConfig.load(config_file).agents.items()
                                   if a.active and a.type == "direct_llm"]}
                self._send(200, "application/json", json.dumps(body).encode("utf-8"))
            elif path == "/api/status":
                try:
                    self._send(200, "application/json", current())
                except Exception as e:  # report it on the page instead of dropping the connection
                    self._send(500, "application/json", json.dumps({"error": str(e)}).encode("utf-8"))
            else:
                self._send(404, "text/plain", b"not found")

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?")[0].rstrip("/")
            if path == "/api/run/start":
                message = start_run()
            elif path == "/api/run/stop":
                message = stop_run(AppConfig.load(config_file))
            elif path == "/api/publish":
                message = publish_now()
            elif path == "/api/relay/start":
                query = self.path.partition("?")[2]
                model = m.group(1) if (m := re.search(r"(?:^|&)model=([a-z0-9_]+)", query)) else ""
                games = int(m.group(1)) if (m := re.search(r"(?:^|&)games=(\d+)", query)) else 0
                opponents = m.group(1) if (m := re.search(r"(?:^|&)opponents=([a-z0-9_,]+)", query)) else ""
                message = start_relay(model, games, opponents)
            elif path == "/api/relay/stop":
                message = stop_relay()
            elif path.startswith("/api/relay/answer/"):
                length = int(self.headers.get("Content-Length") or 0)
                text = self.rfile.read(min(length, 200_000)).decode("utf-8", "replace")
                ok = text.strip() and hand_relay.answer(path[len("/api/relay/answer/"):], text)
                message = "Answer sent." if ok else "That prompt is no longer waiting (or the answer was empty)."
            elif path == "/api/monitor/stop":
                message = "The monitor stopped. Start it again with scripts/monitor.ps1."
                threading.Timer(0.5, lambda: os._exit(0)).start()
            else:
                self._send(404, "text/plain", b"not found")
                return
            cache.clear()  # the next status shows the change
            self._send(200, "application/json", json.dumps({"message": message}).encode("utf-8"))

        def _send(self, code: int, kind: str, body: bytes) -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: Any) -> None:  # quiet: every open page polls every 15 s
            pass

    ThreadingHTTPServer((host, port), Handler).serve_forever()

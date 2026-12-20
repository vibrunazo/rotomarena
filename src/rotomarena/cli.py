"""RotomArena CLI Application."""

from __future__ import annotations

import asyncio
import re
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional
import typer
from pydantic import ValidationError
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

# Ensure UTF-8 output on Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from rotomarena.agents.factory import create_players, resolved_model
from rotomarena import local_servers
from rotomarena.config import AgentConfig, AppConfig
from rotomarena.matchmaker.runner import MatchRunner
from rotomarena.server import engine
from rotomarena.server.manager import ShowdownServerManager
from rotomarena.teams.loader import load_team_file
from rotomarena.rulesets import RulesChanged, current_rules, register
from rotomarena.teams.presets import list_available_teams, load_preset_team

app = typer.Typer(
    name="rotomarena",
    help="RotomArena: Local Pokemon AI Battle Benchmarking Testbed for Gen 9 OU",
    add_completion=False,
)
server_app = typer.Typer(help="Manage local Pokemon Showdown server")
teams_app = typer.Typer(help="Inspect and manage Gen 9 OU teams")
replay_app = typer.Typer(help="Inspect and view battle replays and telemetry")
ladder_app = typer.Typer(help="Season ratings, placement and top-up games")

app.add_typer(server_app, name="server")
app.add_typer(teams_app, name="teams")
app.add_typer(replay_app, name="replay")
app.add_typer(ladder_app, name="ladder")

console = Console(legacy_windows=False)


# ---------------------------------------------------------------------
# Server Commands
# ---------------------------------------------------------------------


@server_app.command("setup")
def server_setup(
    force: bool = typer.Option(
        False, "--force", "-f", help="Force re-clone and re-install Showdown"
    )
):
    """Setup and configure local Pokémon Showdown repository."""
    manager = ShowdownServerManager()
    console.print("[yellow]Setting up Pokémon Showdown headless server...[/yellow]")
    ok, msg = manager.setup(force_reclone=force)
    if ok:
        console.print(f"[bold green][OK] {msg}[/bold green]")
    else:
        console.print(f"[bold red][ERROR] {msg}[/bold red]")
        raise typer.Exit(1)


@server_app.command("start")
def server_start():
    """Start local Pokémon Showdown server in the background."""
    manager = ShowdownServerManager()
    ok, msg = manager.start()
    if ok:
        console.print(f"[bold green][OK] {msg}[/bold green]")
        console.print(
            f"WebSocket URL: [cyan]{manager.config.websocket_url}[/cyan] (Clock managed by RotomArena: 120s turn / 15m bank)"
        )
    else:
        console.print(f"[bold red][ERROR] {msg}[/bold red]")
        raise typer.Exit(1)


@server_app.command("stop")
def server_stop():
    """Stop running Pokémon Showdown background server."""
    manager = ShowdownServerManager()
    ok, msg = manager.stop()
    if ok:
        console.print(f"[bold green][OK] {msg}[/bold green]")
    else:
        console.print(f"[bold red][ERROR] {msg}[/bold red]")
        raise typer.Exit(1)


@server_app.command("status")
def server_status():
    """Check status and health of Pokémon Showdown server."""
    manager = ShowdownServerManager()
    pid = manager.get_pid()

    async def _check():
        healthy = await manager.is_server_healthy(timeout=2.0)
        return healthy

    healthy = asyncio.run(_check())

    table = Table(title="Pokémon Showdown Server Status", show_header=True)
    table.add_column("Property", style="bold")
    table.add_column("Value", style="cyan")

    table.add_row("Process State", "[green]Running[/green]" if pid else "[red]Stopped[/red]")
    table.add_row("PID", str(pid) if pid else "None")
    table.add_row("WebSocket URL", manager.config.websocket_url)
    table.add_row("Health Check", "[green]Online & Ready[/green]" if healthy else "[yellow]Unreachable[/yellow]")

    console.print(table)


# ---------------------------------------------------------------------
# Teams Commands
# ---------------------------------------------------------------------


@teams_app.command("draft")
def teams_draft(
    config_ids: List[str] = typer.Argument(..., help="Registry entries that build their own team"),
    attempts: int = typer.Option(5, "--attempts", "-a", help="Tries, with Showdown's validator messages fed back; "
                                 "after the last, the team is repaired with middling replacements"),
    config_file: str = typer.Option("config.yaml", "--config", "-c", help="Config file"),
    version: Optional[str] = typer.Option(None, "--version", help="Ruleset version to play (default: play in the config)"),
    keep_picks: bool = typer.Option(False, "--keep-picks", help="Keep each model's six picks from its current draft "
                                    "and redo only the sets (when the harness, not the model, spoiled them)"),
):
    """Each model builds its own Gen 9 OU team from the format's rules; Showdown's validator referees.
    Saves every attempt to data/drafts/<format>/<config id>.json."""
    from rotomarena.rulesets import draft_rules_hash, stored_rules
    from rotomarena.teams.draft import (
        DraftUnavailable, draft_count, draft_team, drafts_not_attempted, load_drafts, save_draft,
    )
    from rotomarena.teams.draft_decisions import draft_team_by_decisions

    app_cfg = AppConfig.load(config_file).playing(version)
    agents = [app_cfg.agents[c] for c in config_ids if c in app_cfg.agents]
    unknown = [c for c in config_ids if c not in app_cfg.agents]
    if unknown:
        console.print(f"[bold red]Not in the registry: {', '.join(unknown)}[/bold red]")
        raise typer.Exit(1)
    if app_cfg.ruleset.frozen and app_cfg.ruleset.schedule and app_cfg.ruleset.schedule.roster is not None:
        roster_set = set(app_cfg.ruleset.schedule.roster)
        off_roster = [a.name for a in agents if a.name not in roster_set]
        if off_roster:
            console.print(f"[bold red]Not in rulesets.{app_cfg.ruleset.version}.schedule.roster: {', '.join(off_roster)}. "
                          "Add them to the roster before drafting so their frozen per-model settings are recorded.[/bold red]")
            raise typer.Exit(1)
    if app_cfg.ruleset.schedule:  # a held tier drafts nothing until the hold is lifted (ladder.hold)
        from rotomarena.schedule import held

        waiting = held(app_cfg, [a.name for a in agents], {})
        if waiting:
            console.print(f"[yellow]Held (ladder.hold), not drafted: {', '.join(waiting)}[/yellow]")
            agents = [a for a in agents if a.name not in waiting]
    local = local_servers.local_agents(agents)
    if local and app_cfg.local_llm.manage:
        # Local servers are shared with ladder runs: starting ours would stop theirs mid-game.
        others = {port: m for port, m in local_servers.running(app_cfg).items() if port not in {a.port for a in local}}
        if others:
            console.print(f"[bold red]Other local servers are running ({', '.join(others.values())}); a ladder run may be "
                          "using them. Draft local models when it is idle.[/bold red]")
            raise typer.Exit(1)

    _register_rules(app_cfg)  # a draft is made under the version's rules: stored on the first, checked after
    if app_cfg.ruleset.local_draft_ctx:  # a local model drafts with the draft's context (its server is restarted)
        app_cfg = app_cfg.model_copy(update={"ruleset": app_cfg.ruleset.model_copy(
            update={"local_ctx": app_cfg.ruleset.local_draft_ctx})})
    count = app_cfg.ruleset.drafts or 1  # independent drafts per model (c5: 3)

    async def _run():
        for agent in agents:
            console.print(f"[bold cyan]{agent.name}[/bold cyan] drafting" + (f" {count} teams" if count > 1 else ""))
            if agent in local:
                local_servers.prepare([agent], app_cfg, log=console.print)
            records = []
            try:
                for n in range(count):
                    stop = drafts_not_attempted(records, count, app_cfg.ruleset.min_legal_drafts)
                    if stop:  # DNF (no legal team) whatever the rest would bring
                        records[0]["not_attempted"] = stop
                        console.print(f"  [yellow]stopped after {n} drafts[/yellow]: {stop['why']}")
                        break
                    if count > 1:
                        console.print(f"  draft {n + 1} of {count}")
                    if agent.type == "decision":
                        records.append(await draft_team_by_decisions(agent, app_cfg, attempts=attempts, log=console.print,
                                                                     draft_index=n + 1))
                    else:
                        earlier = load_drafts(app_cfg.drafts_dir, version=app_cfg.ruleset.version, fmt=app_cfg.ruleset.format).get(agent.name) if keep_picks else None
                        records.append(await draft_team(agent, app_cfg, attempts=attempts, log=console.print,
                                                        keep_picks=earlier["picks"] if earlier else None,
                                                        draft_index=n + 1))
            except DraftUnavailable as e:  # all or none: a model's teams are drafted together
                console.print(f"  [red]no draft kept[/red] ({e}); run it again when the provider is back")
                continue
            stored = stored_rules(app_cfg.ruleset.version, app_cfg.rulesets_dir)
            for r in records:  # the rules each draft was made under (a frozen version plays no draft made under others)
                r["rules_hash"] = draft_rules_hash(stored, agent.name) if stored else None
            record = records[0]
            if len(records) > 1:
                record["more"] = records[1:]  # its other drafts: its games take them in turn
            path = save_draft(record, app_cfg.drafts_dir)
            if len(records) > 1:  # each draft's own verdict was logged as it was made
                verdict = f"{draft_count(record)} of {len(records)} drafts its own legal team"
                verdict = f"[green]{verdict}[/green]" if draft_count(record) == len(records) else f"[yellow]{verdict}[/yellow]"
            else:
                verdict = ("[green]legal[/green]" if record["legal"] else f"[yellow]repaired ({len(record['repairs'])} changes)"
                           "[/yellow]") + f" after {len(record['attempts'])} attempt(s)"
            console.print(f"  {verdict} -> {path}")

    asyncio.run(_run())
    if local and app_cfg.local_llm.manage:
        for agent in local:
            local_servers.stop(app_cfg, agent.port)


@teams_app.command("list")
def teams_list():
    """List all available Gen 9 OU sample and custom teams."""
    teams = list_available_teams()
    if not teams:
        console.print("[yellow]No team files found in data/teams.[/yellow]")
        return

    table = Table(title="Available Gen 9 OU Teams", show_header=True)
    table.add_column("Team Name", style="bold cyan")
    table.add_column("File Path", style="dim")
    table.add_column("Members", style="green")

    for t_path in teams:
        try:
            team = load_team_file(t_path)
            species_list = ", ".join(m.species for m in team.members)
            table.add_row(team.name, str(t_path), species_list)
        except Exception as e:
            table.add_row(t_path.stem, str(t_path), f"[red]Error: {e}[/red]")

    console.print(table)


@teams_app.command("show")
def teams_show(team_name: str = typer.Argument(..., help="Team name or path")):
    """Show details and export format for a team."""
    try:
        team = load_preset_team(team_name)
        console.print(Panel(team.to_smogon_text(), title=f"Team: {team.name}", expand=False))
    except Exception as e:
        console.print(f"[bold red]Error loading team:[/bold red] {e}")
        raise typer.Exit(1)


@teams_app.command("validate")
def teams_validate(file_path: str = typer.Argument(..., help="Path to team .txt file")):
    """Validate a Smogon format team file."""
    p = Path(file_path)
    if not p.exists():
        console.print(f"[bold red]File not found: {p}[/bold red]")
        raise typer.Exit(1)

    try:
        team = load_team_file(p)
        if team.is_valid:
            console.print(f"[bold green][OK] Team '{team.name}' is valid with {len(team.members)} Pokemon.[/bold green]")
            for m in team.members:
                console.print(f"  - [cyan]{m.species}[/cyan] ({', '.join(m.moves)})")
        else:
            console.print(f"[bold red][ERROR] Team has {len(team.members)} Pokemon (must be 1-6).[/bold red]")
    except Exception as e:
        console.print(f"[bold red]Validation error:[/bold red] {e}")
        raise typer.Exit(1)


# ---------------------------------------------------------------------
# Replay Commands
# ---------------------------------------------------------------------


@replay_app.command("list")
def replay_list(
    limit: int = typer.Option(15, "--limit", "-n", help="Number of recent matches to show"),
    output_dir: str = typer.Option("./runs", "--dir", "-d", help="Directory containing match runs"),
):
    """List recent match runs and replays."""
    p = Path(output_dir)
    if not p.exists():
        console.print("[yellow]No runs directory found.[/yellow]")
        return

    matches = sorted([d for d in p.iterdir() if d.is_dir()], key=lambda x: x.stat().st_mtime, reverse=True)
    if not matches:
        console.print("[yellow]No recorded matches found.[/yellow]")
        return

    table = Table(title="Recent RotomArena Match Runs", show_header=True)
    table.add_column("Match ID", style="bold cyan")
    table.add_column("Replay HTML", style="green")
    table.add_column("Breadcrumbs JSON", style="yellow")
    table.add_column("Report MD", style="magenta")

    for m in matches[:limit]:
        has_html = "[green]Yes[/green]" if (m / "replay.html").exists() else "[dim]-[/dim]"
        has_json = "[green]Yes[/green]" if (m / "breadcrumbs.json").exists() else "[dim]-[/dim]"
        has_md = "[green]Yes[/green]" if (m / "report.md").exists() else "[dim]-[/dim]"
        table.add_row(m.name, has_html, has_json, has_md)

    console.print(table)


@replay_app.command("open")
def replay_open(
    match: Optional[List[str]] = typer.Argument(None, help="Match folder name or partial match ID (defaults to latest match)"),
    output_dir: str = typer.Option("./runs", "--dir", "-d", help="Directory containing match runs"),
):
    """Open an animated battle replay HTML in your default browser."""
    import webbrowser
    p = Path(output_dir)
    if not p.exists():
        console.print("[red]No runs directory found.[/red]")
        return

    matches = sorted([d for d in p.iterdir() if d.is_dir() and (d / "replay.html").exists()], key=lambda x: x.stat().st_mtime, reverse=True)
    if not matches:
        console.print("[yellow]No match replays with replay.html found in runs/.[/yellow]")
        return

    target_match = None
    if not match:
        target_match = matches[0]
    else:
        match_str = " ".join(match).lower()
        for m in matches:
            if match_str in m.name.lower() or all(token.lower() in m.name.lower() for token in match):
                target_match = m
                break

    if not target_match:
        console.print(f"[red]Could not find match matching: {' '.join(match or [])}[/red]")
        return

    replay_file = target_match / "replay.html"
    console.print(f"[bold green]Opening animated replay:[/bold green] [cyan]{replay_file}[/cyan]")
    webbrowser.open(replay_file.resolve().as_uri())


@replay_app.command("refresh")
def replay_refresh(output_dir: str = typer.Option("./runs", "--dir", "-d", help="Directory containing match runs")):
    """Re-render all replay.html files across the runs/ folder with the embedded animated player."""
    from rotomarena.telemetry.replay_saver import save_battle_replay_html
    import json

    p = Path(output_dir)
    if not p.exists():
        console.print("[yellow]No runs directory found.[/yellow]")
        return

    matches = [d for d in p.iterdir() if d.is_dir()]
    updated = 0
    for match_dir in matches:
        log_file = match_dir / "battle_log.json"
        if not log_file.exists():
            continue
        try:
            data = json.loads(log_file.read_text(encoding="utf-8"))
            raw_logs = data.get("raw_logs", [])
            meta = data.get("metadata", {})
            match_id = data.get("match_id", match_dir.name)
            p1 = "Player 1"
            p2 = "Player 2"
            for line in raw_logs:
                if isinstance(line, (list, tuple)) and len(line) >= 4 and line[1] == "player":
                    if line[2] == "p1": p1 = line[3]
                    elif line[2] == "p2": p2 = line[3]
                elif isinstance(line, str) and line.startswith("|player|"):
                    parts = line.split("|")
                    if len(parts) >= 4:
                        if parts[2] == "p1": p1 = parts[3]
                        elif parts[2] == "p2": p2 = parts[3]

            save_battle_replay_html(
                match_id=match_id,
                player_1=p1,
                player_2=p2,
                winner=meta.get("winner"),
                total_turns=meta.get("turns", 0),
                duration_seconds=meta.get("duration_seconds", 0.0),
                raw_logs=raw_logs,
                output_path=match_dir / "replay.html",
            )
            updated += 1
        except Exception as e:
            console.print(f"[red]Error updating {match_dir.name}: {e}[/red]")

    console.print(f"[bold green]Successfully refreshed {updated} replay.html files with the embedded animated player![/bold green]")


# ---------------------------------------------------------------------
# Battle Commands
# ---------------------------------------------------------------------


def _agent_config(app_cfg: AppConfig, choice: str, provider: str, model: Optional[str]) -> AgentConfig:
    """`choice` is a config id from the agents registry or a bare agent type. A bare type reuses the
    registry entry for the same bot or the same provider and model, so its games count toward that rating."""
    if choice in app_cfg.agents:
        return app_cfg.agents[choice]
    try:
        cfg = AgentConfig(name=choice, type=choice, provider=provider, model=model)
    except ValidationError:
        known = ", ".join(sorted(app_cfg.agents)) or "none"
        console.print(
            f"[bold red]Unknown player '{choice}'.[/bold red] Use an agent type "
            f"(pokechamp, direct_llm, heuristic, max_damage, random) or a config id ({known})."
        )
        raise typer.Exit(1)
    target_model = resolved_model(cfg, app_cfg)
    for entry in app_cfg.agents.values():
        if entry.type == cfg.type and (
            cfg.type != "direct_llm"
            or (entry.provider == cfg.provider and resolved_model(entry, app_cfg) == target_model)
        ):
            return entry
    if cfg.type == "direct_llm":
        cfg.name = re.sub(r"[^a-z0-9]+", "_", f"{cfg.provider}_{target_model}".lower()).strip("_")
    return cfg


@app.command("battle")
def run_battle(
    p1: str = typer.Option("pokechamp", "--p1", help="Player 1: agent type (pokechamp, direct_llm, heuristic, max_damage, random) or config id"),
    p2: str = typer.Option("heuristic", "--p2", help="Player 2: agent type or config id"),
    p1_provider: Optional[str] = typer.Option(None, "--p1-provider", help="LLM provider for player 1 (openrouter, local, gemini, ollama, vllm)"),
    p1_model: Optional[str] = typer.Option(None, "--p1-model", help="LLM model for player 1"),
    p2_provider: Optional[str] = typer.Option(None, "--p2-provider", help="LLM provider for player 2"),
    p2_model: Optional[str] = typer.Option(None, "--p2-model", help="LLM model for player 2"),
    team1: str = typer.Option("balance", "--team1", help="First team of the series (fixed-team versions)"),
    team2: str = typer.Option("hyper_offense", "--team2", help="Second team of the series (fixed-team versions)"),
    games: int = typer.Option(1, "--games", "-n", help="Games in the series; sides alternate every game, teams every two"),
    provider: str = typer.Option("openrouter", "--provider", help="LLM provider when not set per player"),
    model: Optional[str] = typer.Option(None, "--model", "-m", help="LLM model when not set per player (default: the provider's)"),
    config_file: str = typer.Option("config.yaml", "--config", "-c", help="Config file with the agents registry"),
    join: bool = typer.Option(False, "--join", help="Play on the Showdown server a running ladder has up, starting and "
                              "stopping nothing (bots and API models only: local servers belong to the run)"),
    out: str = typer.Option("./runs_scratch", "--out", help="Where the games are saved: never the ladder's runs, so a "
                            "test game can't be rated with a version's games"),
):
    """Run a 1v1 battle series between two agents (a test game: under the version being played, so point --config at
    a scratch config with its own ruleset version and output folder). Own-teams versions play the players' drafted
    teams, and a player without one (a bot) borrows its opponent's, as in the ladder."""
    from rotomarena.ladder import _drafts_of, _team, plan_drafts, plan_teams
    from rotomarena.teams.draft import validate_team

    app_cfg = AppConfig.load(config_file)
    app_cfg.telemetry.output_dir = Path(out)
    p1_cfg = _agent_config(app_cfg, p1, p1_provider or provider, p1_model or model)
    p2_cfg = _agent_config(app_cfg, p2, p2_provider or provider, p2_model or model)
    own = app_cfg.ruleset.team_mode == "draft"
    first_team = second_team = None  # random mode: the format deals the teams
    kind = None  # own-team or mirror: drafted teams only
    if own:
        drafted = []
        for cfg in (p1_cfg, p2_cfg):
            try:
                _drafts_of(cfg, app_cfg)
                drafted.append(cfg)
            except ValueError:
                pass
        if not drafted:
            console.print(f"[bold red]{app_cfg.ruleset.version} plays own teams, and neither player has one: "
                          f"rotomarena teams draft <config id>[/bold red]")
            raise typer.Exit(1)
        if len(drafted) == 2:  # each its own team, by the ladder's rotation
            kind = "own_team"
            first_team, second_team = plan_teams(p1_cfg, p2_cfg, app_cfg, [0], kind)[0]
        else:  # a player without a draft holds the other's six: a mirror, and both are told so
            kind, owner = "mirror", drafted[0]
            other = p2_cfg if owner is p1_cfg else p1_cfg
            first_team = second_team = _team(owner, app_cfg, plan_drafts(app_cfg, owner.name, other.name, kind, [0])[0])
    elif app_cfg.ruleset.team_mode != "random":
        first_team, second_team = load_preset_team(team1), load_preset_team(team2)
        # Showdown refuses a team the format doesn't allow and the game never starts: say so instead of waiting
        for team in (first_team, second_team):
            problems = validate_team(app_cfg, team.to_smogon_text() + "\n")
            if problems:
                console.print(f"[bold red]{team.name} isn't legal in {app_cfg.ruleset.format}:[/bold red] "
                              + " ".join(problems[:4]))
                raise typer.Exit(1)

    runner = MatchRunner(telemetry_config=app_cfg.telemetry, rules=current_rules(app_cfg))
    # Local model servers belong to a live run: readying ours would stop its (a bot-only smoke test in the simulator
    # stopped the run's GPT-OSS and Bonsai servers mid-game on 11 Oct). Bots and API models need no servers at all.
    local = local_servers.local_agents([p1_cfg, p2_cfg])
    if local and (join or ShowdownServerManager(app_cfg.server)._live_run()):
        console.print("[bold red]A run is playing: local models would take its servers. Use bots or API models.[/bold red]")
        raise typer.Exit(1)

    async def _execute():
        async with engine.battles(app_cfg, join=join):
            # Beside a run, a test player under a ladder player's Showdown name signs it out mid-game (PokeChamp, in
            # A/B tests while the ladder played PokéChamp's sets, crashed both): lane 99 names are never the ladder's
            player_1, player_2 = create_players(p1_cfg, p2_cfg, app_cfg, lane=99 if join else 1)
            console.rule(f"[bold cyan]1v1 Matchup: {player_1.agent_name} vs {player_2.agent_name}[/bold cyan]")
            series_res = await runner.run_series(
                player_1, player_2, first_team, second_team, n_games=games,
                before_game=(lambda: local_servers.prepare([p1_cfg, p2_cfg], app_cfg, log=console.print)) if local else None,
                own_teams=own, match_kind=kind,
            )

            console.print("\n[bold green]=== Series Finished ===[/bold green]")
            console.print(f"{player_1.agent_name} Wins: [bold cyan]{series_res.a_wins}[/bold cyan] ({series_res.a_win_rate}%)")
            console.print(f"{player_2.agent_name} Wins: [bold magenta]{series_res.b_wins}[/bold magenta] ({series_res.b_win_rate}%)")
            console.print(f"Draws: {series_res.draws}")
            if series_res.matches:
                latest = series_res.matches[-1]
                console.print("\nArtifacts saved in run folder:")
                if latest.replay_html_path:
                    console.print(f"  - Replay HTML: [cyan]{latest.replay_html_path}[/cyan]")
                if latest.breadcrumbs_json_path:
                    console.print(f"  - Telemetry: [cyan]{latest.breadcrumbs_json_path}[/cyan]")
                if latest.report_md_path:
                    console.print(f"  - Report: [cyan]{latest.report_md_path}[/cyan]")

    if not local:  # bots and API models: the local servers (maybe a live run's) are none of this command's business
        asyncio.run(_execute())
        return
    with local_servers.session(app_cfg):  # stops every local server before and after: only with no run playing
        asyncio.run(_execute())


# ---------------------------------------------------------------------
# Ladder & Site Export
# ---------------------------------------------------------------------


def _print_ratings(app_cfg: AppConfig) -> None:
    from rotomarena.ladder import describe_void_matches, version_state

    state = version_state(app_cfg)
    table = Table(title=f"RotomArena ladder, version {app_cfg.ruleset.version}", show_header=True)
    for col, justify in (("Rank", "right"), ("Config id", "left"), ("Rating", "right"), ("95% CI", "right"),
                         ("Games", "right"), ("W-L-D", "center"), ("", "left")):
        table.add_column(col, justify=justify)
    ordered = sorted(state.ratings.values(), key=lambda r: (r.rating is None, -(r.rating or 0)))
    rank = 0
    for r in ordered:
        role = app_cfg.agents[r.config_id].role if r.config_id in app_cfg.agents else "not in registry"
        notes = [role] if role != "contestant" else []
        if r.games < app_cfg.ladder.provisional_games:
            notes.append("provisional")
        if r.ranked:
            rank += 1
        table.add_row(
            str(rank) if r.ranked else "-",
            r.config_id,
            f"{r.rating:.0f}" if r.ranked else "unranked",
            "fixed" if r.config_id == app_cfg.anchor_for() else (f"{r.ci_low:.0f} to {r.ci_high:.0f}" if r.ranked else ""),
            str(r.games),
            f"{r.wins}-{r.losses}-{r.draws}",
            ", ".join(notes),
        )
    console.print(table)
    console.print(f"{len(state.outcomes)} rated matches, {state.void_count} void.")
    for match_id, reason in describe_void_matches(state, app_cfg.ladder.max_autopilot):
        console.print(f"  [dim]void: {match_id} ({reason})[/dim]")


@ladder_app.command("status")
def ladder_status(config_file: str = typer.Option("config.yaml", "--config", "-c", help="Config file")):
    """Show the ratings of the ruleset version being played."""
    _print_ratings(AppConfig.load(config_file))


@ladder_app.command("place")
def ladder_place(
    config_id: str = typer.Argument(..., help="Registry entry to place (from the agents block)"),
    with_control: bool = typer.Option(False, "--with-control", help="Play the control games even for an expensive model"),
    config_file: str = typer.Option("config.yaml", "--config", "-c", help="Config file"),
):
    """Play a model's placement games: a set against each anchor, a sparring partner and the closest-rated LLM.
    Resumes where an interrupted placement stopped."""
    from rotomarena.ladder import RunHalted, place

    app_cfg = AppConfig.load(config_file)
    _register_rules(app_cfg)

    async def _run():
        async with engine.battles(app_cfg):
            await place(config_id, app_cfg, log=console.print, with_control=with_control)

    try:
        with local_servers.session(app_cfg):
            asyncio.run(_run())
    except RunHalted as e:
        _report_halt(e, app_cfg)
    except ValueError as e:
        console.print(f"[bold red]{e}[/bold red]")
        raise typer.Exit(1)
    _print_ratings(app_cfg)


def _register_rules(app_cfg: AppConfig) -> None:
    """Stores this version's rules on its first run; refuses to play under changed rules (see rulesets.py)."""
    try:
        register(app_cfg)
    except RulesChanged as e:
        console.print(f"[bold red]{e}[/bold red]")
        raise typer.Exit(1)


def _report_halt(e: Exception, app_cfg: AppConfig) -> None:
    """Prints why a ladder run stopped, then the ratings, and exits with status 3, or 4 for a stall (which the run
    monitor's driver restarts by itself)."""
    import datetime

    from rotomarena.ladder import RunStalled

    stalled = isinstance(e, RunStalled)
    console.print(f"[bold red]{datetime.datetime.now():%Y-%m-%d %H:%M} RUN {'STALLED' if stalled else 'HALTED'}: {e}[/bold red]")
    if stalled:
        console.print("Run the same command again: it resumes, replaying the stuck games (the run monitor does this itself).")
        # A stall means poke-env's connection thread is dead, and a normal exit waits on it forever (10 Oct: 10 more
        # minutes until the watchdog): nothing is left to save, so leave at once.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(4)
    console.print("Fix the cause (credits, quota, a broken model), then run the same command again: it resumes.")
    _print_ratings(app_cfg)
    raise typer.Exit(3)


def _wait_for_idle_cpu(threshold: int = 25, quiet_minutes: int = 5) -> None:
    """Blocks until the CPU load has stayed under `threshold`% for `quiet_minutes` checks a minute apart."""
    import time

    quiet = 0
    while quiet < quiet_minutes:
        load = local_servers.cpu_load()
        quiet = quiet + 1 if load is not None and load < threshold else 0
        console.print(f"[dim]{time.strftime('%H:%M')} CPU {load}% (quiet {quiet}/{quiet_minutes} min)[/dim]")
        if quiet < quiet_minutes:
            time.sleep(60)


@ladder_app.command("place-all")
def ladder_place_all(
    config_ids: List[str] = typer.Argument(..., help="Registry entries to place, in this order"),
    wait_idle: bool = typer.Option(False, "--wait-idle", help="Start only after the CPU has been under 25% for 5 minutes"),
    config_file: str = typer.Option("config.yaml", "--config", "-c", help="Config file"),
):
    """Place several models one after another (an unattended run). Each placement resumes where it stopped.
    A broken model is logged and skipped so the rest still run; a provider limit or repeated void games stop
    the whole run."""
    import datetime
    from rotomarena.ladder import RunHalted, place

    app_cfg = AppConfig.load(config_file)
    _register_rules(app_cfg)
    unknown = [c for c in config_ids if c not in app_cfg.agents]
    if unknown:
        console.print(f"[bold red]Not in the registry: {', '.join(unknown)}[/bold red]")
        raise typer.Exit(1)
    if wait_idle:
        _wait_for_idle_cpu()
    for config_id in config_ids:
        console.rule(f"[bold cyan]{datetime.datetime.now():%Y-%m-%d %H:%M} placing {config_id}[/bold cyan]")

        async def _run():
            async with engine.battles(app_cfg):
                await place(config_id, app_cfg, log=console.print)

        try:
            with local_servers.session(app_cfg):
                asyncio.run(_run())
        except RunHalted as e:
            _report_halt(e, app_cfg)
        except Exception as e:  # keep going: one broken model shouldn't stop a weekend run
            console.print(f"[bold red]Placement of {config_id} failed: {e}[/bold red]")
    console.rule(f"[bold green]{datetime.datetime.now():%Y-%m-%d %H:%M} all placements done[/bold green]")
    _print_ratings(app_cfg)


@ladder_app.command("round-robin")
def ladder_round_robin(
    games_per_pair: int = typer.Option(3, "--games-per-pair", "-g", help="Games each pair plays, sides alternating"),
    config_file: str = typer.Option("config.yaml", "--config", "-c", help="Config file"),
    version: Optional[str] = typer.Option(None, "--version", help="Ruleset version to play (default: play in the config)"),
):
    """Every language model plays every other one, pair by pair in balanced rounds (a pair's games run at once),
    so a run stopped early still covers every model evenly. A version with a schedule (c6) plays its two ladders
    instead, wave by wave (ladder.two_ladders_run). Resumes where it stopped."""
    from rotomarena.ladder import RunHalted, round_robin, two_ladders_run, watchdog

    app_cfg = AppConfig.load(config_file).playing(version)
    _register_rules(app_cfg)
    watchdog(app_cfg, app_cfg.ladder.stall_minutes + 10)  # the backstop when the event loop itself hangs

    async def _run():
        async with engine.battles(app_cfg):
            if app_cfg.ruleset.schedule:
                await two_ladders_run(app_cfg, log=console.print)
            else:
                await round_robin(app_cfg, games_per_pair, log=console.print)

    try:
        with local_servers.session(app_cfg):
            asyncio.run(_run())
    except RunHalted as e:
        _report_halt(e, app_cfg)
    _print_ratings(app_cfg)


@ladder_app.command("relay")
def ladder_relay(
    config_id: str = typer.Argument(..., help="The model a person answers for, through its chat app"),
    games: int = typer.Option(3, "--games", "-n", help="Games to play"),
    opponents: Optional[str] = typer.Option(None, "--opponents", help="Comma-separated config ids (default: the "
                                            "nearest rated, never a local model)"),
    config_file: str = typer.Option("config.yaml", "--config", "-c", help="Config file"),
):
    """Games of a model answered by hand through its chat app (Gemini 4 Argon in the Gemini app): each turn's prompt
    waits on the run monitor's Relay panel for its answer. Runs beside the round robin; the games are tagged
    relay:<app>:<model> and count apart from the API's."""
    from rotomarena.ladder import RunHalted, relay_sets

    app_cfg = AppConfig.load(config_file)
    _register_rules(app_cfg)

    async def _run():
        async with engine.battles(app_cfg):
            n = await relay_sets(app_cfg, config_id, games, opponents.split(",") if opponents else None,
                                 log=console.print)
            console.print(f"relay: {n} game(s) played")

    try:
        asyncio.run(_run())
    except RunHalted as e:
        _report_halt(e, app_cfg)


@ladder_app.command("preregister")
def ladder_preregister(
    out: Optional[str] = typer.Option(None, "--out", "-o", help="The JSON file to write (default: beside the version's "
                                      "rules, <rulesets_dir>/<version>.preregistration.json, which the export publishes)"),
    config_file: str = typer.Option("config.yaml", "--config", "-c", help="Config file"),
    version: Optional[str] = typer.Option(None, "--version", help="Ruleset version (default: play in the config)"),
):
    """What a frozen version publishes before its first game: the hashes of its rules file and every draft, the repo
    and Showdown commits (rulesets.preregistration)."""
    import json as _json
    from rotomarena.rulesets import preregistration

    app_cfg = AppConfig.load(config_file).playing(version)
    try:
        record = preregistration(app_cfg)
    except RulesChanged as e:
        console.print(f"[bold red]{e}[/bold red]")
        raise typer.Exit(1)
    out = out or str(Path(app_cfg.rulesets_dir) / f"{app_cfg.ruleset.version}.preregistration.json")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(_json.dumps(record, indent=2) + "\n", encoding="utf-8")
    drafts = sum(len(m["drafts"]) for m in record["models"].values())
    console.print(f"{record['version']}: rules {record['rules_hash'][:12]}, {len(record['models'])} models, {drafts} drafts, "
                  f"commit {(record['repo_commit'] or '?')[:12]}" + (" [yellow](uncommitted changes)[/yellow]"
                                                                      if record["repo_uncommitted_changes"] else "")
                  + f" -> {out}")


@ladder_app.command("local-context")
def ladder_local_context(
    runs: str = typer.Option(..., "--runs", help="A folder of recorded games (match_*/breadcrumbs.json)"),
    drafts: Optional[str] = typer.Option(None, "--drafts", help="A folder of draft records (<id>.json)"),
    config_file: str = typer.Option("config.yaml", "--config", "-c", help="Config file"),
    version: Optional[str] = typer.Option(None, "--version", help="Ruleset version (default: play in the config)"),
):
    """The local servers' context per slot for a version: the longest prompt measured plus the output cap, for battles
    and for drafts, rounded up to 1,024 (set them as ruleset.local_ctx and local_draft_ctx)."""
    import json as _json
    from rotomarena.results import load_matches

    app_cfg = AppConfig.load(config_file).playing(version)
    rules = app_cfg.ruleset
    battle = max((a.get("prompt_tokens") or 0 for m in load_matches(runs) for b in m.breadcrumbs
                  for a in (b.attempt_metrics or ([b.llm_metrics] if b.llm_metrics else []))), default=0)
    draft = 0
    for path in (Path(drafts).rglob("*.json") if drafts else []):
        top = _json.loads(path.read_text(encoding="utf-8"))
        for d in [top] + list(top.get("more") or []):
            for a in d.get("picks", {}).get("attempts", []) + d.get("attempts", []):
                draft = max(draft, a.get("prompt_tokens") or 0)
    up = lambda n: -(-n // 1024) * 1024
    console.print(f"longest battle prompt {battle:,} + cap {rules.max_output_tokens:,} -> local_ctx "
                  f"{up(battle + rules.max_output_tokens):,}")
    if draft:
        cap = rules.draft_max_output_tokens or rules.max_output_tokens
        console.print(f"longest draft prompt {draft:,} + cap {cap:,} -> local_draft_ctx {up(draft + cap):,}")


@ladder_app.command("simulate")
def ladder_simulate(
    roster: Optional[str] = typer.Option(None, "--roster", help="Comma-separated config ids in admission order "
                                         "(default: every model rated on the --costs-from version, best first)"),
    costs_from: str = typer.Option("c5", "--costs-from", help="The version whose games give each model's cost per game"),
    bridges: Optional[str] = typer.Option(None, "--bridges", help="Comma-separated: the three bridges"),
    credit: Optional[str] = typer.Option(None, "--credit", help="Comma-separated id:issuer, e.g. claude_opus_5_5:Anthropic"),
    drafts: int = typer.Option(6, "--drafts", help="Drafts per model"),
    lift: bool = typer.Option(False, "--lift", help="Simulate with the version's hold (ladder.hold) lifted"),
    check_run: Optional[str] = typer.Option(None, "--check-run", help="Comma-separated id:low-high, e.g. "
                                            "gemini_4_hydrogen:0.19-0.36: a model with no cost and no estimate, whose "
                                            "check run decides its tier, simulated at both ends (the table: low)"),
    draft_cost: Optional[str] = typer.Option(None, "--draft-cost", help="Comma-separated id:usd, a measured cost per "
                                             "draft replacing the earlier version's (or standing in for none)"),
    config_file: str = typer.Option("config.yaml", "--config", "-c", help="Config file"),
):
    """The pre-run cost and wall-clock table for a roster under c6's schedule: each model's tier (by its cost per game
    at list price in an earlier version; a model that didn't play it, by the hold's estimate; a model with neither,
    "check run decides", at --check-run's low and high costs), planned games per kind (the real planner, run to the
    end, the held tier left out unless --lift), projected cost (games at the billed cost per game, plus drafts), the
    total against the cap, who is Not run (cost), and both streams' hours. An estimate: c6's prompts and thinking
    differ from the earlier version's."""
    import math
    import statistics
    from types import SimpleNamespace

    from rotomarena.config import ScheduleConfig
    from rotomarena.export.site import model_stats
    from rotomarena.ladder import versions_state
    from rotomarena.schedule import exact_counts, held, projected_plan, simulate, tier_of
    from rotomarena.teams.draft import draft_count, load_drafts

    app_cfg = AppConfig.load(config_file)
    state = versions_state(app_cfg, [costs_from])
    rated_ids = {o.p1 for o in state.outcomes} | {o.p2 for o in state.outcomes}
    version, c6 = next(((v, r.schedule) for v, r in reversed(list(app_cfg.rulesets.items())) if r.schedule),
                       (app_cfg.ruleset.version, ScheduleConfig()))
    ids = roster.split(",") if roster else (c6.roster or sorted(
        (k for k in rated_ids if k in app_cfg.agents and app_cfg.agents[k].is_model and app_cfg.agents[k].active and state.ratings.get(k)
         and state.ratings[k].rating is not None), key=lambda k: -state.ratings[k].rating))
    funded = dict(x.split(":", 1) for x in credit.split(",")) if credit else (c6.credit_funded or {})
    schedule = c6.model_copy(update={"roster": ids, "bridges": bridges.split(",") if bridges else c6.bridges,
                                     "credit_funded": funded})
    app_cfg.ruleset = app_cfg.ruleset.model_copy(update={"schedule": schedule, "version": version})
    hold = app_cfg.ladder.hold.get(version)
    for bot in schedule.bot_mirrors:
        if bot not in app_cfg.agents:
            app_cfg.agents[bot] = AgentConfig(name=bot, type="max_damage", role="control")
    # A model DNF for no legal team under this version (fewer playable drafts than min_legal_drafts) is left out, as
    # the run and its admission leave it out (round_robin_ids): 12 Dec, simulate planned Ling 3.1 Flash's games while
    # the run's admission waited for its check run, which never came. A model that hasn't drafted (held) stays.
    version_drafts = load_drafts(app_cfg.drafts_dir, version=version, fmt=app_cfg.ruleset.format)
    least = app_cfg.ruleset.min_legal_drafts
    dnf = {k: draft_count(version_drafts[k]) for k in ids
           if least and k in version_drafts and draft_count(version_drafts[k]) < least}
    for k, n in dnf.items():
        console.print(f"[yellow]{k}: DNF (no legal team): {n} of its {version} drafts are its own legal team, fewer "
                      f"than {least}; left out[/yellow]")
    if dnf:
        ids = [k for k in ids if k not in dnf]
        schedule = schedule.model_copy(update={"roster": ids})
        app_cfg.ruleset = app_cfg.ruleset.model_copy(update={"schedule": schedule})
    rated = [m for m in state.matches if m.match_id in {o.match_id for o in state.outcomes}]
    fmt = app_cfg.rulesets[costs_from].format if costs_from in app_cfg.rulesets else app_cfg.ruleset.format
    old_drafts = load_drafts(app_cfg.drafts_dir, version=costs_from, fmt=fmt)
    rows, list_cost, billed_cost = [], {}, {}
    estimated = set()
    cases = {k: tuple(float(x) for x in v.split("-")) for k, v in (x.split(":", 1) for x in check_run.split(","))} \
        if check_run else {}
    measured_drafts = {k: float(v) for k, v in (x.split(":", 1) for x in draft_cost.split(","))} if draft_cost else {}
    for k in ids:
        agent = app_cfg.agents[k]
        stats = model_stats(k, rated, agent)
        free = agent.provider == "local" or (agent.model or "").endswith(":free")
        list_cost[k] = 0.0 if free else (stats["direct_cost_per_game_usd"] or stats["cost_per_game_usd"])
        if list_cost[k] is None and hold and k in hold.estimates:  # not played on costs_from: the hold's estimate
            list_cost[k] = hold.estimates[k]
            estimated.add(k)
        # billed as this version plays it, not as costs_from did (c5 batched some games): half the unbatched cost
        # when the model is batched under this version (OpenRouter's Batch API), the whole of it otherwise
        billed_cost[k] = None if list_cost[k] is None else list_cost[k] * (0.5 if agent.batch.get(version) else 1.0)
        if list_cost[k] is None and k not in cases:
            console.print(f"[red]{k} has no cost on {costs_from} and no estimate: give it --check-run {k}:low-high[/red]")
            raise typer.Exit(code=1)

    def per_draft(k: str) -> float:
        if k in measured_drafts:
            return measured_drafts[k]
        record = old_drafts.get(k) or {}
        every = [record] + list(record.get("more") or []) if record else []
        return (sum(a.get("cost_usd") or 0 for d in every for a in d.get("picks", {}).get("attempts", []) + d.get("attempts", []))
                / len(every)) if every else 0.0

    check_games = sum(schedule.bot_mirrors.values())
    from rotomarena.gate import budget
    cap_usd, _ = budget(app_cfg)  # a layered version's from ladder.budget (c7), c6's frozen schedule.cap_usd

    def run(end: int):
        """One simulation, the check-run models at their low (0) or high (1) cost: (table, spent, waiting, plan,
        pairs). A check-run model its cost puts in a held tier plays its check run and drafts, then waits."""
        cost = {**list_cost, **{k: c[end] for k, c in cases.items()}}
        billed = {**billed_cost, **{k: c[end] * (0.5 if app_cfg.agents[k].batch.get(version) else 1.0)
                                    for k, c in cases.items()}}
        waiting = [] if lift else held(app_cfg, ids, cost)
        plan = simulate(app_cfg, ids, cost, held=waiting)
        pairs = projected_plan(app_cfg, SimpleNamespace(kind_games={}), ids, cost, held=waiting)
        spent, left = 0.0, cap_usd
        table = Table(title=f"{version} schedule simulated on {costs_from}'s costs (cap ${cap_usd:.0f}, "
                            f"${schedule.per_entrant_usd:.0f} per entrant)" + (" — check-run models at their low cost" if cases else ""))
        for col in ("#", "Model", "Tier", "$/game list", "$/game billed", "Bots", "Own", "Mirror", "Games", "Projected",
                    "Running total", "Admitted"):
            table.add_column(col, justify="right" if col not in ("Model", "Tier", "Admitted") else "left")
        for i, k in enumerate(ids, 1):
            p = plan[k]
            games = p["bots"] + p["own_team"] + p["mirror"]
            if k in waiting and k in cases:  # its check run told: it played that and drafted, then is held
                games, projected = check_games, check_games * billed[k] + drafts * per_draft(k)
            else:
                projected = 0.0 if k in waiting else games * (billed[k] or 0.0) + drafts * per_draft(k)  # held: no drafts yet
            tier = (tier_of(cost[k], schedule) or "?") + (" (est.)" if k in estimated else "") + \
                (" (check run decides)" if k in cases else "")
            if k in waiting:
                verdict = "held after its check run" if k in cases else "held (Not yet run)"
                if k in cases:
                    spent += projected
                    left -= projected
            elif k in funded:
                verdict = f"credits ({funded[k]})"
            elif projected > schedule.per_entrant_usd or projected > left:
                verdict = "Not run (cost)"
            else:
                verdict = "yes"
                spent += projected
                left -= projected
            table.add_row(str(i), k, tier, f"{cost[k] or 0:.4f}", f"{billed[k] or 0:.4f}", str(p["bots"] if k not in waiting else games),
                          str(p["own_team"]), str(p["mirror"]), str(games), f"${projected:.2f}", f"${spent:.2f}", verdict)
        return table, spent, waiting, plan, pairs, cost

    table, spent, waiting, plan, pairs, cost = run(0)
    console.print(table)
    if cases:
        _, high_spent, high_waiting, _, _, high_cost = run(1)
        for k, (low, high) in cases.items():
            console.print(f"{k}: check run decides; at ${low:.2f} a game {tier_of(low, schedule)}, at ${high:.2f} "
                          f"{tier_of(high, schedule)}" + (" (held after its check run)" if k in high_waiting else ""))
        console.print(f"Spend with the check-run models at their high cost: ${high_spent:.2f} of ${cap_usd:.2f}")
    # Wall-clock: a game lasts as long as its slower player's median game on costs_from (a model that didn't play it:
    # the median API model's, measured as games were played, several at once); a set's games play parallel_games at
    # a time on either stream, as play_set does, and a local model's max_parallel_games lowers that on the GPU. The streams run side by side. A set with a
    # model batched under this version plays beside them, at once with the other batched sets (two_ladders_run): a
    # batched model's sets follow one another at its batched game length on costs_from (else every batched game's
    # median), and the longest such chain is the batched sets' time.
    def tagged(m, k: str) -> bool:
        return f"batch:{k}" in m.tags

    median, batched_median = {}, {}
    for k in ids:
        mine = [m for m in rated if any(x.config_id == k for x in m.players) and m.duration_seconds]
        direct = [m.duration_seconds for m in mine if not tagged(m, k)]
        median[k] = statistics.median(direct) if direct else None
        slow = [m.duration_seconds for m in mine if tagged(m, k)]
        batched_median[k] = statistics.median(slow) if slow else None
    api_median = statistics.median([v for k, v in median.items() if v and app_cfg.agents[k].provider != "local"] or [0])
    every_batched = [m.duration_seconds for m in rated if m.duration_seconds and any(t.startswith("batch:") for t in m.tags)]
    batch_game = statistics.median(every_batched) if every_batched else 0.0
    is_batched = {k for k in ids if app_cfg.agents[k].batch.get(version)}
    local_seconds = api_seconds = 0.0
    chains: Dict[str, float] = {}
    lanes = max(app_cfg.ladder.parallel_games, 1)
    for p in pairs:
        n = p["planned"] - p["done"]
        sides = [x for x in (p["a"], p["b"]) if x in ids]
        slow = [x for x in sides if x in is_batched]
        if slow and not any(app_cfg.agents[x].provider == "local" for x in sides):  # beside the streams
            for x in slow:
                chains[x] = chains.get(x, 0.0) + math.ceil(n / lanes) * (batched_median[x] or batch_game)
            continue
        per_game = max(((batched_median[x] or batch_game) if x in is_batched else (median[x] or api_median))
                       for x in sides)
        if any(app_cfg.agents[x].provider == "local" for x in sides):  # a batched player's set too: the GPU waits
            # as play_set: parallel_games at once, fewer for a model that batches badly (max_parallel_games); the
            # medians were measured that way, so a game's length already holds its share of the GPU
            gpu_lanes = min([lanes] + [app_cfg.agents[x].max_parallel_games for x in sides
                                       if app_cfg.agents[x].max_parallel_games])
            local_seconds += math.ceil(n / max(gpu_lanes, 1)) * per_game
        else:
            api_seconds += math.ceil(n / lanes) * per_game
    batch_seconds = max(chains.values(), default=0.0)
    console.print(f"Maintainer's spend if every admitted model plays its schedule: ${spent:.2f} of ${cap_usd:.2f}"
                  + (f" (credit-funded, outside it: {', '.join(funded)})" if funded else "") + ". "
                  + (f"Held, not simulated: {', '.join(waiting)}. " if waiting else "")
                  + f"Wall-clock at {costs_from}'s median game lengths: GPU stream about {local_seconds / 3600:.0f} h "
                  f"(a set's games {lanes} at once, fewer for a local model's max_parallel_games), API stream about {api_seconds / 3600:.0f} h ({lanes} games of a set at once)"
                  + (f", batched sets about {batch_seconds / 3600:.0f} h (the longest batched model's sets, one after "
                     f"another: {', '.join(sorted(is_batched))})" if is_batched else "") + "; they run side by side.")
    problems = exact_counts(app_cfg, [k for k in ids if k not in waiting], cost, plan)
    for line in problems:
        console.print(f"[red]counts: {line}[/red]")
    if problems:
        raise typer.Exit(code=1)
    console.print("Counts: every paid and very expensive model outside the bridges plays exactly its tier's games of "
                  "each kind; every free model at least its own.")


@ladder_app.command("fill")
def ladder_fill(
    budget: int = typer.Option(8, "--budget", "-b", help="Maximum games to play"),
    include_paid: bool = typer.Option(False, "--include-paid", help="Also schedule paid API models"),
    config_file: str = typer.Option("config.yaml", "--config", "-c", help="Config file"),
):
    """Play extra games between neighbouring models whose ratings still overlap."""
    from rotomarena.ladder import RunHalted, fill

    app_cfg = AppConfig.load(config_file)
    _register_rules(app_cfg)

    async def _run():
        async with engine.battles(app_cfg):
            await fill(app_cfg, budget, free_only=not include_paid, log=console.print)

    try:
        with local_servers.session(app_cfg):
            asyncio.run(_run())
    except RunHalted as e:
        _report_halt(e, app_cfg)
    _print_ratings(app_cfg)


@app.command("dashboard")
def dashboard(
    host: str = typer.Option("0.0.0.0", "--host", help="Address to listen on (0.0.0.0: every device on the LAN)"),
    port: int = typer.Option(8765, "--port", "-p", help="Port to listen on"),
    config_file: str = typer.Option("config.yaml", "--config", "-c", help="Config file"),
):
    """A read-only web page with the round robin's progress, the games being played, finish time and spending."""
    from rotomarena.dashboard.server import serve

    console.print(f"[cyan]Run monitor on http://{host}:{port}/ (Ctrl+C stops it)[/cyan]")
    serve(config_file, host, port)


@app.command("export-site")
def export_site_command(
    out: str = typer.Option("site/src/data", "--out", "-o", help="Output directory for the site's JSON"),
    config_file: str = typer.Option("config.yaml", "--config", "-c", help="Config file"),
):
    """Export every benchmark's games and ratings, and the retracted v0 archive, as JSON for the website."""
    from rotomarena.export.site import export_site

    counts = export_site(AppConfig.load(config_file), out)
    console.print(
        f"[bold green]Exported[/bold green] {counts['models']} models, {counts['matches']} matches "
        f"({counts['rated']} rated, {counts['void']} void), {counts['excluded']} excluded and {counts['retracted']} "
        f"retracted matches to [cyan]{out}[/cyan]"
    )
    if counts["orphans"]:  # kept: match records are never deleted, but a file no game produced needs a look
        console.print(f"[bold yellow]{counts['orphans']} match file(s) in {out} belong to no exported game (kept):"
                      f"[/bold yellow] " + ", ".join(counts["orphan_files"][:10]))


if __name__ == "__main__":
    app()

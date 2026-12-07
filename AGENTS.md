# 🤖 RotomArena AI Agent Instructions & Guidelines

## ⚠️ CRITICAL TESTING POLICY: Free LLM Model for Internal Testing
When running live test battles or automated verification runs that require an LLM agent:
- **NEVER use paid Gemini or paid models for test runs** to avoid burning the user's credits.
- **ALWAYS use the free OpenRouter model:** `nvidia/nemotron-3.5-super-vl:free` (17 Oct: Nemotron 3 Ultra's free endpoint kept failing)

### Standard Test Command:
```powershell
uv run rotomarena battle `
  --p1 direct_llm --p1-provider openrouter --p1-model nvidia/nemotron-3.5-super-vl:free `
  --p2 heuristic `
  --games 1
```

Teambuilding: `uv run rotomarena teams draft <config id>` has a model build its own Gen 9 OU team from the format's
rules (read from Showdown), with Showdown's validator as referee and up to 5 attempts; a team still illegal after
that is repaired with middling replacements. Results go to `data/drafts/gen9ou/`. The own-teams benchmark (`ruleset.team_mode:
draft`) plays these teams: `uv run rotomarena ladder round-robin` has every LLM play every other one. It refuses to start local models while other local servers run (a ladder run may own them).
Credited Smogon sample teams for tests and fixed-team benchmarks live in `data/teams/smogon/` (`index.json` has builders).

Benches and versions: config.yaml has `rulesets:` (every playable version: s4 = Gen 9 OU own teams, c1 = Pokémon
Champions BSS Reg M-B own teams) and `play:` (the one commands use; `--version` overrides for `teams draft` and
`ladder round-robin`). `benches:` are the benchmark families the site presents like SWE-bench (Rotom Gen9 Bench,
Rotom Champ Bench, Rotom BW Bench to come); each `benchmarks:` entry names its bench, the first being the main
leaderboard. Champions formats are RotomArena's copies in src/rotomarena/server/custom_formats.js (one game, no
timer). Benchmarks and versions: `benchmarks:` in config.yaml lists what the site ranks; each lists ruleset versions. A
version's exact rules (ruleset, format, prompt fingerprints) are stored in `data/rulesets/<version>.json` on its first
run; ladder commands refuse to play if the configuration no longer matches, so a rule change needs a new
`ruleset.version` (per-model rules, `thinking_exceptions` and `provider_routing`, are the exception: changing one
model's entry retires only that model's games, which the round robin replays). Each benchmark has its own `anchor`
(default `ladder.anchor`, Bonsai; Champions: GPT-OSS 20B). The export only rates games whose recorded rules match. Boards: one per benchmark (no Overall, no category boards);
every game is exported with its status in `site/src/data/outcomes.json` (rated, void, excluded, retracted), reasoning
traces in `site/src/data/reasoning/`; `uv run python scripts/verify_audit.py` must exit 0 after an export, and
`cd site && pnpm run check:data` checks no exported key is dropped by the site's schemas.

Game data for videos and analysis: `runs/<match>/` has `breadcrumbs.json` (every decision: thought, action,
timing, tokens, cost; decision models also `probabilities` for every option), `battle_log.json` and `replay.html`;
`runs/live/<battle>.jsonl` has the same decisions written as they were made. A model's `battle_name` (16
characters at most) is its Showdown username; `display_name` is what the site shows.

Long runs: start them from the run monitor (`powershell -File scripts\monitor.ps1`, then its Start run button,
http://localhost:8765/), never from an agent's shell: the Claude desktop app kills its shells' child processes when it
restarts or updates, and console windows invite being closed. The monitor shows progress, live battles with the
models' thoughts, costs and a time range; its Stop run button also stops the Showdown and local model servers.
While a run plays, don't start another battle or ladder command: it would need the same Showdown server (refused).

Ladder commands (see README): `ladder status`, `ladder place <config id>`, `ladder fill --budget N`, `export-site`,
`ladder relay <config id> --games N` (a model answered by hand through its chat app: each turn's prompt waits on the
run monitor's Relay panel; games tagged `relay:<app>:<model>`, left out of cost figures). Relay games are exhibitions:
they are written to `runs/exhibitions/`, which the ladder never reads, and a frozen version (c6) never rates a
relay-tagged game; c5's relay games, in `runs/`, stay as c5 rated them.
A version's first games are its smoke test: `ladder.ceiling: {<version>: N}` caps every model at N games against free
opponents (anchor, PokéChamp, chimps) until lifted, so paid tests count. Games voided by hand (`voided` in a match's
breadcrumbs.json, with the reason) aren't rated and don't use up caps; `tags` mark games to retire later (e.g.
`superseded:medium-effort:<model>`, played before c5's 4,096-token budget). A rule change mid-version can be recorded
as an amendment in data/rulesets/<version>.json instead of a new version when the affected games are tagged.
For ladder tests, point `--config` at a scratch config with its own `ruleset.version`, `telemetry.output_dir`,
`rulesets_dir` and `drafts_dir`, so test games, drafts and rules files never land in a real benchmark (`battle` saves
to `./runs_scratch` unless `--out` says otherwise). From c6 a version can be `frozen`: its rules (prompt-writing code,
Showdown commit, scoring settings, every per-model setting) are stored whole on the first draft or game, nothing can
change or be amended (a change is a new version), and `ladder preregister --out <file>` writes what is published
before game one (rules and draft hashes, commits). `scripts/render_prompt_fixtures.py` writes the rendered prompts;
`scripts/replay_draft_answers.py <version>` replays recorded draft answers through today's answer reading offline.
A version with a `schedule` (c6) plays two ladders: `ladder round-robin` plays it wave by wave (ladder.two_ladders_run,
schedule.plan_wave): each model's check run (its bot mirrors) first, then its price tier's own-team and mirror games;
drafts rotate least-used first; every paid and very expensive model outside the three bridges plays exactly its tier's games of each kind (a short model's overflow goes to a free model, else a bridge; `ladder simulate` checks the counts and the run monitor projects the run with the same planner); ratings are two fits (own-team, mirror) and Main, their mean.
c6's thinking tag (thinking_tag.py; its four numbers are `ruleset.thinking_tag`, frozen, and every page words them from
there): a share of a model's rated non-forced battle attempts at or over a line of reasoning tokens, judged from a minimum
of attempts with a count (a missing count is `null`, not 0); attempts over the cap are listed. It is exported with one
exploratory refit without the tagged models (/methods only) and feeds nothing else.

Or for non-LLM testing, prefer fast baseline agents:
```powershell
uv run rotomarena battle --p1 pokechamp --p2 heuristic --games 1
```

---

## ⚙️ Key System Specifications & Defaults
1. **Ruleset (the version being played, `ruleset:` in the tracked `config.yaml`, which also holds the `ladder:` settings and the `agents:` model registry):**
   - `profile: ladder` (default): hidden thinking at OpenRouter **medium** effort, a **4,096-token** cap per turn on
     everything the model writes (local servers stop the thinking at 2,048 and let the model answer), and a
     **2-hour** hang guard. `profile: concise`: thinking off, 1,024 tokens, 15 minutes (fast games, videos).
   - Models keep a short visible `<thought>` (2-4 sentences); the hidden reasoning is recorded too when the provider
     returns it, and OpenRouter's actual cost is logged per turn (`cost_usd`).
   - A cut-off, empty, unparseable or illegal answer plays the default move; from c4 (`answer_attempts: 2`) only after
     a second try that is told what was wrong (breadcrumbs record `attempts` and `first_try`).
   - c4's battle state (`battle_state: 2`) shows what Showdown's interface shows a player, and no more: every turn
     event (failed moves, lost turns, Protect, Mega Evolution, each boost's cause), each legal move's tooltip line,
     priority and effectiveness, ability and item effects, the opponent's stats as their possible range with a speed
     comparison, and Mega Evolution instead of Tera in Champions. No damage calcs or switch-in matchups (Showdown
     shows none). Tooltip texts: `data/dex/<mod>.json` from `node scripts/dump_dex_text.js <gen9|champions>`.
   - c5 (played now; docs/plan-c5.md): battle state 3 (the task stated plainly, the whole battle log, the model's own
     `<notes>` from its last 3 turns as memory, ordered for prompt caching; single-option turns played without asking,
     "forced"), a **4,096-token thinking budget** in an 8,192 cap (per-model exceptions where a budget doesn't work),
     three drafts per model played in turn, the simulator engine, and against a control bot the model is told it
     faces a copy of its own team.
   - `ROTOMARENA_PROMPT_LOG=<file.jsonl>` logs every LLM turn's messages and answer (prompt work; use a scratch config).
   - Every breadcrumb records its `decision_source` (`model`, `timeout`, `api_error`, `parse_error`, `invalid`, `error`).
   - Ladder runs (`place`, `place-all`, `fill`) stop with exit code 3 on a provider limit (402, a daily quota, or a 429
     that outlasts ~6.5 minutes of backoff) or on two void games in a row in one set; the same command resumes.
     The round robin instead sits out a model that is unavailable (a provider limit, its games going void on autopilot,
     its local server not starting) and plays on: its pairs are tried again after `ladder.rest_minutes` (30, doubling
     to 4 h), and after `ladder.max_rests` (6) they wait for the next run.
   - The ladder plays up to `ladder.parallel_games` (4) games of a set at once, each by its own pair of players;
     lanes after the first get a number in their Showdown name only (`username`), display names stay clean.
     Two different local models never generate at once; one model's requests are batched by its server.
     The round robin plays two streams of pairs at once: the pairs with a local model (GPU) and the rest (APIs,
     decision models, the chimps); the second gets lane numbers after the first's and never touches the servers.

2. **Providers:**
   - `openrouter` is the default; its default model is the free Nemotron above.
   - `local` models run on the Smooth Generator's llama.cpp servers (`gen llm serve --model <catalog key> --port <port>`).
     Each local registry entry has its own `port`; `battle` and the ladder start the servers a series needs and stop the
     others (`local_llm.manage` in config.yaml). Weights: `gen llm install --model <key>`.

3. **Where games are played (`server.engine` in config.yaml):**
   - `simulator`: Showdown's simulator directly, no chat server (`src/rotomarena/server/sim.py` +
     `sim_driver.js`, one Node process for all battles). No logins, so no usernames to keep unique, no lane
     numbers, challenges or `--join`; test games can't disturb a run. Teams pass Showdown's validator as on the
     server (it applies Champions' level 50). Each battle records its seed and input log (`battle_log.json`), and
     its spectator log goes to `runs/live/<battle>.log` for the run monitor's watch page. The default from c5.
   - `server` (the default until c4's run ends): bots log into the local chat server and challenge each other.
4. **Pokémon Showdown Server (engine `server`):**
   - Server runs on port `8000` and listens on `127.0.0.1` only.
   - Guest autoconfirmation and battle chat are enabled.
   - Bot usernames are formatted cleanly based on their model/agent type without random hashes (e.g., `Gemini 3.7 Flash`, `DeepSeek V4`, `PokeChamp`). Only identical mirror matches receive clean numeric tags (e.g., `Gemini 3.7 Flash 1` vs `Gemini 3.7 Flash 2`).

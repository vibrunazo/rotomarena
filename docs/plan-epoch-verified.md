# Implementation Plan: Adapting RotomArena for Epoch AI "Verified" Status

**Status:** Revised after Round 2 multi-agent review (`2026-12-06`; see [`docs/plan-epoch-verified-reviews.md`](plan-epoch-verified-reviews.md), section 2)  
**Target repository:** `rotomarena` (retire `c5` + `s4` to archive; target Epoch `Verified` on **`c6`**)  
**Reference rubric (local, offline-readable copy):** [`docs/epoch-benchmark-review-rubric.md`](epoch-benchmark-review-rubric.md) (verbatim Epoch AI Benchmark Reviews **Rubric v1**, sourced from <https://epoch.ai/data/benchmark-reviews-documentation/methodology>)  

---

## 1. Background, Audit Baseline & Decisions

### 1.1 What "Epoch Verified" Means
Epoch AI's **Benchmark Reviews** program audits external AI benchmarks against **Rubric v1** (full local copy in [`docs/epoch-benchmark-review-rubric.md`](epoch-benchmark-review-rubric.md)):

- **Verified:** Section 1 (*Reviewability*) is *Full* or *Partial*, the benchmark can broadly be interpreted as described, and **no Section 2 defect** crosses Epoch's quality threshold (Section 3 items and minor issues are logged as caveats in the review's *Limitations* section).
- **Flawed:** Section 1 is *Full* or *Partial*, and **at least one** Section 2 criterion fails:
  1. **2.1 Scoring:** Defects affecting `>= 20%` of total score or corrupting grading at scale (impossible/underspecified tasks, false negatives including sandbox/infrastructure failures, false positives/exploits, egregious construct mismatch).
  2. **2.2 Benchmark Consistency:** Leaderboard contains incomparable results from different versions (scorer, instructions, or ground truth changed without a version bump — **no 20% floor**).
  3. **2.3 Elicitation:** Model elicitation is extremely constraining relative to task size (token/turn/time limits, poor context management, lack of agentic tools where natural unless the constraint is the stated focus of the benchmark, excessive non-voluntary termination).
  4. **2.4 Bias in Evaluation Setup:** Material model-specific advantage (uneven compute/token budgets, unfair scaffold optimization for a subset of models).
- **Not enough info:** Reviewability is *Inadequate* (tasks, scoring logic, or per-model harness/API settings are undisclosed).

Section 3 (*Evaluation Quality*, desirable though **not** automatically disqualifying) scores: *Elicitation and resource adequacy*, *Scaffold fairness* (`Shared common scaffold` / `Mix of model-specific and common scaffolds` / `Model-specific scaffolds`), *Contamination*, *Human completability*, *Score range*, *Statistical adequacy* (`>= 5` runs/model recommended), and *Construct validity*.

### 1.2 Baseline Audit of `c5` (Why `c5` Is Retired to Archive)
RotomArena is a competitive Pokémon benchmark running on Pokémon Showdown's deterministic simulator. Its public repository (`MIT-0` code in `LICENSE`, `CC0 1.0` data/writing in `LICENSES/CC0-1.0.txt`) currently exports **2,948** matches in `site/src/data/matches/` plus **55** in `site/src/data/retracted/` (**3,003** total; `site/src/data/meta.json`), with `1,506` rated `c5` matches and `107` rated `s4` matches.

Direct source and data inspection (confirmed in Round 1) established why `c5` should be **archived rather than patched for Epoch submission**:

| Rubric Gate | Verified Finding in `c5` | Why `c5` Cannot Be Cleanly Patched |
|---|---|---|
| **1. Reviewability (currently `Partial`, not `Full`)** | `match_record()` (`src/rotomarena/export/site.py:62-80,118-146`) strips `tags`, recorded `ruleset`, `reasoning_tokens`, `completion_tokens`, `finish_reason`, `upstream`, `attempts`, `seed`, and `input_log`; `data/rulesets/c5.json:12-14` omits 3 of 4 configured `thinking_exceptions`; `local_llm.gen` (`config.yaml:276`) is a private script outside the repo. | Fixable in the export pipeline (Section 3.1), which benefits both archived transparency and `c6`. |
| **Verdict Def. ("as described")** | `site/src/pages/paper.mdx` still describes Gen 9 OU on a local chat server, "last three turns", effort-based reasoning, and "two fixed teams"; `faq.astro`, `submit.astro`, `credits.astro`, `changelog.mdx` (stops at `s3`), and `README.md:16` are stale; `Findings.astro:25` falsely attributes 5 `c5` + 1 `c4` matches to the retracted `v0` pilot. | Fixable in shared site docs (Section 3.3). |
| **2.1 Scoring (Underspecified Draft Task)** | `CHAMPIONS_TEXT` (`src/rotomarena/teams/draft.py:132-142`) puts Mega Evolution, no Terastallization, 32/66 Stat Points, Item Clause, and the restricted Champions item pool **only in Step 2 (`BUILD_PROMPT`)**, hiding them in Step 1 (`PICK_PROMPT`). Traces confirm pre-Champions models (`nemotron_3_5_super_vl.json:16`) picked zero Megas thinking *"megas aren't in Gen 9 anyway"*. *(Note: `c5`-only infra failures are NOT a 2.1 issue — only 6 `api_error` turns and 0 timeouts occurred across all 1,506 rated `c5` games.)* | Baked into every `c5` team draft; requires re-drafting in `c6`. |
| **2.2 Benchmark Consistency** | (a) The 13 Oct `thinking_budget: null -> 4096` amendment (`data/rulesets/c5.json:54-62`) split `c5` mid-version: **26 API LLMs** drafted before the amendment (`effort: medium`) while **6** drafted after (`max_tokens: 4096`), and **74 rated battles** (117 pre-amendment matches total, only 32 hand-tagged) involved an OpenRouter LLM under the old request because `same_rules()` (`rulesets.py:104-107`) skips missing keys. (b) `AppConfig.boards()` (`config.py:538-540`) pools `s4` + `c5` into one `overall` Bradley-Terry board anchored to `bonsai_2_27b` (`config.yaml:252`) while `c5` is anchored to `gpt_oss_20b` (`config.yaml:219`). | Pre-amendment drafts are baked into `c5`; `overall` pooling is removed in Section 3.1. |
| **2.3 Elicitation & 2.4 Setup Bias** | (a) `gemini_4_argon` (#1 at `2303.6`, 27 rated `c5` games; 30 on disk, 3 dropped by `settings_current`) had **13/27 (48.1%)** played via consumer Gemini app relay (leaving 14 API games: 5 own-team + 9 mirror controls). (b) Upstream providers enforced `thinking_budget: 4096` unevenly on post-amendment single-attempt turns: strict endpoints clamped at `4,095–4,097` (`nemotron_3_5_super_vl`, `qwen3_8_flash`, `solar_pro_4`), while loose upstreams ran to `7,024–16,441` (`deepseek`, `minimax_m3`, `grok_4_7`), retries reached `16,384–17,506`, and verbose models got dropped (`hy4_preview`: 17/26 = 65.4% `length`, 15/26 = 57.7% fallback across 2 voided games; `mistral_large_4`: 23.1% across 2 voided games; `step_5_preview`: no draft saved) or crippled (`ling_3_1_flash`: 26.0% fallback). | Baked into `c5` games; removing Argon + pre-amendment + mirror controls also empties 4 models to 0 own-team games and demotes `gpt_6_1_sol` (12), `kimi_k3` (12), `gpt_6_luna_pro` (12), and `beam_1_0` (14) below provisional. |
| **Section 3 Caveats & Reporting Bugs** | `export/site.py:424-459` leaks cross-version stats and stale quantization (`qwen3_8_27b` shows `UD-Q4_K_M` from `s2`, `gemma_4_31b` shows `:free`), includes voided matches in `model_stats()`, excludes `batch:` from `tokens_per_turn`/`cost_per_game_usd`, and renders `autopilot_rate` under `"Halluc."`. `ladder.py:292,645` plays only diagonal draft pairs `(i, i)`. | Fixed cleanly in Sections 3 & 4 for `c6`. |

### 1.3 Standing User Constraints & Settled Design Decisions
- **No consumer-subscription crowdsourcing or manual chat-app relay for official rated games.** `ladder relay` stays strictly for **unrated fun/exhibition games** saved outside official `runs/`.
- **No requirement to include unaffordable ultra-premium models.** Skip `$10/$50`-tier models (e.g. `gpt_6_astra`) unless funded via capped official API keys / credits and executed by the maintainer's frozen harness (the Claude models are: the maintainer holds Anthropic API credits, WS 2.3); disclose them transparently under *"Not run (cost)"* so absence is never mistaken for failure.
- **Zero data deletion.** Historical, retired, archived, and voided match records remain publicly exported with explicit reasons — never silently unlinked or hidden inside nested directories.
- **Retire `c5` (and `s4`) to the archive page.** Once `c6` launches, `c5` and `s4` are marked `archived: true` and removed completely from the main page (appearing only on `/archive` for curiosity with honest archive notes). No `c5` replay games and no heavy `c5` score surgery.
- **Zero maintainer-invented teams: two ladders in `c6`.** Every team on the ladder is drafted by a competitor. Three control bots (**PokéChamp**, **Max Damage**, **Chimps at the Zoo**) play only **Mirror** matches, on a copy of the opponent's draft with every set known to the model. Models play both own-team and mirror matches. Three numbers, each described as what it is (WS 2.2):
  - **`Own-Team Elo`**: draft, bring three and play, against others doing the same (bots show `—`).
  - **`Mirror Elo`**: bring three and play when both sides hold the same six; the only scale the three bots are on. Not draft-free: bot mirrors use the model's own drafts.
  - **`Main Rating`** (headline): the mean of the two. Play counts in both halves, so it is play plus half the draft effect, not a drafting/battling split (bots show `—`).
  - No column isolates drafting, and drafting has no bot or chance baseline. `Own-Team − Mirror` with its interval is shown on `/methods` and a Drafts view only.
- **Decision models (`System-1`) keep fighting LLMs directly.** Disclose interface differences honestly (Rubric Section 3: `Mix of model-specific and common scaffolds`) and also export an LLM-only Bradley-Terry refit (`<0.2s` CPU) as a transparency check.
- **Settled in Round 2 (`2026-12-06`):**
  - **Thinking:** a 4,096-token budget inside an 8,192 cap for every model, no provider-default fallback, no per-model setting chosen by hand, the second attempt at identical settings. No gate on realised thinking: upstreams that ignore the budget are not excluded, each model's realised thinking is published, and a rule fixed before game one tags the models that think far past the budget (WS 2.3).
  - **Games a model spoils count.** Only infrastructure failures void a game; a model past a published fault rate is withdrawn as DNF (WS 2.1, WS 2.3).
  - **The check run's first real games are the gate** for every entrant, in place of a synthetic probe (WS 2.3).
  - **A $60 cap** on the maintainer's own spend, $10 at most on one model, and game counts by price tier: 42 games under $0.20 a game, 30 above. Models paid for by API credits (the Claude models) are outside both dollar limits, and the funding is disclosed (WS 2.2, WS 2.3).
  - **A draft with a replaced Pokémon is not rated** (WS 2.1).
  - **PokéChamp is unchanged:** it plays from revealed moves while the model is told the bot's sets; disclosed, not fixed, in `c6`.
  - **Deferred past `c6`:** PokéChamp reading the shared sets, a PokéChamp-piloted draft league, a draft-cluster bootstrap.

---

### 1.4 c6 Ended Early; c7 Replaces It (2026-12-13)

c6 ran from 10 to 12 December 2026 and stopped early on four scheduling faults, none in its frozen rules (the review record, section 5): 716 rated games stand as played and c6 is archived. The user decided on 13 December to fix the faults and start **c7**, pausing at every $20 of spend for a look. Where this plan says c6, c7 keeps it unless listed here:

- **Served model.** A served model name that a model's first ten games didn't give pauses the model until the maintainer rules: the same model, and it plays on, or a different one, and its games from that point on are unrated. Which upstream host served it is recorded and published, not judged; a model pinned to a provider is paused if any other host answers. (c6's code judged the host for every model; WS 2.1's rule did not.)
- **Fault rate.** Judged once, on a model's first games through its check run and until they hold 40 decisions with a choice.
- **Freeze in layers.** The game rules are frozen whole; each model's settings are frozen at its first registration; the roster, the cap ($60 to start) and the pause ($20) are run settings. Models are only added at the roster's end, never removed or moved (the code refuses it); adding in price order is a published policy, not enforced. The cap and the pause change how much is played, never the game counts of a paid or very expensive model outside the bridges; a free model's count is a minimum and the bridges take overflow, so theirs depend on who was admitted. A model that doesn't fit the cap holds up every later model in the order until the cap is lifted.
- **Batching.** Every OpenAI and Anthropic model is batched; a batched set carries over waves and never holds one up.
- **Run safeguards.** A model that cannot play is passed over in the admission order; a run that ends with models past their check run undecided halts with a message, and only a run that ended is exported and pushed.

## 2. Two-Phase Architecture Overview

- **Phase 1 — Shared Export, Site, Docs & Archive Hygiene** (prerequisite for `c6`; fixes all Reviewability, cross-version stat bleed, `overall` pooling, stale docs, and auditability defects across the site and prepares `c5` + `s4` for clean archiving).
- **Phase 2 — `c6` Ruleset, Harness Fixes & Dual-Ladder Launch** (new frozen version `c6` built from scratch to satisfy every Epoch Rubric v1 Section 1 & Section 2 criterion cleanly, with a budgeted roster and pre-registration checks).

---

## 3. Phase 1: Shared Export, Site, Docs & Archive Cleanup

### Workstream 1.1: Audit-Complete Export & Board-Scoped Metrics
Fixes `Reviewability` (`Partial → Full`), eliminates cross-version stat/quantization contamination, and prevents `stale.unlink()` from deleting historical records.

**Changes in `src/rotomarena/export/site.py` & `site/src/content.config.ts`:**
1. **Audit-complete match records (`match_record()` at `site.py:118-146`, `_turn_entries()` at `site.py:62-80`):**
   - Export per match: `tags`, `match_kind` (`"own_team"` | `"mirror"`), `ruleset` (version snapshot / `rules_hash`), `seed`, and `input_log` (from `battle_log.json`, enabling deterministic simulator replay without `runs/`: the replay path is the drafts + `draft_index` + `seed` + `input_log` at the recorded repo commit). Every attempted game is logged, crashed ones too. A small fixture pack of rendered prompts (one per kind of turn and per draft step) is published with the options hash of each draft.
   - Export per player: `draft_index` (`1..K`, when drafted), `team_hash`, `reasoning_sent`, `temperature_sent`, and `quantization`.
   - Export per turn: `prompt_tokens`, `completion_tokens`, `reasoning_tokens`, and **for each attempt** its `finish_reason`, `upstream`, `served_model` (the provider-returned `response.model`; `client.py:383` stores the requested slug today) and the thinking setting sent, plus `attempts` and the decision source (with `length` as its own source).
   - Export a flat machine-readable outcomes ledger (`site/src/data/outcomes.json`) listing every match of every exported version with `id`, `version`, `match_kind`, `players`, `winner_role`, `status` (`rated` | `void` | `excluded_rules` | `excluded_settings`), `reason`, `tags`, `seed`, `draft_indices`, and each draft's replaced-slot, item/move-fix and `normalised` counts — and never unlink excluded/voided match files from `site/src/data/matches/`.
2. **Board-scoped stats & fixed `model_stats()` (`site.py:154-208, 395-459, 504-520`):**
   - Filter `model_stats()` to **rated non-void matches** (`void_reason(m) is None`) for leaderboard metrics (`autopilot_rate`, `model_error_rate`, `infra_error_rate`, `hallucinated_move_rate`, `tokens_per_turn`, `cost_per_game_usd`), exporting `void_games` separately.
   - Include `batch:` turns in `tokens_per_turn` (line `166` currently drops them, which would export 100%-batched `c6` models as `tokens_per_turn: null` and `"free"`). Report both actual billed cost and normalized direct list-price cost (or tag batched cost clearly), export cost as `None`, never `0.0`, when no game was priced (`site.py:198`), show `—` for decision models' tokens, and exclude `:free` historical turns when computing paid cost for models that migrated off `:free` (e.g., `gemma_4_31b`).
   - Compute board-scoped `provider`, `model`, `quantization`, `upstreams` (observed upstream mix), `model_error_rate`, `infra_error_rate`, `tokens_per_turn`, `cost_per_game_usd`, `repaired_draft_share`, and `excluded_count` inside `_board_rating()`, and mirror them in `site/src/content.config.ts:93-96`.
   - Label API models with no local quant as `"provider-served"` (with observed upstreams listed) rather than asserting `"unquantized"`.
   - Scope top-level `models.json` fields (`rating`, `ci_low`, `ci_high`, `games`, `wins`, `losses`, `win_rate`, `autopilot_rate`, `tokens_per_turn`, `cost_per_game_usd`, `quantization`, `provider`, `model`) to `main_id` (the primary live bench's main board), never an all-versions union or `boards[0]`.
3. **Remove cross-format `Overall` pooling (`src/rotomarena/config.py:531-551`):**
   - Delete the pooled `overall` and multi-format `category` board generation in `AppConfig.boards()` outright (no `aggregate_boards` flag). Every leaderboard rates a single format and frozen ruleset version.
4. **Separate infra failures from model errors & rename `"Halluc."` (`site/src/components/LeaderboardTable.astro:50,72`):**
   - Rename the `"Halluc."` column to **`Fallback`** (rendering `model_error_rate` + `infra_error_rate` breakdown in its tooltip: `invalid`, `parse_error`, `length` vs. `api_error`, `timeout`, `error`), with the share of turns answered on a second attempt.
   - Display local quantization badges (`PQ2_0`, `MXFP4`, `Q4_K_M`, `Q8_0`) directly beside model names on the leaderboard row using existing `quantTitle()` (`site/src/lib/data.ts:121-130`).
   - The export and `site/src/content.config.ts` carry three ratings (`main`, `mirror`, `own_team`) under explicit keys; Zod drops unknown keys without an error, so the build passing is not the check (§5).

**Acceptance criteria:**
- `site/src/data/matches/*.json` contains `tags`, `ruleset`, `seed`, `input_log`, and per-turn token/finish/upstream fields.
- Zero cross-version bleed in `models.json`; voided matches never enter rated cost/token/fallback columns; batched models report accurate `tokens_per_turn` and non-zero cost.
- No `overall` pooled board exists anywhere in `meta.json` or generated routes.

---

### Workstream 1.2: Archive `c5` & `s4` Cleanly and Fix All Stale Site Pages
1. **Archive `s4` immediately and archive `c5` once `c6` is ready to publish (`config.yaml:178-219`):**
   - Mark `gen9ou-own-teams` (`s4`) `archived: true` (matching `README.md:16`).
   - Once `c6` has its initial published run, rename/archive `c5` (`champions-bss-own-teams-c5`, `archived: true`) so `c5` disappears completely from the main page and appears only on `/archive` with a clear historical note disclosing its known pre-verification issues (13 Argon relay games, 13 Oct mid-version amendment across 26 pre- vs. 6 post-amendment drafts and 74 affected battles, Step-1 hidden Champions rules, uneven 4k provider enforcement).
   - *(While `c5` remains live before `c6` ships: optionally void Argon's 13 relay games in place with `voided` so the live #1 spot is not consumer-app games, and add a top banner marking `c5` as pre-verification / transitioning to `c6`.)*
2. **Fix all broken links, anchor mismatches & stale site pages:**
   - Remove the hardcoded `/leaderboard/overall/` link in `site/src/pages/benchmarks/index.astro:20` and `"overall ranking"` copy in `site/src/components/Findings.astro:14`.
   - Restrict `zero-token-wins` (`src/rotomarena/export/site.py:245-250`) to `retracted` (`v0`) matches only so `Findings.astro:25` stops misattributing 5 `c5` + 1 `c4` matches to the retracted pilot.
   - Fix `site/src/pages/paper.mdx:22,114,118`, `site/src/pages/faq.astro:7,36`, and `site/src/pages/models/[id].astro:76` to read each board's actual `anchor` (`mainBoard.anchor`) instead of hardcoded `meta.ladder.anchor` (`bonsai_2_27b`).
   - Scope `site/src/components/TokensScatter.astro:7` and `site/src/components/DecisionSources.astro:13-21` to the current board's non-void matches only.
   - Update `site/src/pages/submit.astro` (remove stale "open-weights / consumer GPU / free only" and old placement claims; document sponsorship independence — sponsors have no control over opponents, retries, or publication — and clarify lab-requested vs. integrity-enforced exclusions), `site/src/pages/credits.astro`, `README.md`, and `AGENTS.md` (documenting that `ladder relay` is strictly unrated).
3. **Add a dry, version-generated `/methods` benchmark card + update `paper.mdx`, `faq.astro`, and `changelog.mdx`:**
   - Keep `paper.mdx`'s humorous voice intact while fixing all stale factual sentences (format, simulator engine, full log + `<notes>`, 6 drafts, dual-ladder scoring, actual anchor, scoped "among the models tested" wording).
   - Add a structured **`/methods` page** generated from `meta.json` and `data/rulesets/<version>.json` that explicitly covers every Epoch Rubric v1 Section 1–3 item:
     - Exact ruleset, format, prompts, and **per-model effective settings table** (requested budget/cap, provider routing, batch flag, observed upstreams, quantization, temperature sent) and each model's **realised thinking** (median, 90th percentile, share of turns at or over the budget, share answered on a second attempt), with the thinking tag's test, each model's counts and coverage, the per-upstream figures and any attempt above the output cap (WS 2.3 item 1).
     - **No-tools player-view construct (Rubric 2.3):** Explicitly state that single-request play from Showdown's player UI without damage calculators or external tools is the intentional capability under test.
     - **What each column is (WS 2.2):** `Own-Team` is draft and play; `Mirror` is play with known sets, on the model's own drafts against bots; `Main` is their mean and counts play in both halves. No column isolates drafting; drafting has no chance or bot baseline; the bots never play each other; PokéChamp plays from revealed moves while the model is told its sets. `Own-Team − Mirror` with its interval. The anchor (`gpt_oss_20b = 1500` on both ladders, which fixes its draft effect at zero). The resolution (about ±160 on `Main` at 42 games: tiers, not neighbours), and that intervals don't include draft-to-draft variance. **Multi-architecture scaffold disclosure (Section 3):** Document LLM vs. System-1 decision-model interfaces honestly (including `draft_decisions.py` preset spreads, clause filtering, chunking, and zero `<notes>`).
     - **Contamination statement (Section 3):** Public environment and published transcripts are inherent; fresh drafts and seeds per version bound memorization, and known benchmark-trained models (`laya_rotomarena`) are disclosed/separated.
     - **Draw/stall/forfeit semantics (Rubric 2.1):** Document Showdown turn limits/endless-battle clause, draw = `0.5`, fallback policy, and infra-void vs. model-fallback separation.
     - **Exclusions table** derived from data + config: (a) *DNF (fault rate)* and *DNF (no legal team)*, with recorded stats and transcripts, (b) *Withdrawn / Deprecated*, and (c) *Not run (cost)* (e.g., `gpt_6_astra`, and any model the check run priced over the per-entrant ceiling). Models run on API credits are marked as such, with the provider that issued them. Beside it, what was pre-registered before game one: the cap, both formulas, the thresholds, the roster and its inclusion rule, the stop rule.
   - Complete `site/src/pages/changelog.mdx` through `s4`, `c1`–`c5` archival, and `c6` launch.
4. **Reproducibility & audit verification:**
   - Add a committed local-model manifest (`data/local_models.json` or section in `config.yaml`) listing exact GGUF Hugging Face repos, quant filenames, and verified `llama-server` flags (`--ctx-size`, `--parallel`, `--reasoning-budget`, temperature) and a `scripts/serve_local_llamacpp.ps1` (to be written) so external auditors never depend on the private `local_llm.gen` script.
   - Add **`scripts/verify_audit.py`**: reads `site/src/data/` (`outcomes.json`, `matches/*.json`, `models.json`, `meta.json`), verifies every match/void/exclusion count, recomputes both ladders, `Main` and its interval, and checks point ratings within `0.1` Elo. It checks the solver with about twenty independent lines of logistic regression (importing `rotomarena.rating.compute_ratings` alone would catch no solver bug), refits with a different anchor to show ranks don't move, and computes the **Combined vs. LLM-only** check a refit without the drafts that had flagged item/move fixes, and the exploratory refit without the models carrying the thinking tag (WS 2.3 item 1), which is published on `/methods` and never on a board.

**Acceptance criteria:**
- `cd site && $env:NODE_OPTIONS="--max-old-space-size=6144"; pnpm run build` passes with zero errors and zero dead `/leaderboard/overall/` links.
- `uv run python scripts/verify_audit.py` exits `0`.
- Zero stale claims remain in `paper.mdx`, `faq.astro`, `submit.astro`, `credits.astro`, `README.md`, or `AGENTS.md`.

---

## 4. Phase 2: `c6` Ruleset, Harness Fixes & Dual-Ladder Launch

### Workstream 2.1: Pre-`c6` Harness, Drafting & Provenance Bug Fixes
Fix all verified codebase and drafting bugs before playing a single `c6` match. The `c5` baseline over 144 drafts by 48 models: 93 legal on the first attempt, 6 repaired, 405 attempt records of which 48 ended `length` and 7 came back empty with `stop`; 16 of 48 models put no Mega Stone on any team; 6 of 11 decision models drafted three identical teams.

1. **Draft prompts (`src/rotomarena/teams/draft.py`):**
   - **Step 1 (`PICK_PROMPT`).** Item Clause already reaches it through `{clauses}` (`teams/format_rules.js:44-48`), and level 50 and bring-3 are in the system prompt (`draft.py:133-134`). What it lacks, and gets: Mega Evolution (once per battle, by the species' own Mega Stone), no Terastallization, Stat Points (`0–32` a stat, `<= 66` in all), and the legal item pool in place of the line `Banned items: none` (`draft.py:45`). Mark which legal species Mega Evolve (stone and Mega typing), give the legal list its own heading, and say *"Pick base species names only (e.g., `Lucario`, not `Mega Lucario`); Mega Stones are equipped in Step 2."*
   - **Who plays the team.** Replace *"You will play this team yourself, against other players"* (`draft.py:36-37`) with the truth in `c6`: the model plays it against other models' teams, and rivals and three bots also play a copy of it in mirror games where every set is known.
   - **Step 2 (`BUILD_PROMPT`).** A `CHAMPIONS STAT POINTS` callout above the template: one Stat Point is one point of the stat (not a quarter, as an EV is), at most 32 in a stat and 66 in all, with concrete spreads (`EVs: 32 Atk / 2 Def / 32 Spe`). List the 25 natures. Show a two-Pokémon example separated by a blank line inside **one** `<team>...</team>` block, with the full `Jolly Nature` form. Print each Mega-capable species' stone and its Mega's types, base stats and ability under that species, and keep held items apart from Mega Stones. No fixed list of Gen 9 items: the warning is built from the item the validator rejected (the earlier list named one item never seen in `c5` and missed two that were).
   - Bump `PROMPT_VERSION` and word the two steps differently (`draft.py:166` asserts a single match).
2. **Reading the answer, diagnostics and retries (`draft.py`):**
   - **Extraction.** Strip `<thought>` first. When a reply holds several complete `<team>` blocks, take the last.
   - **Two lossless normalisations, and no others:** a blank line before each `Name @ Item` header, and a bare nature word read as `<word> Nature`. Each attempt that needed one records `normalised: true` with the raw answer; the flag is exported and is never counted as a repair. The retry diagnostics stay.
   - **Diagnostics before raw Showdown errors:** (a) several `<team>` blocks, (b) sets run together without blank lines, (c) a bare nature word, (d) a Stat Point over 32 or a total over 66, with Showdown's own "508 EVs" line suppressed when (d) fires, (e) the rejected item named.
   - **Keep the least-broken team.** The team carried into the retry message and into repair is the attempt with the fewest validator problems, at `draft.py:334` (today: the last attempt with any `<team>`) and in Step 1's same pattern (`draft.py:296-300`). A cut-off or empty reply never replaces it.
   - **Cut-off and empty replies, the same in both steps.** `draft_max_output_tokens: 16384`. A reply that ends `length` is retried at the same settings (no reduced-thinking retry; WS 2.3). An empty reply with `finish_reason == "stop"` is retried at most twice without using a legality attempt, and each such retry is recorded, since they lower the measured error rate.
3. **`teams/species_options.js`:**
   - Test options with legal witness sets on a **cloned** set (`validateSet` mutates its argument and needs a whole set). Fixtures: `Battle Bond` is not offered on Greninja; Greninja with `Flip Turn` **is** legal (the earlier plan had this example wrong).
   - Add each Mega forme's stone, types, base stats and ability (the helper holds none today).
   - Drop species-locked items (e.g. `Light Ball`) and off-species Mega Stones from what both LLMs and decision models are offered.
   - Store the options text's hash and the prompt's provenance (`PROMPT_VERSION`, repo commit) with every draft attempt.
4. **Repair (`teams/repair_team.js`) and which drafts are rated:**
   - **First-holder rule** for items and species: reserve what the valid sets hold before any filler is chosen. (A blanket pre-fill of `usedItems` would make every set find its own item taken at `repair_team.js:79`; the species set has the same order bug at `:109-112,129`.)
   - Seed repairs by draft index (`draft.py:299,335` seed by the model's name, which gave one model the same five fillers in all three `c5` drafts). Record how many Pokémon were replaced and how many item- or move-level fixes were made.
   - Refuse to play a team the validator still rejects after repair (`draft.py:333-340` logs it and plays).
   - **A draft with a replaced Pokémon is not rated and not played.** Item- and move-level fixes are allowed and flagged. A Pokémon whose set the model never wrote (every set attempt cut off or empty, so repair filled in a stub) counts as replaced. When the picks themselves were replaced, the set stage is skipped, and a model's drafting stops once three legal drafts can no longer be reached; both are recorded as such. A model with fewer than three legal drafts is listed as *"DNF (no legal team)"*; one with three to five rotates over those it has.
5. **Fingerprint, freeze and provenance (`src/rotomarena/rulesets.py`, `cli.py`, `server/manager.py`, `llm/`):**
   - Pin Pokémon Showdown to a commit SHA and **fetch that commit** (`server/manager.py:141` clones with `--depth 1`, which can't check out an older one); tie the dex text in `data/dex/` to it; record `showdown_commit` and `server.engine` in `current_rules()`.
   - Extend `current_rules()` (`rulesets.py:35-52`) to hash the code that writes prompt text (the state formatter with the mirror note and speed line in `llm/prompts.py`, the retry messages, the draft diagnostics, and the three JS helpers `format_rules.js`, `species_options.js`, `repair_team.js`) and to hold the scoring settings: the infra-void thresholds, the fault-rate threshold, the rotation rule, sampling settings, game targets, price tiers and the thinking tag's four numbers.
   - Exact key-set equality between `recorded` and `stored` for `c6+` (the forgiving subset check stays for archived `s1`–`c5` only).
   - **Per-model rules are frozen too.** Store them in `data/rulesets/c6.json` (`register()` drops them from the comparison and never updates the stored file, `rulesets.py:96`, which is how `c5.json` lost three exceptions), check every draft against the per-model rules it was made under, and have `teams draft` call `register()` (its only call today is `cli.py:571`). Record `batch` and local context per model as their own map (adding `batch` to `PER_MODEL_RULES` would do nothing: that tuple filters ruleset keys).
   - **`c6` takes no amendment.** Any rule change is `c7`.
   - **If the model a provider serves changes mid-run** (`served_model` or the pinned upstream differs from the model's first games), that model's games stop; what it played stays rated and its row is marked *"incomplete: served model changed"*.
   - **Published before game one:** the hash of `c6.json`, the hash of every draft, and the repo commit.
   - **Per-attempt record.** A turn's two attempts are summed today, keeping only the last one's `finish_reason` and `upstream` (`llm/schemas.py:26-40`). Keep each attempt's finish reason, upstream, served model, the thinking setting sent and its own token counts (prompt, completion, reasoning), which the thinking tag reads. Capture `served_model` from `response.model` (`client.py:383` stores the requested slug). Add `length` as a decision source (`telemetry/breadcrumbs.py:14` has none). Record `temperature_sent = None` when it is stripped for Anthropic thinking (`batch.py:55-58`).
   - Ad-hoc `rotomarena battle` runs default to `./runs_scratch`; the batch heartbeat follows `telemetry.output_dir` (`llm/batch.py:27` writes to `runs/live` whatever the config).
   - `ladder relay` writes only to `./runs/exhibitions/`, and `versions_state()` (`ladder.py:108-118`) rejects any match with a `relay` tag.
6. **Battle prompt, parser and what counts (`llm/prompts.py`, `agents/direct_llm.py`, `results.py`, `ladder.py`):**
   - `speed_line()` (`prompts.py:52-73`) already compares against the possible range and hedges. Add what it misses: Choice Scarf, speed abilities, weather, Tailwind, a Mega Evolution this turn.
   - `bring_preview` (`direct_llm.py:230-266`) validates `<decision>...</decision>` strictly, with no silent team-order backfill on a cut-off answer.
   - **The second attempt uses the same settings as the first, for every model.**
   - **Games a model spoils count.** A turn that ends in the default move after two attempts (`invalid`, `parse_error`, `length`) is the model's play, and the game is rated. `max_autopilot` no longer voids a `c6` game. (At `0.2` on `c5` it voided three more games than at `0.5`, and the failing side had lost all three.)
   - **Only infrastructure failures void a game:** a side with at least two infra-failed turns (`api_error`, `timeout`, `error`) that are also over 10% of its non-forced decisions. One failed turn in a nine-decision game is not enough (the median `c5` side makes 10). Transient infra faults are retried first, and `check_halt` names infra culprits (`ladder.py:212` names them by autopilot only).
   - **Fault rate.** A model's fault rate is the share of its non-forced decisions that end in a default move. Past the published threshold (WS 2.3) it is withdrawn as *"DNF (fault rate)"*.
7. **Decision models' drafts (`teams/draft_decisions.py`, `llm/decisions.py`):**
   - Put Champions' build rules in what they read (`draft_decisions.py:94` sends only the system prompt today), and offer each species only its own Mega Stone and no item locked to another species (`draft_decisions.py:133-134` offers every item for every species).
   - Shuffle option order with a deterministic seed before chunking (`llm/decisions.py:163-186`).
   - **Whether to sample the six drafts is decided by a scratch test** (§5): sampling from the choice distribution, species-only sampling at low temperature, or keeping the argmax team and showing the duplicates. The setting is pre-registered before the drafts are made.

---

### Workstream 2.2: `c6` Two Ladders (`Main`, `Mirror Elo`, `Own-Team Elo`) & Control Bots

**Goal:** Zero maintainer-invented teams; the three control bots as rated competitors on the **Mirror** ladder; three numbers that are each described as what they measure.

| Number | What it measures | What it does not |
|---|---|---|
| `Own-Team Elo` | Draft, bring three and play, against others doing the same, sets hidden | Drafting apart from play; anything about bots or chance (no bot is on it) |
| `Mirror Elo` | Bring three and play when both sides hold the same six and are told so; the only scale with the bots | It is not draft-free: bot mirrors use the model's own drafts. Hidden-information play |
| `Main Rating` | The mean of the two. Play counts in both halves, so it is play plus half the draft effect | A drafting/battling split; a win probability; any bot or chance reference (bots show `—`) |

No column isolates drafting, and drafting has no bot or chance baseline (Chimps is a floor for play only). `Own-Team − Mirror`, centred on the field's mean and shown with its interval (about ±250 to ±315 at these counts, so it separates only the extremes), goes on `/methods` and a Drafts view, **not** on the main table.

**Changes:**
1. **Control bots (`config.yaml`, `agents/heuristic.py`):**
   - `pokechamp` and `random_ai` ("Chimps at the Zoo") are registered already. Pin both in `agent_versions`, and seed Chimps' random choices per match.
   - `max_damage` is new: a registry entry (`factory.py:290` only constructs it), Mega Evolution when it is available (`heuristic.py:60` passes `terastallize` and never `mega`), a deterministic team preview of its own (it has none, so poke-env sends a random order, `player.py:705`), and a pinned `agent_versions` entry.
   - **PokéChamp is not changed for `c6`:** it plays from revealed moves and does not read the shared sets (nothing under `search/` or `agents/pokechamp.py` reads `mirror_of`). The model is told the bot holds its exact sets. This asymmetry is stated beside any PokéChamp headline and on `/methods`.
   - The bots never play each other (control pairs are left out of the schedule, `ladder.py:395-397`); `/methods` says so.
2. **`match_kind` and the mirror note:**
   - Add `match_kind: Literal["own_team", "mirror"] = "own_team"` to `MatchTelemetry` (`telemetry/breadcrumbs.py:66-85`), pass it from `ladder.py` to `MatchRunner.run_single_battle()`, and carry it through `Outcome`, `games_between` and every `state.games()` call (a dozen call sites read it with no kind today).
   - `create_players()` (`agents/factory.py:325-329`) sets `mirror_of` on both players whenever `match_kind == "mirror"`, never from `role == "control"` alone; `set_teams` (`ladder.py:286-292`) picks the mirrored draft by `match_kind` too.
   - **Two note texts**, replacing today's single one (`llm/prompts.py:385-391`: *"a scripted control bot, not a language model. Its six are an exact copy of your team"*): one for a bot opponent and one for a model opponent. Neither calls a model a scripted bot, and each says whose draft both sides hold (the model's own, or the opponent's). Neither names the opponent.
   - In a mirror the prompt shows the built sets of all six shared Pokémon (today only the three the player brought, `prompts.py:520-523`).
   - The note changes the battle prompt, so it lands before the freeze, with a test of both texts.
3. **Two Bradley-Terry fits and their mean (`src/rotomarena/rating.py`, `ladder.py`, `export/site.py`):**
   - `versions_state()` keeps `pair_games` keyed by `(frozenset((p1, p2)), match_kind)`.
   - Two independent fits, both anchored to `gpt_oss_20b = 1500` so `Main` stays on one scale: `own_team_ratings` on own-team games (bots `—`) and `mirror_ratings` on mirror games (all three bots rated, with intervals). `/methods` states that this fixes GPT-OSS's draft effect at zero and that ranks don't depend on the anchor.
   - `main_rating = (own_team_elo + mirror_elo) / 2` for every contestant on both ladders. Its interval is taken per bootstrap replicate over both fits, which needs `rating.py` to return samples (it returns percentiles, `rating.py:112-120`).
   - The bootstrap stays parametric for `c6` (`rating.py:112-113`: resampling real games gives an unbeaten model no width). The intervals therefore don't include draft-to-draft variance, and `/methods` says so. A draft-cluster bootstrap is deferred past `c6` (it needs a coverage test first).
   - A one-solver joint Play/Draft fit is **not** built: with a free draft term per model it gives the same numbers as these two fits (checked on synthetic games, within 0.0001 Elo).
   - Export an LLM-only refit of both ladders beside the combined ratings.
4. **Schedule (`src/rotomarena/ladder.py`): fixed game counts per kind, by price tier.** The tier comes from the cost per game measured in the check run (WS 2.3), by the rule published before game one, and is not changed by hand afterwards.

   | Tier | Own-team | Mirror | Total |
   |---|---|---|---|
   | Free (local models, free endpoints) | Round robin with the rest of the free tier at 3 games a pair; the slow local models (`bonsai_2_27b`, `ornith_1_5_35b_a3b`) by neighbours | 6 PokéChamp, 2 Max Damage, 2 Chimps, 8 against models | at least 42 |
   | Paid, under $0.20 a game | 3 bridge games (one against each of three named bridges, on three different drafts) + 7 neighbour sets of 3 = 24 | 6 PokéChamp, 2 Max Damage, 2 Chimps, 8 against models (4 pairs) = 18 | 42 |
   | Very expensive, $0.20 a game or more | 3 bridge games + 5 neighbour sets of 3 = 18 | 6 PokéChamp, 2 Max Damage, 2 Chimps, 2 against models (1 pair) = 12 | 30 |

   - Fewer games widen a model's interval without biasing its rating: about ±156 on a ladder at 42 games and ±185 at 30, from `c5`'s widths. That is a ranking of tiers, not of neighbours, and the board and `/methods` say so.
   - A model-against-model mirror pair is two games: one on each side's draft.
   - Sets are 3 games (`games_per_set` is 4 today, `config.yaml:263`). A wave is one set per model across several models (`neighbours()` takes one model at a time, `ladder.py:429`).
   - Caps, counts and provisional thresholds are per kind, with these values, in place of `ladder.precision`.
   - Every contestant plays the three bots whatever its cost estimate: `control_opponents` drops them for a model estimated over $2 a game (`ladder.py:128-140`, reached only from `ladder place`), and the estimate takes half the output cap (`costs.py:46`).
   - The three bridges are named in `c6.json`, and none is a free endpoint for a batched model.
5. **Leaderboard UI (`LeaderboardTable.astro`, `LeaderboardBoard.astro`, `index.astro`, `CostRatingChart.astro`):**
   - Main table: `# | Model | Main | Mirror Elo | Own-Team Elo | Games (Own/Mirror) | Fallback | Tokens/turn | Cost/game`. No "50/50" label anywhere.
   - Sorting by **Mirror Elo** puts PokéChamp, Max Damage and Chimps in line with the models; bot reference lines appear on the Mirror view only.
   - `Structure: all | LLM | System-1 | bot` filters stay (default `all`).
   - `provisional` models (`own_games < provisional_own` or `mirror_games < provisional_mirror`) stay in the fit, shown with no rank number and dimmed interval bars.
   - Homepage headline (`index.astro`): *"N of M models run have a Mirror rating whose interval clears PokéChamp's"*, with the count on point ratings beside it and the sentence that the model is told the bot's sets while the bot plays from revealed moves. (On `c5`: 15 entries above PokéChamp's point rating, 2 with intervals clear of its interval.)

---

### Workstream 2.3: `c6` Thinking Policy, Check Run & Budget

1. **One thinking rule for every model, none set by hand:**
   - **Battles:** `thinking_budget: 4096` inside `max_output_tokens: 8192`, as `c5` played. **Drafts:** the same thinking setting inside `draft_max_output_tokens: 16384`.
   - **No provider-default fallback** (the setting `c5` left on 13 Oct), and no `thinking_exceptions` entry chosen by hand. How a budget becomes a request is one mechanical mapping per API style (`llm/client.py:258-281`): a token budget where the provider takes one, an effort from the budget's share of the cap where it takes an effort (50% reads as medium, `config.yaml:116-127`), chat-template switches and a server-side budget for `llama.cpp` (`local_servers.py:149-164`).
   - **No gate on realised thinking.** The cap is the limit nearly every provider enforces (on `c5` one did not: Grok 4.7's upstream returned six answers with 8,800 to 16,400 reasoning tokens, finish reason `stop`). Some upstreams ignore the budget and think to about 7,000 tokens inside the same cap; they are not excluded. Each model's realised thinking (median, 90th percentile, share of turns at or over the budget) and its share of turns answered on a second attempt are published beside its rating and on `/methods`, and the unevenness is stated as a limitation. On `c5`, at these same numbers, four of the five upstreams that ran past the budget still answered inside the cap (default moves on 0% to 3.8% of turns); the fifth is the fault-rate case below.
   - **An automatic tag for thinking far past the budget; not a gate.** A model is tagged when at least **20% of its rated, non-forced battle attempts report 6,144 or more reasoning tokens** (1.5× the budget), judged once it has **100 attempts** with a reported count ("too few turns" before that). Each attempt counts once with its own tokens, a turn's two attempts are never summed, and draft attempts (a 16,384 cap) are not counted. Every model is held to the same 4,096 reference, including those sent an effort, pooled over its upstreams with the per-upstream figures published. Missing counts: with N attempts, H at or over the line and U without a count, the model is tagged if H/N ≥ 20%, not tagged if (H+U)/N < 20%, "not reported" if no attempt has a count (checked before the sample; local servers show "server-side budget, usage not reported"), and otherwise "insufficient telemetry". It is a running figure over the whole run, shown with its counts, provisional until the version's run ends. Separately, any single battle attempt reporting more than 8,192 reasoning tokens is listed as "thinking above the output cap" with its count, upstream and finish reason: no frequency line and no second badge. The tag feeds `/methods` and one preregistered refit without the tagged models, labelled exploratory and kept off the boards (it changes the opponent mix and is no equal-budget estimate). It feeds no rating, admission, withdrawal, retry, schedule or cost figure. The four numbers (6,144, 20%, 100, 8,192) are frozen with the rules. On `c5` the rule tags MiniMax M3 (at least 24% of attempts) and not Grok 4.7 (14% to 15%), which gets the above-the-cap note; Ling 3.1 Flash can't be placed from `c5`'s summed records (7% to 34%; the fault rate withdraws it anyway), and the next model is DeepSeek V4 Pro at 6%.
   - **Local context** is sized as the longest prompt (measured on a 20-turn game) plus the battle cap, and for drafts as the draft prompt plus the draft cap, with parallel slots cut to fit the GPU; `--reasoning-budget 4096`. `--ctx-size 16384` cannot hold a 16,384 draft answer, and `vram_budget_gb` (`config.py:433`) governs which two models stay loaded, not this. The value is set by the smoke test (§5), not here.
   - **A model is never charged for the harness's context limit.** A turn whose prompt no longer fits the context it was given (an HTTP 400 from a local server, an answer cut at the context end before the output cap, or a decision model's input truncated by its runtime, which the record must show) is an infrastructure failure, not a fault: it plays the default move and counts toward the infra-void threshold, so a game that outgrows the context is void and replayed. This loses the very longest games (past about turn 136 for the local text models at 20,480, about turn 80 for Laya's 8,192 positions), which `/methods` says from the stored settings, with a count of the games voided this way. Such a turn is recorded with its own decision source, `context`, and gets no second try. Each decision model's input limit and option count are part of its frozen settings.
2. **Scratch measurement before the freeze (cheap, on a scratch config, registered models only):** it decides nothing about admission. It is for (a) the per-family table of realised thinking that `/methods` publishes, (b) checking what each effort-based provider does with the draft request, where 4,096 of 16,384 would read as a lower effort than a battle turn's 4,096 of 8,192 (if it does, the draft request sends the battle pair's effort), (c) the cost estimate, and (d) registering `Gemini 4 Hydrogen`, `Gemini 4 Neon` and `GPT-6.2 Sol` with list prices, since none is in `config.yaml` or `models.json` today.
3. **The check run is the gate, for every entrant (free, local and paid):**
   - `ladder.ceiling: {c6: 10}`: a model's first games are its ten bot mirrors (6 PokéChamp, 2 Max Damage, 2 Chimps), which it plays anyway and which spend no other paid model's money. They run through the path the model will play (batch included) on its pinned upstream.
   - **Judged once the model has at least 40 non-forced decisions**, on two published numbers:
     - **Fault rate:** over 10% of non-forced decisions ending in a default move after the second attempt → *"DNF (fault rate)"*. First-attempt cut-offs are published and are not a gate. (On `c5` this withdraws `ling_3_1_flash` at 26% and keeps `minimax_m3` at 3.8%.)
     - **Cost:** measured cost per game × the tier's game target, plus drafts, over the per-entrant ceiling or over what is left of the cap → *"Not run (cost)"*. A credit-funded model (item 4) skips this test; its cost is measured and published all the same.
   - A model that passes keeps its check-run games as rated games. A model that fails has its games published and unrated. The same fault-rate threshold applies over the whole run: a model that passes it later is withdrawn as DNF, its games published and left out of the fit.
   - The states, both formulas, the thresholds and the dollar figures are published before any `c6` game; every transcript afterwards, passed or failed.
   - `batch: true` only for verified 50%-discount providers (Anthropic, OpenAI).
4. **Budget and roster, pre-registered in `c6.json` or `/methods` before the first game:**
   - **A cap of $60** on the maintainer's own spend for games, drafts and probes; a per-entrant ceiling of **$10**; the tier edge at **$0.20 a game** (the site's existing "very expensive" edge).
   - **Credit-funded models are outside both dollar limits.** The rule is about who pays, not which lab: a model whose API use is covered by credits the maintainer holds doesn't draw on the $60 and isn't tested against the $10. For `c6` that is the Claude models (Anthropic API credits). Which models ran on credits, and whose, is stated on `/methods` and in the exclusions table; their cost per game is reported at list price like everyone's. Nothing else differs for them: same harness, same thinking rule, same fault-rate gate, and the game count still follows the price tier.
   - The roster and its inclusion rule are published. The reviews sized the run at 20 to 24 models; the roster set on 2026-12-07 has 46, of which 40 play and the 6 of the very expensive tier are held (below), because the cheap models cost little: `ladder simulate` on `c5`'s costs puts the 40 at about $42 of the cap.
   - The stop rule if money runs out: models are admitted in a published order, and one whose projected entry cost exceeds what is left is listed *"Not run (cost)"*; no admitted model's games are cut short. The order is cost per game, cheapest first, and the very expensive tier is held (the user, 2026-12-07): its models are frozen with `c6` like everyone's, play nothing until the maintainer lifts the hold after the cheaper tiers have run cleanly, and are listed *"Not yet run"* until then. A model's tier is read from its check run's measured cost, and before that from a list-price estimate; one whose check run lands it in the held tier keeps those ten games on the board, provisional, and plays no more until the hold is lifted. The hold is a switch outside the frozen rules, set by price tier and never by results; lifting it changes no other paid model's game counts (the free models and the bridges take the extra games).
   - A pre-run cost and wall-clock table. Every review estimate put the local GPU stream, not dollars, as the limit on the run's length.

---

### Workstream 2.4: `K = 6` Drafts, Draft Rotation & Draft Reporting

1. **Six drafts and least-used rotation (`ladder.py:269-292,638-647`):**
   - Each model drafts **6 teams**.
   - **Rotation:** a model's next game of a kind uses its least-used draft of that kind, ties broken by a fixed digest of `(model, opponent, match_kind, game)` (not Python's `hash()`, which changes per process). This replaces the pair-hashed offset formula, which kept one offset inside a pair and used a draft anywhere from two to six times.
   - Bot mirrors cover all six drafts: PokéChamp one game on each; Max Damage and Chimps on four different drafts between them.
   - In a model-against-model mirror the team's owner is decided apart from the side (`p1`/`p2`).
   - Persist `draft_index` and `team_hash` on `MatchPlayer` (`breadcrumbs.py:28-35`, `runner.py:113-118`).
2. **Draft reporting, as description:**
   - Each model's per-draft W–L and a leave-one-draft-out Elo range on its model page and `/methods`. At 24 own-team games over six drafts a draft has four games, so these describe; they are not a stability test and say so.
   - `Own-Team − Mirror` with its interval on `/methods` and the Drafts view (WS 2.2).
   - `/methods` notes the weak `prior_draws = 1.0` regulariser (`rating.py:74`: virtual draws against a fixed strength 0).
   - Deferred past `c6`: a draft-cluster bootstrap, and a PokéChamp-piloted draft league on `c6`'s frozen drafts (a rating for each team with no model's play in it; nothing in `c6` depends on it).
   - Human baselines stay deferred (Rubric Section 3 accepts `Not established`).

---

## 5. Verification & Testing Plan

All automated tests obey `AGENTS.md`'s free-model testing policy (**never use paid LLMs for automated tests**; use bots or `nvidia/nemotron-3.5-super-vl:free` on a scratch config).

1. **Pre-freeze checks (free unless marked):**
   - **Replay `c5`'s 405 recorded draft answers** through the new extraction, normalisation and diagnostics, offline: do they fire on what models actually wrote?
   - **Loader check:** a unit test that `Nature: Jolly`-style lines and a `Stat Points:` line that pass Showdown's validator are not broken or zeroed by the Python loader (`teams/loader.py:223-224`).
   - **Decision-model sampling:** scratch drafts of six on three or four decision models at each candidate setting (distinct teams, legality, cost in cents); then pre-register the setting.
   - **Scratch measurement** of WS 2.3 item 2 (cheap, paid: realised thinking, the draft request's effort, cost).
2. **Python Unit & Integration Tests (`uv run pytest`):** extend `tests/test_ladder.py` and add `tests/test_export.py` and `tests/test_rating.py`:
   - **Two ladders:** `versions_state()` keeps `(pair, match_kind)` counts; two fits; `main_rating` and its per-replicate interval; bots `None` on Main and Own-Team and rated on Mirror; `relay*` matches rejected.
   - **Scoring rules:** a game with model-fault default moves is rated; a game voids only at two or more infra-failed turns and over 10%; the fault-rate DNF at the threshold.
   - **Export integrity:** void matches out of board stats; `batch:` turns in `tokens_per_turn`; unpriced cost is `None`, not `0.0`; per-attempt fields, `tags`, `ruleset`, `seed`, `input_log`, `draft_index` exported; archived and voided match files never deleted; no `overall`; the three ratings present under explicit keys (Zod drops unknown keys without an error, so a clean build proves nothing).
   - **Fingerprint:** changing any prompt-bearing string (mirror note, retry message, draft diagnostic, a JS helper) or a scoring setting changes the rules; `same_rules()` rejects missing keys on `c6` and still passes stored `s1`–`c5`.
   - **Rotation:** every model's drafts are used within one of equally per kind (not "visits all"); the tie-break digest is stable across processes.
   - **Repair:** first-holder keeps a later valid slot's item and species; seed by draft index; a team still illegal after repair is refused; a draft with a replaced Pokémon is not scheduled.
   - **Options:** `Battle Bond` not offered on Greninja, Greninja with `Flip Turn` legal; no species-locked item or off-species stone offered on either path.
   - **Drafting:** Step 1 and Step 2 texts hold the rules above; least-broken team kept across a cut-off; empty `stop` replies retried without using a legality attempt and counted; the two normalisations set the flag and keep the raw answer.
   - **Replay:** a recorded seed and input log give the same winner.
   - **`_reasoning_kwargs`** per API style: budget, effort and local, and identical on the second attempt.
   - **`factory.py`** sets `mirror_of` iff `match_kind == "mirror"`, with the right note text for a bot and for a model opponent.
   - **Miniature end-to-end fixture:** a synthetic `c6` schedule (own-team, mirror, all three bots, model-fault, relay and infra-error matches) through `ladder` → `export-site` → `scripts/verify_audit.py`.
3. **Scratch `c6` live smoke test (free only):** scratch config (`ruleset.version: "c6-smoke"`, `telemetry.output_dir: "./runs_smoke"`):
   - `nvidia/nemotron-3.5-super-vl:free` in a mirror against `pokechamp` and against `max_damage`, and **two drafted free models against each other** for the own-team game (`battle` lends a player without a draft the other's team, `cli.py:444-445`, so a game against `heuristic` is an untold mirror, not an own-team game). Verify `draft_index`, `match_kind`, the mirror note's presence and text, per-attempt records, `served_model`, and no truncation.
   - **A 20-turn local game at the context size computed for `c6`**, and one local draft at the draft cap.
4. **Site & Audit Build Check:**
   - `uv run rotomarena export-site --out site/src/data`
   - `uv run python scripts/verify_audit.py` (must exit `0`)
   - `cd site && $env:NODE_OPTIONS="--max-old-space-size=6144"; pnpm run build` (zero Zod schema, Astro, or broken-route errors).

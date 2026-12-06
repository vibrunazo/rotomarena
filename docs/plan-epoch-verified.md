# Implementation Plan: Adapting RotomArena for Epoch AI "Verified" Status

**Status:** Revised after Round 1 multi-agent review (`2026-12-06`; see [`docs/plan-epoch-verified-reviews.md`](plan-epoch-verified-reviews.md))  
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
- **No requirement to include unaffordable ultra-premium models.** Skip `$10/$50`-tier models (`gpt_6_astra`, `claude_fable_5_1`) unless funded via capped official API keys / credits and executed by the maintainer's frozen harness; disclose them transparently under *"Not run (cost)"* so absence is never mistaken for failure.
- **Zero data deletion.** Historical, retired, archived, and voided match records remain publicly exported with explicit reasons — never silently unlinked or hidden inside nested directories.
- **Retire `c5` (and `s4`) to the archive page.** Once `c6` launches, `c5` and `s4` are marked `archived: true` and removed completely from the main page (appearing only on `/archive` for curiosity with honest archive notes). No `c5` replay games and no heavy `c5` score surgery.
- **Zero maintainer-invented teams — Dual-Ladder Mirror + Own-Team Design in `c6`:** Every team in the ladder is drafted by the competitors. Three control bots (**PokéChamp**, **Max Damage**, and **Chimps at the Zoo**) compete in **Mirror** matches (borrowing the opponent's team, open-team-sheet). Models compete in **both** own-team matches and mirror matches, scored cleanly as:
  - **`Main Rating`** (headline): 50/50 composite of `Own-Team Elo` and `Mirror Elo` (bots show `—`).
  - **`Mirror Elo`** (dedicated column): pure in-battle play across all mirror games, where **all 3 bots sit directly on the Elo ladder** alongside LLMs and Decision models.
  - **`Own-Team Elo`** (dedicated column): drafting + battling across own-team games only (bots show `—`).
- **Decision models (`System-1`) keep fighting LLMs directly.** Disclose interface differences honestly (Rubric Section 3: `Mix of model-specific and common scaffolds`) and also export an LLM-only Bradley-Terry refit (`<0.2s` CPU) as a transparency check.

---

## 2. Two-Phase Architecture Overview

- **Phase 1 — Shared Export, Site, Docs & Archive Hygiene** (prerequisite for `c6`; fixes all Reviewability, cross-version stat bleed, `overall` pooling, stale docs, and auditability defects across the site and prepares `c5` + `s4` for clean archiving).
- **Phase 2 — `c6` Ruleset, Harness Fixes & Dual-Ladder Launch** (new frozen version `c6` built from scratch to satisfy every Epoch Rubric v1 Section 1 & Section 2 criterion cleanly, with a budgeted roster and pre-registration checks).

---

## 3. Phase 1: Shared Export, Site, Docs & Archive Cleanup

### Workstream 1.1: Audit-Complete Export & Board-Scoped Metrics
Fixes `Reviewability` (`Partial → Full`), eliminates cross-version stat/quantization contamination, and prevents `stale.unlink()` from deleting historical records.

**Changes in `src/rotomarena/export/site.py` & `site/src/content.config.ts`:**
1. **Audit-complete match records (`match_record()` at `site.py:118-146`, `_turn_entries()` at `site.py:62-80`):**
   - Export per match: `tags`, `match_kind` (`"own_team"` | `"mirror"`), `ruleset` (version snapshot / `rules_hash`), `seed`, and `input_log` (from `battle_log.json`, enabling deterministic simulator replay without `runs/`).
   - Export per player: `draft_index` (`1..K`, when drafted), `team_hash`, `reasoning_sent`, `temperature_sent`, and `quantization`.
   - Export per turn: `prompt_tokens`, `completion_tokens`, `reasoning_tokens`, `finish_reason`, `upstream`, `served_model` (provider-returned `response.model`, logged in `client.py:383`), and `attempts`.
   - Export a flat machine-readable outcomes ledger (`site/src/data/outcomes.json`) listing every match of every exported version with `id`, `version`, `match_kind`, `players`, `winner_role`, `status` (`rated` | `void` | `excluded_rules` | `excluded_settings`), `reason`, `tags`, `seed`, and `draft_indices` — and never unlink excluded/voided match files from `site/src/data/matches/`.
2. **Board-scoped stats & fixed `model_stats()` (`site.py:154-208, 395-459, 504-520`):**
   - Filter `model_stats()` to **rated non-void matches** (`void_reason(m) is None`) for leaderboard metrics (`autopilot_rate`, `model_error_rate`, `infra_error_rate`, `hallucinated_move_rate`, `tokens_per_turn`, `cost_per_game_usd`), exporting `void_games` separately.
   - Include `batch:` turns in `tokens_per_turn` (line `166` currently drops them, which would export 100%-batched `c6` models as `tokens_per_turn: null` and `"free"`). Report both actual billed cost and normalized direct list-price cost (or tag batched cost clearly), and exclude `:free` historical turns when computing paid cost for models that migrated off `:free` (e.g., `gemma_4_31b`).
   - Compute board-scoped `provider`, `model`, `quantization`, `upstreams` (observed upstream mix), `model_error_rate`, `infra_error_rate`, `tokens_per_turn`, `cost_per_game_usd`, `repaired_draft_share`, and `excluded_count` inside `_board_rating()`, and mirror them in `site/src/content.config.ts:93-96`.
   - Label API models with no local quant as `"provider-served"` (with observed upstreams listed) rather than asserting `"unquantized"`.
   - Scope top-level `models.json` fields (`rating`, `ci_low`, `ci_high`, `games`, `wins`, `losses`, `win_rate`, `autopilot_rate`, `tokens_per_turn`, `cost_per_game_usd`, `quantization`, `provider`, `model`) to `main_id` (the primary live bench's main board), never an all-versions union or `boards[0]`.
3. **Remove cross-format `Overall` pooling (`src/rotomarena/config.py:531-551`):**
   - Delete the pooled `overall` and multi-format `category` board generation in `AppConfig.boards()` outright (no `aggregate_boards` flag). Every leaderboard rates a single format and frozen ruleset version.
4. **Separate infra failures from model errors & rename `"Halluc."` (`site/src/components/LeaderboardTable.astro:50,72`):**
   - Rename the `"Halluc."` column to **`Fallback`** (rendering `model_error_rate` + `infra_error_rate` breakdown in its tooltip: `invalid`, `parse_error`, `length` vs. `api_error`, `timeout`, `error`).
   - Display local quantization badges (`PQ2_0`, `MXFP4`, `Q4_K_M`, `Q8_0`) directly beside model names on the leaderboard row using existing `quantTitle()` (`site/src/lib/data.ts:121-130`).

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
     - Exact ruleset, format, prompts, and **per-model effective settings table** (requested budget/cap, provider routing, batch flag, observed upstreams, quantization, temperature sent).
     - **No-tools player-view construct (Rubric 2.3):** Explicitly state that single-request play from Showdown's player UI without damage calculators or external tools is the intentional capability under test.
     - **Dual-ladder construct (`Own-Team` vs. `Mirror` vs. 50/50 `Main`)** and **Multi-architecture scaffold disclosure (Section 3):** Document LLM vs. System-1 decision-model interfaces honestly (including `draft_decisions.py` preset spreads, clause filtering, chunking, and zero `<notes>`).
     - **Contamination statement (Section 3):** Public environment and published transcripts are inherent; fresh drafts and seeds per version bound memorization, and known benchmark-trained models (`laya_rotomarena`) are disclosed/separated.
     - **Draw/stall/forfeit semantics (Rubric 2.1):** Document Showdown turn limits/endless-battle clause, draw = `0.5`, fallback policy, and infra-void vs. model-fallback separation.
     - **Three-category exclusions table** derived from data + config: (a) *Failed / DNF* (budget/truncation/autopilot failure with recorded stats), (b) *Withdrawn / Deprecated*, and (c) *Not run (cost cap)* (e.g., `gpt_6_astra`, `claude_fable_5_1`).
   - Complete `site/src/pages/changelog.mdx` through `s4`, `c1`–`c5` archival, and `c6` launch.
4. **Reproducibility & audit verification:**
   - Add a committed local-model manifest (`data/local_models.json` or section in `config.yaml`) listing exact GGUF Hugging Face repos, quant filenames, and verified `llama-server` flags (`--ctx-size`, `--parallel`, `--reasoning-budget`, temperature) alongside `scripts/serve_local_llamacpp.ps1` so external auditors never depend on the private `local_llm.gen` script.
   - Add **`scripts/verify_audit.py`**: imports `rotomarena.rating.compute_ratings` directly (avoiding a drifting duplicate solver), reads `site/src/data/` (`outcomes.json`, `matches/*.json`, `models.json`, `meta.json`), verifies every match/void/exclusion count and point rating within `0.1` Elo (and CIs within stated tolerance), and computes both the **Combined vs. LLM-only sensitivity check** and **repaired-team sensitivity check**.

**Acceptance criteria:**
- `cd site && $env:NODE_OPTIONS="--max-old-space-size=6144"; pnpm run build` passes with zero errors and zero dead `/leaderboard/overall/` links.
- `uv run python scripts/verify_audit.py` exits `0`.
- Zero stale claims remain in `paper.mdx`, `faq.astro`, `submit.astro`, `credits.astro`, `README.md`, or `AGENTS.md`.

---

## 4. Phase 2: `c6` Ruleset, Harness Fixes & Dual-Ladder Launch

### Workstream 2.1: Pre-`c6` Harness, Drafting & Provenance Bug Fixes
Fix all verified codebase and drafting bugs (including the `c5` audit findings across 144 drafts where only 93/144 passed on Attempt 1) before playing a single `c6` match:

1. **Overhaul drafting prompts & retry harness (`src/rotomarena/teams/draft.py`, `species_options.js`):**
   - **Step-1 & Step-2 complete Champions rules (`draft.py:132-179`):** Move all Champions format rules — **Singles, level 50, bring 3 of 6, Mega Evolution (once per battle via species Mega Stone), no Terastallization, Item Clause (6 distinct items), Champions Stat Points (`0–32` per stat, `<= 66` total), and Champions' reduced item pool** — into **Step 1 (`DRAFT_SYSTEM_PROMPT`)** *and* **Step 2 (`BUILD_PROMPT`)**. Explicitly instruct Step 1: *"Pick base species names only (e.g., `Lucario`, not `Mega Lucario`); Mega Stones are equipped in Step 2."*
   - **Make Stat Points, format, and Gen 9 traps unmissable in Step 2:**
     - Add a prominent `CHAMPIONS STAT POINTS (NOT 252 EVs! Max 32/stat, 66 total)` callout right above the template with concrete spreads (`EVs: 32 Atk / 2 Def / 32 Spe`, `EVs: 32 HP / 32 Def / 2 SpD`).
     - Show a **2-Pokémon example separated by a blank line inside ONE `<team>...</team>` block** with the full `Nature` suffix (`Jolly Nature`), explicitly warning *"Put all 6 Pokémon inside a single `<team>...</team>` block, separated by a blank line."*
     - Warn that common Gen 9 staples (`Choice Band`, `Choice Specs`, `Heavy-Duty Boots`, `Rocky Helmet`, `Air Balloon`) are not in Champions, separate held items from Mega Stones in the prompt, and print each Mega-capable species' exact Mega Stone + Mega types/base stats/ability directly under that species (for both LLMs and decision models).
   - **Preserve best/last valid `<team>` across retries (`draft.py:267-270`):** Never overwrite `last` with an empty/truncated reply so a `length` cutoff never wipes out earlier Stat Point or move fixes.
   - **Cutoff & empty-reply retry handling:** Raise `draft_max_output_tokens` to `16384`; when a draft attempt hits `finish_reason == "length"`, retry at reduced/off reasoning (`thinking_budget=1024` or `reasoning="low"`). When a provider returns an empty `""`/`"\n"` reply with `finish_reason == "stop"`, retry up to 2–3 times with backoff as a transient API glitch without burning a legality attempt.
   - **Targeted format diagnostics (`draft.py:188,313-326`):** Before falling back to raw Showdown errors, detect and explain: (a) multiple `<team>` blocks in one reply, (b) multiple `@`/`Ability:` headers merged without blank lines (*"Separate each Pokémon with a blank line"*), (c) bare nature words missing `"Nature"`, and (d) any EV > 32 or total > 66 (*"Use Champions Stat Points: max 32/stat, 66 total"*).
   - **Fix `teams/species_options.js:23-24` illegal-option leak:** Filter candidate abilities and moves through Showdown's `validator.validateSet(...)` for the active format so the harness never advertises illegal Champions options (such as `Battle Bond` / `Greninja-Bond` or `Flip Turn` on Greninja).
2. **Fix `teams/repair_team.js:79-82,129-130` Item Clause mutation bug:**
   - Pre-populate `usedItems` from all valid non-repaired sets *before* iterating and assigning fallback items to broken sets, so repairing an early slot can never strip a valid item (e.g., `Leftovers`) from a later slot.
3. **Tighten rule fingerprinting & ingest provenance (`src/rotomarena/rulesets.py`, `cli.py`, `server/manager.py`):**
   - Pin Pokémon Showdown to an explicit git commit SHA in `server/manager.py` and record `showdown_commit` + `server.engine` in `current_rules()` for `c6` (optional `None` default so archived `s1`–`c5` never trigger `RulesChanged`).
   - Tighten `same_rules()` (`rulesets.py:104-107`) to require exact key-set equality between `recorded` and `stored` for `c6+` (preserving the forgiving subset check strictly for archived `s1`–`c5`).
   - Add `batch` to `PER_MODEL_RULES` (`rulesets.py:64`) and record resolved per-player inference config (`provider`, `model`, `quantization`, `reasoning_sent`, `temperature_sent`, `batch`, `local_ctx`) inside every match's `MatchPlayer` / `llm_metrics` (`client.py:372-385`, `schemas.py:10-40`) — logging `served_model = response.model` (not only `target_model`) and `temperature_sent = None` when stripped for Anthropic thinking (`batch.py:55-58`).
   - Default ad-hoc `rotomarena battle` runs (`cli.py:379-474`) to a separate scratch output directory (`./runs_scratch`) unless explicitly pointed at an official run, so ad-hoc tests can never leak into `runs/`.
   - Isolate `ladder relay` (`cli.py:675-695`, `dashboard/`, `llm/relay.py`) to write strictly into `./runs/exhibitions/` (unrated fun/human games only), and add a hard ingest exclusion in `versions_state()` (`ladder.py:108-118`) rejecting any match carrying a `relay` prefix tag (`relay:*`, `relay-finished-by-api:*`) — keeping `void_reason()` purely for in-game validity so `check_halt()` and `games_played()` are never conflated.
4. **Fix battle prompt & parser edge cases (`prompts.py:549-573`, `direct_llm.py:97,230-266`):**
   - Remove unqualified faster/slower speed verdicts in `prompts.py:549-573` when Choice Scarf, abilities, weather, or Mega Evolution could invert speed (show the stat range cleanly without misleading claims).
   - Unify `bring_preview` (`direct_llm.py:230-266`) with strict `<decision>...</decision>` validation (no silent team-order backfill on truncated output).
   - Fix retry-on-truncation (`direct_llm.py:97`, `client.py:412`): when Attempt 1 stops with `finish_reason == "length"`, run Attempt 2 at reduced reasoning (`thinking_budget=1024` or `reasoning="low"`) so retries emit `<decision>` instead of double-truncating and double-billing.
   - Separate infrastructure failures (`api_error`, `timeout`, `error`) from model failures (`invalid`, `parse_error`, `length`) in `results.py:50-74`: retry transient infra faults, void a `c6` match if either side has `> 10%` infra failures, and tighten model `max_autopilot` from `0.5` to **`0.2`** for `c6` (as a per-version `LadderConfig` setting alongside per-version `provisional_games` and `precision`).
5. **Fix `draft_decisions.py` diversity & Mega Stones (`teams/draft_decisions.py:134`, `llm/decisions.py`):**
   - **Always filter out cross-species Mega Stones** so each species is only offered its *own* Mega Stone (eliminating dead equips like `Incineroar @ Pyroarite` or `Rotom-Wash @ Abomasite` seen on `clef`), and optionally attach Showdown one-line item/ability/move tooltips after running the `docs/TODO.md` cheap scratch A/B test.
   - When `drafts > 1`, sample stochastically from the Choice probability distribution (with temperature/top-p and recorded seed) so decision models like `gpt_6_luna_decisions` draft `K = 6` distinct teams instead of 6 identical byte-for-byte copies.
   - Shuffle option order with a deterministic seed before chunking (`llm/decisions.py:163-186`) to remove alphabetical bracket bias on `laya`/`solar_decide_flash`.

---

### Workstream 2.2: `c6` Dual-Ladder Design (`Main 50/50`, `Mirror Elo`, `Own-Team Elo`) & Control Bots

**Goal:** Zero maintainer-invented teams; include all three control bots (**PokéChamp**, **Max Damage**, **Chimps at the Zoo**) as real rated competitors on the **Mirror Elo** ladder; combine Own-Team and Mirror play cleanly in a **50/50 Main Rating** where bots show `—`.

**Changes:**
1. **Register all three control bots (`config.yaml`):**
   - `pokechamp` (`type: "pokechamp"`, `role: "control"`, pinned `agent_versions`)
   - `max_damage` (`type: "max_damage"`, `display_name: "Max Damage"`, `role: "control"` — already wired in `factory.py:290`)
   - `random_ai` (`type: "random"`, `display_name: "Chimps at the Zoo"`, `role: "control"`)
2. **Explicit `match_kind` & uniform open-team-sheet mirror prompt:**
   - Add `match_kind: Literal["own_team", "mirror"] = "own_team"` to `MatchTelemetry` (`src/rotomarena/telemetry/breadcrumbs.py:66-85`) and pass it explicitly from `ladder.py` → `MatchRunner.run_single_battle()`.
   - Update `create_players()` (`src/rotomarena/agents/factory.py:325-329`) to set `mirror_of` on **both** players whenever `match_kind == "mirror"` — whether `Model vs. Bot` **or** `Model vs. Model` — and **never** from `cfg.role == "control"` alone. Every mirror match in `c6` is then an identical open-team-sheet game. *(Document on `/methods` whether PokéChamp's 1-turn minimax search reads opponent sets or uses standard battle state.)*
3. **Two separate Bradley-Terry fits + 50/50 composite `Main Rating` (`src/rotomarena/rating.py`, `ladder.py`, `export/site.py`):**
   - In `versions_state()`, keep `pair_games` keyed by `(frozenset((p1, p2)), match_kind)` over **all** valid matches so `round_robin()` and `place()` accurately track both own-team and mirror set completion without ever infinite-looping.
   - Fit two independent Bradley-Terry models, **both anchored to `gpt_oss_20b = 1500`** (an own-team model that plays both ladders heavily):
     - **`own_team_ratings`**: fitted strictly on `match_kind == "own_team"` outcomes (LLMs + Decision models; bots have `None` / `—`).
     - **`mirror_ratings`**: fitted strictly on `match_kind == "mirror"` outcomes (`Model vs. Model` mirrors + `Model vs. PokéChamp / Max Damage / Chimps`). **All 3 bots receive full Elo ratings and 95% CIs on this scale.**
   - Compute **`main_rating = (own_team_elo + mirror_elo) / 2`** for every contestant that is ranked on both ladders (bots show `—`). Compute its 95% CI via **joint lockstep bootstrap** (in each bootstrap replicate `s`, refit both BT models and compute `(own_s + mirror_s) / 2`), guaranteeing exact 50/50 weighting regardless of whether a model played 24 or 90 own-team games.
   - Also compute an **LLM-only refit** of both `own_team_ratings` and `mirror_ratings` (excluding `type == "decision"` matches, `<0.2s` CPU) and export it alongside the combined ratings for transparency and `scripts/verify_audit.py`.
4. **Mirror + Own-Team schedule (`src/rotomarena/ladder.py`):**
   - **Own-team schedule:**
     - Cheap/free `everyone` models play full own-team round robin (`3` or `6` games/pair).
     - Paid `neighbours` models start with **3 free/cheap own-team placement bridges** spanning the ladder (weak local + mid `gpt_oss_20b` + strong free/cheap API model = `9` own-team games) to triangulate `Own-Team Elo`, then play interleaved `neighbours()` sets (one set per model round-robin, not exhausting capped opponents sequentially) up to `>= 24` own-team games.
   - **Mirror schedule:**
     - Every contestant plays mirror games against all 3 bots (**`6` vs. PokéChamp** — 1 per draft; **`3` vs. Max Damage**; **`3` vs. Chimps** = `12` bot mirrors; bot side is free) **plus** model-vs-model mirror pairs (`2` games per mirror pair: Game 1 both use `A`'s draft, Game 2 both use `B`'s draft; `>= 6` model-vs-model mirrors for paid `neighbours` models against nearby Mirror-Elo rivals = `~18` mirrors total per paid model).
5. **Leaderboard UI (`LeaderboardTable.astro`, `LeaderboardBoard.astro`, `index.astro`, `CostRatingChart.astro`):**
   - Columns on the main `c6` table: `# | Model | Main Rating (50/50) | Mirror Elo | Own-Team Elo | Games (Own/Mirror) | Fallback | Tokens/turn | Cost/game`.
   - Clicking **Mirror Elo** sorts the table with PokéChamp, Max Damage, and Chimps right in line with the models so readers immediately see who outplays each bot.
   - Keep `Structure: all | LLM | System-1 | bot` filters intact (defaulting to `all` so LLMs, Decision models, and the 3 bots' Mirror Elos are all visible, with `LLM` filter toggling cleanly and showing the LLM-only sensitivity note).
   - Keep `provisional` models (`own_games < provisional_own` or `mirror_games < provisional_mirror`) in the fit and shown clearly with unnumbered `—` rank and dimmed CI bars until they complete placement.
   - Homepage headline (`index.astro`): *"N of M models out-rate PokéChamp in mirror battles (exact same team)."*

---

### Workstream 2.3: `c6` Elicitation Policy, Budget Table & Pre-Flight Qualification
Replaces the rejected `reasoning: "medium"` + `thinking_budget: null` proposal with a cost-bounded, VRAM-safe policy verified before freezing `c6`.

1. **Pre-freeze ablation (`~$2–$4` total on scratch config):**
   - Run a small PokéChamp ablation on 3–4 models (including **Gemini 4 Hydrogen** and **Gemini 4 Neon**, plus `qwen3_8_flash` / `deepseek_v4_1_flash`) testing `thinking_budget: 4096` vs. `8192` vs. uncapped inside `max_output_tokens: 16384`.
   - **Primary `c6` setting (if Hydrogen/Neon honor `max_tokens`):** Explicit `thinking_budget: 8192` (or `4096` if ablation shows zero gain at 8k) inside `max_output_tokens: 16384` (`draft_max_output_tokens: 16384`), `provider_routing` pinning compliant OpenRouter upstreams where available, and local `llama.cpp` at `--ctx-size 16384` + `--reasoning-budget 4096/8192` with `max_parallel_games: 1` for 35B MoE models (`ornith_1_5_35b_a3b`) so KV cache stays safely inside `12.5 GB` VRAM (`vram_budget_gb: 12.5`).
   - **Fallback `c6` setting (only if Hydrogen/Neon ignore `max_tokens` like Argon did):** Single uniform `max_output_tokens: 16384` total cap, no `thinking_budget`, provider-default reasoning, and strict pre-flight cost qualification.
   - Export realised `reasoning_tokens` (median, p90, max, `% > budget`) per model on `/methods` so upstream compliance is 100% transparent.
2. **Pre-flight qualification & dollar cap (replaces paid 6-game DNFs):**
   - Before admitting any paid model to `c6`, run a curated **5-state calibration probe** (draft pick, draft build, team preview, mid-game turn, long late-game turn) logging actual `reasoning_sent`, `temperature_sent`, `served_model`, `upstream`, `finish_reason`, and projected `cost_per_game_usd`.
   - Enforce a pre-registered **cost gate** (e.g., `max_projected_entry_usd`, budgeted for `24 own-team + 18 mirror = 42` games plus 6 drafts) and a **truncation gate** (if `> 20%` of calibration turns truncate even after reduced-reasoning retry). Models failing the cost gate are listed publicly under *"Not run (exceeds solo budget)"*; models failing truncation are listed under *"DNF (failed turn cap)"* with calibration transcripts saved.
   - Keep `batch: true` **only** for verified 50%-discount fast providers (Anthropic & OpenAI), with multi-opponent wave batching in `neighbours()` (launch 3 neighbour sets in parallel per wave instead of 1 set serially).
3. **Curated `c6` roster & budget (`ladder.ceiling: {c6: N}`):**
   - Start `c6` with `ladder.ceiling: {c6: 6}` check run against free opponents before lifting caps, per `AGENTS.md`.
   - Budget by **dollars per entrant** rather than spreading thin 9-game stubs across 40 models: curate ~20–25 models that can each afford the full settled target (`>= 24` own-team + `>= 18` mirror games; e.g., local + free APIs + cheap/mid APIs + budgeted flagships like Gemini 4 Hydrogen/Neon, GPT-6.1/6.2 Sol, Claude Sonnet/Opus 5.5 via Batch API), and publish a pre-run cost/wall-clock estimate table before lifting the ceiling.

---

### Workstream 2.4: `K = 6` Drafts, Non-Diagonal Rotation & Draft-Stability Reporting
Fixes the verified diagonal-pairing and unplayed-draft bugs without GLMM or ad-hoc human-baseline over-engineering.

1. **`drafts: 6` + independent non-diagonal draft rotation (`ladder.py:269-292,638-647`):**
   - Each model drafts **6 independent teams** (divides 3-game sets and 24-game targets evenly).
   - Replace lockstep `set_teams(..., game)` with deterministic pair-hashed offsets:
     `idx_a = (pair_hash(a, b, match_kind) + game) % K_a`  
     `idx_b = (pair_hash(b, a, match_kind) + game + game // K_b) % K_b`  
     so every draft `1..6` plays equally across 3-game sets and across distinct opponent drafts (not diagonal `(i, i)`).
   - For mirror games (`match_kind == "mirror"`), Game `g` uses `team_owner = a if g % 2 == 0 else b` (or the contestant's draft `(g % 6)` against a bot) so both sides alternate whose draft is mirrored and every draft is tested in mirrors too.
   - Persist `draft_index` (`1..6`) and `team_hash` on `MatchPlayer` (`breadcrumbs.py:28-35`, `runner.py:113-118`).
2. **Honest draft-stability uncertainty (no GLMM, no ad-hoc human baseline):**
   - First, run a **free offline check on `c5`** (recovering `c5` draft indices via `scripts/laya/draft_ladder.py` / `battle_log.json`) to measure how much actual within-model draft variance widens CIs vs. the game-level parametric bootstrap.
   - For `c6`:
     - Show each model's **per-draft W–L record** and a **leave-one-draft-out Elo range** (6 refits dropping one draft at a time) on its model page and in `/methods` — directly showing whether a model's Own-Team Elo depends on one lucky draft.
     - If the `c5` offline check shows large within-model draft variance, upgrade the `Own-Team Elo` CI to **Rubin's Bayesian (Dirichlet) cluster bootstrap** over each model's `K = 6` drafts (strictly positive weights `w > 0`, ~15 lines of NumPy, no zero-weight graph disconnects) and note in `/methods` that `rating.py:58-59` uses a weak `prior_draws = 1.0` regularizer.
   - Defer human baselines (Rubric Section 3 explicitly accepts `Not established` and penalizes small ad-hoc human samples as `Poor implementation`).

---

## 5. Verification & Testing Plan

All automated tests obey `AGENTS.md`'s free-model testing policy (**never use paid LLMs for automated tests**; use bots or `nvidia/nemotron-3.5-super-vl:free` on a scratch config).

1. **Pre-freeze Diagnostics (free / cheap):**
   - Run the free `c5` offline draft-variance script (`battle_log.json` / `draft_ladder.py` mapping) to check whether `c6` needs Dirichlet cluster CIs alongside leave-one-draft-out range.
   - Run the `$2–$4` scratch ablation (4k vs. 8k vs. uncapped inside 16k) including Gemini 4 Hydrogen & Neon before locking `c6`'s `thinking_budget`.
2. **Python Unit & Integration Tests (`uv run pytest`):**
   - Extend `tests/test_ladder.py` (where existing ruleset & rating tests live) and add `tests/test_export.py` (new) + `tests/test_rating.py` (new):
     - **Dual-ladder & anti-loop:** verify `versions_state()` keeps `(pair, match_kind)` counts intact (no infinite control loop), fits `own_team_ratings` and `mirror_ratings` separately, computes the 50/50 `main_rating` + joint bootstrap CI, gives bots `None` on Main/Own-Team and valid ratings on Mirror, and rejects `relay*` tagged matches without affecting `void_reason()`/`check_halt()`.
     - **Export integrity:** verify board-scoped `model_stats()` excludes void matches, includes `batch:` turns in `tokens_per_turn`, exports `tags`/`ruleset`/`seed`/`input_log`/`draft_index`/per-turn fields, never deletes archived/voided match files, removes `overall`, and restricts `zero-token-wins` to `retracted`.
     - **Harness & drafting bug fixes:** verify `teams/draft.py` Step 1 & Step 2 contain full Champions rules (Mega Evolution, Stat Points `32/66`, Item Clause, base-species-only pick rule, 2-Pokémon blank-line example); verify `draft.py` preserves the last non-empty team across cutoffs, retries empty `stop` replies without burning legality attempts, retries `length` cutoffs at reduced reasoning, and emits actionable blank-line / multi-`<team>` / missing-`Nature` / Stat-Point diagnostics; verify `species_options.js` excludes illegal Champions abilities/moves (`Battle Bond` / `Flip Turn` on Greninja); verify `draft_decisions.py` never offers cross-species Mega Stones and generates distinct teams across `K = 6`; verify `repair_team.js` never strips a valid later Pokémon's `Leftovers`; verify `factory.py` sets `mirror_of` iff `match_kind == "mirror"`; verify `same_rules()` rejects missing keys on `c6` while still passing stored `s1`–`c5` rulesets; verify `ladder.py` non-diagonal draft rotation visits all `K = 6` drafts across 3-game sets; verify `direct_llm.py` retries `length` cutoffs at reduced reasoning; verify `cli.py` `battle` defaults outside `runs/`.
     - **Miniature end-to-end fixture:** run a synthetic multi-entrant `c6` schedule (own-team + mirror + all 3 bots + invalid/relay/infra-error matches) through `ladder` → `export-site` → `scripts/verify_audit.py`.
3. **Scratch `c6` Live Smoke Test (free only):**
   - Scratch config (`ruleset.version: "c6-smoke"`, `telemetry.output_dir: "./runs_smoke"`):
     - Run `nvidia/nemotron-3.5-super-vl:free` vs. `pokechamp` (`mirror`), vs. `max_damage` (`mirror`), and vs. `heuristic` (`own_team`), verifying `draft_index`, `match_kind`, `mirror_of` prompt presence/absence, `reasoning_sent`, `temperature_sent`, `served_model`, and zero truncation.
4. **Site & Audit Build Check:**
   - Run `uv run rotomarena export-site --out site/src/data`
   - Run `uv run python scripts/verify_audit.py` (must exit `0`)
   - Run `cd site && $env:NODE_OPTIONS="--max-old-space-size=6144"; pnpm run build` (zero Zod schema, Astro, or broken-route errors).

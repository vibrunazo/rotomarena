# Implementation Plan: Adapting RotomArena for Epoch AI "Verified" Status

**Status:** Draft for independent multi-agent review (`review-round`)  
**Target repository:** `rotomarena` (`c5` live benchmark + planned `c6` ruleset)  
**Date:** 2026-12-01  
**Reference rubric (local, offline-readable copy):** [`docs/epoch-benchmark-review-rubric.md`](epoch-benchmark-review-rubric.md) (verbatim Epoch AI Benchmark Reviews **Rubric v1**, sourced from <https://epoch.ai/data/benchmark-reviews-documentation/methodology>)  

---

## 1. Background & Goal (Self-Contained Context)

### 1.1 What "Epoch Verified" Means
Epoch AI's **Benchmark Reviews** program audits external AI benchmarks against a public rubric (**Rubric v1** — full local copy in [`docs/epoch-benchmark-review-rubric.md`](epoch-benchmark-review-rubric.md)) and assigns one of three verdicts:

- **Verified:** Section 1 (*Reviewability*) is *Full* or *Partial*, and no score-affecting defect in Section 2 crosses Epoch's quality threshold (minor weaknesses and Section 3 items are logged as caveats in the review's Limitations section).
- **Flawed:** Section 1 (*Reviewability*) is *Full* or *Partial*, but **at least one** Section 2 item fails (`Scoring`, `Benchmark Consistency`, `Elicitation`, or `Bias in Evaluation Setup`). Recent interactive/agentic failures include *Vending-Bench 2* (inconsistent provider token/context handling + environment exploits) and *ARC-AGI-3* (scoring conflation, version consistency, setup bias, and elicitation constraints).
- **Not enough info:** Required information (tasks, scoring logic, or per-model harness/API settings) was unavailable (`Inadequate` reviewability).

Section 2's four mandatory pass criteria (failing **any** one → `Flawed`):
1. **2.1 Scoring:** No defects affecting `>= 20%` of total score or corrupting grading at scale (impossible tasks, false negatives, false positives, egregious construct mismatch).
2. **2.2 Benchmark Consistency:** No incomparable results from different versions on the same leaderboard (scorer, instructions, or ground truth changed without a version bump).
3. **2.3 Elicitation:** Model elicitation is not extremely constraining (under-resourced token/turn/time limits, poor context management, excessive non-voluntary termination) where constraints aren't the focus of the benchmark.
4. **2.4 Bias in Evaluation Setup:** No material model-specific advantage (uneven compute/token budgets, unfair scaffold choice optimizing only a subset of models).

Section 3 (*Evaluation Quality*, desirable though not automatically disqualifying) further scores: *Elicitation and resource adequacy*, *Scaffold fairness*, *Contamination*, *Human completability*, *Score range*, *Statistical adequacy* (`>= 5` runs/model recommended), and *Construct validity*.

### 1.2 Baseline Audit of RotomArena (`c5`)
RotomArena is a competitive Pokémon benchmark where models draft their own teams and battle on Pokémon Showdown's simulator. Its active main benchmark is **Rotom Champ Bench** (`champions-bss-own-teams`, ruleset `c5`: Pokémon Champions Battle Stadium Singles Regulation M-B, level 50, bring 6 pick 3, Stat Points, Mega Evolution, 3 independent drafts per model, battle state 3 with full log + 3-turn `<notes>` memory, Bradley-Terry Elo ratings anchored to `gpt_oss_20b` at 1500).

**Where RotomArena already passes Epoch's rubric:**
- **Reviewability (`Full`):** All harness code, prompts, Showdown validator/simulator glue, rating code (`src/rotomarena/rating.py`), fingerprinted rulesets (`data/rulesets/*.json`), drafts (`site/src/data/drafts.json`), and **3,009 match transcripts** (`site/src/data/matches/*.json` — full battle logs, visible thoughts, hidden reasoning, tokens, latency, billed cost, void reasons) are public and MIT-0 / CC0 licensed.
- **Scoring & Environment Integrity:** Pokémon Showdown's deterministic simulator is the referee — no LLM-as-a-judge, no ground-truth ambiguity, no grader tampering, and exact seeded replay logs (`battle_log.json`).

**Measured defects in `c5` that would likely trigger a `Flawed` verdict today:**

| # | Defect | Concrete Evidence in Repo / Data | Rubric Axis Violated |
|---|---|---|---|
| **D1** | **Consumer-app relay games mixed into API leaderboard** | `gemini_4_argon` (#1 at 2304 Elo) has **13 of 30 non-void `c5` games (43.3%)** played manually via the Gemini consumer app (`relay:gemini-app-max:gemini_4_argon`, incl. 1 hybrid `relay-finished-by-api:turn7`), representing almost all of its top-tier matches (`gpt_6_1_sol`, `gemini_3_8_flash`, `muse_wonder`, `mimo_v2_6_flash`). Consumer apps inject hidden system prompts, memory, and different thinking budgets. | Setup Bias / Consistency |
| **D2** | **Mid-version `superseded:medium-effort` games still rated** | `data/rulesets/c5.json` recorded a 13 Oct amendment switching from `medium` effort to `thinking_budget: 4096`. **32 tagged `superseded:medium-effort:*` games** remain rated in `c5`: **100%** of `nemotron_3_ultra` (5/5), **66.7%** of `qwen3_8_max_prime` (6/9), **33.3%** of `grok_4_7` & `deepseek_v4_pro` (3/9 each), **20%** of `qwen3_8_27b` (6/30), **10%** of `mimo_v2_6_pro` & `glm_5_3` (3/30), **5%** of `solar_pro_4` (3/60). | Benchmark Consistency |
| **D3** | **Uneven thinking-budget enforcement & silent drops of verbose models** | (a) `gemini_4_argon` has the sole non-4096 override (`thinking_exceptions: "high"` in `config.yaml:143`). (b) Empirical `c5` single-attempt turn logs prove OpenRouter upstreams do not enforce `thinking_budget: 4096` uniformly: `nemotron_3_5_super_vl` (max 4,095), `qwen3_8_flash` (max 4,096), and `solar_pro_4` (max 4,097) hard-clamp at 4k, whereas `grok_4_7` reaches **16,441** (31.4% >4k), `minimax_m3` reaches **7,803** (40.9% >4k), and `deepseek_v4_1_flash` / `deepseek_v4_pro` reach **7,024–7,733** (13–17% >4k). (c) Verbose models that blew past `max_output_tokens: 8192` were dropped (`hy4_preview`: 65.4% cutoffs; `mistral_large_4`: 23.1% cutoffs; `step_5_preview`: drafts truncated) or left crippled (`ling_3_1_flash`: 47% retry rate, **26.0% cutoffs/autopilot**). | Elicitation / Setup Bias |
| **D4** | **Cross-version stat & quantization contamination in `models.json`** | `src/rotomarena/export/site.py:424-459` computes `model_stats` and `identity.quantization` over `all_versions` (`s1`–`s4`, `c1`–`c5` combined), and `_board_rating()` (`export/site.py:395-405`) omits `autopilot_rate`, `tokens_per_turn`, `cost_per_game_usd`, `provider`, `model`, and `quantization`. Result: `c5` table columns leak retired versions' stats, and `qwen3_8_27b` displays `quantization: "UD-Q4_K_M"` on `c5` even though `config.yaml:368-379` runs it unquantized via OpenRouter. Local quantizations (`PQ2_0`, `MXFP4`, `Q4_K_M`, `Q8_0`) are also not visibly labeled on leaderboard names. | Reporting Accuracy / Transparency |
| **D5** | **Public documentation contradicts `c5`** | `site/src/pages/paper.mdx` still describes Gen 9 OU on a local chat server, "last three turns", effort-based reasoning, and "two fixed teams". `site/src/pages/faq.astro` claims the lineup is only local open-weights models + two sparring partners. `site/src/pages/changelog.mdx` stops at `s3` (omitting `s4`, `c1`–`c5`, the `c5` amendment, and relay/withdrawn models). | Reviewability / Truthful Description |
| **D6** | **Construct mixing across formats, control mirrors, and player modalities** | (a) `AppConfig.boards()` (`config.py:538-540`) pools `s4` (Gen 9 OU, 107 games, 1,024 budget, 1 draft) + `c5` (Champions BSS, 1,506 games, 4,096 budget, 3 drafts) into one `overall` Bradley-Terry fit. (b) In `c5`, control bots (`pokechamp`, `random_ai`) borrow the opponent's team (`ladder.py:286-291`), making those games **mirror matches (play only)** while model-vs-model games measure **teambuilding + play** (`r = 0.9` team correlation in `docs/plan-c5.md:20`); for low-game models (`grok_4_7`, `deepseek_v4_pro`, `qwen3_8_max_prime`, `nemotron_3_ultra`, `ling_3_1_flash`), **57%–67% of rated games** are mirror-team control matches! (c) Decision models (`type: "decision"`, bare-name drafting, no `<notes>`, `decision_max_options: 24/26` chunking) share default rank numbering `#` with LLMs. | Construct Validity |
| **D7** | **Understated CIs (team clustering) & under-sampled top/provisional models** | `src/rotomarena/rating.py:112-120` uses a game-level parametric bootstrap assuming i.i.d. games, ignoring that 9–140 games reuse only 3 drafted teams. `MatchPlayer.team` (`ladder.py:276`) does not even record which draft index (`1..3`) was played. Models with 5–13 games (`muse_wonder`, `grok_4_7`, `deepseek_v4_pro`, `minimax_m3`, `qwen3_8_max_prime`, `ling_3_1_flash`, `nemotron_3_ultra`) carry 505–672 Elo 95% CIs yet appear inline in the main ranked table. | Statistical Adequacy |

### 1.3 Non-Goals & Hard Policy Constraints
- **No consumer-subscription crowdsourcing or manual chat-app relay for official rated games.** Piping consumer subscriptions (Claude Pro/Max OAuth, ChatGPT Plus/Pro, Gemini Advanced) into automated third-party harnesses violates provider Terms of Service, injects hidden app system prompts/memory/dynamic thinking, and breaks audit provenance. Community help, if accepted, must be **official API-credit / capped API-key sponsorship** executed by the maintainer's frozen harness.
- **No requirement to include unaffordable ultra-premium models.** Skipping `$10/$50`-tier models (e.g., `gpt_6_astra`, `claude_fable_5_1`) unless funded cleanly via API/Batch API is fully acceptable under Epoch's rubric; weakening benchmark rules or game counts to squeeze them in is not.
- **Zero data deletion.** Retired, voided, or withdrawn matches and models remain archived on disk and documented in the changelog/site for full auditability.

---

## 2. Two-Track Architecture Overview

Changes are divided into two cleanly separated tracks so `c5` becomes clean and audit-ready immediately without invalidating 1,500 existing matches, while `c6` resolves ruleset-level elicitation and statistical design issues cleanly under a fresh version id:

- **Track 1 — `c5` Cleanup, Export Integrity, UI Separation & Doc Sync** (no new `c5` games required; pure data hygiene, Python export/rating code, Astro site UI, and docs).
- **Track 2 — `c6` Ruleset Upgrade** (new frozen version `c6` for upcoming frontier onboarding such as Gemini 4 Hydrogen/Neon and re-admission of verbose reasoners like Mistral Large 4, Hy4, Step 5, and Ling 3.1 Flash).

---

## 3. Track 1: `c5` Hardening (Immediate)

### Workstream 1.1: `c5` Data Hygiene & Guardrails (`D1`, `D2`, `D3a`)

**Problem:** `c5` currently rates 13 consumer-app relay games (`gemini_4_argon`), 32 `superseded:medium-effort` games, and one model (`gemini_4_argon`, recently abandoned by Google) carrying the sole `"high"` thinking exception in `c5`. Dropping only Argon's 13 relay games leaves 14 API games (`14–0`: 6 PokéChamp, 3 Chimps, 3 GPT-OSS 20B, 2 Gemini 3.8 Flash — only 5 own-team games once mirror controls are excluded), which cannot be meaningfully rated or completed.

**Changes:**
1. **Withdraw `gemini_4_argon` from rated `c5`:**
   - Set `active: false` on `gemini_4_argon` in `config.yaml` and remove `gemini_4_argon: "high"` from `rulesets.c5.thinking_exceptions`.
   - Void its 13 `relay:gemini-app-max:gemini_4_argon` matches (`voided: "played via consumer Gemini app relay, not the official API harness"`) and mark its remaining 14 API matches as withdrawn/unrated (`voided: "withdrawn: model deprecated by provider before completing API placement under uniform c5 rules"`) — or move its runs to `runs/withdrawn/gemini_4_argon_c5/` following the existing `laya_rotomarena_v1` precedent (`config.yaml:867`).
   - Result: `c5` instantly has **0 relay games** and **0 non-4096 thinking exceptions** (`claude_sonnet_5_5`, `qwen3_8_flash`, `minimax_m3` all specify `4096`, matching `thinking_budget: 4096`).
2. **Void all 32 `superseded:medium-effort:*` matches in `runs/`:**
   - Run a small idempotent maintenance script (`scripts/void_superseded.py`) that sets `voided = "superseded: played under pre-amendment medium effort before c5 4,096 thinking budget"` on every `c5` match carrying a `superseded:medium-effort:*` tag.
   - Re-verify `nemotron_3_ultra` (drops from 5 → 0 valid games; already `active: false`), `qwen3_8_max_prime` (9 → 3), `grok_4_7` (9 → 6), `deepseek_v4_pro` (9 → 6), `qwen3_8_27b` (30 → 24), `mimo_v2_6_pro` (30 → 27), `glm_5_3` (30 → 27), `solar_pro_4` (60 → 57).
3. **Hard-code exclusion guardrails in `src/rotomarena/results.py`:**
   - Update `void_reason(match, max_autopilot)` (lines 59–74) to automatically treat any match containing a `relay:` or `superseded:` tag as unrated (`return "relayed outside official API harness"` / `"superseded ruleset amendment"`), preventing future accidental inclusion in `rated_outcomes()`.
   - Add an optional `exclude_tags: Tuple[str, ...] = ("relay:", "superseded:")` parameter if historical/offline scripts ever want to inspect them.
4. **Explicitly catalog excluded / DNF models (`config.yaml` + `export/site.py`):**
   - Add an optional `excluded_reason: Dict[str, str]` field (mapping `version -> reason`) on `AgentConfig` in `src/rotomarena/config.py`.
   - Populate it in `config.yaml` for `hy4_preview`, `mistral_large_4`, `step_5_preview`, `nemotron_3_ultra`, `gemini_4_argon`, and `laya_rotomarena` under `c5` so the site renders a transparent **"Excluded / Did Not Finish"** disclosure table below each leaderboard rather than silently omitting models that failed the 8,192 cap.

**Acceptance criteria:**
- `0` rated `c5` matches carry `relay:*` or `superseded:*` tags.
- `c5.thinking_exceptions` contains no effort overrides differing from `4096`.
- Every `active: false` model that attempted `c5` appears in the exported `excluded` list with a concrete reason and recorded failure stats.

---

### Workstream 1.2: Fix Board-Scoped Stats & Quantization Metadata (`D4`)

**Problem:** In `src/rotomarena/export/site.py`, `_model_rows()` (lines 424–459) aggregates `model_stats()` across `all_versions` (`s1`–`s4`, `c1`–`c5`) and takes `identity` (including `provider`, `model`, `quantization`) from the last match iterated across all versions. Because archived `c4`–`c1` appear after `c5` in `all_versions`, older metadata overwrites `c5` (`qwen3_8_27b` shows `UD-Q4_K_M` on `c5` despite running unquantized on OpenRouter), and `Halluc.`, `Tokens / turn`, and `Cost / game` on the `c5` table mix retired versions' games.

**Changes:**
1. **`src/rotomarena/export/site.py`:**
   - Extend `_board_rating(state, config_id, app_cfg)` (lines 395–405) to compute and return **board-scoped** fields from `state.matches`:
     - `autopilot_rate`, `hallucinated_move_rate`, `decision_sources`, `tokens_per_turn`, `cost_usd`, `cost_per_game_usd`, `turns`
     - `provider`, `model`, `quantization` (taken from the latest non-void match in `state.matches` for that board, falling back to `app_cfg.agents[config_id]` for active boards so `qwen3_8_27b` reports `quantization: null` on `c5` and `UD-Q4_K_M` on `s4`).
   - Update `export_site()` (lines 507–520) so top-level `models.json` fields (`rating`, `ci_low`, `ci_high`, `autopilot_rate`, `tokens_per_turn`, `cost_per_game_usd`, `quantization`, etc.) default to `main_id` (the primary live benchmark, `champions-bss-own-teams`), not `boards[0]` (`overall`) or an all-versions union.
   - Keep an explicit `all_versions_stats` block only if model detail pages need lifetime totals across archived versions.
2. **`site/src/content.config.ts`:**
   - Add the new optional board-scoped fields (`autopilot_rate`, `hallucinated_move_rate`, `tokens_per_turn`, `cost_per_game_usd`, `provider`, `model`, `quantization`, `controls`) to the `boards` Zod schema (lines 93–96) so `boardModels(board.id)` (`site/src/lib/data.ts:57-62`) overrides top-level fields cleanly.
3. **`site/src/components/LeaderboardTable.astro`:**
   - Render an explicit quantization badge (e.g., `<span class="quant" title={quantTitle(m.quantization)}>{m.quantization}</span>`) next to the model name whenever `m.quantization` is non-null, using the existing `quantTitle()` helper in `site/src/lib/data.ts:121-130`.

**Acceptance criteria:**
- On `champions-bss-own-teams` (`c5`), `qwen3_8_27b` has `quantization: null` and `provider: "openrouter"`.
- `c5` table values for `Halluc.`, `Tokens / turn`, and `Cost / game` match pure `c5` matches within rounding tolerance (zero bleed from `c1`–`c4` or `s1`–`s4`).
- Every local quantized model (`bonsai_2_27b`, `gpt_oss_20b`, `ornith_1_5_35b_a3b`, `ling_3_0_tiny`, `minicpm5_2b`, `drex_v1_5`) displays its quantization directly on the leaderboard row.

---

### Workstream 1.3: Eliminate Construct Mixing in Ratings & Leaderboards (`D6`, `D7`)

**Problem:** Three distinct construct-mixing issues distort interpretation:
1. Raw game pooling of `s4` (Gen 9 OU) + `c5` (Champions BSS) into `overall` (`config.py:538-540`).
2. Mirror-team control games (`control_team == "opponent's"`) pooled into own-teams Bradley-Terry ratings (`ladder.py:103-125`).
3. Decision models (different prompt/drafting scaffold, no `<notes>`, chunked options) and low-game provisional models ranked inline with settled LLMs.

**Changes:**
1. **Remove cross-format `overall` raw-game pooling (`src/rotomarena/config.py`, `export/site.py`, `site/`):**
   - In `AppConfig.boards()` (`config.py:531-551`), stop emitting `id="overall"` and category boards that pool raw outcomes across different formats/rulesets (or gate behind an explicit `aggregate_boards: bool = False` flag, off by default).
   - Update `export_site()` (`export/site.py:505, 518`) so `main_id` is always the first live, non-archived bench's main board (`champions-bss-own-teams`), removing any assumption that `boards[0]` is `overall`.
   - Update `site/src/components/LeaderboardBoard.astro` (`combined` tabs, lines 25 & 52) and `site/src/lib/data.ts:31` so navigation cleanly switches between live benches (`Rotom Champ Bench`, `Rotom Gen9 Bench`) without an "All benchmarks" pooled tab.
2. **Exclude mirror-team control games from own-teams Bradley-Terry fits (`src/rotomarena/ladder.py`, `export/site.py`, `site/`):**
   - In `versions_state()` (`ladder.py:103-125`), detect when a version's stored rules have `control_team == "opponent's"`. For such versions:
     - Split `rated_outcomes` into `own_team_outcomes` (neither player has `role == "control"`) and `control_outcomes` (one player has `role == "control"`).
     - Fit `compute_ratings()` on **`own_team_outcomes` only** so every rated Elo reflects the single construct `(Team A + Play A) vs (Team B + Play B)`.
     - Store `control_records: Dict[str, Dict[str, Dict[str, Any]]]` on `LadderState` (per contestant `config_id` → per control bot `pokechamp`/`random_ai` → `{games, wins, losses, draws, win_rate}`).
   - Note on scheduling (`ladder.py:schedule()`, `neighbours()`): Keep playing control bots during placement as a fast free sanity check, and ensure `games_played()` / `provisional_games` thresholds for ranking count **own-team rated games** (so a model with 6 mirror-bot games + 3 anchor games is not treated as halfway through placement).
   - Export `controls` per model/board in `export/site.py` and render **`vs PokéChamp`** (and `vs Random` in tooltips/model pages) as a dedicated battling-diagnostic column in `LeaderboardTable.astro`.
   - Update `site/src/pages/index.astro:13-16, 55-58` and `site/src/components/CostRatingChart.astro:15, 45, 114-119`: when `control_team == "opponent's"` (so `pokechamp` has no own-teams BT rating), replace *"N of M models rate above PokéChamp"* with *"N of M models beat PokéChamp (>50% in mirror matches)"* and omit unrated control dashed lines cleanly (re-enabling them automatically if `c6` adopts fixed-team controls).
3. **Separate Decision Models (System-1) and Provisional Models in UI (`LeaderboardTable.astro`, `LeaderboardBoard.astro`):**
   - **Provisional models (`games < provisional_games`):** Render settled models (`!provisional`) in the main ranked `#1..N` table and render `provisional` models in a clearly separated **"Provisional (fewer than N own-team games)"** sub-table (unnumbered `—` rank, dimmed CI bars in `ForestPlot.astro`), preventing 6–13 game models with ±300 Elo intervals from sitting inline as ranked positions.
   - **Modality split (`LLM` vs `System-1`):** Add an explicit, prominent modality toggle defaulting to **`LLMs`** (with **`System-1 (Decision)`** and **`All (combined)`** one click away) AND document in `paper.mdx` both the shared game rules and the exact interface tradeoffs (LLM text + reasoning + `<notes>` + free-form Showdown draft vs. Decision-model Choice API + zero reasoning/notes + sequential menu draft with 9 preset `CHAMPIONS_SPREADS` and automatic Species/Item Clause filtering in `src/rotomarena/teams/draft_decisions.py:35-45, 97-135`).
   - **Empirical sensitivity check (`c5`):** Comparing Combined (LLM + Decision) Bradley-Terry ratings against LLM-only Bradley-Terry ratings across all 26 `c5` LLMs with `>= 10` LLM-vs-LLM games (excluding mirror-team controls) yields **Pearson `r = 0.9962`**, median `|diff| = 18.3 Elo`, max `|diff| = 39.9 Elo` (well inside ±100–150 Elo 95% CIs). Include this sensitivity check in `paper.mdx` and `scripts/verify_audit.py`. *Review-round agents should weigh whether this empirical invariance makes a shared LLM+System-1 BT graph with separate display tabs sufficient, or whether an LLM-only BT refit should also be exported (see Section 6, Q3).*

**Acceptance criteria:**
- No leaderboard pools raw outcomes across incompatible ruleset versions (`s4` + `c5`).
- In `c5`, PokéChamp and Random AI mirror games do not enter own-teams Bradley-Terry ratings; every model's mirror win rate vs PokéChamp and Random AI is exported and visible.
- Settled vs. provisional models and LLMs vs. System-1 models are cleanly distinguished in the UI.
- `cd site && pnpm run build` succeeds with zero Astro schema or runtime errors.

---

### Workstream 1.4: Documentation Sync & Independent Auditability (`D5`)

**Problem:** `paper.mdx`, `faq.astro`, and `changelog.mdx` contradict `c5`, failing Epoch's requirement that *"the benchmark can broadly be interpreted as described by the developer"*.

**Changes:**
1. **Rewrite `site/src/pages/paper.mdx`:**
   - Replace all stale Gen 9 OU / chat-server / "last three turns" / "two fixed teams" prose with exact `c5` (and bench-level) methodology: Champions BSS Reg M-B, Showdown simulator engine, battle state 3 (full log + 3-turn `<notes>` memory, forced single-option moves), 3 independent drafts per model, thinking-budget rule + explicit disclosure of observed upstream provider enforcement variance (citing the exact measured breakdown), mirror-team control diagnostics, and the **team-clustering CI limitation** (explaining clearly that `c5` uses game-level parametric bootstrap over 3 fixed drafts per model, so true uncertainty over teambuilding capability is wider than the plotted bars).
   - Pull all version/ruleset numbers dynamically from `meta.rulesets[mainBoard.versions[0]]` so copy cannot silently drift from `data/rulesets/*.json`.
2. **Update `site/src/pages/faq.astro`:**
   - Update lineup description (commercial API, open-weights API, local quantized models, decision models), team drafting (3 independent drafts), thinking/token caps, autopilot/DNF handling, and why consumer-app relay is disallowed.
3. **Complete `site/src/pages/changelog.mdx`:**
   - Add dated entries covering `s4`, `c1`, `c2`, `c3`, `c4`, `c5` launch, the 13 Oct `c5` thinking-budget amendment (and subsequent voiding of the 32 `superseded:medium-effort` games), the `gemini_4_argon` deprecation/withdrawal, the mirror-control BT separation, and the DNF exclusions (`hy4_preview`, `mistral_large_4`, `step_5_preview`).
4. **Add turnkey local reproduction docs & audit verification script:**
   - Add a `scripts/serve_local_llamacpp.ps1` (and equivalent bash snippet in `README.md`) documenting exact stock `llama-server` flags (`--ctx-size 12288`, `--parallel <lanes>`, `--reasoning-budget <budget>`, temperature `0.2`, exact GGUF quant names) so external auditors do not need the private `local_llm.gen` script.
   - Add `scripts/verify_audit.py`: a standalone script using only stdlib + numpy that reads `site/src/data/` (`meta.json`, `models.json`, `matches/*.json`, `drafts.json`), recomputes every match count, void/exclusion count, autopilot rate, control win rate, and Bradley-Terry rating independently, and asserts exact agreement with `models.json`.

**Acceptance criteria:**
- Zero stale references to "two fixed teams", "last three turns", or "open-weights only" remain in `paper.mdx` or `faq.astro`.
- `uv run python scripts/verify_audit.py` exits `0` against freshly exported `site/src/data/`.

---

## 4. Track 2: `c6` Ruleset Upgrade (Next Frozen Version)

Track 2 creates a clean new frozen version **`c6`** (keeping `c5` archived and untouched once `c6` launches) to fix the three structural limitations that cannot be changed retroactively inside `c5`: **(1) non-uniform thinking-budget enforcement & 8,192 cutoffs (`D3`)**, **(2) mirror-team controls vs. own-team rating (`D6b`)**, and **(3) team-clustered uncertainty + draft sample size (`D7`)**.

### Workstream 2.1: Uniform Elicitation Without Artificial Cutoffs (`D3`)

**Why `c5`'s `thinking_budget: 4096` + `max_output_tokens: 8192` failed empirically:**
- Strict endpoints (`nemotron_3_5_super_vl`, `qwen3_8_flash`, `solar_pro_4`, local `llama.cpp`) hard-clamped at 4,096.
- Loose endpoints (`grok_4_7` up to 16,441; `minimax_m3` 7,803; `deepseek` 7,024–7,733) silently received 2×–4× more reasoning.
- Verbose models (`hy4_preview`, `mistral_large_4`, `step_5_preview`, `ling_3_1_flash`) hit the 8,192 wall and got dropped or crippled (26%–65% cutoffs).
- Meanwhile, concise frontier models (`gpt_6_1_sol`: 212 tok/turn, `claude_sonnet_5_5`: 447 tok/turn, `claude_opus_5_5`: 714 tok/turn) spend far less than 4,096 tokens naturally — so raising the safety ceiling does **not** raise their API cost.

**`c6` Elicitation Policy:**
1. **`reasoning: "medium"` + `max_output_tokens: 16384` (and `draft_max_output_tokens: 16384`), `thinking_budget: null`:**
   - Every model runs at a uniform effort target (`medium`) with a 16,384-token safety ceiling so verbose reasoners can finish their thought and emit `<decision>...</decision>`.
   - **Deterministic provider-translation rule (not ad-hoc model overrides):** In `src/rotomarena/llm/client.py` (`_reasoning_kwargs`), map `reasoning: "medium"` via a single documented table by API protocol (e.g., effort-based APIs receive `reasoning: {"effort": "medium"}`; budget-only APIs where `effort: "medium"` yields 0 tokens — e.g. Anthropic budget models — receive the documented 50% share `8192`; local `llama.cpp` receives `--reasoning-budget 8192` inside `--ctx-size 24576`). Record the exact sent request payload (`reasoning_sent`) in `TurnBreadcrumb.llm_metrics` for full auditability.
   - **Pre-registration smoke check:** Before adding any new model (e.g., Gemini 4 Hydrogen, Gemini 4 Neon, GPT-6 Astra), run a 3-turn scratch check logging actual reasoning tokens and cost/game.
   - **No silent drops:** Any model that still hits 16,384 or fails >50% of games plays a minimum smoke set (e.g., 6 games) and is either rated with its cutoff/autopilot rate visible or listed in the public DNF table with its transcripts preserved.
2. **Sanctioned cost control:**
   - Use **OpenRouter / Anthropic Batch API (`50% off`) + prompt caching** for expensive models (already implemented in `src/rotomarena/llm/batch.py` and `client.py:cache_marked()`).
   - Skip unaffordable `$10/$50` models cleanly unless sponsored via API credits — never alter rules or use consumer-app relay to afford them.
3. **Standardize and log sampling parameters:**
   - Include `temperature` (currently `0.2` in `config.py:72, 388`) in `rulesets.current_rules()` (`src/rotomarena/rulesets.py:32-53`) so it is fingerprinted and locked per version, and log actual provider-returned model slug + upstream provider in every breadcrumb (already partially present in `llm_metrics`).

---

### Workstream 2.2: Fixed Reference Teams for Control Bots (`D6b`)

**Changes:**
- Add `control_team: Literal["opponent", "fixed_reference"] = "opponent"` to `RulesetConfig` (`src/rotomarena/config.py`) and fingerprint it in `rulesets.current_rules()` (`src/rotomarena/rulesets.py:49`).
- For `c6`, set `control_team: "fixed_reference"` and create a frozen, version-pinned pool of **3–6 standard Champions BSS Regulation M-B teams** in `data/teams/champions/control_v1/` (validated with Showdown's validator, SHA-fingerprinted into `data/rulesets/c6.json`).
- Update `set_teams()` (`src/rotomarena/ladder.py:279-292`) so control bots (`pokechamp`, `random_ai`) rotate through `control_v1` teams instead of borrowing the opponent's team.
- Result: `Model A (own drafted team)` vs `PokéChamp (fixed reference team)` now measures the **exact same `(Team + Play)` construct** as LLM-vs-LLM matches, allowing PokéChamp and Random AI to sit validly inside the `c6` Bradley-Terry ratings and `CostRatingChart.astro` reference lines.
- *(Optional companion)*: Keep a lightweight CLI command (`rotomarena ladder mirror-check <model>`) if a separate battling-only mirror diagnostic vs PokéChamp is ever wanted.

---

### Workstream 2.3: Draft Tracking, More Drafts & Team-Clustered Uncertainty (`D7`)

**Problem:** In `c5`, team strength correlates at `r = 0.9` with model rating (`docs/plan-c5.md:20`), yet each model has only 3 drafts, `MatchPlayer.team` does not identify which draft slot (`1..3`) was played, and `rating.py` assumes i.i.d. games.

**Changes:**
1. **Record `draft_index` in match telemetry:**
   - Add `draft_index: Optional[int] = None` to `MatchPlayer` (`src/rotomarena/telemetry/breadcrumbs.py:28-35`).
   - Update `own_team()` (`src/rotomarena/ladder.py:269-276`) and `MatchRunner.run_single_battle()` (`src/rotomarena/matchmaker/runner.py:113-118`) to record the 1-based draft slot (`(game % n_drafts) + 1`) and team hash in `MatchPlayer`.
2. **Increase `drafts: 5` (or `6`) in `c6`:**
   - Drafting 5–6 independent teams costs pennies per model (`$0.05–$0.30` total even for flagship models) and dramatically cuts teambuilding-sample noise while increasing unique opponent team-pairings from `3 × 3 = 9` to `5 × 5 = 25`.
3. **Add team-clustered bootstrap option in `src/rotomarena/rating.py`:**
   - Extend `Outcome` (`src/rotomarena/results.py:14-20`) with `p1_draft: Optional[int] = None`, `p2_draft: Optional[int] = None`.
   - Implement a **two-stage cluster bootstrap** in `rating.py`: in each bootstrap replicate, for each player `i` with `K_i` drafts, resample `K_i` drafts with replacement (creating team-weight multipliers `w_{i,d}`) and resample game outcomes conditional on fitted BT probabilities (or nonparametric game resampling weighted by `w_{p1, d1} * w_{p2, d2}`).
   - Report the cluster-adjusted 95% CI as the headline CI for `c6` (and verify on synthetic simulations with known team random effects that nominal 95% coverage holds!).
4. **Statistical adequacy thresholds & human baseline:**
   - Set `provisional_games: 24` (or `25`, evenly divisible by `drafts: 5`) and target `precision: 120.0` (CI half-width) for settled models.
   - Add a **human calibration anchor**: have 1–2 documented human players (with known Pokémon Showdown BSS Elo / ladder rating) play 15–30 games under the exact `c6` ruleset (using the simulator UI or a clean human Showdown client against the same frozen bot/model pool, tagged `type: "human"`) — or run PokéChamp `v4` on the live Showdown BSS ladder for external Elo calibration — to ground construct validity.

---

### Workstream 2.4: Decision Models Track Parity (Track 2 Design Choice)

In `c5`, decision models (`src/rotomarena/teams/draft_decisions.py`) draft from bare species/item/ability/move names without Showdown's one-line descriptions, have no `<notes>` memory, and `laya` / `solar_decide_flash` chunk option lists at 24 / 26 options (`config.yaml:860, 890`).
- **Recommendation for `c6`:** Keep Decision Models as a **clearly separate track (`champions-bss-decision` or separate Systems-1 tab with its own documented protocol)**, and run the `docs/TODO.md` A/B test on adding Showdown's one-line descriptions to `draft_decisions.py` before freezing `c6` so decision models get the same Showdown UI text LLMs already see in battle state 3.

---

## 5. Verification & Testing Plan

All automated verification must follow `AGENTS.md` testing policy (**never use paid models for automated tests**; use `pokechamp`/`heuristic` bots or free `nvidia/nemotron-3.5-super-vl:free` on a scratch config with a separate `ruleset.version` and `telemetry.output_dir`).

1. **Python Unit & Integration Tests (`uv run pytest`):**
   - `tests/test_results.py` (new or extend `test_ladder.py`): verify `relay:*` and `superseded:*` matches are automatically excluded from `rated_outcomes()`.
   - `tests/test_export.py` (new): verify `_board_rating()` produces strictly board-scoped `autopilot_rate`, `tokens_per_turn`, `cost_per_game_usd`, and `quantization` (synthetic multi-version fixture where model X is quantized in `s4` and unquantized in `c5`); verify `overall` pooled board is not emitted; verify mirror-team controls are excluded from own-teams BT and exported under `controls`; verify `excluded_reason` models appear in export metadata.
   - `tests/test_rating.py` (new): verify deterministic seeded Bradley-Terry convergence and verify via Monte Carlo simulation that the `c6` cluster bootstrap produces wider, properly calibrated ~95% coverage intervals when team random effects are large (`SD = 200 Elo`), unlike game-level i.i.d. bootstrap.
   - `tests/test_rulesets.py`: verify `temperature` and `control_team` are fingerprinted in `current_rules()` without breaking existing stored `c1`–`c5` ruleset checks.
   - `tests/test_audit_repro.py`: run `scripts/verify_audit.py` on a fixture export and assert exit code `0`.
2. **End-to-End Export & Site Build Verification:**
   - Run `uv run rotomarena export-site --out site/src/data` on cleaned `c5` data.
   - Run `uv run python scripts/verify_audit.py` to independently recompute and verify every exported number.
   - Run `cd site && $env:NODE_OPTIONS="--max-old-space-size=6144"; pnpm run build` and verify zero Astro Zod schema or template errors.
3. **Scratch `c6` Smoke Test (before freezing `c6`):**
   - Point `--config` at a scratch copy (`ruleset.version: "c6-smoke"`, `telemetry.output_dir: "./runs_smoke"`).
   - Run `pokechamp` vs `heuristic` with `control_team: "fixed_reference"` and verify `draft_index` is recorded in `breadcrumbs.json`.
   - Run 1 game of free `nvidia/nemotron-3.5-super-vl:free` vs `pokechamp` verifying `reasoning_sent` logging and zero truncation.

---

## 6. Open Design Questions for Review Round

Reviewing agents should explicitly critique and recommend resolutions for these 6 decisions:

1. **Track 1 (`c5` cleanup) vs. jumping straight to `c6`:** Is it worth shipping Track 1 on `c5` first (fast, preserves 1,450+ valid games, immediately fixes D1–D7 except the upstream 4k enforcement asymmetry), or should `c5` be archived immediately and all effort go into `c6`?
2. **Control bots in `c6` (`fixed_reference` teams vs. permanent separation):** Giving `pokechamp`/`random_ai` 3–6 fixed reference teams puts them cleanly on the own-teams BT scale, *but* makes their rating depend slightly on how strong those hand-picked reference teams are. Is `fixed_reference` better than keeping controls permanently as mirror-match battling diagnostics?
3. **Decision models (`System-1`) in the BT graph:** Should LLMs and Decision Models stay in the same Bradley-Terry rating graph (with separate default tabs/ranks in the UI) because they actually play each other on Showdown, or should the headline LLM leaderboard refit Bradley-Terry on **LLM-vs-LLM games only** so System-1 opponents don't influence LLM Elo?
4. **Cluster bootstrap estimator (`rating.py`) with `K = 5` drafts:** With `K = 5` clusters (drafts) per model, standard nonparametric cluster bootstrap can exhibit small-sample downward bias or degenerate zero-game draws for a model. Should `c6` use (a) a Bayesian/Dirichlet-weighted cluster bootstrap (Rubin's Bayesian bootstrap over drafts so no draft gets weight 0), (b) a mixed-effects logistic regression (`glmm` / Laplace approximation with player + team random effects), or (c) `K >= 6` drafts with standard cluster bootstrap?
5. **`c6` output cap (`16,384` vs. `32,768`) and runaway-loop protection:** `grok_4_7` hit 16,441 reasoning tokens once in `c5`, and `hy4_preview` / `mistral_large_4` hit 14k–16k. Is `16,384` high enough at `medium` effort, or should `max_output_tokens` be `32,768` with a documented cost/safety cap?
6. **Minimum sample size & Epoch "Flawed" risk for low-game models (`provisional`):** In `c5`, after voiding the 32 `superseded:medium-effort` games, `qwen3_8_max_prime` (3 games), `grok_4_7` (6 games), and `deepseek_v4_pro` (6 games) remain in the dataset. Should models below `provisional_games` be moved to a separate unranked "Incomplete / Provisional" table (keeping their games in the BT graph) or excluded from the public leaderboard until they finish placement?

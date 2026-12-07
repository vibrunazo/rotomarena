Round two, 2026-12-06

## 1. The Dual-Ladder Design (`Main 50/50`, `Mirror Elo`, `Own-Team Elo`)

Separating `own_team` and `mirror` schedules is the right structural move given your fixed constraints (zero maintainer-invented teams, bots borrowing opponent teams, and all three bots on the ladder). However, **how the three numbers are anchored and combined in Workstream 2.2 (`docs/plan-epoch-verified.md:43-46, 169-174`) introduces scale-anchoring and construct distortions** that keep readers from cleanly comparing drafting skill.

### What each number measures, what it cannot, and what readers will misread

1. **`Mirror Elo` (`plan:45, 171, 178-185`)**
   - **Measures:** In-battle play (`pick: 3` selection + turn decisions) when both sides hold the same 6-Pokémon sheet, placing LLMs, System-1 decision models, `PokéChamp`, `Max Damage`, and `Chimps at the Zoo` on one Bradley-Terry scale (`src/rotomarena/rating.py:69-125`).
   - **Cannot measure:** (a) Teambuilding quality (cancels within each game); (b) hidden-information scouting, bluffing, and set inference (absent when sets are known); (c) team-agnostic piloting across a neutral pool of teams. In the 12 bot mirrors (`6` PokéChamp, `3` Max Damage, `3` Chimps; `plan:179`), each model plays **only on its own 6 drafts**. Because `MaxDamagePlayer` never switches or uses status wincons (`src/rotomarena/agents/heuristic.py:31-66`) and cannot Mega Evolve (`heuristic.py:60`), and `PokéChamp` uses a 1-turn horizon blind to unrevealed opponent items/moves (`src/rotomarena/search/opponent_model.py:28-43`, `simulator.py:28-38`), a model that drafts stall/status/Mega-heavy teams hands the bots teams they mispilot, inflating its `Mirror Elo` relative to a model that drafts straightforward offense.
   - **Reader misinterpretation:** *"Model X out-rates PokéChamp on equal terms in pure Pokémon battling."* In reality, LLMs are told the opponent has an exact copy of their team (`prompts.py:390`) while PokéChamp is not, models choose the teams bots must pilot, and closed-sheet scouting is untested.

2. **`Own-Team Elo` (`plan:46, 170, 176-177`)**
   - **Measures:** End-to-end closed-sheet strength (`drafting + hidden-info team preview + piloting own teams`) among models (`direct_llm` and `decision`).
   - **Cannot measure:** (a) **Drafting skill in isolation** — even via `Own-Team Elo - Mirror Elo`; (b) standing vs. bots or random chance (bots are `—`). Two independent BT fits both pinned to **`gpt_oss_20b = 1500`** (`plan:169`) force `Own(gpt_oss_20b) - Mirror(gpt_oss_20b) == 0` by definition. If `gpt_oss_20b` drafts poorly in `c6` (e.g., +0 piloting, -120 Elo teams), *every other model's* `Own-Team Elo` shifts up by ~120 Elo relative to its `Mirror Elo`. Worse, `Own-Team` games carry exogenous team-matchup variance absent in symmetric mirrors, changing the effective logistic dispersion (`rating.py:107`) between the two scales, and `Own - Mirror` still bundles team quality with closed- vs. open-sheet play and familiarity with one's own win condition vs. piloting `B`'s team in half of MvM mirrors (`plan:179`).
   - **Reader misinterpretation:** *"Model A has Own-Team 1720 and Mirror 1650, so its drafting adds +70 Elo"* (actually relative only to `gpt_oss_20b`'s draft gap), or treating `Own-Team Elo` itself as a "Drafting Elo" column when a weak drafter / elite pilot scores near the middle.

3. **`Main Rating (50/50)` = `(Own-Team Elo + Mirror Elo) / 2` (`plan:44, 172`)**
   - **Measures:** Equal-weight arithmetic average of the two separately fitted, `gpt_oss_20b`-anchored Elo scales, with CIs from a lockstep bootstrap.
   - **Cannot measure:** (a) **A 50/50 split between drafting and battling.** Because `Own-Team` is roughly `Draft + Pilot` and `Mirror` is `Pilot`, `0.5 * (Draft + Pilot) + 0.5 * Pilot = 0.25 * Draft + 0.75 * Pilot`: **in-battle play drives ~75% of `Main Rating` and drafting ~25%**. (b) Win odds in any real game (averaging parameters from two separate logistic scales with different dispersions is not a generative BT parameter). (c) Bot/random comparison (`—` for bots).
   - **Reader misinterpretation:** *"Main Rating weights teambuilding 50% and battling 50%"* and *"Main Rating 1750 beats PokéChamp's Mirror Elo 1680"* (invalid cross-scale comparison whenever `gpt_oss_20b` has non-zero draft effect).

### Better scoring from the exact same Dual-Ladder games (Epoch-Verified safe)
- **Best fix (1-scale joint additive BT, ~25 lines in `rating.py`):** Fit one concave MAP Bradley-Terry model over *all* `own_team` and `mirror` games simultaneously, giving every contestant+bot a `Play` strength $\theta_i^{\text{play}}$ and every drafting model a `Draft` offset $\theta_i^{\text{draft}}$ ($\sum_{i \in \text{models}} \theta_i^{\text{draft}} = 0$):
  $$P(i \text{ with } d_1 \text{ beats } j \text{ with } d_2) = \sigma\big((\theta_i^{\text{play}} + \theta_{o(d_1)}^{\text{draft}}) - (\theta_j^{\text{play}} + \theta_{o(d_2)}^{\text{draft}})\big)$$
  In **every mirror game** ($o(d_1) = o(d_2)$), $\theta_{o(d)}^{\text{draft}}$ cancels algebraically (for both `Model vs. Bot` and `Model vs. Model`), identifying $\theta^{\text{play}}$ on one scale containing PokéChamp, Max Damage, and Chimps; in **own-team games**, total strength is $\theta_i^{\text{play}} + \theta_i^{\text{draft}}$, directly identifying **`Draft ΔElo` ($\theta_i^{\text{draft}}$)** with bootstrap CIs! Keep `Own-Team Elo` and `Mirror Elo` standalone fits in `/methods` (or secondary columns), and show `Play Elo`, `Draft ΔElo`, and `Total Own-Team Elo` (`Play + Draft`).
- **Minimum fix if keeping two separate BT fits:** Anchor **both** boards so the **mean of non-provisional models ranked on both boards = `1500`** (eliminating single-model `gpt_oss_20b` draft-luck shift and cutting anchor-estimation CI inflation in `rating.py:107`), label the headline *"Combined Elo (50% Own-Team / 50% Mirror)"* while stating in `/methods` that battling enters both halves (~75% weight), and rotate competitor drafts in half of bot mirrors so bots are not tested solely on each model's own archetype.

---

## 2. The New `c6` Drafting Prompt & Harness: Error-by-Error Audit

Checked against `src/rotomarena/teams/draft.py`, `draft_decisions.py`, `species_options.js`, `format_rules.js`, `repair_team.js`, `loader.py`, `llm/decisions.py`, `server/pokemon-showdown/dist/sim/teams.js`, and 6 recorded `c5` draft files (`nemotron_3_5_super_vl.json`, `clef.json`, `hy4_preview.json`, `gpt_6_luna_decisions.json`, `ling_3_0_tiny.json`, `minicpm5_2b.json`).

### Errors identified by the plan — would the `c6` changes catch them?

1. **Step-1 hidden Champions rules: 0 Megas picked or `"Mega <Species>"` picked (`plan:33, 126, 130`):**
   - *Verified in `c5`:* `CHAMPIONS_TEXT` (`draft.py:132-142`) rewrote Mega Evolution, Stat Points, and item pool only in `BUILD_PROMPT` (Step 2). `nemotron_3_5_super_vl.json:156` wondered if `Reg M-B` meant *"Mega Ban"*; `ling_3_0_tiny.json:187-249` picked `Mega Scizor`/`Mega Blastoise`, got `"not a legal Pokémon"`, and concluded *"Mega Pokémon are banned"*.
   - *Caught?* **Yes for base-species syntax and general Mega awareness in LLMs; NO for knowing *which* species Mega Evolve in Step 1.** Champions (`mod: 'champions'`) adds dozens of Legends: Z-A Mega Stones absent from Gen 6–7 (`Dragoninite`, `Clefablite`, `Chandelurite`, `Excadrite`, `Greninjite`, `Glimmoranite`, `Pyroarite`, `Froslassite`, etc.; seen in `nemotron_3_5_super_vl.json:48`, `clef.json:52`). Because `plan:130` prints Mega Stones/stats **only in Step 2** under already-picked species and `DRAFT_SYSTEM_PROMPT` (`draft.py:45`) prints `- Banned items: none`, models in Step 1 (both LLMs and `draft_decisions.py:101`) still pick 6 species blind to Champions' new Mega roster. Also add a specific `check_picks()` (`draft.py:208`) message when a pick starts with `"Mega "`.
2. **Step-2 Stat Points (`252/510` vs `32/66`) & missing Gen 9 items (`Choice Specs/Band`, `Boots`, `Rocky Helmet`, `Air Balloon`) (`plan:128, 130, 133d`):**
   - *Verified in `c5`:* `ling_3_0_tiny.json:93-98` drafted `Choice Specs` and `Rocky Helmet`; `hy4_preview.json:48,62` burned tokens confused by `32/66`.
   - *Caught?* **Yes** for `252` spreads and missing Gen 9 staples, **with two new traps uncovered below** (`Stat Points:` prefix and `EV Limit` clause text).
3. **Missing blank lines merging all 6 Pokémon into 1 set, missing `"Nature"` suffix, multiple `<team>` blocks (`plan:129, 133a-c`):**
   - *Verified in `c5`:* `minicpm5_2b.json:64-71, 196-203` omitted blank lines between Pokémon and wrote bare `Jolly`; `loader.py:156` and Showdown `Teams.import` merged all 6 into `"Alcremie has 24 moves"`, ending in 5 fallback Pokémon (`minicpm5_2b.json:140-144`).
   - *Caught?* **Blank-line merge: yes** (2-Pokémon example + pre-Showdown diagnostic, though auto-inserting `\n\n` before `<KnownPick> @` is even cleaner). **Bare nature words & multiple `<team>` blocks: NO as written** — see Uncovered Errors #1 and #2 below.
4. **Length cutoffs wiping `last` & burning attempts / empty `stop` glitches (`plan:35, 131-132`):**
   - *Verified in `c5`:* `hy4_preview.json:46-89` truncated at `8,192` tokens 3 times in a row; `draft.py:269, 332` overwrote `last` with `"(empty reply: cut off at the token budget)"`, hiding prior valid sets during retries (note: final repair on `draft.py:334` already scans `reversed(record["attempts"])`, so the bug is strictly in retry context `last` on `line 312`).
   - *Caught?* **Partially.** Preserving `last`, `16384` cap, and empty-`stop` retries help compliant APIs, **but** reduced-reasoning retry fails on `llama.cpp` (`client.py:272-279`, `local_servers.py:163`), `16384` output overflows `--ctx-size 16384` on local servers (`plan:194`), and Stage 1 (`picks`, `draft.py:286-296`) needs the same cutoff/empty-`stop` handling as Stage 2.
5. **`species_options.js:23-24` illegal-option leak (`plan:134`):**
   - *Caught?* **Yes** for single-ability/single-move Champions legality (e.g. `Battle Bond` under `Obtainable`), **provided** the dummy set passed to `validator.validateSet` uses legal Champions EVs (`<= 66`, level 50) and filters out unrelated placeholder errors as `format_rules.js:22-28` does.
6. **`repair_team.js:79-82, 130` Item Clause sequential mutation (`plan:135-136`):**
   - *Verified in source:* `usedItems` (`repair_team.js:34, 80, 130`) assigns `Leftovers` to an early broken slot and then strips valid `Leftovers` from a later slot.
   - *Caught?* **Yes for items, NO for the identical `used` (`baseSpecies`) bug in the same loop** (Uncovered Error #4).
7. **`draft_decisions.py` cross-species Mega Stones, `K=6` identical copies, alphabetical chunk bias (`plan:148-151`):**
   - *Verified in `c5`:* `clef.json:118, 184` equipped `Incineroar @ Pyroarite`, `Rotom-Wash @ Abomasite`, `Dragapult @ Dragoninite`; `gpt_6_luna_decisions.json:52, 118, 184` produced 3 byte-identical teams; `decisions.py:189-193` chunks unshuffled lists.
   - *Caught?* **Cross-species Mega Stones & chunk order: yes.** **Stochastic sampling (`plan:150`): introduces a severe new defect** (Uncovered Error #6).

### Drafting errors that stay uncovered in `c6`

1. **Dual-parser divergence (`loader.py:223-226` vs. Showdown `teams.js:358, 381`) silently zeroes EVs or crashes battles:**
   - `draft.py:117` validates raw text via Showdown `Teams.import`, while battles (`ladder.py:276`) re-parse via Python `parse_smogon_team()` (`loader.py:153`).
   - If a model writes `Nature: Jolly`, Showdown `teams.js:381` (`/^[A-Za-z]+ (N|n)ature/`) ignores it and returns **`problems == []` (`legal: True`)**, then `loader.py:223-224` (`"Nature" in line` -> `line.split()[0]`) packs `nature = "Nature:"`, causing `sim_driver.js:31` to **throw `Error: illegal team` and crash every battle**!
   - If a model writes `Stat Points: 32 Atk / 2 Def / 32 Spe` (echoing `plan:128`'s `CHAMPIONS STAT POINTS` header) or bare `Jolly`, Showdown `validate-team` **passes it with `0` problems**, silently leaving `0` EVs or neutral `Serious` nature; running diagnostics *"Before falling back to raw Showdown errors"* (`plan:133`) misses any silent Showdown no-op unless checks run **unconditionally** and validate `parse_smogon_team(team).to_showdown_packed()`.
2. **`_tag()` regex (`draft.py:187-189`) matches `<team>` mentioned inside `<thought>`:**
   - Verified in `minicpm5_2b.json:229-238` (`"team": "block and closed with"`) and `hy4_preview.json:75-83`: writing `<team>...</team>` inside `<thought>` prose hijacks `re.search`, and `plan:133a` (*"multiple `<team>` blocks"*) will falsely reject valid replies that mention `<team>` inside `<thought>`. Strip `<thought>...</thought>` before extracting `<pokemon>`/`<team>`.
3. **`format_rules.js:46` leaks `- EV Limit: Maximum total EVs on each pokemon` into `{clauses}`:**
   - Verified in `hy4_preview.json:48, 62, 75, 233`: models waste thousands of thinking tokens trying to reconcile Showdown's generic `EV Limit` description with `32/66` Stat Points. Exclude `EV Limit` in `format_rules.js:46`.
4. **`repair_team.js:109, 112, 129` sequential `used` (`baseSpecies`) mutation wipes valid later Pokémon:**
   - If Slot 1 is illegal and `fallbackSet()` (`repair_team.js:41-56`) picks `Goodra` (`minicpm5_2b.json:141`), a **valid** `Goodra` drafted by the model in Slot 4 fails `!used.has(species.baseSpecies)` (`line 112`) and gets replaced as a duplicate. Pre-populate `used` from all valid sets before repairing.
5. **`draft_decisions.py:129-143` asks `ability`, `item`, `nature`, and `evs` in parallel before moves, creating incoherent sets:**
   - Verified in `gpt_6_luna_decisions.json:52` (`Greninja @ Greninjite`, `32 SpA` EVs + **`Jolly` `-SpA` Nature** with `Ice Beam/Hydro Pump/Dark Pulse`) and `clef.json:52` (`Dragapult`, `32 SpA` EVs + **`Jolly` `-SpA` Nature**). Because `nature` and `evs` are queried simultaneously in one stateless batch (`draft_decisions.py:129-142`), mixed-capable species combine physical natures with special EVs. Query sequentially (`item -> ability -> moves -> evs + nature`).
6. **Stochastic sampling across 54 Choice calls (`plan:150`) sabotages calibrated decision models & breaks on `_chunks()` (`decisions.py:178-185`):**
   - Each team takes `6 + 6 * (4 + 4) = 54` Choice decisions. High-entropy calibrated models (`clef.json:16, 49`: top move `9–15%`, long tail over 60 weak moves) sampled 54 times will draw junk moves/natures on nearly every draft (`0.9^54 = 0.003`), while peaky models (`gpt_6_luna_decisions.json:16`: `100%` Pick 1, `99%` Pick 2) barely diversify; moreover `_chunks()` (`decisions.py:185`) only returns probabilities over chunk winners. Sample **only Stage-1 species cores** (low-temperature / Gumbel-top-k) and keep Stage-2 set construction deterministic argmax, plus make dex item tooltips mandatory so decision models stop equipping `Light Ball` on `Rotom-Wash`/`Tyranitar` (`clef.json:52`, `ling_3_0_tiny.json:129`).

---

## 3. Fairness & Auditor Review of Pre-Flight / Truncation Retry, Plus Budget & Wall-Clock Estimate

### 3A. Provider asymmetries & Epoch auditor objections (`Workstream 2.1:132,146` & `Workstream 2.3:198-200`)

1. **"Retry cut-off turns with less thinking" (`thinking_budget=1024 or reasoning="low"`, `plan:132, 146`) behaves differently on every backend:**
   - **Local `llama.cpp` (`client.py:272-279`, `local_servers.py:163-164`):** Per-request `thinking_budget` is **ignored** (`--reasoning-budget` is fixed at server startup). Sending `reasoning="low"` leaves `enable_thinking: True` (`client.py:276`), so Qwen/Ornith/Ling/Bonsai/MiniCPM templates run the **exact same full budget on Attempt 2** (`gpt-oss` is the sole local model reading `reasoning_effort`).
   - **OpenRouter integer `max_tokens` vs. string `effort` (`client.py:266`):** `thinking_budget=1024` is ignored by effort-only endpoints (`muse_spark_1_3`, `config.yaml:39-40`; `ling_3_1_flash`, `hy4_preview`, `mistral_large_4`, `config.yaml:564,634,727`) and collapsed `gemini_4_argon` thinking to `0–160` tokens (`config.yaml:141`), while `reasoning="low"` collapsed `claude_sonnet_5_5` to **0 thinking tokens** (`config.yaml:138`).
   - **Anthropic Batch temperature flip (`batch.py:55-58`):** Batched Claude runs at implied `temperature=1.0` when reasoning is enabled (`temperature` popped at `batch.py:58`), but flips to `temperature=0.2` if a retry sets `reasoning="off"` (`plan:132`).
   - **Direct `openai` style (`client.py:280`):** Drops `thinking_budget` completely.
   - **Auditor objection (Rubric 2.4 — perverse bonus-compute reward):** Under `thinking_budget: 8192` inside `max_output_tokens: 16384` (`plan:194`), a compliant endpoint stops thinking at `8,192` tokens on Attempt 1. A non-compliant upstream (`grok_4_7`, `minimax_m3`, unpinned DeepSeek; `plan:35`) thinks all **`16,384` tokens** (`finish_reason == "length"`) and is then rewarded with a **second `1,024`-thinking call (`17,408+` total reasoning tokens)** instead of forfeiting the turn!
2. **5-state pre-flight qualification (`plan:198-200`) has 4 fairness / statistical flaws:**
   - **Binomial error of `> 20%` (`>= 2/5`) truncation DNF gate:** At `N = 5`, a genuinely broken model with `30%` truncation passes **`52.8%`** of the time ($0.7^5 + 5(0.3)(0.7^4)$), while a healthy model with `10%` truncation on outlier prompts (`draft build` + `long late-game turn` are 2 of the 5 states!) has an **`8.1%+`** chance of false disqualification. An Epoch auditor will object to publicly labeling a model *"DNF (failed turn cap)"* on `2/5` calls (Epoch's own 20% rule requires `N >= 50–100`, `docs/epoch-benchmark-review-rubric.md:107`).
   - **Paid-only truncation gate (`plan:198`):** *"Before admitting any paid model to `c6`"* exempts local and `:free` models from the truncation gate — a clear 2.4 double standard.
   - **0% prefix-cache hit rate distorts `cost_per_game_usd`:** Real `battle_state: 3` games cache 70–90% of prompt prefixes across turns `2..14` (`prompts.py:512-517`, `client.py:69-92`). Five isolated states have **0% cache hits** (and Anthropic BYOK bills isolated `cache_write_tokens` at **1.25x**, `schemas.py:16`), over-projecting game cost for cache-reliant providers.
   - **Batch discount (`plan:200`):** Giving Anthropic/OpenAI a 50% Batch discount in the cost gate is acceptable for a solo maintainer budget *only* if framed strictly as *"maintainer out-of-pocket USD"*, never model token efficiency.

### 3B. Dollar & wall-clock estimate for `42 games + 6 drafts` across `20–25` models

**Assumptions (from `site/src/data/models.json`, `config.yaml`, `local_servers.py`, `batch.py`):**
- Concrete **24-model roster** (`12` `everyone` = `6` local [`gpt_oss_20b`, `bonsai_2_27b`, `ornith_1_5_35b_a3b`, `ling_3_0_tiny`, `drex_v1_5`, `laya`] + `2` `:free` LLMs + `4` API Decision models; `12` paid `neighbours` API LLMs = `6` cheap/mid `$0.006–$0.033/g` + `4` batched Sol/Claude `$0.04–$0.14/g` batched + `2` unbatched `$2/$10`-tier flagships like Gemini 4 Hydrogen/Neon at Argon's `$0.24/g` `c5` rate, `models.json:1056`, since Google Batch stalled 27h, `config.yaml:585`).
- Champions games average **`14.5` player turns** (`models.json`: 12–18.6 turns/game); `6` drafts (`12` Stage-1/2 calls + ~25% retries) cost **`~3` game-equivalents** per model (`45` game-eq total for a 42-game paid model).
- Total `c6` schedule: `198` (`everyone` own RR, 3g/pair) + `~210` (paid own: `108` bridge + `~102` neighbour) + `288` (bot mirrors) + `132` (`everyone` MvM mirrors) + `~48` (paid MvM mirrors) = **`~876` rated matches** (`~930` incl. check-run/voids).

**Dollar cost estimate:**
- **At `thinking_budget: 4096` (`c5` token profile):**
  - 6 local + 2 `:free` = `$0`; 4 API Decision (~65g+6d) = `~$0.80`; 6 cheap/mid paid (45g-eq × `$0.018` avg) = `~$4.90`; `claude_sonnet_5_5` + `claude_opus_5_5` batched (`$0.040` + `$0.138` × 45) = `~$8.00` (covered by Claude BYOK credit, `config.yaml:463`); 2 `gpt_6_1/6_2_sol` batched (`$0.046` × 45 × 2) = `~$4.15`; 2 unbatched `$0.24/g` flagships (Hydrogen + Neon × 45) = `~$21.60` (if +2 more unbatched `$0.25/g` models like `qwen3_8_max_prime`/`muse_wonder`/`grok_4_7`, add `+$22.50`); plus `$3` ablation + `$3` probes + `10%` retries/voids -> **`~$48–$75` out-of-pocket OpenRouter (`~$56–$85` incl. BYOK)**.
- **At `thinking_budget: 8192` (primary `plan:194`) or uncapped `16384` (fallback `plan:195`):**
  - Output tokens dominate billings (`$10/M` vs `$2/M` input): 8k budget raises thinking-heavy models by `~1.5x–1.9x` -> **`~$80–$135`**; uncapped `16384` fallback risks **`$130–$220+`**.

**Wall-clock hours estimate (the real hidden bottleneck):**
- **GPU stream (`_LocalGate` runs 1 local model at a time, `client.py:119-125`):**
  - `bonsai_2_27b` (`max_parallel_games: 1`, `45 tok/s`, `1,836` tok/turn in `models.json:107` -> `~50s/turn` at 4k, `~75s` at 8k) × `~60` games (`~950` serial turns) = **`13–20h`**.
  - `ornith_1_5_35b_a3b` forced to **`max_parallel_games: 1`** at `--ctx-size 16384` (`plan:194`, down from `2` in `config.yaml:411`! `2,252` tok/turn -> `~55–80s/turn` serial) × `~60` games = **`14–22h`**.
  - `gpt_oss_20b` (`~110` games incl. 36 bridge games, 4-lane batched) + `ling_3_0_tiny` (`~95` games incl. bridges, `2,412` tok/turn) + `drex_v1_5` + `laya` + **36 serial local drafts** (`cli.py:170` loops `for n in range(count)` serially!) = **`16–28h`**.
  - **GPU stream total:** **`~43–70h` at 4k (`~60–95h` at 8k)**.
- **Batch API stream (`batch.py:120`):** Each 14-turn game takes `14–16` sequential batch round-trips × `~8.5 min` = **`~2.1h/wave`**. Even with parallel waves, 6–10 sequential waves (bridges, bot mirrors, MvM mirrors, neighbour rounds) take **`~15–25h`** (longer if any batch hits multi-hour OpenRouter queue delay).

**Recommended tuning:**
1. **Lock `thinking_budget: 4096`** with **battle `max_output_tokens: 5120`** (leaving `1,024` tokens for `<notes>+<decision>`, keeping `local_llm.ctx: 12288` so `ornith_1_5_35b_a3b` retains `max_parallel_games: 2`!) and `draft_max_output_tokens: 10240`.
2. **Tune target to `36` games (`18 own + 18 mirror`, `provisional_own: 15`, `provisional_mirror: 12`):** `18` still divides `K = 6` drafts (`3` games/draft on each ladder) and `3`-game sets (`3` bridge sets + `3` neighbour sets), gives `~±80` Elo composite CI half-width (7.2x Epoch's `>= 5` floor), and cap `bonsai`/`ornith` MvM mirrors to `6` games instead of `22` RR games.
3. **Parallelize `teams draft` across `K = 6`** (`asyncio.gather` up to `slots`). Result: **`~$38–$58` out-of-pocket and `~24–34h` (one weekend)**.

---

## 4. Would `c6` Pass as Epoch `Verified` as Written? (Rubric v1 Item-by-Item)

### Section 1 — Reviewability
- **Verdict:** **`Full`** `[proceed to 2]`
- **Plan text earning it / gap:** Workstreams 1.1–1.2 (`plan:64-68, 100-111`) export full match logs, `seed`, `input_log`, per-turn tokens/finish/upstream/`served_model`, `outcomes.json`, `/methods` effective settings table, local GGUF manifest, and `scripts/verify_audit.py`. *Gap:* `draft.py:230-233` and `export/site.py:384-390` still omit `reasoning_tokens`, `upstream`, `served_model`, `reasoning_sent`, and `temperature_sent` on draft attempts (raw draft JSONs are in git, so Section 1 stays `Full`, but add them for parity).

### Section 2 — Scoring (Minimum Standard for `Verified`)
- **2.1 Scoring:** **`At Risk of Flag [Flawed]` as written** (`Pass` once fixed).
  - *Earned:* Step-1/2 Champions rules (`plan:126-130`), `species_options.js` validation (`plan:134`), `repair_team.js` `usedItems` fix (`plan:136`), `>10%` infra-void split (`plan:147`), draw = `0.5` (`plan:106`).
  - *Gap:* Setting `mirror_of` on both sides in `Model vs. Model` mirrors (`plan:166`) without rewriting `mirror_note()` (`prompts.py:390-391`) tells **both models** their LLM opponent is *"a scripted control bot, not a language model"*; `format_battle_state_3` (`prompts.py:520-531`) hides the 3 unbrought Pokémon's sets on Turn 1 (breaking open-team-sheet play); `MaxDamagePlayer` (`heuristic.py:13-66`) cannot Mega Evolve and uses unseeded random `teampreview`; PokéChamp (`opponent_model.py:28-43`) lacks the open-team-sheet info LLMs get; and `loader.py:223-225` vs `teams.js:358,381` silently zeroes `Stat Points:` EVs or crashes on `Nature: X`. Together these corrupt the Mirror half (`50%` of `Main Rating`, `>= 20%` threshold).
- **2.2 Benchmark Consistency:** **`Pass` (with code guard gap)**.
  - *Earned:* Deletes `overall`/`category` cross-version pooling (`plan:75-76`), archives `c5`/`s4` (`plan:89-91`), pins `showdown_commit` and exact key-set `same_rules()` (`plan:138-140`), isolates `relay` (`plan:142`).
  - *Gap:* `register()` (`rulesets.py:96`) still strips `PER_MODEL_RULES` after first run (the exact bug that left 3/4 `thinking_exceptions` out of `c5.json`, `plan:31`), and `load_drafts()` (`ladder.py:272, 300`) never checks `settings_current()` if a model's per-model rule changes after drafting. Freeze `PER_MODEL_RULES` inside `register()` for `c6`.
- **2.3 Elicitation:** **`Pass` (conditional on fixing local `--ctx-size`)**.
  - *Earned:* `/methods` defines single-call Showdown player-view without external calculators as the intended construct (`plan:103`), raises output cap, and tightens `max_autopilot` to `0.2` (`plan:147`).
  - *Gap:* `--ctx-size 16384` (`plan:194`) is smaller than `prompt (3k–6k) + max_output_tokens (16384)` on `llama.cpp`; retry-on-`length` is a no-op on `llama.cpp` (`client.py:272-279`); `N=5` `>20%` DNF gate (`plan:199`) has high false-DNF risk.
- **2.4 Bias in Evaluation Setup:** **`Pass` under Primary `plan:194` (if loose upstreams bounded); `Flag [Flawed]` under Fallback `plan:195`**.
  - *Earned:* Shared uniform `thinking_budget`, `provider_routing` pinning, and `/methods` realised `reasoning_tokens` audit (`plan:194, 196`).
  - *Gap:* **Fallback `plan:195` (`no thinking_budget, provider-default reasoning` inside `16384`) fails 2.4 outright**: in `c5`, provider-default reasoning gave `0` thinking tokens to Claude Sonnet (`config.yaml:138`), `27–314` to MiniMax Flash (`config.yaml:322`), `8,192` to local `llama.cpp` (`local_servers.py:163`), and `16,384` to verbose APIs. Even under Primary `plan:194`, `max_output_tokens: 16384` gives unpinnable first-party endpoints (`grok_4_7`, `minimax_m3`) `8,192` extra reasoning tokens over compliant endpoints, and the pre-flight truncation gate (`plan:198`) skips free/local models.

### Section 3 — Evaluation Quality (Caveats / Desirable Standards)
1. **Elicitation & resource adequacy:** **`Constraining`** — 4k/8k thinking cap, 3-turn/120-word `<notes>` memory (`direct_llm.py:175`), and no calculator tool; justified as construct on `/methods` (`plan:103`).
2. **Scaffold fairness:** **`Mix of model-specific and common scaffolds`** — `DirectLLMPlayer` vs. `DecisionPlayer`/`draft_decisions.py` (preset spreads, no `<notes>`, sequential Choice drafting, option chunking) plus scripted bots; mitigated by LLM-only BT refit (`plan:47, 173`).
3. **Contamination:** **`100% public rules/code; 0% static test items (dynamic opponent pairings + fresh `c6` drafts/seeds)`** (`plan:105`). *Caveat:* `c5` transcripts and `scripts/laya/` training code are public.
4. **Human completability:** **`Not established`** — intentionally deferred (`plan:223`), which Rubric v1 accepts cleanly over small ad-hoc samples.
5. **Score range:** **Empirical random floor on `Mirror Elo` (`Chimps at the Zoo`), heuristic (`Max Damage`), 1-ply search (`PokéChamp`), unbounded logistic ceiling.** *Gap:* `Own-Team` and `Main` have no empirical random floor (`—` for Chimps).
6. **Statistical adequacy:** **`>= 42 games + 6 drafts/model` (`>= 5` met)** (`plan:177-179, 203`). *Gaps:* Game-level parametric bootstrap (`rating.py:114-120`) ignores `K=6` draft clustering unless Dirichlet bootstrap is enabled unconditionally (`plan:222`), and single-model `gpt_oss_20b` anchoring inflates non-anchor CIs.
7. **Construct validity:** **`Partially measures stated capabilities`** as written (`Main 50/50` is ~75% piloting, `gpt_oss_20b` anchor confounds `Own - Mirror`, mirror prompt/bot flaws); **`Measures stated capabilities`** once fixed.

### Overall Verdict on `c6` as Written
**Not yet `Verified` as written — high risk of `Flawed` on 2.1 (`mirror_note` / incomplete open-team-sheet / `MaxDamage` missing Mega) and 2.4 (if `plan:195` fallback triggers or loose upstreams use `16k` output headroom for thinking), plus "interpreted as described" (`Main 50/50` and PokéChamp parity claims).** Fixing Findings 1–5 below before freezing `c6` brings it cleanly to **Epoch `Verified`**.

---

## Prioritized Findings (Most Important First)

### Finding 1: `mirror_note()` lies to models in `Model vs. Model` mirrors, `format_battle_state_3` drops unbrought sets on Turn 1, and `PokéChamp` plays closed-sheet
- **Plan section:** Workstream 2.2 item 2 & item 5 (`docs/plan-epoch-verified.md:43, 166, 185`)
- **Source:** `src/rotomarena/llm/prompts.py:385-392, 520-531, 605-618`, `src/rotomarena/agents/factory.py:325-329`, `src/rotomarena/agents/pokechamp.py:48-56`, `src/rotomarena/search/opponent_model.py:28-43`, `src/rotomarena/search/simulator.py:18-38, 117-122` (Basis: **Read in source**)
- **Issue:**
  1. `plan:166` sets `mirror_of` on both players whenever `match_kind == "mirror"`, including `Model vs. Model`, without changing `mirror_note()` (`prompts.py:390-391`), which injects: *"Your opponent is {opponent}, a scripted control bot, not a language model."* That actively misinforms both LLMs about their opponent and leaks the opponent's display name (breaking blind play).
  2. Even in `Model vs. Bot` mirrors, `format_battle_state_3()` (`prompts.py:520-523`) prints full sets (`_own_set_line`) **only for the 3 Pokémon the player brought**, while `OPPONENT'S TEAM AT TEAM PREVIEW` (`prompts.py:526-531`) reverts to stat ranges and possible abilities. Because turns are stateless and `notes[0]` from Team Preview ages out on Turn 4 (`notes_shown=3`), neither player can see the sets of the 3 unbrought Pokémon during battle — contradicting `plan:166` (*"identical open-team-sheet game"*).
  3. **Settling `plan:166`'s unverified note on PokéChamp:** Source inspection confirms `PokeChampPlayer` and `PokeChampSearchEngine` **never** read `mirror_of` or unrevealed opponent sets. At team preview (`pokechamp.py:53-54`) and in battle (`opponent_model.py:28-43`, `simulator.py:28-38`), PokéChamp assumes neutral ~84-EV opponent stats, ignores opponent items/Megas, and uses 80-BP STAB placeholders until moves are revealed (and once *any* single move is revealed on `opp_active`, `if opp_active.moves:` at `opponent_model.py:28` stops considering unrevealed STAB moves!). Thus LLMs get open-team-sheet information that PokéChamp lacks.
- **Fix:** Rewrite `mirror_note()` (`prompts.py:385-391`) to take `match_kind == "mirror"` (boolean, no opponent name, no *"scripted control bot"* claim) and print `_own_set_line(mon)` for all 6 shared team Pokémon under `OPPONENT'S TEAM AT TEAM PREVIEW` in `format_battle_state_3` (`prompts.py:524-531`). Disclose prominently beside `Mirror Elo` and the homepage headline (`plan:185`) that PokéChamp plays from standard unrevealed battle state rather than reading the open sheet (or pass known mirror sets into `PokéChamp` v5).

### Finding 2: `MaxDamagePlayer` cannot Mega Evolve or log deterministic `pick: 3` team preview, and `cli.py` invalidates the Section 5 `own_team` smoke test
- **Plan section:** Workstream 2.2 item 1 (`docs/plan-epoch-verified.md:161-163`) & Section 5 item 3 (`line 242`)
- **Source:** `src/rotomarena/agents/heuristic.py:13-66`, `src/rotomarena/agents/random.py:32-55`, `src/rotomarena/cli.py:434-446`, `server/pokemon-showdown/dist/sim/side.js:766-785` (Basis: **Read in source**)
- **Issue:**
  1. Contrary to `plan:162` (*"already wired"*), `MaxDamagePlayer._async_choose_move()` (`heuristic.py:51, 60`) checks `battle.can_tera` and never `battle.can_mega_evolve`, so **`Max Damage` can never Mega Evolve in Champions** (handicapping it on every Mega draft).
  2. Neither `MaxDamagePlayer` nor `HeuristicPlayer` implements `teampreview(battle)`. In `pick: 3`, `poke_env`'s unseeded `random_teampreview` sends `/team <6 random digits>` (truncated to 3 by Showdown `side.js:779`), leaving `self.brought` unset, recording **no team-preview breadcrumb**, and using unseeded global `random` (as `RandomBenchmarkPlayer` also does in `random.py:36, 49`).
  3. In Section 5 (`plan:242`), running `nemotron vs. heuristic (own_team)` hits `cli.py:444-445` (`second_team = teams.get(p2_cfg.name) or teams[p1_cfg.name]`): because `heuristic` has no draft, `cli.py` silently copies Nemotron's team onto `heuristic`, testing a mirror team under `own_team`!
- **Fix:** Update `MaxDamagePlayer` (`heuristic.py:42-60`) to evaluate `battle.can_mega_evolve` (`mega=True`), add deterministic greedy matchup `teampreview()` + telemetry breadcrumb (and seed `RandomBenchmarkPlayer`'s RNG per match), and give `c6-smoke` a second drafted free/bot team instead of `heuristic` without a draft.

### Finding 3: Tightening battle `max_output_tokens` to `thinking_budget + 1024` eliminates the loose-upstream 2.4 bias, fixes `--ctx-size` overflow, and lets you delete the flawed `line 195` fallback
- **Plan section:** Workstream 2.1 items 1 & 4 (`docs/plan-epoch-verified.md:132, 146`) & Workstream 2.3 items 1 & 2 (`lines 192-199`)
- **Source:** `src/rotomarena/llm/client.py:258-280`, `src/rotomarena/local_servers.py:150-165`, `src/rotomarena/llm/batch.py:55-58`, `config.yaml:125-149, 411` (Basis: **Read in source + inferred**)
- **Issue:**
  1. Battle answers (`<notes>` <= 60 words + 1 `<decision>` line, `prompts.py:699-708`) require `< 200` visible tokens, yet `plan:194` sets `max_output_tokens: 16384` for an `8192` (or `4096`) thinking budget. That `8,192–12,288` unused headroom gives non-compliant OpenRouter upstreams (`grok_4_7`, `minimax_m3`) 2x–4x extra hidden thinking tokens + a retry bonus, AND causes `prompt (3k–6k) + 16384` to exceed `llama.cpp` `--ctx-size 16384` (`plan:194`), while forcing `ornith_1_5_35b_a3b` down to `max_parallel_games: 1`.
  2. Fallback `plan:195` (`no thinking_budget, provider-default reasoning` inside `16384`) recreates `c5`'s worst 2.4 setup bias (`0` tokens on Sonnet effort/default vs. `8,192` local vs. `16,384` verbose APIs).
  3. Retry-on-`length` (`thinking_budget=1024 or reasoning="low"`, `plan:132, 146`) does nothing on `llama.cpp` (`client.py:272-279`), where only `reasoning="off"` stops thinking on Qwen-family templates.
- **Fix:** Drop the `line 195` fallback completely. Set `thinking_budget: 4096`, **battle `max_output_tokens: 5120`** (`4096` thinking + `1024` answer headroom, hard-capping non-compliant upstreams within 25% of budget and keeping `local_llm.ctx: 12288` with `ornith` at `max_parallel_games: 2`), and `draft_max_output_tokens: 10240` (with local draft `--ctx 16384` at `slots: 1–2`). On Attempt 2 after `finish_reason == "length"`, send `reasoning="off"` for `llama.cpp` (`enable_thinking=False`) and provider-tested minimal thinking (`thinking_budget=1024` or `effort="low"` per family), keeping `temperature` fixed across attempts (`batch.py:55-58`). Replace the paid-only `N=5` `>20%` DNF gate (`plan:198-199`) with the `ladder.ceiling: {c6: 6}` check run (`~85` turns/model, applied identically to local, `:free`, and paid entrants).

### Finding 4: Draft rotation (`Workstream 2.4`) neither distributes `K = 6` drafts evenly nor covers all drafts in mirrors
- **Plan section:** Workstream 2.4 item 1 (`docs/plan-epoch-verified.md:210-217`)
- **Source:** `src/rotomarena/ladder.py:269-293, 428-465`, `src/rotomarena/matchmaker/runner.py:55-58, 199-207` (Basis: **Read in source + mathematical verification**)
- **Issue:**
  1. In `idx_a = (pair_hash(a, b, match_kind) + game) % 6` (`plan:213`), summing 8 pseudorandom length-3 arcs (`3` bridges + `5` neighbour sets = `24` games) does **not** visit drafts `1..6` equally (`4` each); random pair hashes yield skewed counts like `[1, 2, 4, 5, 6, 6]`. Moreover, `game // 6 == 0` for all `game in 0..5`, so `idx_b - idx_a (mod 6)` never changes within 3-game sets or 6-game `neighbour_repeats: 2` pairs, and `1/6` of pairs collide on exact diagonal `(i, i)`.
  2. In mirrors (`plan:179, 216`), playing `(g % 6)` against `Max Damage` (`3` games -> drafts `0, 1, 2`) and `Chimps` (`3` games -> drafts `0, 1, 2`) leaves **drafts `3, 4, 5` with zero games against Max Damage and Chimps**. In 2-game MvM mirrors (`g = 0, 1`), `team_owner = a if g % 2 == 0 else b` neither specifies which of `a`'s/`b`'s 6 drafts is used (if `g % 6`, drafts `2..5` never play MvM mirrors!) nor decouples `team_owner` from `b_challenges = (g % 2 == 1)` (`runner.py:57`), so `team_owner` is always `p1`.
- **Fix:** Track per-model draft usage (or stride each model's own-team set index by `3 * set_num % 6` so consecutive 3-game sets alternate `{0,1,2}` and `{3,4,5}` = exact `3` games/draft at `18` games or `4` at `24`), cyclically shift `b`'s within-set order by `(pair_hash(a, b) % 2) + 1` in `{1, 2}` so `(i, i)` is impossible on 3-game sets, assign drafts `0, 1, 2` vs. `Max Damage` and `3, 4, 5` vs. `Chimps`, and pick each model's least-mirrored draft in MvM mirrors.

### Finding 5: Dual-ladder scheduler gaps in `ladder.py` — shared game cap, parallel wave-batching vs. interleaving contradiction, and 1-turn `>10%` infra-void trigger
- **Plan section:** Workstream 2.1 item 4 (`line 147`), Workstream 2.2 items 3–4 (`lines 168-180`), Workstream 2.3 item 2 (`line 200`)
- **Source:** `src/rotomarena/ladder.py:202-216, 225-267, 422-478`, `src/rotomarena/config.py:268-286, 402-405` (Basis: **Read in source + inferred**)
- **Issue:**
  1. `AgentConfig.cap()` and `games_played()` (`ladder.py:225-266`) enforce a single version-wide game counter that includes auto-voided games. Without separate `own_team` and `mirror` caps (and explicit `provisional_own` / `provisional_mirror` numbers, missing from `plan:184`), neighbour pull-ins or 1–2 auto-voided games will starve one ladder below provisional.
  2. `plan:177` specifies *"interleaved `neighbours()` sets (one set per model round-robin)"* while `plan:200` specifies *"launch 3 neighbour sets in parallel per wave"* (`9` of `15` post-bridge games chosen at once from a noisy 9-game bridge rating!). Those conflict: launching 3 sets *of the same model* at once ruins adaptive neighbour matching.
  3. Champions `3v3` games often end in `7–9` non-forced turns (`models.json`). Under `> 10%` infra failures (`plan:147`), a **single** failed turn (`1/9 = 11.1%`) voids the whole match, and two such games trigger `check_halt()` (`ladder.py:211-216`).
- **Fix:** Split `max_games` into `own_games` and `mirror_games` (counting **rated** games toward placement targets while keeping a dollar/total-call circuit breaker), interleave **1 set per model across multiple models concurrently per wave** (giving `BatchQueue` 12+ parallel games without stale pairings), and void on infra errors only when **`infra_turns >= 2 and infra_rate > 0.10`**.

### Finding 6: Unvalidated parser discrepancies (`loader.py` vs. Showdown `Teams.import`), `_tag()` `<thought>` collision, and `repair_team.js` `usedSpecies` bug
- **Plan section:** Workstream 2.1 items 1–2 (`docs/plan-epoch-verified.md:128-136`)
- **Source:** `src/rotomarena/teams/loader.py:153-265`, `src/rotomarena/teams/draft.py:115-122, 187-189`, `src/rotomarena/teams/repair_team.js:109-131`, `server/pokemon-showdown/dist/sim/teams.js:358-387` (Basis: **Read in source**, verified against `minicpm5_2b.json:64, 141, 232`)
- **Issue:** As detailed in Section 2 above: (a) `Nature: Jolly` passes `validate_team` and crashes `sim_driver.js:31` via `loader.py:223-224`, while `Stat Points: ...` passes both with silent `0` EVs; (b) `_tag()` (`draft.py:188`) grabs `<team>` inside `<thought>` prose; (c) `repair_team.js:112` sequentially mutates `used` (`baseSpecies`) and overwrites valid later picks; (d) `format_rules.js:46` emits `- EV Limit: Maximum total EVs on each pokemon`.
- **Fix:** Strip `<thought>...</thought>` before `_tag()`; normalize or reject unrecognized lines (`Nature:`, `Stat Points:`, bare natures, `0` total EVs) **unconditionally before calling `validate_team`** and validate the **packed output** of `parse_smogon_team()`; pre-populate `used` alongside `usedItems` in `repair_team.js`; filter `EV Limit` in `format_rules.js:46`.

### Finding 7: `scripts/laya/draft_ladder.py` does not measure CI widening, and combining Dirichlet weights with `rating.py`'s parametric bootstrap double-counts game variance
- **Plan section:** Workstream 2.2 item 3 (`line 172`), Workstream 2.4 item 2 (`lines 219-222`), Section 5 item 1 (`line 232`)
- **Source:** `scripts/laya/draft_ladder.py:42-112`, `src/rotomarena/rating.py:112-125` (Basis: **Read in source + statistical inference**)
- **Issue:** **Settling `plan:219, 232`:** `draft_ladder.py` computes within-model Pearson `r` and pair concordance against `data/laya/team_ratings.json` — it contains **no Bradley-Terry refit or CI comparison**, and drops mismatches (`line 66`). Furthermore, `rating.py:118` currently uses a **parametric** bootstrap (`rng.random(len(rated)) < win_prob`); if `Own-Team` is "upgraded" by applying Dirichlet cluster weights on top of simulated Bernoulli redraws, game noise is counted twice, whereas parametric redraws ignore between-draft variance altogether.
- **Fix:** Enable Rubin's Dirichlet cluster bootstrap unconditionally for `own_team_ratings` by resampling **observed** outcomes with `Gamma(1, 1)` weights per `(model, draft_index)` (with `prior_draws = 1.0` keeping extreme draws finite, scaled by $\sqrt{K/(K-1)}$ for $K=6$), paired in lockstep with `mirror_ratings` replicates.

### Finding 8: Provenance & reproducibility gaps in `register()`, `draft.py`, `speed_line()`, and shallow `git clone`
- **Plan section:** Workstream 1.1 (`lines 64-67`), Workstream 2.1 items 3–4 (`lines 138-145`)
- **Source:** `src/rotomarena/rulesets.py:64, 76-101`, `src/rotomarena/teams/draft.py:230-233, 378`, `src/rotomarena/export/site.py:384-390`, `src/rotomarena/llm/prompts.py:52-74`, `src/rotomarena/server/manager.py:137-148` (Basis: **Read in source**)
- **Issue:**
  1. `register()` (`rulesets.py:96`) strips `PER_MODEL_RULES` on subsequent runs so changes to `thinking_exceptions`/`provider_routing`/`batch` never update `data/rulesets/c6.json`, and `load_drafts()` (`ladder.py:272, 300`) never checks whether a model's draft was built under current `PER_MODEL_RULES`.
  2. `_attempt_record()` (`draft.py:230-233`) and `draft_rows()` (`site.py:384-390`) omit `reasoning_tokens`, `upstream`, `served_model`, `reasoning_sent`, and `temperature_sent`.
  3. `manager.py:141` runs `git clone --depth 1`, which cannot check out a pinned historical `showdown_commit` SHA (`plan:138`) once upstream advances; `data/dex/champions.json` (`scripts/dump_dex_text.js`) must also be regenerated from that exact SHA.
  4. `speed_line()` is at `prompts.py:52-74` (not `549-573` as cited on `plan:144`); rather than deleting speed comparisons completely, qualify the line explicitly (*"before unrevealed items/abilities such as Choice Scarf or Swift Swim"*).
- **Fix:** Freeze `PER_MODEL_RULES` inside `c6.json` (any change bumps version or forces re-draft + `c6.json` audit entry), log full LLM provenance on draft attempts, fetch `--depth 1 origin <SHA>` in `manager.py:141` + pin `dex_text` to it, and qualify rather than delete `speed_line()`.

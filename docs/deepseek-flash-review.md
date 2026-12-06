Round one, 2026-12-01

## 1. c6's elicitation policy repeats the c5 failure it is supposed to fix

**Section 2.1.** The plan proposes `reasoning: "medium"`, `thinking_budget: null`, and a 16,384-token total cap for every model, with a "deterministic provider-translation rule" that gives budget-only APIs 8,192 tokens. That is not a uniform unit. "Medium" is defined by each provider; c5's amendment moved away from effort precisely because providers read it differently ("Sonnet thought 0 tokens, some spiralled to the cap", `config.yaml:125-128`). The raw logs (finding 9) show no endpoint enforces a token budget exactly; a larger total cap only prevents truncation, it does not equalise thinking. The proposed translation table is also not supported by the code: every OpenRouter model shares `api_style: "openrouter"` and `_reasoning_kwargs()` sends either `reasoning.max_tokens` or `reasoning.effort`, never both (`src/rotomarena/llm/client.py:258-280`). A budget-only exception is necessarily a per-model override, which is the thing the plan says it wants to avoid.

**Source:** `config.yaml:125-129`, `src/rotomarena/llm/client.py:258-280`, `src/rotomarena/config.py:406-413` (read in source). The "medium is not a unit" conclusion is inferred from those mechanics.

**What to do instead:** keep a uniform token budget (say 8,192) and a separate total cap (say 16,384), route each model only to providers that honour `reasoning.max_tokens` (the existing `provider_routing`, `config.py:165-169`), and record the realised `reasoning_tokens` per turn. Exclude or flag models whose realised budget deviates beyond a stated tolerance. For Claude, a native Anthropic `thinking.budget_tokens` path is more defensible than sending `effort: medium` through OpenRouter. Also resolve the temperature conflict: Anthropic thinking requires temperature 1, and `batch.py:55-58` already drops temperature for Claude; the plan's "standardise temperature 0.2" would either stop Claude thinking or require another exception. The plan's "3-turn scratch check" is also too small to estimate a heavy-tailed reasoning distribution: grok's 16,441-token turn and qwen's 16,384-token turn are rare events that three turns can easily miss.

## 2. The rubric severity map is wrong: most of Track 1 is not a Section 2 failure

**Sections 1.2, 1.3, 1.4.** The table is headed "Measured defects in c5 that would likely trigger a Flawed verdict today", but D4 (reporting accuracy), D5 (stale docs), D6a/D6c (construct validity) and D7 (statistical adequacy) are not Section 2 failures. The rubric puts construct validity and statistical adequacy in Section 3, which is "not necessarily disqualifying" (`docs/epoch-benchmark-review-rubric.md:85-97`); D4/D5 are reviewability/transparency, and Section 1 can be Partial and still proceed to Section 2. The plausible Section 2 failures are D1 (2.4 setup bias and 2.2), D2 (2.2 consistency), D3 (2.3/2.4 elicitation) and D6b (2.4/2.1 construct mismatch). The plan spends most of Track 1's effort on caveat-level items and under-weights the scoring/consistency questions.

**Source:** `docs/epoch-benchmark-review-rubric.md:48-81` and `:85-97` (read in source). The mapping of each defect to a rubric line is inferred.

**Consequence:** label every finding "Flawed risk" or "Section 3 caveat" and reorder Track 1 accordingly. D4/D5 are still worth doing because they are cheap and improve reviewability, but they should not drive the c5 cleanup, and D6c/D7 should be c6 work. The plan also never applies the rubric's actual thresholds: 2.1's 20%-of-score test, 2.2's "any incomparable results" test (no 20% floor), and 2.4's "material model-specific advantage" test. D2's 32 tagged games are 2.1% of c5's 1,506 rated games, but finding 3 shows the old-rule exposure is larger (about 6%); D2 is a 2.2 question, not a 2.1 one; D1 is a 2.4 question because it gives one model a different harness. State which test each defect fails.

## 3. D2 fixes only the 32 tagged games; the other pre-amendment c5 games remain rated under the old rule

**Sections 1.1, 1.2 (D2).** The plan treats the 32 `superseded:medium-effort:*` games as the whole c5 consistency defect. The amendment changed the version-level rule: before 2026-10-13 17:13 UTC (14:13 local, the timezone of the match ids), matches record `reasoning: "medium"` and `thinking_budget: null` (for example `match_20261013_020159_GPT-OSS 20B_vs_Solar Decide_g1`); after, `thinking_budget: 4096`. There are 148 c5 matches before the amendment, but only 32 carry the tag. The other 116 are not tagged; 91 of them pass the hand-void/autopilot filter, and the plan accounts for none of them. They are not retired by either check because `same_rules()` only compares keys present in the recorded game (`src/rotomarena/rulesets.py:104-107`) and `settings_current()` only checks per-model rules (`:76-82`), so the version-level `thinking_budget` change is invisible to both. That is about 6% of c5's 1,506 rated games; the 32 tagged games are only 2.1%. Voiding only the 32 tagged games leaves the rest of the old-rule games on the leaderboard, and the plan's acceptance "0 rated c5 matches carry superseded tags" can pass while the inconsistency remains.

**Source:** counted from `runs/*/breadcrumbs.json` match ids and `ruleset` snapshots (read in source/counted); `src/rotomarena/rulesets.py:76-82`, `:104-107`; the c5 amendment in `data/rulesets/c5.json:54-62` (read in source). The 91 figure is an upper bound: it excludes hand-voided and autopilot-voided matches but not the per-model `settings_current` exclusions.

**Consequence:** either exclude every pre-amendment c5 game (148, not 32), or justify with measured realised reasoning tokens that the untagged pre-amendment games are behaviourally equivalent to the post-amendment rule. The plan's own D3 evidence suggests they are not, because effort-medium and budget-4096 produced different token distributions. The former is cleaner and makes c5's rated set genuinely homogeneous; the latter needs a per-model equivalence table. As written, D2 is incomplete.

## 4. Q1 is left open, and the cleaner answer is "minimal c5 hygiene, c6 as the headline"

**Sections 2, 6 (Q1).** The plan asks whether to ship Track 1 on c5 first or archive c5 and go to c6, but never decides. The findings above point to a simpler split than the document's: do the c5 items that are cheap and rubric-critical (unrate the relay games, exclude the pre-amendment games rather than only the 32 tagged, resolve Argon explicitly, fix `paper.mdx`/`faq.astro`/`changelog.mdx`/`README.md`, board-scope the exported stats), but do not re-architect c5's rating (mirror-control exclusion, cluster bootstrap, provisional table) for a version that c6 will replace. Those are c6 design changes, and finding 6 shows that the c5 re-fit collapses the sample for four models anyway. If c5 remains live for months, disclose the mirror-control share and add an own-team-only sensitivity board; do not silently re-fit the headline. Keep c5 visible as a transition/archived board with its known limitations, and make c6 the headline as soon as it has enough games. "Preserve 1,450+ valid games" is not by itself a reason to keep a version whose construct is being changed under it; a clean c6 is easier to defend to Epoch than a surgically re-scored c5.

**Source:** the plan's Track 1/Track 2 split and Q1 (read from the document); `docs/epoch-benchmark-review-rubric.md:61-65` and `:85-97` (read in source). The recommendation is inferred.

## 5. The c6 draft schedule cannot produce the claimed team pairings

**Section 2.3, D7.** The plan says more drafts increase "unique opponent team-pairings from `3 × 3 = 9` to `5 × 5 = 25`". That is not what the code does. `set_teams()` gives both players the same `game` index: `return own_team(agent_a, app_cfg, game), own_team(agent_b, app_cfg, game)` (`src/rotomarena/ladder.py:292`), and `play_set()` passes the same `game` to both (`ladder.py:645-647`). `playable_team()` takes `index % len(records)` (`src/rotomarena/teams/draft.py:344-348`). With `games_per_set: 4` (`config.yaml:263`) and 3 drafts, the pairings are (0,0), (1,1), (2,2), (0,0): three unique pairings, not nine. With 5 drafts and 4 games, there are four unique pairings, not twenty-five; draft 4 is unused in every set (and with 3 drafts, draft 0 is the one double-weighted).

**Source:** `src/rotomarena/ladder.py:292`, `:645-647`; `src/rotomarena/teams/draft.py:344-348`; `config.yaml:263` (read in source).

**Consequence:** the "dramatically cuts teambuilding-sample noise" claim is unsupported, and the cluster bootstrap's clusters are unbalanced (draft 0 has twice the games). If c6 wants a cross, it needs `draft_a = game % K`, `draft_b = (game // K) % K` (or independent randomisation) and enough games per set; otherwise keep K small and describe the design honestly as a diagonal, not a cross product. The plan's `provisional_games: 25` is also not divisible by `games_per_set: 4`.

## 6. Track 1.1 plus Track 1.3 leaves four named models with zero own-team games

**Sections 1.1, 1.3, 6 (Q6).** The plan's Q6 says that after voiding the 32 superseded games, `qwen3_8_max_prime` has 3 games, `grok_4_7` 6 and `deepseek_v4_pro` 6. Those are raw game counts. Of the 32 tagged games, 9 are control games (3 `qwen3_8_27b`, 3 `nemotron_3_ultra`, 3 `qwen3_8_max_prime`), so the own-team effect of voiding is 23 games, not 32. Once Track 1.3 also excludes mirror-control games, the same models have no own-team games at all:

- `grok_4_7`: 9 rated, 6 vs controls, 3 own-team, all 3 superseded -> 0.
- `deepseek_v4_pro`: 9 rated, 6 vs controls, 3 own-team, all 3 superseded -> 0.
- `qwen3_8_max_prime`: 9 rated, 6 vs controls, 3 own-team, all 3 superseded -> 0.
- `nemotron_3_ultra`: 5 rated, 3 vs controls, 2 own-team, both superseded -> 0.
- `ling_3_1_flash`: 7 rated, 4 vs controls, 3 own-team, none superseded -> 3.

**Source:** counted from `runs/*/breadcrumbs.json` tags and players, and `site/src/data/models.json` c5 board counts (read in source/counted). The per-model control/own split is inferred from the player config ids in those matches.

**Consequence:** Q6's choice "keep their games in the BT graph" is impossible for four of the five; they have no own-team games. The plan must choose: keep a separate play-only rating that includes mirror controls, accept these models as unranked, or schedule more own-team games (which costs money and may be impossible for deprecated models). The document currently assumes a dataset that its own filters remove.

## 7. The `control_team` and `temperature` changes will break the existing c5 record

**Sections 2.1, 2.2.** `current_rules()` hard-codes `rules["control_team"] = "opponent's"` (`src/rotomarena/rulesets.py:49`), and `data/rulesets/c5.json:50` stores that exact value. The plan proposes `control_team: Literal["opponent", "fixed_reference"] = "opponent"` and fingerprinting it. With a default of `"opponent"`, `register()` sees `control_team` changed for c5 and raises `RulesChanged` (`rulesets.py:85-101`); if the stored rules are then regenerated with the new value, `same_rules()` compares the recorded `"opponent's"` with the stored `"opponent"` and excludes every c5 game (`rulesets.py:104-107`). Either way, the plan's "without breaking existing stored c1-c5 ruleset checks" is not achievable as written. Use `"opponent's"` as the literal/default, or add a backward-compatible alias and only set `"fixed_reference"` for c6.

The same problem applies to adding `temperature` to `current_rules()`: `register()` compares stored and current version rules and will raise `RulesChanged` for c1-c5 because the new key is absent from the stored files. `same_rules()` is more forgiving (it iterates recorded keys), but `register()` is not. Add new rules only to c6, or record an amendment that rewrites the stored rules for existing versions; do not add a global `current_rules()` key and expect old versions to pass.

**Source:** `src/rotomarena/rulesets.py:32-53`, `:85-107`; `data/rulesets/c5.json:50` (read in source).

## 8. Argon's withdrawal is over-correction and contradicts the record

**Section 1.1.** The config comment for `gemini_4_argon` says "its 18 played stand" and explains that its remaining games are relayed because Google's batches took a day (`config.yaml:588-596`). The plan instead voids all 14 API matches and calls the model "recently abandoned by Google"; that deprecation is not verifiable from the repo, where the entry is still present and only capped. The 14 API matches include five own-team wins (3 vs GPT-OSS 20B, 2 vs Gemini 3.8 Flash; three of the five are pre-amendment, so the stricter D2 exclusion in finding 3 would leave two). Even two to five own-team games are a weak but rateable provisional record; it is not "impossible to meaningfully rate". There is a real trade-off: if zero non-4096 exceptions is the priority, removing the exception and unrating all Argon games is defensible, because `settings_current()` will retire them; if preserving evidence is the priority, keep the exception and the own-team games as a flagged exception. The plan should state which trade-off it is taking and show the before/after rating, not assert that the API games cannot be rated. If Google deprecated the model, `active: false` is enough; historical games do not need to be voided.

The alternative "move its runs to `runs/withdrawn/gemini_4_argon_c5/`" is worse for auditability: `load_matches()` only globs `runs/*/breadcrumbs.json` (`src/rotomarena/results.py:32`), so moved games disappear from `site/src/data/` and the public record. The `laya_rotomarena` precedent is a model withdrawn before official play (`config.yaml:863-869`), not a way to handle games that were officially played.

**Source:** `config.yaml:588-596`, `:863-869`; `src/rotomarena/results.py:28-42`; `site/src/data/models.json` Argon c5 record (read in source). Removing `gemini_4_argon: "high"` from `thinking_exceptions` already makes its games non-current through `settings_current()` (`rulesets.py:76-82`), so the extra `voided` labels are a second, redundant mechanism; choose one and state why.

## 9. D3's "strict endpoints clamp at 4k" is contradicted by the raw logs

**Section 1.2, D3.** The plan says `nemotron_3_5_super_vl` maxes at 4,095, `qwen3_8_flash` at 4,096 and `solar_pro_4` at 4,097. The raw `reasoning_tokens` in `runs/*/breadcrumbs.json` do not support that:

- `qwen3_8_flash`: 16,384 at `match_20261013_053856_Qwen3_8 Flash_vs_GPT-OSS 20B_g1`, turns 3, 4, 5, 11, 13, 15, with `finish_reason: "length"` (and 5,618 in a post-exception rated game).
- `nemotron_3_5_super_vl`: max 8,190.
- `solar_pro_4`: max 13,770.
- `minimax_m3`: max 17,506 (the plan says 7,803).

The plan's figures may be a filtered subset (rated games, post-amendment, single-attempt), but it never states the filter. For an audit document, that is a reproducibility defect. The direction of the claim (providers do not enforce the budget uniformly) is supported; the "strict endpoints hard-clamp at 4k" claim is not, and it is the premise for c6's 16k cap. The correct conclusion is that no endpoint enforces the budget exactly, which argues for provider routing and a realised-budget check, not a larger ceiling.

**Source:** `runs/*/breadcrumbs.json` `llm_metrics.reasoning_tokens` (read in source/counted); the plan's D3 text (read from the document).

**Related scoring gap (D3c).** The plan calls `ling_3_1_flash` "left crippled" at 26% cutoffs/autopilot but leaves it rated, and it leaves `max_autopilot: 0.5` unchanged (`config.yaml:269`). `autopilot_rate` is the share of turns the fallback played (`src/rotomarena/results.py:50-56`); a game with 49% fallback turns is still rated. If 26% is crippled, the 50% threshold is too lax; either lower it and void the affected games, or state why a quarter-default game still measures the model. The plan's excluded/DNF table should show the autopilot rate for every excluded model, not only the ones that hit 8,192.

## 10. The `void_reason` guardrail conflates "not official" with "void" and does not control caps

**Section 1.1.** The plan proposes making `void_reason()` treat any `relay:` or `superseded:` tag as unrated. `check_halt()` calls `void_reason()` on the last two games and raises `ModelUnavailable`/`RunHalted` when both are void (`src/rotomarena/ladder.py:202-216`); a relay run that plays two relay games in a row would therefore halt. Meanwhile `games_played()` counts any match that is not `m.voided` and whose settings are current (`ladder.py:225-231`); it never calls `void_reason()`, so tag-excluded relay/superseded games still consume caps and the `ladder.ceiling`. The plan's guardrail therefore does not do what it says.

**Source:** `src/rotomarena/results.py:59-74`, `:88-89`; `src/rotomarena/ladder.py:202-216`, `:225-231`, `:633-635` (read in source).

**Consequence:** introduce one `is_rated(match, app_cfg)` (or `rated_reason`) predicate and use it in `rated_outcomes()`, `games_played()`, `check_halt()`, `match_record()` and the export. Choose one source of truth: either the tag excludes the game (no file edits, no `void_superseded.py`) or `voided` does (script edits, tag is historical). Doing both creates two records that can disagree. The no-relay constraint also has a command-level consequence the plan does not draw: `ladder relay` should write to a non-official path or set an explicit non-official flag, rather than relying on a rating-time filter that still lets relayed games consume caps and trigger halts.

## 11. `provisional_games` and `precision` are global, not per-version

**Section 2.3.** The plan sets c6's `provisional_games: 24` (or 25) and `precision: 120.0` as if they were version settings. They are fields of the single `LadderConfig` (`src/rotomarena/config.py:269-283`); `_board_rating()` uses the same threshold for every board (`src/rotomarena/export/site.py:404`), and `neighbours()` uses the same precision for every version (`src/rotomarena/ladder.py:441`). Raising them for c6 also changes c5's provisional flags and the stop condition for c5's neighbours-paired `qwen3_8_27b`.

**Source:** `src/rotomarena/config.py:269-283`, `src/rotomarena/export/site.py:404`, `src/rotomarena/ladder.py:441` (read in source).

**Consequence:** add per-version fields (the existing `ladder.ceiling` is already a per-version dict, `config.py:277-282`), or accept and document the cross-version change. The plan's "c6" language implies a scope the code does not have. Also note that `provisional` is computed from `rating.games` (`export/site.py:404`), not from `games_played()`; `games_played()` is the cap counter (`ladder.py:225-231`). If the BT is fit on own-team outcomes only, `rating.games` will count own-team games automatically, and `games_played()` should keep counting control games because they cost money. Do not change `games_played()` to the ranking threshold.

## 12. Track 1.3 changes c5's scoring/aggregation without a version bump

**Section 1.3.** Excluding mirror-control games from the Bradley-Terry fit changes the set of outcomes used to compute the published c5 ratings. That is a scoring/aggregation change, not "pure data hygiene" as Track 1 describes itself. The rubric's 2.2 example includes "Scorer ... changed without a version bump" (`docs/epoch-benchmark-review-rubric.md:61-65`). The plan voids games for the c5 thinking-budget amendment but then changes the rating rule for the remaining games and still calls the board c5. It will move ratings, especially for the five low-game models in finding 6, and the old and new c5 boards are not comparable.

**Source:** `docs/epoch-benchmark-review-rubric.md:61-65`; `src/rotomarena/rating.py`; `src/rotomarena/ladder.py:118-125` (read in source; the 2.2 application is inferred).

**Consequence:** either keep c5's original all-games BT and publish the own-team fit as a separate sensitivity board, or record a rating-method amendment with a before/after table, or defer the re-fit to c6. Do not present the change as a correction that leaves the version untouched. At the code level, `LadderState.outcomes` feeds `compute_ratings`, `games_between`, `_head_to_head` and `fill_pairs` (`ladder.py:118-125`; `export/site.py:408-421`); the plan needs a separate `own_team_outcomes` for the BT while `outcomes` stays all-rated for scheduling, or placement/fill will lose the control games. The plan says "split" but does not name the field or update these consumers.

## 13. The c6 local-model context and repro flags are wrong

**Sections 2.1, 1.4, 6 (Q5).** c5's `local_llm.ctx` is 12,288 tokens per slot (`config.yaml:278`); the repo's wrapper passes `--ctx` and `--slots`, not the plan's `--ctx-size`/`--parallel` (`src/rotomarena/local_servers.py:149-164`). The plan's script is described as "stock llama-server" flags, which may be a different binary from the wrapper; it must say which one it drives, because an auditor following it will not reproduce the arena setup if the wrapper is expected. More importantly, c6's 16,384-token output plus a ~6k prompt does not fit in a 12,288-token context; the plan's "inside `--ctx-size 24576`" would require changing `local_llm.ctx`, which it does not mention. At `parallel_games: 4`, four 24k slots are ~98k KV tokens; `local_servers.py:152` already records that four 12,288-token slots spilled Ornith out of VRAM and fell to 0.4 tok/s. Q5's 32,768 option is worse.

**Source:** `config.yaml:278`, `:263-267`; `src/rotomarena/local_servers.py:149-164`, `:152` (read in source); the VRAM conclusion is inferred from the comment and the slot count.

**Consequence:** either keep a lower output cap for local models, reduce their parallel lanes, or raise `ctx` and test VRAM before freezing c6. The plan's "uniform 16k" is not uniform across local and API models if local models cannot fit it.

## 14. Decision models in the same BT graph are not justified by the correlation check

**Sections 1.3 (D6c), 6 (Q3).** There are 11 decision models in c5, accounting for 921 of 3,012 player-game slots (30.6%; counted from `site/src/data/models.json`). They use a different scaffold: no `<notes>`, bare-name drafting, chunked option lists (`config.yaml:860`, `:890`; `src/rotomarena/teams/draft_decisions.py:97-135`). The plan's `r = 0.9962` is a sensitivity check, not a construct justification: BT ratings are transitive, most models are mid-table, and a high correlation is expected even if a few individual ranks move. It also does not address the setup-bias question: a model's rating depends on how many of its games were against a different interface.

**Source:** `site/src/data/models.json` types and board games (read in source/counted); `config.yaml:860`, `:890`; `src/rotomarena/teams/draft_decisions.py:97-135`; `site/src/components/LeaderboardTable.astro:23-28` already has an LLM/System-1/bot Structure filter (read in source).

**Consequence:** make the LLM-only BT the headline board and keep the combined graph as a sensitivity tab, or keep the shared graph but report rank changes and CI overlap, not just Pearson r. The plan's Q3 asks the right question but its "or" in 2.4 is not a decision.

## 15. Fixed reference teams do not make controls the same construct as own-team models

**Section 2.2, Q2.** The plan says a model on its own drafted team vs PokéChamp on a fixed reference team measures "the exact same `(Team + Play)` construct". It does not. Model-vs-model measures teambuilding plus play; control-vs-model measures play with a team the control did not build. Giving the control a fixed team removes the mirror, but the control's rating then depends on the hand-picked reference pool (the plan admits this in Q2). The `r = 0.9` citation (`docs/plan-c5.md:20`) is a c4 experiment with 8 teams and PokéChamp piloting both sides, not a c5 measurement, so it does not establish that c5's team variance is a nuisance either.

**Source:** `src/rotomarena/ladder.py:279-292`; `docs/plan-c5.md:20`; the plan's 2.2 text (read in source; the construct argument is inferred).

**Consequence:** keep controls as a diagnostic ("vs PokéChamp" win rate) or run a separate fixed-team board where everyone, including models, uses the same reference teams. Putting controls in the own-team BT and calling it the same construct is the worst of both: it mixes constructs and makes the control's rating an artefact of the team pool.

## 16. D4's board-scoped stats would include voided games; top-level fields remain lifetime

**Section 1.2.** `model_stats()` loops over `state.matches` and never filters `void_reason` (`src/rotomarena/export/site.py:154-208`); `state.matches` includes voided matches. The plan says to compute the new board-scoped `autopilot_rate`, `tokens_per_turn` and `cost_per_game_usd` "from `state.matches`", which would mix voided games into a leaderboard column. Use `state.outcomes` for rated stats and `state.matches` only for the DNF/excluded table. Separately, `_model_rows()` still sets top-level `games`, `wins`, `losses`, `draws` and `win_rate` from the union state (`export/site.py:430-457`), and `export_site()` only replaces the rating fields from `boards[0]` (`:517-519`); `site/src/pages/index.astro:8` and `findings()` still use those lifetime numbers. The plan's "top-level fields default to main_id" must include them, or the homepage/model pages remain all-version.

**Source:** `src/rotomarena/export/site.py:154-208`, `:395-405`, `:424-459`, `:517-519`; `site/src/pages/index.astro:8` (read in source).

## 17. Reviewability is Partial now, not Full; the exact prompt is not in the public match record

**Sections 1.1, 1.2.** The plan's baseline says "Reviewability (`Full`)" while its own D1 (undisclosed consumer-app settings) and D5 (docs contradicting c5) are reviewability defects; at best c5 is Partial today. After the relay games are unrated and the docs are rewritten, Full is plausible. The exact task prompt is also not in the exported match record: `match_record()` has the battle log and decisions but no prompt text (`src/rotomarena/export/site.py:118-146`), and `TurnBreadcrumb` has state fields but not the rendered prompt (`src/rotomarena/telemetry/breadcrumbs.py:38-63`). The prompts are hashed in `current_rules()` (`src/rotomarena/rulesets.py:37-52`), and the code is public, so an auditor can reconstruct them; but the plan should not claim "all tasks inspectable" without giving the auditor a prompt-reconstruction check or a sampled prompt block in `verify_audit.py`/the match page.

Also, `data/rulesets/c5.json:12-14` stores only the first-registration exception (`claude_sonnet_5_5: 4096`), not the four current entries in `config.yaml:137-149`. An auditor reading the ruleset file sees an incomplete per-model settings record; the match snapshots have the full dict, but the plan should export an aggregated per-model settings table with the version.

**Source:** `src/rotomarena/export/site.py:118-146`; `src/rotomarena/telemetry/breadcrumbs.py:38-63`; `src/rotomarena/rulesets.py:37-52`; `data/rulesets/c5.json:12-14`; `config.yaml:137-149`; `site/src/pages/paper.mdx:73`, `:82`, `:133`; `site/src/pages/faq.astro:15` (read in source).

## 18. The cluster bootstrap is underspecified and statistically fragile

**Section 2.3, Q4.** The current bootstrap is a game-level parametric bootstrap (`src/rotomarena/rating.py:112-120`). The plan's replacement says "resample `K_i` drafts with replacement (creating team-weight multipliers) and resample game outcomes ... (or nonparametric game resampling weighted by ...)"; the "or" leaves two different estimators, and the weight definition is not a standard cluster bootstrap for Bradley-Terry. With `games_per_set: 4` and the same draft index for both players (`ladder.py:292`), draft 0 has twice the games of the other drafts, so the clusters are unbalanced; with K=5, a nonparametric cluster bootstrap is unreliable and a mixed-effects model is weakly identified. The plan's synthetic coverage study (SD = 200 Elo) is a research project, not a maintenance task.

**Source:** `src/rotomarena/rating.py:112-120`; `src/rotomarena/ladder.py:292`; `config.yaml:263` (read in source; the statistical critique is inferred).

**Consequence:** define the target of inference (these drafts vs the model's draft distribution) and use a simpler, auditable sensitivity: fit the BT separately per draft round or leave-one-draft-out, and show the spread. If a cluster bootstrap is kept, use a player-level bootstrap over games grouped by the model's draft and state how the diagonal design is handled.

## 19. The c4 `r = 0.9` team result does not support the c5 D7 diagnosis

**Sections 1.2 (D7), 2.3.** The plan uses `r = 0.9` "team correlation" from `docs/plan-c5.md:20` as evidence that c5's CIs are understated. That line describes a c4 experiment: 8 c4 teams, PokéChamp piloting both sides, 112 games, team strength vs the model's c4 rating. c5's teams are built by the models themselves, so team strength is part of the teambuilding capability being measured, not an external nuisance. The c4 result does not establish c5's team variance or the right target of inference. D7 should distinguish "conditional on the three drafts" from "generalising over the model's draft distribution"; the current text treats team variance as a statistical bug.

**Source:** `docs/plan-c5.md:20`; the c5 draft design in `src/rotomarena/ladder.py:269-292` (read in source; the construct argument is inferred).

## 20. The human baseline is not feasible as described

**Section 2.3.** The plan proposes human players "using the simulator UI or a clean human Showdown client" and a `type: "human"` tag. `AgentType` has no `"human"` member (`src/rotomarena/config.py:13`); the simulator engine is headless (`src/rotomarena/config.py:45-49`, `config.yaml:12`; `src/rotomarena/server/sim.py`), so there is no simulator UI or chat server for a human to join. A human would need the `server` engine, a separate version/board and a client, which is not the same game path as c6's simulator. "Run PokéChamp v4 on the live Showdown BSS ladder" is also a separate project with its own account, team and rules. Mark the human baseline optional or cut it; Epoch's Section 3 human completability is not a mandatory Section 2 item.

**Source:** `src/rotomarena/config.py:13`, `:45-49`; `src/rotomarena/server/sim.py`; `docs/epoch-benchmark-review-rubric.md:94` (read in source; the UI absence is inferred from the simulator engine).

## 21. There is no c6 budget or ceiling, and "pennies" understates the draft cost

**Sections 2.1, 2.3.** The exported `models.json` total billed cost across all versions is $53.47. The most expensive 3-draft costs are $0.167 (Hy4), $0.1529 (Qwen3.8 Max Prime), $0.1438 (Opus 5.5), $0.1134 (Muse) and $0.1046 (Sonnet) in `site/src/data/drafts.json`; 5-6 drafts are ~$0.25-0.35 for those models, not "pennies". Drafting is still small compared with battles: grok is $0.30/game, hy4 $0.46, mistral $0.29, and a 16k output cap can increase those. The plan re-admits Hy4, Mistral, Step 5 and Ling but does not publish a per-model c6 estimate, and `ladder.ceiling` is `{}` (`config.yaml:266`), so there is no check-run cap for c6.

**Source:** `site/src/data/models.json`; `site/src/data/drafts.json`; `config.yaml:266` (read in source/counted).

**Consequence:** set `ladder.ceiling: {c6: N}` for the first c6 run and publish a per-model expected cost/game and total, as AGENTS.md requires for a version's first games. The "skip unaffordable models" constraint is respected in principle but not costed in the plan.

## 22. The c5 integer thinking exceptions are no-ops

**Section 1.1, D3a.** `AgentConfig.thinking()` returns an integer exception as the thinking budget (`src/rotomarena/config.py:406-413`), and `_reasoning_kwargs()` sends it as `reasoning.max_tokens` (`src/rotomarena/llm/client.py:266`). c5's default is `thinking_budget: 4096` (`config.yaml:129`), and `claude_sonnet_5_5`, `qwen3_8_flash` and `minimax_m3` are also 4096 (`config.yaml:140`, `:146`, `:149`). Those three exceptions therefore change nothing; the only effective exception is `gemini_4_argon: "high"`. The plan's "0 non-4096 thinking exceptions" is true but cosmetic: it does not prove uniform behaviour, and the real variation is provider enforcement (finding 9). Removing the no-ops would retire those models' games through `settings_current`, so leave them if historical, but describe them as historical markers rather than active uniformity controls.

**Source:** `src/rotomarena/config.py:406-413`; `src/rotomarena/llm/client.py:266`; `config.yaml:129`, `:140`, `:146`, `:149` (read in source).

## 23. Missing site and doc changes: README, `/leaderboard/overall/`, head-to-head grid, ForestPlot

**Sections 1.3, 1.4.** The plan's D5 covers `paper.mdx`, `faq.astro` and `changelog.mdx`, but `README.md:16` says "An older Rotom Gen9 Bench (Gen 9 OU) is archived on the site" while `rotom-gen9-bench` is live (`config.yaml:178-181`) and `gen9ou-own-teams` has 107 rated games (`site/src/data/meta.json`). Removing the overall board also leaves `site/src/pages/benchmarks/index.astro:20` linking to `routes.board('overall')`, which will 404; the plan cites only `LeaderboardBoard.astro` and `data.ts:31`. Finally, excluding controls from BT drops them from `LeaderboardBoard.astro:36` (`played = models.filter((m) => m.games > 0)`) and from `ForestPlot`/`CostRatingChart`, not just from the table; the head-to-head grid loses the "model vs PokéChamp" records unless the components are changed to include diagnostic rows.

**Source:** `README.md:16`; `config.yaml:178-181`; `site/src/data/meta.json`; `site/src/pages/benchmarks/index.astro:20`; `site/src/components/LeaderboardBoard.astro:36`, `:69`; `site/src/components/CostRatingChart.astro:15`; `site/src/pages/index.astro:13-16`, `:55-58` (read in source; the 404 is inferred from the route). The index's replacement "N of M models beat PokéChamp" also needs a per-model control record; the plan's `control_records` is keyed by contestant/control, but the export schema for it and the `controls` field in the board Zod object are not specified.

## 24. The audit script should not reimplement Bradley-Terry

**Section 1.4.** `verify_audit.py` is specified as "stdlib + numpy" and must recompute every Bradley-Terry rating "independently". `compute_ratings()` uses Newton's method with a prior and a parametric bootstrap seeded at 0 (`src/rotomarena/rating.py:44-125`); exact agreement requires the same algorithm, prior, anchor, seed and NumPy version. A second implementation will drift or false-fail on the next change. "Independent" should mean independent of the exported JSON, not a second estimator: import `compute_ratings` (or pin the algorithm in the audit script) and compare the raw-match recomputation with `models.json`; use a tolerance for CIs rather than exact equality. A stdlib+numpy reimplementation is a maintenance burden that a solo maintainer will not keep in sync. The data source is also insufficient for the claims: `match_record()` exports `version` but not the full `ruleset` snapshot, `tags` or `voided` (`src/rotomarena/export/site.py:118-146`), so `verify_audit.py` cannot verify rules matching, per-model settings or tag exclusions from `site/src/data/` alone; it needs `runs/*/breadcrumbs.json` or the export must add those fields.

**Source:** `src/rotomarena/rating.py:44-125` (read in source; the maintenance conclusion is inferred).

## 25. The factual counts need correcting

**Section 1.2.** The plan says "3,009 match transcripts (`site/src/data/matches/*.json`)". The current export has 2,948 match files plus 55 retracted files (`site/src/data/matches`, `site/src/data/retracted`; `site/src/data/meta.json` says `matches: 2948`, `retracted_matches: 55`). The plan also says Argon has "13 of 30 non-void c5 games (43.3%)"; there are 30 c5 matches, 27 rated, 13 relay. 13/27 = 48.1% of rated games; 13/30 = 43.3% of all matches. The 3 excluded ones are not "void"; they are excluded by `settings_current` because their recorded per-model rules predate the exception. The c5 rated count 1,506 and s4 107 are correct.

**Source:** `site/src/data/matches/*.json`, `site/src/data/retracted/*.json`, `site/src/data/meta.json`, `site/src/data/models.json` (read in source/counted).

## 26. D6a's removal of the overall board leaves two anchors and the union top-level fields

**Section 1.3.** The overall board is anchored to `self.ladder.anchor` (`config.py:538-540`), which is `bonsai_2_27b` (`config.yaml:252`), while the c5 board is anchored to `gpt_oss_20b` (`config.yaml:219`). The same c5 game is therefore rated on two different scales; `models.json`'s top-level `rating` fields come from `boards[0]` (overall) via `export_site()` (`src/rotomarena/export/site.py:517-519`), while top-level `games`/`wins`/`losses` come from the union `_model_rows()` state. Removing the overall board fixes the pooling, but the plan must also change the top-level fields, `findings()` and `index.astro`'s model count to `main_id`, and disclose that the headline rating's anchor changes from Bonsai to GPT-OSS 20B. Otherwise the site's "top model" and model pages still mix the two scales.

**Source:** `src/rotomarena/config.py:538-540`; `config.yaml:219`, `:252`; `src/rotomarena/export/site.py:517-519`; `site/src/pages/index.astro:8` (read in source; the headline change is inferred).

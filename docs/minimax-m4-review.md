Round two, 2026-12-06

Read in source: config.yaml, data/rulesets/c5.json, site/src/data/meta.json, site/src/data/models.json (searched),
all 48 c5 draft records (aggregated by script; three opened in full), src/rotomarena/{rating,rulesets,results,
config,ladder,local_servers,costs,export/site}.py, src/rotomarena/llm/{client,batch,prompts,decisions,relay,
schemas}.py, src/rotomarena/agents/{factory,direct_llm,heuristic,pokechamp,base}.py, src/rotomarena/teams/
{draft,draft_decisions}.py and {species_options,format_rules,repair_team}.js, src/rotomarena/{matchmaker/runner,
search/minimax,search/opponent_model,search/simulator,server/sim,telemetry/breadcrumbs}.py,
src/rotomarena/server/custom_formats.js, site/src/content.config.ts, site/src/components/LeaderboardTable.astro,
tests/test_ladder.py (grepped). One game record opened for per-turn latency
(site/src/data/matches/match_20261013_050228_GPT-OSS 20B_vs_Opus 5_5_g1.json). Nothing built or run; no file
changed except this one.

## 1. The dual-ladder design (Main 50/50, Mirror Elo, Own-Team Elo)

Verdict: yes, it is the right shape for the goal, and it is the only design in the plan that meets the
"no maintainer-invented teams" constraint while still giving a play-only number. Three things must change
before it answers the reader's three questions.

What each number measures, and what it cannot.

- Own-Team Elo measures drafting *as mediated by piloting*: the team is judged by how often its own builder
  wins with it. It cannot separate "built a strong team" from "pilots this team well", and it is contaminated
  by the opponent's drafting. A reader could conclude "A drafts better than B" from drafting + piloting + the
  opponents' drafting. Read in source: ladder.py:269-292.
- Mirror Elo measures play with teams drawn from the competitors' own draft pool. With 12 of 18 mirror games
  against the three bots (§2.2.4) it is mostly "play PokéChamp / Max Damage / Chimps on an equal team", which is
  the bot comparison wanted; the 6 model-vs-model mirrors are neighbours-paired, so a model paired with weak
  drafters plays weaker teams. A reader could conclude "A outplays B" from 6 games. Read in source:
  ladder.py:390-407, 422-478.
- Main Rating is a weighted average of two different scales, both pinned to gpt_oss_20b = 1500 (§2.2.3), so the
  anchor's own drafting skill is never measured. The 50/50 weight has no stated justification and no weight
  sensitivity (the LLM-only refit in §2.2.3 is a scaffold sensitivity). A reader could conclude "A is better
  than B at Pokémon" when A drafts better and B plays better, and could read a ±157 Elo interval as precision
  it does not have. Bots show "—" here (§2.2.5), so the headline cannot be compared to bots at all.
- Max Damage is not a validated baseline: no registry entry (config.yaml has no `max_damage` key), no rated
  games in any exported version (no row in models.json), no Mega Evolution (agents/heuristic.py:31-37) and the
  first three Pokémon in team order (bring_order, agents/base.py:192-200). Read in source.
- The question the plan defers (§2.2.2, does PokéChamp read opponent sets?) is settled: it does not.
  search/simulator.py:28-31 uses the real stat only for our own Pokémon and a base-stat estimate for the
  opponent; search/opponent_model.py:28-35 uses only revealed moves; search/simulator.py:50-55 uses the
  revealed ability or one every possible ability grants. Its information set is a subset of battle state 3's
  (prompts.py:510-587); its advantage is a damage formula and one-turn lookahead. Read in source.

The precision problem, which is the real limit on the design. Measured on c5's own board
(site/src/data/models.json, 46 models with >= 9 games): CI half-width x sqrt(games) has median 1008. So
24 own-team games give about ±206 Elo, 18 mirror games about ±238, and the 42-game composite about ±157
(two roughly independent halves). c5's own 93-game models sit at ±105. A ±157 board separates tiers, not
neighbours, and the plan never states a target resolution. Since dollars are not the binding constraint
(section 3), the right move is fewer models x more games, not 22 models x 42.

What I would add, because it answers the drafting question directly and needs no anchor: report
`own_team_elo - mirror_elo` per model with its CI from the same joint bootstrap (state that it is relative
to the anchor's unmeasured drafting skill), and report each model's record *in mirror games with its own
draft* against its record in mirrors of the opponent's draft. §2.4.2 already exports per-draft W-L; extending
it to "own draft vs opponent's draft in mirrors" is the cleanest anchor-free drafting measure the design can
produce. Both are cheap; neither is in the plan.

## 2. The new c6 drafting prompt and harness

Measured on the 144 c5 drafts (48 models, 405 attempts, 411 validator problem lines; the plan's "93/144
passed on Attempt 1" is correct and means both stages clean on attempt 1):

| c5 error class | lines | share | would the c6 change catch it? |
|---|---|---|---|
| Stat Points / EVs | 144 | 35.0% | Yes. Step-2 callout + diagnostic (d), §2.1.1. 0 of 48 models mentioned Stat Points at pick stage, 24 at build stage. |
| unknown species / nature / item | 57 | 13.9% | Partly. Diagnostic (c) covers a bare nature word; it does not cover `"timely" is an invalid nature` (4 lines) or `The Pokemon "" does not exist` (4 lines). |
| no answer block / cut off | 54 | 13.1% | Yes: 16,384 cap, reduced-reasoning retry, empty-`stop` retry, last-non-empty team. |
| move/ability not on the species | 44 | 10.7% | Unverified. See below. |
| fewer than six in one `<team>` | 38 | 9.2% | Yes: 2-Pokémon blank-line example + diagnostics (a)(b). |
| too many / duplicate moves | 24 | 5.8% | No. Nothing in §2.1.1 warns against dumping the whole move list or repeating a move (9 + 9 lines from minicpm5_2b alone). |
| Item Clause | 14 | 3.4% | Yes at Step 2; the Step-1 half is redundant. |

Corrections to the plan's diagnosis, read against the traces:

- Item Clause is *not* hidden in Step 1. format_rules.js:34-49 puts every rule with a description into the
  Step-1 system prompt, and the recorded pick reasoning quotes it: "Species Clause, Item Clause"
  (data/drafts/gen9championsrotomarenabssregmb/c5/nemotron_3_5_super_vl.json:16). §1.2 and §2.1.1 overstate
  what re-drafting buys; the genuine Step-1 gaps are Stat Points, no Terastallization, Mega Evolution, the pool.
- The same trace shows the real Step-1 defect: the prompt says "Banned abilities: none, Banned moves: none,
  Banned items: none", because Champions restricts items as a non-standard pool, not as bans
  (format_rules.js:36-52). A model reading that concludes every item is legal. Print the pool in Step 1.
- The quoted Mega evidence checks out (same line: "maybe 'Mega Ban' but megas aren't in Gen 9 anyway"), but the
  failure it motivates is narrow: only ling_3_0_tiny picked Mega formes (6 rejected lines), and 0 of 48 models'
  picks were Mega-named. The "pick base species only" rule is cheap and right; do not expect it to move the field.
- The Mega-Stone leak is real, confined to decision models, and worse than the plan says: 23 slots sit on the
  wrong species (clef 5, laya 9, solar_decide_flash 7, microsoft_decision_1 2 — Incineroar @ Pyroarite,
  Rotom-Wash @ Abomasite, Torkoal @ Delphoxite), every one recorded `legal: true, repaired: false`. Cause:
  draft_decisions.py:133-134 offers the whole item pool to every species, and Showdown's referee accepts a
  stone the species cannot use. §2.1.5 fixes the option list only; add a harness check for the LLM path too.
- The species_options.js fix ("Filter ... through validator.validateSet") is unproven. The file already filters
  abilities by ruleTable bans and moves by `checkCanLearn` (species_options.js:23-24); the plan's two examples
  (Battle Bond, Flip Turn on Greninja) are asserted, not shown, and the c5 lines in this class (Tyranitar Swords
  Dance, Incineroar Knock Off, Alcremie Weak Armor / Sand Veil) fit model invention equally well. `validateSet`
  validates a whole set, so a species-level option list needs a synthetic legal set per candidate. Cheaper and
  checkable: record the options text (or its hash plus the pinned commit) per attempt — `_attempt_record`
  (draft.py:230-233) stores neither prompt nor options, so neither the leak nor any future prompt claim is
  auditable.
- The repair_team.js Item Clause bug is exactly as described (repair_team.js:79-82, with usedItems filled only
  at :129-130), and the fix is right — but a set is not known to be legal until it is validated, so the
  pre-population needs a validation pass first.
- The reduced-reasoning and empty-reply retries target the right class (48 `length` cutoffs, 11.9% of attempts),
  but "transient API glitch" misdescribes the empty-`stop` case: gemini_4_argon returned an empty answer with
  `finish_reason: "stop"` on 5 of its 6 attempts in one draft, then succeeded. That is a model spending its
  whole budget thinking; c6's larger cap is the real fix.
- "Preserve best/last valid `<team>` across retries (draft.py:267-270)" is right about the conversation (`last`
  is overwritten at draft.py:332); the repair path already keeps the last non-empty team (draft.py:334).
- The decision-model fixes are well targeted: 6 of 11 decision models produced three byte-identical drafts,
  because llm/decisions.py:200-205 takes the API's `choice` (an argmax). Two caveats: sampling must also cover
  the chunked two-stage path (llm/decisions.py:163-186; laya 24 options, solar_decide_flash 26), and for the
  other 5 models the API already varies between calls, so a harness seed fixes the sampling, not the drafts.

Errors that stay uncovered: too many / duplicate moves; invalid nature names; the misleading "Banned items:
none" line; wrong Mega Stones on the LLM path and at the referee; a still-illegal repaired team being played;
the prompt and options not recorded per attempt; and §5.2's tests, which check that prompt *strings* are present
rather than that the diagnostics fire. A free offline replay of c5's rejected answers through the new
diagnostics would test the behaviour and cost nothing.

## 3. The 5-turn pre-run test, the reduced-thinking retry, and whether 42 games x 22 models is realistic

Where the probe treats providers differently, and what an auditor would object to.

1. It runs only on paid models (§2.3.2: "Before admitting any paid model"). Free and local models are admitted
   untested, so the truncation gate filters by price, not behaviour, and "DNF (failed turn cap)" would contain
   only paid models — selection on cost. Run the probe on every contestant (it is nearly free), one gate.
2. Five turns cannot support a 20% gate: with n = 5, "> 20%" needs 2 of 5 truncations, so a model with a 30%
   per-turn truncation rate passes 53% of the time (binomial, mine). State the false-pass rate or use ~20 turns.
3. The probe's states are not specified as identical across models, and c5 prompts grow to ~6,000 tokens by
   turn 20 (config.yaml:278), so a 5-state probe cannot see the late-game truncation it exists to catch. Use a
   fixed replayed prefix, or a real recorded game, for every model.
4. It logs `reasoning_sent`, `temperature_sent` and `served_model`, none of which exist: client.py:296-304
   never records the request kwargs, and client.py:383 records the requested slug, not `response.model`. The
   probe therefore depends on §2.1.3 landing first. Only `upstream` is response-derived (client.py:385).
5. `estimated_cost_per_game` (costs.py:34-47) assumes 25 decisions and half the output cap in completion
   tokens, against a measured ~13.7 decisions per side per game (meta.json: 80,754 turns / 2,948 matches) and
   200-2,000 completion tokens per turn (models.json); it also reads `max_output_tokens`, so c6's 16,384 doubles
   it. It feeds `control_opponents` (ladder.py:128-140), which skips control games above $2/game — so the paid
   models would skip exactly the 12 bot mirrors the mirror ladder needs. The plan never overrides the limit.

Where the retry treats providers differently.

1. Trigger: `finish_reason == "length"`. c5's draft records show 42 `length` cutoffs but also 6 empty answers
   with `finish_reason: "stop"` and 1 `error` — cut off in substance with no `length` flag. The same behaviour
   gets a reduced-thinking second try or none, depending on the upstream's metadata.
2. Effect: `thinking_budget=1024` reaches only OpenRouter-style providers (client.py:262-271). llama.cpp takes
   the budget at server start and per request sends only `chat_template_kwargs` (client.py:272-279), so for a
   local model the retry changes nothing unless `reasoning` is lowered, and `reasoning_effort` is honoured only
   by gpt-oss-style templates. Three effective rules under one name.
3. Wall-clock: for a batched model the retry is a second batch submission (batch.py:49-67), about 8 minutes
   (config.yaml:585), against seconds for a direct model — inside a 2-hour turn timeout.
4. Money: a verbose model pays for two attempts per turn and a concise one for one, under a per-model game cap.
   That is an uneven token budget in the sense of Rubric 2.4. A uniform *total* per-turn budget (attempt 1 gets
   most of it, attempt 2 the rest) removes the asymmetry.
5. Evidence: `LLMUsageMetrics.add` (llm/schemas.py:26-40) sums tokens and cost and keeps only the last
   attempt's `finish_reason` and `upstream`, and direct_llm.py:89-90 stores that aggregate — so the exported
   per-turn record cannot show "attempt 1 cut off, attempt 2 answered at reduced thinking", which is the whole
   evidence base for the rule. Keep per-attempt metrics.

Is 42 games + 6 drafts x 20-25 models realistic? Dollars: yes, easily. Wall-clock: it is the binding
constraint, and 42 games is on the low side for the resolution the plan implies.

Assumptions: 22-model roster (my choice, from the registry); 42 games each = 24 own-team + 18 mirror;
per-game cost = c5's measured `cost_per_game_usd` from models.json; 27.4 decisions per match (meta.json);
median 12.1-13.0 s per decision in c5 (one record: GPT-OSS 20B vs Opus 5.5, 20 decisions, 201.6 s), assumed
20 s in c6 with the doubled budget; sets of 3 run in parallel (lane_count, ladder.py:219-222) so a set takes
about one match; the round robin plays one pair per stream at a time in two streams (ladder.py:480-563).

- Dollars: 42 games x 22 models at c5 prices = $23.28; $26.78 if the three budget-limited models (mean
  completion >= 2,000 tokens/turn: ornith_1_5_35b_a3b, ling_3_0_tiny, nemotron_3_5_super_vl) double and the rest
  rise 15%. Six drafts add about $1.10 (c5's 144 drafts cost $2.07 over 405 attempts and 5.69M tokens; opus
  alone $0.189 for three); the ablation $2-4 as the plan says. Total about $30-35, of which Sonnet $3.41 and Opus
  $11.13 come from the Claude Max credits, not OpenRouter (config.yaml:463-464). Nothing here is unaffordable:
  "Not run (exceeds solo budget)" should read "not run (wall-clock / monthly credit reset)".
- Wall-clock: 594 matches (264 own-team, 264 bot mirrors, 66 model mirrors) = about 198 sets. GPU stream: 7 local
  models x 42 games x 13.7 decisions = 4,028 decisions x 20 s = 22.4 h of generation, about 12.4 h with the
  gate's batching (client.py:119-160; GPT-OSS 2.4x, config.yaml:267), plus 2-3 h of server start/stop and swap
  (local_servers.py:176-216; Ornith's swap reloads 21.7 GB at 77 s) = about 15 h. API stream: about 110 non-local
  sets x 10 min = 18 h, plus batched flagships at 8.25 min per round trip x 13.7 turns = 113 min per batched
  match, so 3 batched models x 42 games with the plan's 3-set waves = about 26 h. Total about 45-60 h unattended,
  before the ceiling run, the ablation and any rests (30 min doubling to 4 h, ladder.py:515).
- Taken literally, §2.2.4's "full own-team round robin" gives the 17 everyone-models 63 own-team games each, not
  24 — 1,071 model-games instead of 408 — and roughly doubles the GPU stream.

What I would run instead: about 15 models at about 66 games each (33 own + 33 mirror). Same matches (~608),
same dollars (~$35-40), same wall-clock (~50-65 h), and the CI half-width falls from about ±157 to about ±124.
If the roster must stay at 22, keep 42 games and state the resolution as ±160 Elo on the board and in /methods
— a tier ranking, not a neighbour ranking.

## 4. Would c6 pass as Epoch Verified as written?

Section 1, Reviewability: Partial, trending to Full. Not secured as written.
Earns it: audit-complete match records and an outcomes ledger (§1.1.1), per-turn token/finish/upstream/attempt
fields, a per-model effective settings table, a pinned Showdown commit (§2.1.3), a committed local-model
manifest with GGUF repos, quantisations and llama-server flags (§1.2.4), `scripts/verify_audit.py`, and a
`/methods` page covering every rubric item. Gaps that hold it at Partial:
- The draft task as sent is not inspectable: draft.py:230-233 records the answer but not the prompt or the
  species-options text, which is rebuilt from Showdown at draft time.
- `served_model` does not exist (client.py:383 logs the requested slug), so "the model actually served" is
  undisclosed; per-attempt metrics are aggregated (schemas.py:26-40), so the export cannot show what each
  attempt was asked.
- The settings table omits the retry budget, `answer_attempts`, the forced-turn rule (direct_llm.py:120-125),
  the 120-word notes cap (direct_llm.py:174-176), `notes_shown`, the Anthropic-only prompt-cache breakpoints
  (client.py:69-92, 294-295) and the local server flags (local_servers.py:149-164).
- No test asserts that every model in models.json has a complete settings row (§5.2 checks match fields only).

Section 2.1, Scoring: Pass, with three items to close.
- Wrong Mega Stone accepted as legal: 23 slots in c5 across 4 models, all `legal: true`. At that rate it is far
  below the 20% threshold — a caveat, not a Flag — but a referee that accepts an illegal set becomes "corrupts
  grading at scale" if the option list keeps leaking.
- A repaired team the referee still rejects is played (draft.py:333-340).
- A crashed battle leaves no record (runner.py:104-109 raises before `telemetry.save_json`), so the ledger's
  four statuses cannot account for attempted-but-unrecorded games.

Section 2.2, Benchmark Consistency: Pass, with a hole to close.
Sound: exact key-set `same_rules` for c6 (rulesets.py:104-107), `batch` in PER_MODEL_RULES (rulesets.py:64), no
`overall` pooling (config.py:531-551), c5 and s4 archived, one frozen version id. The hole: the fingerprint does
not cover the harness c6 introduces. `current_rules` hashes the battle prompt and user template
(rulesets.py:37-39), the decision instructions (43), the five draft prompts plus PROMPT_VERSION and ATTEMPTS
(47-48) and the decision-draft instructions, spreads and DECISION_DRAFT_VERSION (50-52) — not the
reduced-reasoning retry rule, the empty-`stop` retry count, RETRY_PROMPT (direct_llm.py:21), the parser
(client.py:176-214), the bring-3 backfill (direct_llm.py:230-245), the new decision sampling policy and seed, the
option shuffle seed, or the Mega-Stone filter. A later change to any of them raises no RulesChanged. Also state
that c6 admits no amendments (AGENTS.md permits them; an amendment is what the plan criticises in c5).

Section 2.3, Elicitation: Pass, if the fallback is dropped or justified.
16,384 total with an 8,192 thinking budget is less constraining than c5's 8,192/4,096 — good. But the fallback
(§2.3.1: no `thinking_budget`, provider-default reasoning) is the c5 pre-amendment setting the plan itself calls
a 2.3/2.4 defect (loose upstreams ran to 7,024-16,441). If taken, c6 inherits it: pin compliant upstreams (as
c5 does for deepseek, config.yaml:150-155), or use a uniform effort level, or exclude non-compliant models.
"DNF (failed turn cap)" must stay a disclosed category with transcripts, never a capability result.

Section 2.4, Bias in Evaluation Setup: Pass, if the asymmetries are disclosed or removed.
The probe's paid-only gate; the retry's provider-dependent trigger, effect and cost; batched Claude requests
dropping `temperature` (batch.py:55-58) while direct ones send it (client.py:299), a different request body for
the same model; Anthropic-only prompt-cache breakpoints, a cost and latency advantage for Claude only; and local
models taking the thinking budget from the server flag (local_servers.py:159-164) while `_reasoning_settings`
ignores per-model exceptions (local_servers.py:40-44), so a local `thinking_exceptions` entry has no effect.

Section 3 (not disqualifying): Elicitation and resource adequacy — Sufficient under the primary setting,
Constraining under the fallback. Scaffold fairness — "Mix of model-specific and common scaffolds"; the plan
discloses the LLM/decision split, chunking, preset spreads and zero notes; add the cache breakpoints and the
temperature drop. Contamination — stated; note that 3,003 published records carry full prompts and answers, so
fresh drafts bound memorisation but do not remove it, and keep laya_rotomarena out (already `active: false`,
config.yaml:869). Human completability — "Not established" is defensible; name the three bots as the reference
points rather than leaving it blank. Score range — not stated; give the floor (Chimps at 1109 on c5's board, a
mirror measurement by construction) and say there is no ceiling.
Statistical adequacy — 42 games meets ">= 5 runs", but the resolution is about ±157 Elo; state it or raise
the counts. Construct validity — "Partially measures stated capabilities": Own-Team Elo is drafting x
piloting and Mirror Elo's team pool is the models' own drafts. Say so.

Overall: c6 would plausibly be Verified, but not as written. The items that could actually change the verdict
are Section 1 (draft prompt and options per attempt, `served_model`, per-attempt metrics, a complete settings
table — all four are "harness/API settings fully disclosed") and Section 2.2's fingerprint hole, which is
prospective but is the same class of defect the plan is retiring c5 for. Everything else is a Section 3
caveat or a sub-threshold 2.1 caveat. Close the five Section-1 gaps, the three 2.1 items and the fingerprint,
drop the 2.3 fallback, disclose the 2.4 asymmetries, and the plan's case is sound.

## Findings, most important first

1. §2.2.3-4, §2.3.3 — The precision the board can deliver is never stated, and 42 games is not enough for the
   comparisons the plan advertises. CI half-width x sqrt(games) has median 1008 over 46 c5 models
   (site/src/data/models.json), so 24 games ≈ ±206, 18 ≈ ±238, 42 ≈ ±157. Read in source; arithmetic mine.
   Fix: state the resolution, or cut the roster to ~15 models at ~66 games each (same matches, dollars and
   wall-clock, ±124).

2. §2.2.4 — The schedule contradicts itself. "Cheap/free `everyone` models play full own-team round robin
   (3 or 6 games/pair)" gives 21 x 3 = 63 own-team games per model with a 22-model roster, against the plan's
   own ">= 24 own-team" target and its 42-game budget (§2.3.2). Inferred from ladder.py:307-318 and
   config.yaml:268 (games_per_set is 4, not the 3 the plan's arithmetic assumes — "3 bridges = 9 own-team
   games" needs games_per_set 3, which the plan never sets).

3. §2.2.4 — A single per-version game cap cannot budget two ladders. `game_cap` / `games_played`
   (ladder.py:225-266) count every game of a version, and `neighbours` (ladder.py:422-478) spends the cap on
   own-team sets only, so `extra_games: {c6: 42}` could be spent entirely on own-team games. The per-kind
   `pair_games` key does not touch caps. Read in source. Fix: per-kind caps.

4. §2.2.2-3 — `match_kind` stops at the telemetry model. `Outcome` (results.py:13-20) and `games_between`
   (results.py:92-97) have no kind, and `state.games()` (ladder.py:89-90) is called in fill_pairs (:179),
   strongest_opponents (:365, :375, :378), neighbours (:449, :459), promised (:500), the stream loop (:549),
   place (:679, :684, :692) and relay_opponents (:726). The plan names only `versions_state`. Read in source.
   Fix: thread it through `Outcome` and every call site, and say what `neighbour_repeats` means per kind.

5. §2.2.2 — Setting `mirror_of` on both players of a model-vs-model mirror makes the prompt lie:
   `mirror_note` (prompts.py:385-391) says "Your opponent is {opponent}, a scripted control bot, not a language
   model." §2.2.2 changes `create_players` (factory.py:325-329) but not `mirror_note`. Read in source. Fix:
   parameterise the note (bot vs model) and test both.

6. §2.2.3 — The joint bootstrap cannot be built from `compute_ratings`: it returns percentiles only
   (rating.py:120-124), so per-replicate samples must be exposed. Related: "<0.2s CPU" for the LLM-only refit
   holds only for a point estimate — timing the same arithmetic myself gives 0.9-1.7 s per fit with 1,000
   replicates at n = 25-48, so two ladders x two fits x 8 boards is ~40-50 s per export. Read in source
   (rating.py:112-124); the timing is my own replica, not the project's code path.

7. §2.1.3 — `served_model` is claimed to be "logged in client.py:383"; it is not. That line records
   `model=target_model`, the requested slug, and `response.model` is never read; the only response-derived
   identity is `upstream` (client.py:385). Read in source. Fix: capture `response.model`, correct the citation.

8. §2.1.1, §5.2 — The illegal-option leak is asserted, not shown, and the proposed fix is the wrong tool:
   species_options.js:23-24 already filters abilities by ruleTable bans and moves by `checkCanLearn`, and
   `validateSet` validates a whole set. Read in source. Fix: record the options text per attempt (draft.py:230-233
   stores neither prompt nor options) and test the filter on a concrete case.

9. §2.1.5 — Wrong Mega Stones are accepted by the referee, not only offered by the harness. 23 slots on 4
   decision models in c5, every draft `legal: true, repaired: false`; cause is draft_decisions.py:133-134.
   §2.1.5 fixes the option list only. Read in source + data. Fix: add a harness check and a diagnostic for the
   LLM path too.

10. §2.1.1 — A still-illegal repaired team is played: draft.py:333-340 logs `fixed["problems"]`, sets
    `record["legal"] = not record["repaired"]`, and `playable_team` (draft.py:344-348) returns the team
    regardless. Read in source. Fix: hard gate (re-draft, or mark unplayable and the model DNF).

11. §2.2.2, §1.1.1 — A battle that never finishes leaves no record: runner.py:104-109 raises before
    `telemetry.save_json`, so a crashed game is neither rated, void, nor in the ledger, and the four statuses in
    §1.1.1 cannot be reconciled with games attempted. Read in source. Fix: log every attempt.

12. §2.1.4, §2.3.2 — The reduced-reasoning retry is not provider-neutral (trigger on `finish_reason`; budget
    ignored by llama.cpp, client.py:272-279; a second 8-minute batch round trip for batched models,
    batch.py:49-67), and its evidence is destroyed by `LLMUsageMetrics.add` (schemas.py:26-40). Read in source.
    Fix: uniform per-turn total budget, per-attempt metrics retained, retry budget in the settings table.

13. §2.3.2 — The 5-state probe has almost no power and is applied by price: with n = 5 a "> 20%" gate needs 2 of
    5 truncations, so a 30%-truncating model passes 53% of the time, and c5 prompts reach ~6,000 tokens by turn
    20 (config.yaml:278), which 5 states cannot exercise. Read in source; binomial is mine. Fix: ~20 probe turns,
    an identical replayed prefix for every model, one gate for all contestants.

14. §2.3.2 — The bot mirrors can be skipped for exactly the models that matter: `control_opponents`
    (ladder.py:128-140) skips control games when `estimated_cost_per_game` exceeds $2, and costs.py:46 reads
    `max_output_tokens`, so c6's 16,384 doubles the estimate. 12 of the 18 mirror games are bot games. Read in
    source. Fix: raise or override `control_max_cost_per_game_usd`; prefer the probe's measured cost.

15. §2.3.1 — The fallback setting is a regression to a defect the plan itself diagnoses: "No `thinking_budget`,
    provider-default reasoning" is c5 before its 13 Oct amendment, which §1.2 calls a 2.3/2.4 defect. Read in
    source (config.yaml:124-149, data/rulesets/c5.json:52-62). Fix: pin compliant upstreams, a uniform effort
    level, or exclude non-compliant models.

16. §2.3.1 — The local-model settings do not fit the plan's own numbers, and the anchor is the model at risk.
    `_serve_args` (local_servers.py:149-164) passes `--ctx local_llm.ctx` (12,288, config.yaml:278) and
    `--slots ladder.parallel_games` (4); Ornith at 4 slots of 12,288 already spilled out of VRAM
    (local_servers.py:150-152, config.yaml:411). The plan raises ctx to 16,384 and the budget to 8,192 and caps
    only Ornith, so the proposed anchor gpt_oss_20b (MXFP4, no `max_parallel_games`) would run 4 x 16,384 with
    no stated KV arithmetic against the 12.5 GB budget. Read in source; the VRAM arithmetic is not verifiable here.

17. §2.2.3 — Anchoring both ladders to gpt_oss_20b puts the noisiest own-team drafter on the scale: 81 validator
    problem lines in c5 (2nd worst of 48), 72 of them Stat Points, 8 set attempts for 3 drafts, 1 repaired
    draft. Read in source + data. Not fatal (BT is relative), but say why it is still the anchor, and note that
    its own drafting skill is fixed at 1500 by construction on both ladders.

18. §2.2.2, §2.2.5 — Max Damage is an unvalidated control under a headline claim ("N of M models out-rate
    PokéChamp in mirror battles"). PokéChamp's information set is checked above and is fair; Max Damage has no
    registry entry, no rated games, never Mega Evolves (agents/heuristic.py:31-37) and brings the first three
    in team order (agents/base.py:192-200). Read in source. Fix: disclose on /methods or fix the bot.

19. §2.4.1 — Draft-rotation arithmetic is under-specified. `game` is per pair, not global (`play_set` passes
    `already_played` = that pair's rated games, ladder.py:608-647), so the `pair_hash` offsets are what make
    coverage work — but `pair_hash` is never defined, and if it is symmetric in (a, b) the diagonal bug
    returns. `idx_b = (h + game + game // K_b) % K_b` adds nothing for games 0-5. Read in source. Fix: define
    the hash; test coverage across pairs, not only within a set.

20. §2.4.1 — c5 draft indices are recoverable, but not the way the plan says. `MatchPlayer.team` holds the
    team's *name* (runner.py:204, 114-117; ladder.py:276), identical for all six drafts, so no record says which
    draft was played; the index follows from each pair's rated-game order (ladder.py:608-647), not from
    `battle_log.json` or `scripts/laya/draft_ladder.py` (which does exist). Read in source. Fix: say how, and
    note that two drafts sharing six species stay ambiguous.

21. §2.1.4 — Tightening `max_autopilot` from 0.5 to 0.2 is unquantified, and `check_halt` (ladder.py:202-216)
    rests a model on two void games in a row. At a 10% per-turn fallback rate and ~13.7 turns a game, about 15%
    of its games fall above 0.2 (binomial, mine), and voided games still consume the cap (`games_played`,
    ladder.py:225-231). Read in source. Fix: re-run `void_reason(m, 0.2)` over c5 (free) and report the void
    share per model before freezing the threshold.

22. §2.1.4 — An infra-void game would halt the run instead of resting the model: §2.1.4 adds a "> 10% infra
    failures" void reason, but `check_halt` identifies culprits with `autopilot_rate` only (ladder.py:212), so
    such a game yields no culprit and raises `RunHalted`. Read in source. Fix: extend the culprit test.

23. §2.1.3 — Two path bugs. (a) Relay isolation partly happens by accident: `load_matches` globs one level
    (`runs/*/breadcrumbs.json`, results.py:32), so `runs/exhibitions/<battle>/` is already invisible to rating,
    to `games_played` and to the export; the extra exclusion is only needed for the c5 relay games already in
    `runs/`, and `relay-finished-by-api:*` appears nowhere in src/ (the only tag is `relay:<channel>:<config
    id>`, llm/relay.py:29-30). (b) `batch.py:27` hardcodes `runs/live/heartbeat`, so a batched turn on a
    scratch config writes into the official run's live directory and the scratch run's watchdog
    (ladder.py:33-57) cannot see it — and the plan relies on scratch configs. Read in source. Fix: match the
    `relay:` prefix, use a sibling directory, derive the heartbeat from `telemetry.output_dir`.

24. §5.3 — The smoke test cannot run as written. "nemotron vs. heuristic (own_team)": `heuristic` has no draft
    and role `contestant` (config.yaml:912-913), so `battle` gives both sides nemotron's team (cli.py:433-445)
    — a mirror in substance, labelled `own_team`, with no mirror note in the prompt. Read in source. Fix: use a
    second model for the own-team case, or register `heuristic` as a control and label the game `mirror`.

25. §5.2, §1.1.2 — The export tests miss the site's real failure mode, and the scoping fix is half-stated.
    `boards` is `z.record(z.string(), z.object({rating, ci_low, ci_high, games, wins, losses, draws, win_rate,
    provisional}))` (site/src/content.config.ts:93-96), so the three ladder numbers have nowhere to live and Zod
    strips unknown keys rather than erroring: "zero Zod errors" would pass with empty Mirror and Own-Team
    columns. Separately, `export_site` computes `main_id` (site.py:509) but `model_stats` runs on the pooled
    state (site.py:457, 505) and the top-level rating comes from `boards[0]` (site.py:518-519), which is
    `overall`; move `cost_per_game_usd` and `tokens_per_turn` with them, since `price_tiers` reads `main_cost`
    separately (site.py:510-512). Read in source. Fix: extend the schema, assert three numbers per model.

26. §1.1.1 — "deterministic simulator replay without `runs/`" needs the team text, not a hash. `input_log` and
    `seed` are recorded (runner.py:169-170) but the exported player record carries only the team *name*
    (runner.py:114-117, 204); the six sets live in drafts.json. Read in source. Fix: say the replay path is
    drafts.json + `draft_index` + `seed` + `input_log`, and keep `team_hash` as the link.

27. §2.3.3 — The roster names models that do not exist in the registry: "Gemini 4 Hydrogen", "Gemini 4 Neon"
    (§2.3.1) and "GPT-6.1/6.2 Sol" (§2.3.3). config.yaml has `gemini_3_8_flash`, `gemini_4_argon` and
    `gpt_6_1_sol` only (grepped). The ablation and the budget table rest on unpriced, unregistered models.
    Read in source. Fix: register them with list prices first, or run the ablation on models that exist.

28. §2.1.1, §2.1.4, §2.2.3 — Citation slips and two prompt mechanics. (a) `rating.py:58-59` is cited for
    `prior_draws = 1.0`; it is the signature default at rating.py:74, described at :45-47 — and say what the
    prior shrinks toward (a strength-0 opponent, the fitted mean, not the anchor), which matters with two
    ladders. (b) `prompts_for` asserts each Champions replacement matches exactly one prompt
    (draft.py:166-167), so putting one sentence into both Step 1 and Step 2 can trip it at import; use distinct
    wording and bump `PROMPT_VERSION` (draft.py:29). (c) The `speed_line` citation points at the call site
    (prompts.py:572-573), not the function (prompts.py:52-73); the defect is real — `adjust` (:59-61) applies
    only boosts and paralysis, so the verdict ignores Choice Scarf, speed abilities, weather, Tailwind and Mega
    Evolution on both sides. Read in source. Fix: show the range, drop the verdict or state its conditions.

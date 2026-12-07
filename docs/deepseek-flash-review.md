Round two, 2026-12-06

## 1. The dual-ladder design (Main 50/50, Mirror Elo, Own-Team Elo)

**What each number measures.**

*Own-Team Elo* is fitted only on model-vs-model games in which each side plays the six it drafted. It measures
drafting and piloting jointly, on a scale where 1500 is `gpt_oss_20b`'s own-team strength. It cannot separate the
team from the pilot: a model that drafts badly and pilots well and one that drafts well and pilots badly can land on
the same number. It cannot be compared to a bot (no bot appears on that ladder) or to chance (no random-draft
entrant). The opponent's draft is half of every result, so it is not a property of the model's team alone. And
because both ladders fix the same anchor at 1500, the design silently asserts that `gpt_oss_20b` drafts exactly as
well as it pilots; that assertion sets the zero of the drafting axis.

*Mirror Elo* is fitted on games where both sides use the same six. It measures piloting with the team held constant
within a game, and it is the only number that can be put beside PokéChamp, Max Damage and the chimps. It cannot say
anything about drafting. It is also not a constant-team comparison across models: each model's bot mirrors use its
own drafts, and its model mirrors use its own and its opponent's, so the set of teams differs per model. A search
bot's strength varies with the team it is handed, so "who outplays PokéChamp" is partly "whose drafts suit
PokéChamp".

*Main Rating* is `(own + mirror) / 2`. It measures overall strength with play counted twice, because own-team
already contains play. It cannot be read as "50% drafting, 50% play". It cannot be compared to the bots (—). Its
zero is arbitrary. And the average of two log-odds is not a log-odds: a reader who converts Main 1600 vs 1500 into
"64% expected score" gets a number that corresponds to no game the benchmark ever plays.

**What a reader could wrongly conclude.**

- "Own-Team Elo measures drafting." It measures draft plus play. The plan's own parenthetical is honest
  ("drafting + battling", section 1.3), but the column name and the 50/50 story invite the stronger reading.
- "A model above another on Main is the better drafter." It may simply be the better pilot.
- "Model X out-rates PokéChamp, therefore X plays better than PokéChamp." That rests on 6 direct games, on X's own
  drafts, not on a common team (section 2.2.4: "6 vs. PokéChamp — 1 per draft").
- "Main is on the same footing as the bot numbers in the Mirror column." Bots have no Main.

**Is it a good strategy?** The decomposition is right in principle: play-only versus draft-plus-play is the correct
split, and putting the bots on the play ladder is the correct way to give an absolute reference. The 50/50 average
is the wrong presentation of it. Report Own and Mirror as the two headline numbers, and report `Own − Mirror` from
a joint fit with a per-model mirror term as the drafting value, with a CI on the difference. That difference is the
only quantity in the design that isolates drafting; the average re-conflates what the two ladders separated. If
Main stays, call it "overall (play-weighted)" and drop "50/50".

Two consequences of the fixed decisions that the document does not draw:

- No maintainer-invented team means there is no random-draft floor. The chimps give a random-*play* floor on the
  mirror ladder only. The goal "compare drafting to random chance" is therefore not answerable, and the document
  should say so rather than let the chimps stand in for both.
- Because a bot plays a copy of its opponent's team, every bot game is a mirror game by construction; none can
  enter Own-Team Elo. So the own-team ladder has no external reference at all, only model-to-model differences.

One factual correction: "all 3 bots sit directly on the Elo ladder" is true, but control-vs-control pairs are
dropped from the schedule (`ladder.py:395-397`, read in source), so the three bots never play each other. Their
relative order is inferred through models. Say that on `/methods`; a reader will otherwise assume they met.

## 2. The new c6 drafting prompt and harness

I read the 144 c5 draft records to check the plan's counts and error classes. The plan's 93/144 first-attempt figure
is exact (verified), and only 6/144 drafts were repaired (verified). Taking the errors the plan says c5 had, one by
one:

- **Stat Points.** 72 occurrences of "more than 32 in a stat" and 30 of the "508 EVs / 66 total" kind — by far the
  largest class. The plan's Step-2 callout, worked examples and pre-Showdown diagnostic (d) would catch these.
  This is the change most likely to work, and the diagnostic is the part that matters, not the prose.
- **Truncation.** 37 replies with no `<team>` block at the token budget. The 16,384 cap helps only where the
  provider honours `max_tokens`; the reduced-thinking retry is the fallback, and see section 3 for why that retry
  is not fair. Partly caught.
- **Illegal moves.** 32 "can't learn X". For decision models the diagnosis is right and the fix works:
  `microsoft_decision_1` picked Flip Turn on Greninja, and a decision model can only choose from the offered list
  (`draft_decisions.py:146-151`), so `species_options.js` did offer it. For LLMs the same errors are Gen-9 memory
  (Incineroar Knock Off, Toxapex Scald, Corviknight Spikes); filtering the offered list cannot prevent those, and
  the existing Showdown retry already catches them. The fix is real for one architecture and inert for the other,
  and the plan's test (section 5.2) only tests the JS filter, not the LLM path.
- **Illegal items.** 24 "item X does not exist in Gen 9". The item pool is already in the build prompt
  (`draft.py:140`, fed by `format_rules.js:52`), so the claim that the pool is hidden in Step 1 is a misdiagnosis:
  items are a Step-2 concept and the list was already there. The added warning against Gen-9 staples helps; the
  Step-1 move does nothing for this class.
- **Zero Megas.** Confirmed: `nemotron_3_5_super_vl.json` has no Mega Stone in any of its three teams. Moving the
  rules into Step 1 informs the model, but nothing checks the result, and the plan records no `mega_count`. A
  reader will not be able to tell whether c6 fixed it. Add the field and publish the share of drafts with a Mega.
- **Identical decision-model drafts.** Confirmed: `gpt_6_luna_decisions.json` has three records and one distinct
  team. Stochastic sampling fixes it, but it changes what the own-team number means for decision models: their
  draft becomes a draw from their distribution while their battle play stays argmax. Disclose that.
- **Dead and cross-species items.** `clef.json` carries `Rotom-Wash @ Light Ball`, a Pikachu-only item. The plan's
  filter removes cross-species *Mega Stones* only; Light Ball, Thick Club, Soul Dew and the orbs survive. Extend
  the filter to every species-locked item.
- **Item Clause repair bug.** Real (`repair_team.js:34,79-82,129-130`, read in source): an early repaired slot can
  take the item a later valid slot holds. Fixed correctly, but it affected 6/144 drafts, so it is a small win.
- **Multiple `<team>` blocks, merged headers, missing "Nature".** 12 + 4 + 4 occurrences; the targeted diagnostics
  catch them.

What stays uncovered:

- Strategy errors: no Mega, a Jolly Dragapult running Shadow Ball (a SpA-hindering nature on a special move,
  `clef.json`), a Torkoal with Solar Beam and no second sun setter (`nemotron_3_5_super_vl.json`). No validator
  catches these, and the per-draft W-L is too thin to attribute them (finding 9).
- LLM illegal moves, as above.
- The Mega Stone data the plan wants to print does not exist in `species_options.js`, which returns only
  name/types/abilities/moves (`species_options.js:20-26`, read in source). The fix needs a new field (the Mega
  forme's stone, types, stats, ability) and a dex lookup; the plan does not specify either.
- The repair fallback picks the *last* attempt that contains any `<team>` (`draft.py:333-337`), not the best one.
  The plan's "never overwrite `last`" fix points at `retry()` (`draft.py:267-270`), which is the message list, not
  the variable that decides the repaired team. Aim the fix at the selection at 333-337.
- The plan's framing ("fix all verified bugs before playing a single c6 match") overstates the validity impact.
  The prompt fixes mostly reduce retries; only 6/144 final teams were affected. The validity-relevant fixes are
  the ones that change the recorded team (Mega usage, decision diversity, dead items) and battle play
  (truncation, fallback).

Verdict: the prompt changes would materially reduce the largest error class (Stat Points) and fix the decision-model
diversity bug. They would not catch the strategic failure the plan leads with (zero Megas), and the species-option
fix is narrower than claimed.

## 3. The 5-turn pre-run test, the reduced-thinking retry, and the game count

**The pre-run test is too small and too route-dependent to be a gate.**

- Five turns cannot support a 20% threshold. With a true 20% truncation rate, P(≥2 of 5) = 0.26: one model in four
  that meets the standard is excluded. With a true 40% rate, P(≤1 of 5) = 0.34: one model in three that fails it
  is admitted. That is a coin flip, not a qualification (inferred: binomial).
- The five states are curated, not sampled. Draft build and the long late-game turn dominate tokens, and their
  weight in the projection is a judgment. The projection is not an estimate of `cost_per_game`.
- Five requests measure whichever upstream OpenRouter happens to route to. `provider_routing` pins only a few
  models (`config.yaml:150-155` for c5). A model can pass on a compliant upstream and play on a loose one, or fail
  on a bad one. The roster then becomes a function of routing luck, and the "DNF (failed turn cap)" list blames the
  model for a provider accident.
- The probe is paid-only. Free and local models are admitted without it, so the admission evidence differs by
  provider class, and a local model that truncates in play can void its opponents' games.

**The retry treats providers differently.** The trigger is `finish_reason == "length"`, which is provider-determined:
c5 measured 4,095-4,097 on strict endpoints and 7,024-16,441 on loose ones (section 1.2). The same model therefore
gets a reduced-thinking retry on one upstream and full thinking on another. The retry at 1024 is also a different
elicitation for that turn; c5's Solar ran out of room at 1024, so the retry can turn a truncation into a fallback
move, which is worse. It bills the first attempt as well, so models that truncate cost more than the projection
says. Separately, retrying empty `stop` replies "without burning a legality attempt" reclassifies model failures as
provider failures and lowers the measured `model_error_rate`; cap it and report it separately.

What an auditor would accept: pin the provider for every paid model in both probe and run; run the probe three
times and use the worst; apply the same probe to free and local models; keep the retry at the same budget with a
larger cap (or continue the truncated reasoning) instead of dropping to 1024; export `length_retries`,
`empty_replies` and the effective budget distribution per model.

**Dollars.** Assumptions: a 22-model roster (5 local, 2 free API, 9 cheap/mid API, 4 flagships of which 3 batched,
2 decision models); 42 games; the site's realised `cost_per_game_usd` from `site/src/data/models.json` scaled 1.6x for
the 8192 budget; 6 drafts at twice c5's per-draft cost (c5 median $0.006, expensive models $0.04-0.07, computed
from the 144 draft records). That gives about **$29** for the base roster, about **$36** for 54 games with 3 drafts,
plus **$32** if two Argon-class flagships ($0.24/game at 4096, `models.json`) are added, plus the $2-4 ablation.
Call it **$35-75**, with a tail if Opus-class models run many games. For scale, all spend recorded in
`models.json` (every version the site exports) is $53.47 over 5,754 games. The money is not the constraint.

**Wall clock.** Local games are the constraint, not API games: five local models x 42 = 210 games at 13.4 turns
(median, `models.json`) and 25-30 s a turn (`config.yaml:254,365`) is 20-33 hours of serialized generation, because
two local models never generate at once (AGENTS.md). Add local drafting (5 models x 6 drafts, several minutes each
at 45 tok/s) and batch latency (Claude/Sol ~8 min per turn, `config.yaml:585-586`): **2-4 days continuous**, 3-5
with seven local models. c5 played 1,506 rated games between its 13 Oct registration and the 21 Oct export, about
190/day (inferred: `c5.json` registered_at, `meta.json` generated_at); 924 games is therefore about five days at
c5's rate, consistent with the local estimate.

**Game counts I would run instead.** Dollars fit, so the count needs reallocating, not cutting. Use K = 3 drafts,
not 6: 27 own-team games (9 per draft, 9 pairs x 3) and 18 mirror games (9 vs PokéChamp, 3 per draft; 6 vs Max
Damage; 3 vs Chimps) = 45 games per model. That gives every draft 9 own-team games and 3 games against the
strongest bot, which is the minimum that can support a per-draft record and a per-model bot comparison. The plan's
24 own-team games over 6 drafts gives 4 games per draft; a 4-game W-L is 0/4 to 4/4 and a leave-one-draft-out range
will swing further than the CI it is meant to inform. The plan's 6 games vs PokéChamp give a 95% Wilson interval on
the win rate of roughly 0.30-0.90 for a 4-2 record; the BT graph narrows the rating gap somewhat, but not enough to
carry a headline.

## 4. Would c6 pass as Verified?

**Section 1, Reviewability: Full, achievable.** The plan's export list (section 1.1: `tags`, `ruleset`, `seed`,
`input_log`, per-turn `reasoning_tokens`, `finish_reason`, `upstream`, `served_model`, `attempts`), the `/methods`
per-model effective-settings table (2.3), the local-model manifest (1.2.4), the pinned `showdown_commit` (2.1.3)
and the prompts in the repo cover the rubric's list. Gap: `local_llm.gen` is still what starts the servers
(`config.yaml:276`, read in source). The plan adds a manifest and a serve script but does not say c6's runs use it.
If the runs still go through the private script, "harness fully disclosed" depends on an artifact that is not the
thing that ran. Also record the c6 commit SHA, not only the Showdown commit.

**2.1 Scoring: Pass.** The draft task is now fully specified in both stages, the 93/144 count is right, and the
repaired share is 6/144 (4%), well under the 20% threshold. Residual risks, all small: up to `max_autopilot` (0.2
proposed) of a rated game's turns can be the harness's default move, and a repaired team is a false negative for
those 6 drafts. The mirror-note defect below is a task-description error that could affect play, and must be fixed.

**2.2 Benchmark Consistency: Pass, with one condition.** `register()` refuses rule changes (`rulesets.py:85-101`),
`same_rules()` is to be tightened for c6+ (`rulesets.py:104-107`), and per-model changes are handled by
`settings_current()` and replayed (`rulesets.py:76-82`). The two ladders are two fits on one frozen version. The
condition: the roster and the dollar gate are part of the version's definition but are not rules in
`data/rulesets/c6.json`; a mid-version roster change would not be caught. Freeze and record both before the first
rated game.

**2.3 Elicitation: Pass.** 8192 thinking in a 16384 cap, the whole battle log, notes, no tools (stated as the
construct) is a defensible elicitation for this task. It is `Constraining` rather than `Sufficient` for the longest
thinkers (c5's hy4 thought to the 8,192 cap and still failed 15 of 26 turns, section 1.2), which the plan should
say on `/methods` rather than claim adequacy.

**2.4 Bias in Evaluation Setup: at risk — this is the item that decides the verdict.** The plan's own c5 finding is
that providers enforce the budget unevenly (section 1.2: 4,095-4,097 vs 7,024-16,441). The c6 policy sets one
global budget and relies on routing "where available"; its fallback (2.3.1) is explicitly provider-default reasoning,
and the plan never says whether c5's per-model `thinking_exceptions` (`config.yaml:137-149`) stay. If they do, they
are model-specific budgets by definition. If extra thinking helps, that is a material
model-specific advantage. The ablation is the right experiment, but the plan uses it to pick a number, not to test
whether uneven enforcement matters. Use it that way: if win rate is flat from 4k to 16k, uneven enforcement is
immaterial and 2.4 passes; if it rises, the plan must enforce the budget (pin providers or exclude models whose
providers ignore it), because transparency alone does not cure 2.4.

**Section 3.**
- *Elicitation and resource adequacy:* `Constraining`, not `Sufficient` — 8192 is below what the longest c5
  thinkers used, and there are no tools.
- *Scaffold fairness:* `Mix of model-specific and common scaffolds` — earned by the plan's disclosure of LLM vs
  decision-model interfaces (1.3, 2.3).
- *Contamination:* `—% public, no solution set`. Public environment and published transcripts are inherent; fresh
  drafts do not bound knowledge of the format, and exporting every prompt makes c6 training data for later models.
  Say that c6 is a one-time measurement.
- *Human completability:* `Not established` — acceptable under the rubric, and the plan's reasoning (2.4.2) is
  sound.
- *Score range:* not computed. The chimps give a floor and the top model a ceiling; add both to `/methods`.
- *Statistical adequacy:* `42 games, 6 drafts per model`. The rubric's ">= 5 runs" is met on the letter, but games
  within a draft and within a 3-game set are correlated; the parametric bootstrap (`rating.py:112-120`) assumes
  independence. The Dirichlet cluster bootstrap should be unconditional, not conditional on a c5 check.
- *Construct validity:* `Partially measures stated capabilities`. The mirror ladder measures play; own-team
  measures draft+play; nothing isolates drafting, and Main re-conflates. Claim "Partially", not three separate
  constructs.

**Overall: not Verified as written — one fix away.** Sections 1 and 2.1-2.3 are in good shape; 2.4 is the gate, and
the plan's own c5 evidence is the reason. If the ablation shows thinking does not help above the floor, or the plan
enforces the budget, c6 is a credible Verified. If neither, an auditor has a defensible Flawed on 2.4 — not on
2.1.

---

# Findings

**1. Main Rating counts play twice.** Section 1.3, 2.2.3. Own-Team already contains piloting; averaging it with
Mirror gives play a 2:1 weight against drafting. "50/50 composite" and "exact 50/50 weighting" (2.2.3) describe the
arithmetic on two Elos, not the constructs. Fix: report the two Elos and the difference (Own - Mirror) from a joint
fit; label Main "overall (play-weighted)" if kept. (Inferred from the plan's own definitions.)

**2. Six games against PokéChamp cannot carry the headline.** Section 2.2.4, 2.2.5. The homepage claim "N of M
models out-rate PokéChamp in mirror battles" rests on 6 direct games per model (1 per draft). A 4-2 record has a
95% Wilson interval of about 0.30-0.90; the BT graph narrows the gap but not to headline quality. Use at least 9-12
games vs PokéChamp, and state the claim as "models whose Mirror Elo CI lies wholly above PokéChamp's". (Inferred:
binomial.)

**3. The bot comparison is team-confounded across models.** Section 2.2.2, 2.2.5. "Exact same team" is true within
a game; across models each faces the bot on its own drafts, and a search bot's strength varies with the team. The
headline therefore partly ranks drafts, not pilots. This is a consequence of the fixed "no maintainer-invented
teams" decision that the document does not draw. Say it on `/methods`: the bot comparison answers "who pilots
better on their own drafts", not "who pilots better on a common team".

**4. The 16,384 draft cap does not fit the local context.** Section 2.1, 2.3. `local_llm.ctx` is 12,288 tokens per
slot (`config.yaml:278`) and `local_servers.py:157-158` passes it as `--ctx` with one slot per parallel game
(`ladder.parallel_games: 4`, `config.yaml:267`). A 6,000-token draft prompt plus a 16,384-token answer needs about
22k; even the plan's proposed `--ctx-size 16384` leaves less than the draft cap. Four slots of 22k will not fit
12.5 GB, and Ornith already spills at four slots of 12,288 (`config.yaml:411`, `local_servers.py:150-152`). Either
raise `local_llm.ctx` and cut slots for drafts, or keep a lower local draft cap and disclose the difference. (Read
in source: `config.yaml:278`, `local_servers.py:149-164`.)

**5. The global 8192 budget repeats the c5 defect the plan retires c5 for.** Section 2.3.1. c5's finding is that
providers enforce the budget unevenly (1.2). The c6 "primary setting" assumes compliance and pins only "where
available"; the fallback is provider-default reasoning, and the plan never says whether the per-model
`thinking_exceptions` stay (`config.yaml:137-149`). If thinking helps, this is 2.4. Make the ablation a test of win
rate vs budget, and make the rule explicit: enforce, or exclude. (Read in source: `config.yaml:137-149`; inferred
for 2.4.)

**6. The mirror/own-team switch is not specified end to end.** Sections 2.2.2, 2.4.1.
(a) `set_teams()` still chooses the mirror by `role == "control"` (`ladder.py:286-292`); a model-vs-model mirror
would still play each side's own team unless it is changed, and the plan does not say so.
(b) `_pair_matches()` (`ladder.py:183-189`) and `played_before` (`ladder.py:631`) do not filter by `match_kind`, so
an own-team set would count mirror games as played and stop early.
(c) `round_robin_ids()` includes controls (`ladder.py:304`); an own-team round robin must exclude them or
`set_teams()` will call `own_team()` on a bot and raise (`ladder.py:275`).
(d) `mirror_note()` says "a scripted control bot, not a language model" (`prompts.py:390-391`); in a
model-vs-model mirror that is false and would mislead the model. Branch the text. (All read in source.)

**7. `batch` cannot be added to `PER_MODEL_RULES` as written.** Section 2.1.3. `PER_MODEL_RULES` filters keys of
the ruleset dict (`rulesets.py:64,67-68`), and `batch` is an `AgentConfig` field (`config.py:367-371`), not a
`RulesetConfig` field (no such field in the class, read in source). Adding the string is a no-op. `current_rules()`
must build a `{config_id: bool}` dict from `app_cfg.agents` instead. Same for any per-model `local_ctx`.

**8. The pair-hash rotation leaves the draft alignment fixed within a pair.** Section 2.4.1. With K = 6 and 3-game
sets, `idx_a = h_a + g` and `idx_b = h_b + g`, so `idx_a - idx_b` is constant for the whole set: a model's draft 1
always meets that opponent's draft 4, and the `game // K_b` term never fires. That is the diagonal problem shifted
by a hash, not removed, and it makes the leave-one-draft-out range measure opponent-specific effects. Use a second
multiplier or a per-game hash for one side. Also define `pair_hash` as order-sensitive, or both offsets coincide.
(Inferred from the formula as written.)

**9. Six drafts x 24 games gives four games per draft, which cannot support the stability reporting.** Section
2.4.1-2. 24 / 6 = 4. A 4-game W-L is 0/4 to 4/4; a leave-one-out refit drops a sixth of the games and will swing
more than the CI it is meant to inform. Either K = 3 with 9 games per draft (see section 3), or drop the per-draft
record and the leave-one-out range. (Inferred.)

**10. The plan assumes 3-game sets but the config plays 4.** Section 2.2.4, 2.4.1. `games_per_set: 4`
(`config.yaml:263`) is "2 teams x 2 sides". The 24 = 8 pairs x 3 arithmetic needs `games_per_set: 3`; the plan
never lists that change, and with 4 the draft rotation and the "3 or 6 games/pair" schedule do not divide as
stated. (Read in source: `config.yaml:263`.)

**11. The smoke test against `heuristic` in `own_team` cannot run.** Section 5.3. `heuristic` has no `role:
control` (`config.yaml:911-913`), so `set_teams()` takes the non-control branch and calls `own_team("heuristic")`,
which finds no draft record and raises "has no team of its own yet" (`ladder.py:269-276`). Use a second drafted
model for the own-team leg, or give the smoke test a scratch draft. (Read in source.)

**12. The 5-turn probe is a coin flip at its own threshold.** Section 2.3.2. P(>= 2 of 5) is 0.26 at a true 20%
rate and P(<= 1 of 5) is 0.34 at a true 40% rate; a model's admission is close to random. The curated states also
do not weight the late-game turn as a real game does. Replace it with three real games under the existing
`ladder.ceiling` (`config.yaml:264-266`, `ladder.py:254-261`), which is already the cost-capped way to measure this,
or run the probe three times and use the worst. (Inferred: binomial.)

**13. The reduced-thinking retry is provider-triggered and changes the task.** Section 2.1.1, 2.1.4. The trigger is
provider-determined (c5: 4,095-4,097 vs 7,024-16,441), so the same model gets a cheaper second attempt on one
upstream and full thinking on another; c5's Solar ran out of room at 1024. It also bills the first attempt, so
truncating models cost more than the projection. Keep the budget and raise the cap, or continue the truncated
reasoning; report `length_retries` per model. (Read in source for the c5 numbers, section 1.2; inferred for the
effect.)

**14. The empty-`stop` retry reclassifies model failures as infrastructure.** Section 2.1.1. An empty reply with
`finish_reason: "stop"` can be a refusal or a format failure, not only a glitch. Retrying it 2-3 times "without
burning a legality attempt" lowers the measured `model_error_rate` and the autopilot rate for exactly the models
that fail most. Cap it, record `empty_replies`, and report it separately from `api_error`. (Inferred from
`results.py:50-56`, which counts all non-model sources together.)

**15. The repair fallback picks the last team, not the best.** Section 2.1.1. `draft.py:333-337` takes the last
attempt with any `<team>` block, even a truncated one with one Pokémon, and repairs that; an earlier complete but
illegal team may be closer. The plan's "never overwrite `last`" fix targets `retry()` (`draft.py:267-270`), which
is the message list, not this selection. Fix the selection: prefer the attempt with the fewest validator problems.
(Read in source.)

**16. The species-option filter is narrower than the plan claims.** Section 2.1.1, 2.1.5. It fixes the decision-model
path (verified: Flip Turn was offered to `microsoft_decision_1`), but LLM illegal moves are Gen-9 memory and the
filter does nothing for them. The cross-species Mega Stone filter also leaves dead species items
(`clef.json`: Rotom-Wash @ Light Ball). Extend to all species-locked items, and add a targeted "that move is not in
the list above" diagnostic for LLMs. (Read in source: `species_options.js:14,23-24`; draft records.)

**17. The Mega Stone data the plan wants to print does not exist yet.** Section 2.1.1. `species_options.js:20-26`
returns name, types, abilities and moves only; no Mega forme, stone, types, stats or ability. The fix needs a new
field and a dex lookup for `otherFormes`/`requiredItem`, for both LLM and decision prompts. As written the
instruction cannot be implemented from the current helper. (Read in source.)

**18. The speed-line item is based on a stale line reference and a misreading.** Section 2.1.4. `prompts.py:549-573`
is the Mega/Tera availability and opponent section; the speed verdict is `speed_line()` at `prompts.py:52-73`, and
it already compares against the possible range and says "either could move first" plus "unless a move has
priority". The residual issue is real but different: the range does not model Choice Scarf (x1.5), Swift Swim
(x2) or Mega speed changes, so a verdict can still be wrong. Either widen the range for known multipliers or drop
the verdict; do not "remove" a hedge that is already there. (Read in source.)

**19. The roster and the cost gate are not pre-registered.** Section 2.3.2-3. The plan says "pre-registered cost
gate (e.g., `max_projected_entry_usd` ...)" without a number, and "curate ~20-25 models" without an inclusion rule.
A gate chosen after seeing the projections is not pre-registered, and a roster chosen after the probe is a post-hoc
field. Fix the list and the number before the first rated game, and record both in `data/rulesets/c6.json` (or a
sibling file) so 2.2 is checkable. (Read in source: the plan's own wording; `rulesets.py:85-101` for what is
recorded.)

**20. The bootstrap assumes independent games.** Section 2.4.2, 5.1. `compute_ratings()` replays each game with the
fitted probability (`rating.py:112-120`), which ignores that games share a draft, an opponent and a set. The plan
makes the Dirichlet cluster bootstrap conditional on a c5 check. Make it unconditional: with 6 drafts and 3-game
sets the design effect is likely above 1.5, so the published CIs are too narrow by a visible margin. (Read in
source: `rating.py:112-120`; inferred for the design effect.)

**21. The plan's own new models are not in the registry.** Section 2.3.1, 2.3.3. "Gemini 4 Hydrogen" and "Gemini 4
Neon" appear only in the plan; they are absent from `config.yaml` and `site/src/data/models.json` (searched both,
read in source). The whole primary/fallback elicitation decision is gated on two models that have never been run,
and the $2-4 ablation includes them. Either add them to the registry with prices and a first probe before the
decision, or base the decision on models that exist (`qwen3_8_flash`, `deepseek_v4_1_flash`, Sonnet). The ablation
also omits the one model whose c5 exception was needed (`claude_sonnet_5_5`, `config.yaml:140`), which is the
model the global-budget choice most affects.

**22. `gpt_oss_20b` is asked to anchor two different quantities at 1500.** Section 2.2.3. It is a local 20B model
(`config.yaml:381-390`) and the c5 anchor (`config.yaml:219`). Fixing both its own-team and mirror ratings at 1500
asserts that its drafting is exactly as good as its piloting and removes its own uncertainty from the bootstrap.
The assertion may be harmless, but it should be stated, and the two fits should carry their own anchor uncertainty
or a sensitivity check at another anchor (the plan already has the LLM-only refit; add an anchor-swap refit).
(Read in source: `config.yaml:219,381-390`; inferred.)

**23. `ladder.ceiling: {c6: 6}` is too small to test the thing it is for.** Section 2.3.3. Six games per model
against free opponents will not reveal a 20% truncation rate or a drafting bug that appears in one draft of six.
The ceiling is the right mechanism; set it to 9-12 (one 3-game set against each of the three bots plus the anchor)
so the check sees every draft at least once. (Inferred; `config.yaml:264-266`.)

**24. The `/methods` "no-tools player-view" claim needs one qualification.** Section 1.2.3, 2.3. The prompt is
single-request and tool-free, which is the stated construct, but `battle_state: 3` includes the whole battle log
and the model's own notes, and the plan adds `input_log`/`seed` to the export. A reader could conclude the model
sees only what a human sees on screen; it also sees its own earlier reasoning verbatim. State both. (Read in
source: `prompts.py:510-541`.)

**25. A model with one ladder incomplete has no defined Main.** Section 2.2.5. "bots show —" is specified, but a
model with 24 own-team games and 0 valid mirror games (all voided) would also show —, and the plan does not say
whether it is ranked, provisional, or excluded from the headline. Define the minimum for each ladder and what the
headline does with a one-sided model. (Inferred from 2.2.5.)

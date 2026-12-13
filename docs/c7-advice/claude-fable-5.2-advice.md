c7 advice, 2026-12-13

Adviser: Claude Fable 5.2. Marks: **[read]** I read the cited lines; **[inferred]** reasoned from lines I read, not
run; **[brief]** taken from brief.md, unchecked (runs/ is off limits); **[computed]** my own arithmetic. Of `ladder.py`
I read lines 85-176, 420-459 and 905-1016 only. A citation with no mark is [read]. I read no other adviser's file.

## 1. Freeze in layers, so a mistake costs what it should

A frozen version can make four kinds of mistake, and only two can't be recovered:

| Layer | What is in it | A mistake here |
|---|---|---|
| Game | every byte a model reads or sends, its request settings, drafts, simulator, bots | spoils every game it touched; only replaying fixes it |
| Record | what each game writes down | what wasn't recorded can never be added (c5 had no `served_model`, plan:164) |
| Judgment | voids, fault rate, withdrawals, admission, game counts, the rating fit | recomputable from the games at no cost, unless it stopped games from being played |
| Operations | order of play, retries, parallelism, logs | costs time only |

All three c6 failures are judgment or operations; the brief names no defect in what a model read or sent
(brief.md:20-36) [inferred]. But c6 prices them as game mistakes: a game belongs to a version by its id
(`results.py:41`) and counts only if its recorded rules equal the stored rules whole (`rulesets.py:303-304`), and those
rules mix request settings with thresholds, the schedule and the roster (`c6.json:29-140`) [read]. So fixing one stop
rule means a new version and a full replay. That coupling, not any single bug, is what c7 should remove.

**Change: two hashes.** `game_rules` (prompt code, request settings, Showdown commit, format, drafts, bot code; the
per-model entries compared per player, not as one map) and `run_rules` (thresholds, schedule, roster, caps, stop
rules, the hash of the judgment code). A game is rated on a board when its game hash and its two players' entries
match the board's. A run-rules change is still a new version with its own preregistration, but it replays nothing.

What that buys:

- **c7 can be c6's game layer byte for byte with fixed run rules, and keep c6's games.** 716 rated games and $16.04
  [brief, brief.md:17-18] stay; c7 pays only for the games c6 never played. The plan says the local GPU, not
  dollars, limits a run (plan:258) [read], so the saving is mostly days. I recommend this. It means c7 changes
  nothing a model reads or sends: prompt wishes, routing filters and batching changes wait for c8.
- **A new model joins without a new version.** Today the roster is inside the frozen rules (`c6.json:67`) and
  `per_model` is compared whole (`rulesets.py:292`), so GPT-6.3 Astra (`config.yaml:926`) needs a new version
  [read]. With per-player entries the roster is append-only under a published inclusion rule, and each newcomer gets
  a preregistration supplement (settings, draft hashes) before its first game.

What to tell Epoch, and the risk. Rubric 2.2 asks for a version bump when "scorer, instructions, or ground truth"
change (rubric:63) [read]. Carrying games across a bump is defensible only if stated before c7's first new game:
which hash is equal, that the run-rule changes are structural (none reads a result), and each game's original
version in `outcomes.json`. Publish beside the board a refit on c6-run games alone and one on c7-run games alone. A
reviewer may still call it an amendment by another name; the answer is that c6's board stays published unchanged.
It also keeps c6's drafts, where the contamination statement promises fresh drafts and seeds per version (plan:115):
that sentence would have to change. If the user would rather not argue either, c7 is a full run, and everything
below still applies.

## 2. One bug class, at least five instances: a model that can't play blocks models that can

`gate.admit` walks `schedule.roster` (`gate.py:109`) while the planner gets `contestants`, the roster minus no-team,
withdrawn and resting models (`ladder.py:437-452`, `960`) [read]. Two definitions of who is in the run. Every model
the second drops and the first still waits for is a block at `gate.py:112-113`:

1. Ling 3.1 Flash, no legal team [brief; its 4 drafts are all `played: false`, prereg:1138-1166, read].
2. DeepSeek V4 Pro: 2 of 6 drafts played (prereg:292-334), under `min_legal_drafts` 3 (`c6.json:140`). It sits after
   Ling in the roster (`config.yaml:234-235`), so it is the next block once Ling is passed over [inferred].
3. **A model that fails its check run on fault rate.** Its games leave `state.matches` (`ladder.py:142-151`);
   `admit` builds `gone` from those matches (`gate.py:101`), so the model is no longer in it (`results.py:205`);
   `check_run_done` counts rated games, now zero (`gate.py:85-87`, `ladder.py:106-110`), and the loop breaks. The
   gate's own expected outcome stops everyone behind it [inferred; write the test before anything else].
4. A model resting in its check run ("sits out the rest of this run", `ladder.py:1000-1005`) [inferred].
5. A batched model in its check run: checked models behind it wait out its batches (529 minutes for one, brief.md:35)
   [inferred].

Check the prepared patch against all five. The durable fix is one function that gives every roster model exactly one
state (check run, admitted, each terminal state, paused, held), used by `admit`, `plan_wave`, the export and the
simulation. Admission order should only matter when money is short: admit a checked model when its cost fits after
reserving the estimated entry cost of every undecided model ahead of it. c6 spent $16 of $60 [brief], so the strict
order protected a limit that never bound.

The run also ends the same way whether finished or stuck: "no model has games left to play" (`ladder.py:967-970`)
[read]. c7: an empty wave with any model outside a terminal state exits non-zero and names who waits on whom.

## 3. The five proposals

**1. Only a served model name stops a model; hosts shown, not judged. Change.**
Take the first half: with `session_id` "per game and player" (`c6.json:207`) an unpinned model is routed afresh each
game, so a 10-game reference (`c6.json:127`) samples at most ten hosts and the pair check was likely to fire
(`results.py:181-192`) [read; the routing behaviour inferred]. But a name-only rule keeps two faults. The code's
own docstring says one model can return different strings from different upstreams (`results.py:171-173`), so a new
host can still bring a new name; and one attempt in one game is enough to stop (`results.py:188-192`) [read]. A name
change is neither necessary nor sufficient evidence of new weights. So: a name outside the reference **pauses** the
model and flags the row; its games stay rated and each already records its served name (plan:164); the maintainer
publishes the evidence and either resumes it or marks it final, in the changelog. Missing telemetry must show as
"not reported": today an empty reference never triggers (`results.py:189`) [read]. A paused model must stay in the
planner's counts (section 4, second point).
**Drop the quantization routing filter for c7.** Routing is a request field (`client.py:287` sends `provider.only`)
[read], so it is game layer and would forfeit section 1. Fewer hosts also means more unavailable models, and
quantization labels are the hosts' own claims [my memory of OpenRouter, unverified]. Publish a per-host table
(games, win rate, fault rate) from the recorded upstreams instead.

**2. Say what is a rule and what is operations. Take, with a test instead of a list.**
A list will miss the next case. The test: a fix is operations when (a) the game hash is unchanged and (b) the export
run on the games already played gives the same ledger before and after (every game's status, every model's state,
ratings within `verify_audit`'s 0.1). The admission patch should pass, since it changes no played game and no terminal
state [inferred; I have not seen the patch]; "hosts are not judged" fails (seven rows change), so it is a rule. Add a third class, **conformance**: the code disagrees with a published worked case (proposal 3);
fixing the code toward the case is allowed mid-run and logged. Add a **precedence clause**: the worked cases bind;
a case they don't cover defaults to the least destructive action (pause, nothing un-rated) and is settled in the
next version. c6 has no such clause, which is why the gap between plan:162 and `results.py:181` can't be settled.
c6 already did this informally: the preregistration pins commit 148eb362 (prereg:5), and 07a61b8d changed
`ladder.py` on 11 Dec, mid-run, because c5's registry caps were stopping c6's API models at 8 games [read: git log
and that commit]. Nothing but git records it, and a match records no repo commit (no such field in
`telemetry/breadcrumbs.py`; drafts have one, `draft.py:439`) [read by grep]. c7: every match records the commit it
was played at; a published changelog lists each mid-run fix with its class, commits and the ledger diff.

**3. Generate each withdrawal rule's wording from the code's settings. Change.**
It would not have caught c6's drift: the setting was right (`check_run_games: 10`, `c6.json:127`) and the difference
was in logic, pairs against names (`results.py:181`) [read]. Keep generated numbers, and add **worked cases**: one
fixtures file per stop rule (inputs, verdict: "host changes, name the same: plays on"; "fault rate crosses in game
30"; "no legal team: skipped by admission"). pytest runs them, /methods prints them, the preregistration hashes
them. Also publish a hash of the judgment code (`results.py`, `gate.py`, `schedule.py`, `rating.py`,
`thinking_tag.py`) in the preregistration and changelog. Not inside each game's rules: exact equality
(`rulesets.py:303-304`) would un-rate every game at the first fix. `PROMPT_CODE` covers none of them
(`rulesets.py:33-35`) [read].

**4. Rehearse the full schedule on the real roster with free models, no hand edits. Take the aim, change the means.**
The hand edit was not the root cause. `ladder simulate` calls `schedule.simulate`, which runs `plan_wave` with every
model admitted (`schedule.py:277-289`, `cli.py:892`), and does its own admission sum (`cli.py:914-921`).
`gate.admit` is called only by the real run (`ladder.py:964`) and by tests [read by grep]. No roster could have
shown the block in simulation [inferred]. And free models can't rehearse the paid paths: a cost of 0 is the free
tier (`schedule.py:36-37`), so no cost gate, no bridges, no multi-host routing, no batch [inferred]. Instead:
- Drive `two_ladders_run` itself with scripted stand-in players behind the real roster ids and drafts: instant
  moves, no API, injected telemetry (cost, upstream, served name, faults, batch delay).
- Inject each event once: no legal team, a check-run fault DNF, a model resting in its check run, a host change, a
  name change, a late fault-rate crossing, a bridge stopped, a model over the per-entrant ceiling, the cap reached.
- Assert at the end: every roster model in exactly one terminal state with a reason, `exact_counts` clean on the
  real state (`schedule.py:202-226`), and a non-zero exit otherwise.
- **Replay c6's recorded games through c7's judgment code** and publish who it would stop and when. It is free, and
  it is the only test on real multi-host telemetry.
- State the principle: a stop rule on a signal first recorded in this version is report-only for that version.
  The plan back-tested the fault rate and the thinking tag on c5 (plan:241, 248) and could not back-test the
  served-model rule, because c5 never recorded the name (plan:164) [read]. That rule is the one that misfired.

**5. Review every permanent stop: final or recoverable. Take, with the default written down: a stop is a pause
unless continuing would spend money the cap doesn't have.** No game already played is made invalid by a later game,
so nothing else needs to be final. The stops I found:

| Stop | Where | c6 | c7 |
|---|---|---|---|
| DNF (no legal team) | `ladder.py:437-452` | final before game one | final; a terminal state admission skips |
| DNF (fault rate), check run | `results.py:204-211` | final, games unrated | final, judged once on the whole check run |
| DNF (fault rate), later | same; plan:250 | final at any wave, all its games un-rated | row unranked at the end; games stay in the fit |
| Served model changed | `results.py:212-215` | final | pause (proposal 1) |
| Not run (cost) | `gate.py:124-128` | final, kept only in `c6.run.json` [inferred] | decided again at the run's end if the cap has room, in order |
| Resting | `ladder.py:1000-1005` | until the command is rerun, no label [inferred] | "incomplete: unavailable" after N rests; never blocks |
| Held tier | `config.yaml:374-381` | recoverable | same |

## 4. What is missing

- **The fault-rate rule is a repeated test and its late form is expensive.** It fires the first time the running
  rate passes 10% after 40 decisions (`results.py:208`), looked at every wave. With 10 decisions a game (plan:172)
  over 42 games, a model whose true rate is 6% is withdrawn about 15% of the time and one at 7% about 28%; one look
  at 100 decisions gives about 4% and 9% [computed: 20,000 simulated runs, a look after every game, independent
  decisions; faults that cluster in a game make it worse]. A late DNF un-rates the model's games (`gate.py:142-147`), which takes them out
  of its opponents' counts (`ladder.py:142-151`, `106-110`), so exact-count paid models are scheduled, and billed,
  again [inferred]. c7: judge once on the whole check run; afterwards the rate only un-ranks a row. "Games a model
  spoils count" (plan:171) already says this.
- **A stopped model's games vanish from its opponents' counts.** The planner counts a model's games only against
  current `contestants` (`schedule.py:99-104`), and a withdrawn model is removed from them (`ladder.py:444-447`,
  `960`). So the seven stops keep their 116 games rated [brief], but each opponent loses planner credit for its
  games against them, is scheduled past its tier's count, and costs more than `gate.tier_games` projected
  [inferred]. Count games against every model that ever played, stopped or paused.
- **Structural models have no succession rule.** GLM 5.3 Flash is a named bridge (`config.yaml:221`, `c6.json:47`)
  and one of the seven stopped (brief.md:29). `plan_wave` drops a bridge that isn't a contestant (`schedule.py:85`),
  so later models get two bridge games, not the published three (plan:217) [inferred]. c7: bridges and the anchor
  are local or host-pinned models no provider event can stop, with named substitutes in the rules.
- **Missing cost reads as free.** `check_run_cost` sums `cost_usd` with a default of 0.0 (`ladder.py:925-927`,
  `gate.py:52`) and `tier_of` calls 0 "free" (`schedule.py:36-37`); a paid model whose provider reports no cost
  would get the free tier's open-ended counts and absorb overflow (`schedule.py:140-142`) [inferred]. A paid model
  with no cost figure should be undecided, never free. The thinking tag already treats a missing count this way.
- **One rule, three sets of games.** `withdrawals` gets the games left after rule exclusions (`ladder.py:145`),
  every game on disk for the version (`ladder.py:444`) and the games left after un-rating (`gate.py:101`) [read].
  Void games count toward the fault rate in all three (only `outcomes` drops them, `ladder.py:154`), while the
  thinking tag counts rated games only (`ladder.py:159`) [inferred]. Its docstring says withdrawn models' games "stay published and rated"
  (`results.py:199-200`) while `gate.unrated_models` un-rates DNFs (`gate.py:142-147`) [read]. One definition, in
  the worked cases.
- **Decisions that can't be recomputed sit in an untracked file.** `c6.run.json` holds admissions and Not run
  verdicts (`gate.py:10-11`) and was untracked at the start of this session (git status) [read]. Commit it after
  every wave, and record with each decision the numbers it was made on (spent, reserved, left, per-game cost).
- **The preregistration is incomplete for held models.** It has 39 models (prereg, counted) for a roster of 45
  (`config.yaml:225-237`): the six held models draft only when the hold lifts (`ladder.py:436`,
  `config.yaml:369-373`) [read; the difference inferred]. Their settings are frozen but their draft hashes are not
  published before game one, which plan:163 promises. c7: a dated supplement before a held model's first game.
- **Batching.** Only the two Sol models are batched (`c6.json:943`, `1073`). GPT-6.2 Sol is estimated at $0.11 a
  game (`config.yaml:381`), so half price saves about $2 over 42 games [computed]. The flag is game layer
  (`rulesets.py:119-122`): with section 1 it stays in c7 with the prepared carry-over; drop it at the next game-layer
  version unless it saves more than a few dollars a model.

## 5. What Epoch's reviewers will weigh

- 2.2 (rubric:61-65): "operations, fixable mid-run" is the riskiest sentence in c7, because a mid-run change to
  scoring code is the rubric's own example. The ledger-diff test in proposal 2 is the evidence that a fix was not one.
- 2.1 and 2.3 (rubric:55, 72): c6's games are valid, but 16 of its 39 drafted models had their play cut short by the
  harness (seven stopped, nine never admitted; brief.md:20-33) [brief; my count]. A reviewer can read that as
  infrastructure failure independent of the model. Give c7 a published target: no row shortened by a harness rule
  unless the model failed a worked case.

## 6. First steps

Decide section 1 (keep c6's games, or a full run): everything else depends on it. Then the test for section 2's
third block, the one-state function, the worked cases, and the rehearsal on the real loop, before anything is frozen.

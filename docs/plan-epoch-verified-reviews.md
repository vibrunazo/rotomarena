# Implementation Plan (Epoch Verified): record of the reviews

This file is the history of `docs/plan-epoch-verified.md`: what each round of reviews said, what is taken, what isn't,
and why. It is not needed to carry out the document. Section numbers such as §4 or WS2.2 refer to the document;
`plan:N` is a line of it at the commit reviewed.

The review files in `docs/` are overwritten by each round.

---

## 1. Round one (2026-12-01, taken on 2026-12-06)

Removed from the working tree on 2026-12-06 at the user's request, so that round two started clean. Its record
(`docs/plan-epoch-verified-reviews.md`) and its nine review files are in git at commit `2ef4012`; the plan it
reviewed is at `5039987`. Round two's judgements below lean on two of its tables where a point came back: "not take"
(1.4) and "claims that did not hold" (1.5).

---

## 2. Round two (2026-12-06)

**State: taken on 2026-12-06.** 2.10 changed several of 2.4, 2.5 and 2.9's recommendations before the user answered; where they differ, 2.10 and 2.11 are what was taken. 2.12 says where each change went.

Eight reviews of the document at `2ef4012` are in `docs/`. The round was a clean slate: reviewers were told not to
read round one from git, were given the user's fixed decisions by name (c5 and s4 retired; no rated relay; no record
deleted; no maintainer-invented team; decision models stay; the three bots on the ladder; unaffordable models need
not run) and were told everything else in Phase 2 is open. Each answered the user's four questions first.

| Review | From | Note |
|---|---|---|
| `claude-opus-5.5-review.md` | Agent tool, `opus`, effort high | 302 lines. Flagged by `round.py check` (1 of 20 quotes found): its quotes are source lines and its own wording of what a reader might conclude, not plan text. Read with care; its source claims held. Opened 10 draft files, projects no rates from them |
| `claude-fable-5.2-review.md` | Agent tool, `fable`, effort high | 374 lines, check ok. Ran a read-only tally over all 48 draft files where the prompt said a handful (aggregate counts only). The file grew by nine lines after this session first read it (finding 1 reworded); reread |
| `deepseek-flash-review.md` | Hermes, OpenRouter `~deepseek/deepseek-flash-latest`, `max`, $0.19 | 384 lines. Flagged (3 of 17), same reason as Opus. Tallied all 144 draft records |
| `gpt-6.2-sol-review.md` | Hermes, OpenRouter `openai/gpt-6.2-sol`, `medium`, $0.67 | 95 dense lines, check ok |
| `minimax-m4-review.md` | Hermes, OpenRouter `minimax/minimax-m4`, `xhigh`, $1.59 (16.8M tokens in, 97% cached) | 416 lines (400 asked), check ok. It trimmed its file after this session first read it; the finding list was rechecked |
| `gemini-4-carbon-review.md` | Hermes, Google's API, `gemini-4-carbon`, `high` | 222 lines. **The run ended on Google's HTTP 402, "prepayment credits are depleted"**, after 22 calls and 5.5M tokens in; the review had been written and reads complete through its eighth finding. Cost not reported (round one's was $4.22). Flagged (4 of 22), same reason as Opus. One arithmetic slip, in 2.7 |
| `gemini-4-hydrogen-review.md` | Antigravity `agy`, `gemini-4-hydrogen-xhigh`, started in the repo, no shell | 132 lines, check ok |
| `gemini-4-neon-review.md` | Antigravity `agy`, `gemini-4-neon-xhigh`, started in the repo, no shell | 196 lines, check ok |

OpenRouter cost $2.45 for three reviewers. `git status` after the round shows the eight review files and nothing else
changed by a reviewer.

**Status** in the tables below: **C** checked in source or data by this session on 2026-12-06; **R(n)** read in
source by n reviewers, not rechecked; **V** to verify, by the test named.

### 2.1 The user's four questions

All eight reviewers were asked all four, in the user's words.

**1. "The Dual-Ladder Design (Main 50/50, Mirror Elo, Own-Team Elo). Is it a good strategy to achieve the goal of
being able to compare how good models are at drafting, how good are the models at playing pokémon battles, how good
are the models compared to bots and random chance? All while staying epoch verified."**

Two ladders are the right split and stay inside the fixed decisions (8 of 8). None of the three numbers is what the
plan calls it, and no number measures drafting.

| Number | What it measures | What it can't | Wrong reading |
|---|---|---|---|
| Own-Team Elo | Draft, bring three and play, against others doing the same, sets hidden | Drafting apart from play; anything about bots or chance (no bot is on it) | "A drafts better than B" |
| Mirror Elo | Bring three and play when both sides hold the same six and the model is told so; the only scale with the bots | It is not draft-free: 12 of a paid model's ~18 mirror games are bot games on the model's own drafts. Against bots it is not symmetric (2.3, rows 2 to 4). Hidden-information play is never tested | "X out-plays PokéChamp" from point ratings on six games |
| Main | The mean of the two. With Own = play + draft and Mirror = play, it is play + half the draft effect | A drafting/battling split; a win probability; any bot or chance reference (bots show `—`) | "Half drafting, half battling" |

- Own − Mirror is the nearest thing to a drafting number. At 24 and 18 games its interval is about ±250 to ±270
  by Opus's and Fable's reading of c5, and ±315 from the widths in 2.3 row 28. It also carries hidden-versus-open
  information and the anchor's own drafts.
- Under "no maintainer-invented team" drafting has no chance baseline and no bot baseline. Chimps is a floor for
  play only (Opus, Fable, Deepseek, Sol). The plan doesn't say so.
- What they would do: one joint fit giving Play, Draft and their sum (Opus, Fable, Carbon, Neon; Deepseek as "the
  difference from a joint fit"); drop the composite as headline and add a fixed-pilot draft diagnostic (Sol); keep it
  and add Own − Mirror with its interval (MiniMax). Hydrogen lists defects and no alternative. Decision 1.
- Epoch: the design itself doesn't endanger Verified; describing the columns as more than they are does (the
  rubric's "as described").

**2. "The New c6 Drafting Prompt & Harness. Would it help fix previous errors?"**

Mostly yes for what it aims at; the diagnosis is partly wrong and several fixes don't work as worded.

| c5 error | In c5's 144 drafts (C, this session's tally unless marked) | Would c6's change catch it? |
|---|---|---|
| Rules missing at the pick step | 16 of 48 models have no Mega Stone on any team | Yes for the rules. Item Clause, level 50 and bring-3 were already there (2.3 row 1). Step 1 still can't say which species Mega Evolve, and says "Banned items: none" |
| Stat Points read as EVs | 144 problem lines, the most of any class, but in 4 drafts by 3 models | Yes; the diagnostic matters more than the callout. Showdown's own "508 EVs" line misleads and should be suppressed (Fable, Neon) |
| Answer cut off | 48 of 405 attempts ended `length`; about 23 drafts had a no-team reply (Fable) | The 16,384 cap: mostly. The reduced-thinking retry: not for local models or models that ignore thinking controls, which were the ones cut off most |
| Sets run together, several `<team>` blocks | Fewer than six parsed in 8 drafts, several blocks in 4, merged sets in 3 (Fable, R1). All three MiniCPM drafts ended as one real Pokémon and five fillers | The diagnostic fits. A 2B model ignored an exact message four times (Opus); fixing the format on the harness side would work |
| Gen 9 items | 31 item lines in 11 drafts | Partly: the plan's list names an item never seen and omits two that were (Fable). Build the warning from the rejected item |
| A cut-off reply wiping earlier fixes | GPT-OSS draft 1 (R3) | Yes, if the fix is aimed at the right lines (2.3 row 10) |
| Illegal options offered | Two lines each of "Greninja-Bond does not exist" and "can't learn Flip Turn", one model | Battle Bond: yes. The Flip Turn example is wrong (2.3 row 12) |
| Item Clause repair bug | 6 drafts repaired | Not as worded: it would strip every valid item (2.3 row 11) |
| Decision models: identical drafts, wrong stones | 6 of 11 decision models drafted three identical teams (the plan names one); 23 wrong-stone slots on 4 models, all recorded legal (MiniMax, R1) | Stones: yes, for decision models only. Sampling: disputed (2.8) |

Still uncovered: dead species-locked items such as Light Ball (Deepseek, Neon, Hydrogen, Carbon, Opus); wrong Mega
Stones on the LLM path; invalid nature names; repairs seeded alike for every draft; decision models never shown
Champions' build rules; a prompt that says "you will play this team yourself"; nothing recording which options a
model was shown.

**3. "Check whether our 5-turn pre-run test (used to skip models that are too expensive or keep getting cut off) and
our "retry cut-off turns with less thinking" rule are fair across different providers and convincing to an Epoch
auditor. Also check if running 42 games + 6 drafts per model across 20–25 models is actually realistic on a solo
budget, or if the game count needs tuning."**

Neither rule is fair or convincing as written (8 of 8). The run is affordable; time, not money, is the limit.

- **The pre-run test.** Five samples can't carry a 20% gate: "over 20%" means two of five, so a model that truly
  truncates 30% of turns passes 53% of the time and one at 10% fails 8% of the time (C, binomial). It is applied to
  paid models only (6 reviewers). Five requests sample whichever upstream answered. Unrelated states get no cache
  hits, which overprices caching providers, and batched models are probed on a path they don't play (Fable, Neon,
  Carbon, Opus, Sol). The cost gate has no number.
- **The retry.** A per-request thinking change exists only for OpenRouter-style providers; llama.cpp fixes the budget
  when the server starts; providers that ignore thinking controls get the same reply twice and two bills; budget-based
  and effort-based providers read "1,024" differently (2.3 rows 17 and 18). A loose upstream that thinks to the cap
  is then given a second call that a compliant one never needs (Carbon, Neon). Nothing records what each attempt was
  asked (2.3 row 20).
- **Dollars and hours**, each reviewer's own assumptions:

| Reviewer | Whole run | Wall clock | Would run instead |
|---|---|---|---|
| MiniMax | $30 to $35 | 45 to 60 h | 15 models at 66 games (same total, ±124 where 42 games give ±157) |
| Hydrogen | $28 to $47; $75 to $120 with three to five unbatched flagships | 35 to 55 h | 18 own + 16 mirror |
| Neon | $41 at 4k, $51 at 8k | 34 to 58 h; GPU 75 to 100 h at six games a pair | Slow local models paired by neighbours; three a pair; two games each against Chimps and Max Damage |
| Deepseek | $35 to $75 | 2 to 4 days | Three drafts, 27 own + 18 mirror |
| Fable | $45 to $80 | 4 to 6 days | 42 kept, split differently; 30 for models at $0.25 a game or more |
| Carbon | $48 to $75 at 4k, $80 to $135 at 8k | GPU 43 to 70 h, 60 to 95 h at 8k | 18 own + 18 mirror at a 4,096 budget |
| Sol | provision $70 to $150 | 20 to 70 h | 12 to 16 entrants, three drafts, 12 own + 13 mirror, topped up later |
| Opus | $110 to $140, high case $210 | 3 to 4 days running, 1 to 2 weeks on the calendar | 18 own + 15 mirror, two a pair for the cheap tier, one Gemini 4 |

  Opus is the outlier because it gives cheap and mid models about 120 games each (c5's caps) and prices the two
  Gemini 4 models at $0.25 to $0.50 a game. Those two, with GPT-6.2 Sol, are in no registry, so every figure for
  them is a guess (2.3 row 27). For scale, every version played so far sums to $53.47 in `models.json` (C).
- **Where they agree on counts:** the local GPU stream sets the length of the run; the "everyone" tier at six games
  a pair roughly doubles it (Hydrogen, Neon, Fable); three games against Chimps and three against Max Damage tell
  almost nothing about a model that wins them (Hydrogen, Neon, Opus, Fable); 42 games give a ranking of tiers, not
  of neighbours (2.3 row 28).

**4. "The plan as written c6 still would pass as epoch verified?"**

Not securely. No reviewer says yes to the plan as written; all eight say the gaps close before the freeze.

| Reviewer | Verdict on the plan as written |
|---|---|
| Opus | More likely Verified than Flawed, not secure; 2.4 close to a coin flip |
| Fable | Probably Verified with caveats, if three things close first |
| MiniMax | Plausibly Verified, not as written (Section 1 gaps, the 2.2 fingerprint) |
| Deepseek | Not Verified as written, one fix away (2.4) |
| Sol | No defensible Verified verdict on a plan; attainable with narrower claims |
| Carbon | Not yet; high risk of Flawed on 2.1 and 2.4 |
| Neon | Borderline, likely Flawed as literally written; easily upgraded |
| Hydrogen | Flawed as written on 2.1, 2.2 and 2.4; recoverable |

| Rubric item | Where the reviewers land | What decides it |
|---|---|---|
| 1 Reviewability | Full once Phase 1 lands (6); Partial or not yet adequate (MiniMax, Sol) | Settings and metrics per attempt, the model actually served, the draft prompt and options as sent |
| 2.1 Scoring | Pass at risk (Opus, Fable, MiniMax, Deepseek); flag risk (Sol, Carbon, Neon, Hydrogen) | The mirror note, bot asymmetry, voided model-fault games, repaired teams |
| 2.2 Consistency | Pass with a hole (7); flag (Hydrogen) | A fingerprint that covers what c6 changes; no amendments; per-model rules frozen |
| 2.3 Elicitation | Pass (7); not demonstrated (Sol) | Local context that holds the budget |
| 2.4 Setup bias | At risk or flag (Opus, Deepseek, Sol, Hydrogen, Neon); pass if the fallback goes and the asymmetries are disclosed (Carbon, Fable, MiniMax). The item most often named as the one that decides the verdict | Budget enforced by some upstreams only; the fallback branch; the paid-only gate; the retry |
| 3 | Scaffold: mix. Human: not established. Construct: partially measures. Statistical: 42 games meets "5 runs"; intervals omit draft variance | None disqualifies |

### 2.2 What the reviewers agree on

| Theme | Raised by |
|---|---|
| Main is not half drafting and half battling: play is in both halves | Sol, Hydrogen, Neon, Carbon, Opus, Deepseek, Fable (MiniMax: the weight is unjustified) |
| No column isolates drafting | All 8 |
| Mirror is not draft-free: bot mirrors use the model's own drafts | All 8 |
| The mirror note is false in a model-against-model mirror | Sol, Hydrogen, Carbon, Opus, Deepseek, Fable, MiniMax |
| Bot mirrors are not symmetric: the model is told the bot's sets, PokéChamp isn't | Opus, Fable, Carbon, Neon, Sol, Hydrogen (MiniMax read the same code and calls it fair) |
| Max Damage never Mega Evolves and has no team-preview logic | Hydrogen, Neon, Carbon, Fable, MiniMax, Sol |
| Five probe states can't carry a 20% gate | All 8 (paid-only: Sol, Hydrogen, Carbon, Deepseek, Fable, MiniMax) |
| The reduced-thinking retry differs by provider and doesn't exist for local models | All 8 |
| Local `--ctx-size 16384` can't hold the prompt plus the output cap | All 8 |
| The fallback branch (provider-default reasoning) is c5's defect again | Hydrogen, Neon, Carbon, Opus, Fable, Deepseek, MiniMax |
| The rotation formula keeps a fixed offset inside a pair and doesn't use drafts equally | All 8 |
| Caps, counts and pairing are one number per model; two ladders need them per kind | Neon, Carbon, Opus, Deepseek, Fable, MiniMax, Sol |
| The smoke test's "vs heuristic (own_team)" is not an own-team game | Opus, Fable, Carbon, Neon, MiniMax, Deepseek, Sol |
| The fingerprint misses what c6 changes; per-model rules aren't frozen; amendments aren't ruled out | All 8, in parts |
| Step 1 can't say which species Mega Evolve | Opus, Fable, Neon, Carbon, Sol |
| The Item Clause repair fix as worded strips valid items | Hydrogen, Neon, Opus, Fable, Sol |
| Gemini 4 Hydrogen, Neon and GPT-6.2 Sol are in no registry | Opus, Deepseek, MiniMax, Fable, Sol |
| Voiding games a model spoiled drops its worst games | Opus, Fable, Sol (MiniMax: measure it first) |
| The headline should count models whose interval clears PokéChamp's | Opus, Fable, Deepseek, Sol |
| Dollars fit; the local GPU stream is the limit | Hydrogen, Neon, Carbon, Deepseek, Fable, MiniMax |

### 2.3 Facts the document had wrong, or didn't know

| # | The document said | What was found | From | Status |
|---|---|---|---|---|
| 1 | Item Clause and the format's basics are hidden in Step 1 (§1.2, `plan:126`) | Item Clause reaches Step 1 through `{clauses}` (`teams/format_rules.js:44-48`); level 50 and bring-3 are in the system prompt (`teams/draft.py:133-134`). Step 1 lacks Mega Evolution, no Tera, Stat Points and the item pool, and prints "Banned items: none" (`draft.py:45`) while only a short list is legal | Opus, Fable, MiniMax, Sol | **C**; the trace quote R(4) |
| 2 | "Document whether PokéChamp's search reads opponent sets" (`plan:166`) | It doesn't: nothing under `search/` or `agents/pokechamp.py` reads `mirror_of` (grep); it models only revealed moves (`search/opponent_model.py:27-42`) | 7 reviewers | **C** (grep), R(7) |
| 3 | "Every mirror match in c6 is then an identical open-team-sheet game" (`plan:166`) | The note reads "a scripted control bot, not a language model. Its six are an exact copy of your team" (`llm/prompts.py:390-391`): false of a model opponent, and false of "your team" on the other side's draft. During battle the prompt shows built sets only for the three the player brought (`prompts.py:520-523`) | 7 reviewers; Carbon for the three | **C** |
| 4 | Max Damage is "already wired in `factory.py:290`" (`plan:162`) | Construction only. No registry entry; it passes `terastallize` and never `mega` (`agents/heuristic.py:60`); it has no `teampreview`, so poke-env's default sends a random order (`player.py:705`) | Hydrogen, Neon, Carbon, Fable, MiniMax, Sol | **C** |
| 5 | "Register all three control bots" (`plan:160-163`) | `pokechamp` and `random_ai` are registered already; only `max_damage` is new | Opus | R(1); `max_damage` absent **C** |
| 6 | `served_model` is "logged in `client.py:383`" (`plan:67`) | That line stores the requested slug (`model=target_model`); `response.model` is never read. Only `upstream` comes from the response (`client.py:385`) | MiniMax, Sol | **C** |
| 7 | "Add `batch` to `PER_MODEL_RULES`" (`plan:140`) | A no-op as written: that tuple filters ruleset keys (`rulesets.py:64-73`), and `batch` is a field of each agent (`config.yaml:477`) | Deepseek, Hydrogen | **C** |
| 8 | Exact key-set matching freezes c6 (`plan:139`) | `register()` drops per-model rules from the comparison and never updates the stored file (`rulesets.py:96`), which is how `c5.json` lost three exceptions. `teams draft` never calls `register()` (its one call is `cli.py:571`), and no draft is checked against the per-model rules it was made under | Carbon, Neon | **C** |
| 9 | The fingerprint covers the rules (`plan:138-140`) | `current_rules()` hashes the ruleset fields, the two battle templates, the dex text and the draft templates (`rulesets.py:35-52`). Not covered: the code that writes the mirror note, the speed line and the battle state; the retry messages and draft diagnostics; the three JS helpers; `ladder:` settings that decide which games count (`max_autopilot`) | Fable, MiniMax, Sol, Hydrogen | **C** |
| 10 | "Preserve best/last valid `<team>` (`draft.py:267-270`)" (`plan:131`) | Those lines build the retry message. The team that gets repaired is chosen at `draft.py:334`: the last attempt with any `<team>`, not the least broken. Step 1 has the same pattern (`draft.py:296-300`) | Deepseek, Carbon, Neon, Opus, Hydrogen, Sol, MiniMax | **C** |
| 11 | Pre-populate `usedItems` from all valid sets (`plan:136`) | `repair_team.js:79` replaces an item that is already in `usedItems`; filled from every set first, each set finds its own item used. The species set `used` has the same order bug (`repair_team.js:109-112,129`): a filler can take a species a later valid slot holds | Hydrogen, Neon, Opus, Fable, Sol; species: Carbon, Sol | **C** |
| 12 | `species_options.js` leaks "`Battle Bond` or `Flip Turn` on Greninja" (`plan:134,238`) | Flip Turn is legal on ordinary Greninja. In the one trace that has it, "can't learn Flip Turn" comes with "Greninja-Bond does not exist", so it failed only beside Battle Bond; Luna's Greninja with Flip Turn is recorded legal | Hydrogen, Sol, Neon | Trace **C**; the learnset R(2) |
| 13 | (not in the plan) | Repairs are seeded with the model's name for every draft (`draft.py:299,335`); MiniCPM got the same five fillers in all three c5 drafts. A team the validator still rejects after repair is logged and played (`draft.py:333-340`) | Opus, Fable, Hydrogen; MiniMax | Seed and gate **C**; fillers R(2) |
| 14 | (not in the plan) | Decision drafts get only the system prompt (`draft_decisions.py:94`), so never the Stat Point, Mega and item-pool sentence, and are offered every item for every species (`draft_decisions.py:133-134`) | Opus, Fable; MiniMax | **C** |
| 15 | (not in the plan) | The draft prompt says "You will play this team yourself, against other players" (`draft.py:36-37`). In c6 rivals and three bots also play it, sets known | Opus, Fable | **C** |
| 16 | "93/144 passed on Attempt 1" (`plan:123`) | Holds. Also: 6 repaired, 405 attempt records, 48 ended `length`, 7 empty with `stop`; Stat Point lines 144, in 4 drafts; 65 of 144 teams hold a Mega Stone and 16 of 48 models hold none; 6 decision models drafted three identical teams | this session's tally; Deepseek, Fable, MiniMax | **C** |
| 17 | Retry "at reduced/off reasoning (`thinking_budget=1024` or `reasoning="low"`)" (`plan:132,146`) | OpenRouter gets a token budget or an effort, never both; llama.cpp gets only chat-template switches, its budget fixed at server start; other API styles get an effort and no budget (`llm/client.py:258-281`, `local_servers.py:163-164`) | 7 reviewers | **C** |
| 18 | `thinking_budget: 4096` inside a 16,384 cap as an ablation arm (`plan:193-194`) | Effort-based providers turn the budget back into an effort by its share of the cap: c5's 50% reads as medium (`config.yaml:116-127`), so 25% would read lower | Opus, Neon, Carbon | Comment **C**; the mapping R(3), **V** by test 1 |
| 19 | Local `--ctx-size 16384` with an 8,192 budget and a 16,384 output cap (`plan:194`) | Context holds prompt plus output. Prompts reach about 6,000 tokens by turn 20 (`config.yaml:278`), leaving about 2,200 for the answer after 8,192 of thinking and less later; a 16,384 output, or a 16,384 draft, can never fit. `vram_budget_gb` governs which two models stay loaded, not this (`config.py:433`) | All 8 | **C** |
| 20 | The export shows the retry (`plan:67`) | A turn's two attempts are summed, keeping the last one's `finish_reason` and `upstream` (`llm/schemas.py:26-40`); no thinking setting is stored per attempt; there is no `length` decision source (`telemetry/breadcrumbs.py:14`) | MiniMax, Sol, Opus, Fable; Hydrogen | **C** |
| 21 | Tighten `max_autopilot` from 0.5 to 0.2 (`plan:147`) | A game is void when either side's non-model share passes the threshold (`results.py:59-74`), and the round robin replays until the pair has its target of valid games (`ladder.py:548-551`). On c5's 1,550 games: 44 void at 0.5 (26 by hand), 47 at 0.2. The three more are Ling 3.1 Flash twice and Ornith once, and the failing side lost all three. 58 of 1,506 rated games have any model-fault turn, 6 any infra turn | Opus, Fable, Sol, MiniMax; tally this session | **C** |
| 22 | Void above 10% infra failures (`plan:147`) | Median 10 non-forced decisions a side in c5, and 43% of games have a side under 10, where one failed turn is over 10%. `check_halt` names culprits by autopilot only (`ladder.py:212`), so two such voids halt the run | Hydrogen, Carbon, Sol; MiniMax | **C** |
| 23 | Every contestant plays all three bots (`plan:179`) | In `ladder place`, its only caller (`ladder.py:678`), `control_opponents` drops the bots for a model estimated over $2 a game (`ladder.py:128-140`), and the estimate takes half the output cap (`costs.py:46`), so it doubles at 16,384. The round robin's schedule has no such test. Control pairs are left out of the schedule (`ladder.py:395-397`): the bots never meet each other | MiniMax, Opus; Deepseek | **C** |
| 24 | Mirrors by `match_kind` (`plan:166-168`) | `set_teams` picks the mirror by `role == "control"` (`ladder.py:286-292`), and both sides get the same `game` index (`ladder.py:645`). `state.games()` is read at a dozen call sites with no kind | Deepseek, MiniMax | `set_teams` **C**; call sites R(1) |
| 25 | Three-game sets (`plan:176-179`) | `games_per_set: 4` (`config.yaml:263`); `neighbours()` takes one model at a time (`ladder.py:429`), which contradicts three parallel sets a wave (`plan:200`) unless the waves span models | Deepseek, MiniMax; Carbon, Opus, Fable | **C** |
| 26 | "every draft `1..6` plays equally" (`plan:213-215`) | `game // K_b` is 0 for every game the plan schedules, so the two indices keep one offset inside a pair; across eight three-game sets a draft is used anywhere from two to six times; `g % 6` over three games gives Max Damage and Chimps drafts 1 to 3 only; owner by `g % 2` ties the team's owner to the side. Python's `hash()` changes per process | All 8 | **C** (arithmetic on the plan's formula) |
| 27 | Ablation and roster on Gemini 4 Hydrogen, Neon and GPT-6.2 Sol (`plan:193,203`) | None is in `config.yaml` or `models.json`: no price, no endpoint behaviour, no batch support on record | Opus, Deepseek, MiniMax, Fable, Sol | **C** |
| 28 | (no resolution stated) | On c5's board, interval half-width × √games has median 1,010: ±238 at 18 games, ±206 at 24, ±156 at 42, ±124 at 66. PokéChamp is 1722 ±95 on 153 games, Chimps 1109. 15 entries sit above PokéChamp's point rating; 2 have intervals clear of its interval (Fable) | MiniMax, Opus, Fable; tally this session | **C**; the 15 and 2 R(1) |
| 29 | Choose 4,096 "if ablation shows zero gain at 8k" (`plan:194`) | In c5 after the amendment, of 28 models with recorded thinking: **three were held at the budget** on a real share of turns (Nemotron 3.5 60%, Solar 27%, Qwen Flash 12%, each with a 90th percentile of 4,095 or 4,096); **five ran past it** and would at any budget (MiniMax M3 68% of turns at or over it, Ling 3.1 Flash 65%, Grok 4.7 35%, DeepSeek Pro 22%, DeepSeek Flash 21%; 90th percentiles 5k to 13k); Argon (12%) played under its own "high" effort exception, not the budget; **14 reached it on under 2% of turns**. (A turn's two attempts are summed in the record, so the shares are upper bounds.) A $2 to $4 ablation can't show a win-rate difference (Opus, Fable, Sol) | tally this session | **C** |
| 30 | (no budget figure) | $53.47 is every version's recorded spend in `models.json` | Deepseek, Fable | **C** |
| 31 | `rating.py:58-59` uses `prior_draws = 1.0` (`plan:222`) | The default is in the signature at `rating.py:74`, described at `:45-47` (virtual draws against a fixed strength 0). The bootstrap is parametric on purpose: resampling real games gives no width to an unbeaten model (`rating.py:112-113`). It returns percentiles, not samples, so a joint interval needs them exposed | MiniMax, Fable, Carbon | **C** |
| 32 | Speed verdicts at `prompts.py:549-573` (`plan:144`) | `speed_line()` is `prompts.py:52-73`; it already compares against the possible range and hedges. What it misses: Choice Scarf, speed abilities, weather, Tailwind, a Mega this turn | Neon, Carbon, Deepseek, Fable, MiniMax | **C** |
| 33 | Pin Showdown to a commit (`plan:138`) | `server/manager.py:141` clones with `--depth 1`, which can't check out an older commit | Carbon | **C** |
| 34 | Scratch configs keep tests apart (§5) | `llm/batch.py:27` writes its heartbeat to `runs/live` whatever the config | MiniMax | **C** |
| 35 | Batched models' cost fixed by including `batch:` turns (`plan:71`) | `export/site.py:198` also returns `0.0` when no game was priced, so a fully batched model reads "free" | Neon | **C** |
| 36 | A free c5 check with `scripts/laya/draft_ladder.py` measures how much draft variance widens intervals (`plan:219`) | That script finds each game's draft from the six at team preview and sets per-draft results beside a league's team ratings. It fits nothing and compares no interval. The league it reads, PokéChamp piloting both sides at 60 games a team, exists (`config.yaml:864-866`) | Carbon, Sol, Fable | **C** |
| 37 | Smoke test "vs. `heuristic` (`own_team`)" (`plan:242`) | `battle` lends a player without a draft the other's team (`cli.py:444-445`): an untold mirror | Opus, Fable, Carbon, Neon, MiniMax | **C** |
| 38 | "alongside `scripts/serve_local_llamacpp.ps1`" (`plan:110`) | No such file yet | Fable | **C** |

### 2.4 Recommended: take

These need no decision from the user. Each is a change to the document's text or to a step's list.

| Change | From |
|---|---|
| **Mirror note.** One text for bot opponents and one for model opponents, neither calling a model a scripted bot; say whose draft both sides hold; decide whether it names the opponent; show all six shared sets during battle or say they aren't shown. It changes the battle prompt, so it lands before the freeze, with a test of both texts | Sol, Hydrogen, Carbon, Opus, Deepseek, Fable, MiniMax |
| **Three sentences to correct.** `plan:166` "identical open-team-sheet game"; `plan:185` the headline (count models whose interval clears PokéChamp's, or print both counts, and say "among the models run"); `plan:215` "plays equally" | Fable, Opus, Deepseek, Sol |
| **Say what each column is** on `/methods` and the table: Own-Team is draft and play; Mirror is play with known sets, on the model's own drafts against bots; Main is their mean and counts play in both halves; drafting has no chance or bot baseline; the bots never play each other | All 8 |
| **Max Damage.** A registry entry, Mega Evolution when it is available, its own deterministic team preview, a pinned `agent_versions` entry; seed Chimps' random choices per match | Hydrogen, Neon, Carbon, Fable, MiniMax, Sol |
| **Step 1 of the draft prompt.** Besides the rules already planned: replace "Banned items: none" with the pool; mark which legal species Mega Evolve (stone and Mega typing); give the legal list its own heading; say the team is also played by rivals and by three bots with every set known; correct the plan's claim about Item Clause; bump `PROMPT_VERSION` and word the two steps differently (`draft.py:166` asserts one match) | Opus, Fable, Neon, Carbon, Sol, MiniMax |
| **Step 2.** Say a Stat Point is one point of the stat, not a quarter; list the 25 natures; suppress Showdown's "508 EVs" line when the Stat Point diagnostic fires; build the item warning from the item that was rejected | Hydrogen, Neon, Fable |
| **Answer extraction.** Strip `<thought>` first; when a reply holds several complete `<team>` blocks take the last; normalise format on the harness side where meaning is kept (a blank line before each `Name @ Item` header, "Nature" after a bare nature word) | Neon, Carbon, Hydrogen, Opus, Sol |
| **Retries in drafting.** Keep the least-broken team for the retry message and for repair, at `draft.py:334` and in Step 1 too; the same cut-off and empty-reply handling in both steps; cap the free empty-reply retries and record them, since they lower the measured error rate | Deepseek, Neon, Carbon, Hydrogen, Opus, Fable, Sol, MiniMax |
| **Repair.** Reserve valid sets' items and species with a first-holder rule (not a blanket pre-fill); seed by draft index; record how many slots were replaced; refuse to play a team the validator still rejects | Hydrogen, Neon, Opus, Fable, Sol, Carbon, MiniMax |
| **Species options.** Correct the Flip Turn example (a positive fixture: Greninja with Flip Turn is legal; a negative one: Battle Bond is not offered); test options with legal witness sets on a cloned set, since `validateSet` mutates and needs a whole set; add the Mega forme's stone, types, stats and ability to the helper, which holds none today; drop species-locked items and off-species stones from what LLMs and decision models are offered; store the options text or its hash, and the prompt's provenance, with each draft attempt | Hydrogen, Sol, Neon, Carbon, Deepseek, MiniMax, Fable |
| **Decision drafts.** Put Champions' build rules in what they read; ask moves before nature and spread, so a special attacker isn't given Jolly | Opus, Fable; Hydrogen, Neon, Carbon |
| **Per-attempt record.** Keep each attempt's finish reason, upstream, served model and thinking setting; add `length` as a decision source; capture `response.model`; export each model's share of turns answered on a second attempt | MiniMax, Sol, Opus, Fable, Hydrogen |
| **Pre-run test, whatever its size (decision 5).** The same test for every entrant, local and free included; through the path the model will play (batch included) on a pinned upstream; judged on the first-attempt truncation rate and on list price times measured tokens; the states, the formula, the dollar figure and the DNF thresholds published before any c6 game, and every transcript afterwards, passed or failed. Set the check run's ceiling to cover the bot mirrors, which are games the model plays anyway | Carbon, Deepseek, Opus, MiniMax, Sol, Fable, Neon, Hydrogen |
| **State c6's rule for per-model thinking settings**, which the plan leaves out: none set by hand; any exception comes from one mechanical test every model passes through (decision 4 sets it) | Opus, Fable, Deepseek |
| **Decide the budget on compliance, truncation and cost**, not win rate, and on models that are registered; add Sonnet, whose c5 exception the choice most affects | Opus, Fable, Sol, Deepseek |
| **Local context.** Size it as prompt plus budget plus answer for a long game and for a draft, with slots cut to fit, and put a 20-turn local game at that exact size in the smoke test | All 8 |
| **Draft rotation.** Each model's next game of a kind uses its least-used draft, ties broken by a fixed digest (not `hash()`); bot mirrors cover all six drafts across the three bots; the team's owner is decided apart from the side. Test "within one of equal per kind", not "visits all" | Opus, Fable, Neon, Carbon, Hydrogen, Deepseek, MiniMax, Sol |
| **Scheduler.** Caps, counts and provisional thresholds per kind, with values; `match_kind` through `Outcome`, `games_between` and every `state.games()` call; `set_teams` for model mirrors; three-game sets stated against `games_per_set: 4`; waves of one set per model across several models; fixed game counts in place of `ladder.precision`; bots forced on for c6 whatever the cost estimate; `check_halt` naming infra culprits; the three bridges named, none of them a free endpoint for a batched model | Neon, Carbon, Opus, Deepseek, Fable, MiniMax, Sol, Hydrogen |
| **Infra void rule.** At least two infra-failed turns and over 10%, not one turn in a nine-turn game | Carbon, Hydrogen, Sol |
| **Freeze.** Hash the files that write prompt text (state formatter, retry messages, draft diagnostics, the three JS helpers); move scoring settings into the recorded rules (autopilot and infra thresholds, rotation rule, sampling settings); record `batch` and local context per model as their own map; store per-model rules in `c6.json` and check drafts against them; `teams draft` calls `register()`; c6 takes no amendment; publish the hash of `c6.json`, of every draft and the repo commit before game one; say what happens when a served model changes mid-run; fetch the pinned Showdown commit instead of a depth-1 clone and tie the dex text to it | Fable, MiniMax, Sol, Hydrogen, Carbon, Neon, Deepseek, Opus |
| **Pre-register**, in `c6.json` or `/methods` before the first game: the dollar cap and the per-entrant formula, the roster and its inclusion rule, both provisional thresholds, the DNF rules, the stop rule if money runs out | Opus, Deepseek, Fable, Sol, Neon |
| **Site and export.** A schema with room for three ratings (Zod drops unknown keys without an error, so "zero Zod errors" proves nothing); head-to-head split by kind; bot reference lines on the Mirror view only; no rank number for provisional models; `—` for decision models' tokens; cost `None`, never `0.0`, when unpriced; replay path stated as drafts + `draft_index` + `seed` + `input_log`; every attempted game logged, crashed ones too; `outcomes.json` carries replaced-slot counts | MiniMax, Hydrogen, Neon |
| **`verify_audit.py`.** Recompute the composite and its interval, and check the solver with twenty independent lines of logistic regression: importing the solver it audits catches no solver bug | Fable, Opus, Sol |
| **Tests §5.** Two drafted free models for the own-team smoke; a recovery test (known strengths in, fit and interval coverage out); a fingerprint test (change any prompt-bearing string, the rules change); a replay test (seed and input log give the same winner); a resume test (same draft sequence after a kill); `_reasoning_kwargs` per API style; an offline replay of c5's rejected draft answers through the new diagnostics | Opus, Fable, MiniMax, Sol, Neon, Carbon |
| **Citations.** `speed_line` is `prompts.py:52-73` (qualify the verdict, it is already hedged); `prior_draws` is `rating.py:74`; `served_model` is not logged at `client.py:383`; `serve_local_llamacpp.ps1` is to be written; batch heartbeat path follows `telemetry.output_dir` | Neon, Carbon, Deepseek, Fable, MiniMax |

### 2.5 Recommended: take in part

| Suggestion | From | What to take |
|---|---|---|
| One joint fit giving Play, Draft and Overall | Opus, Fable, Carbon, Neon; Deepseek | The Draft column (decision 1) and the plain labels. Not a new solver: with one free draft term per model the likelihood splits into the two ladder fits, so Play is Mirror Elo, Play + Draft is Own-Team Elo and Draft is their difference (checked on synthetic games, 2.7). Centre Draft on the field's mean so it doesn't hang on GPT-OSS's drafts |
| Anchor Mirror on PokéChamp; or on the mean of the field | Fable, Opus; Carbon, Sol | Keep GPT-OSS at 1500 on both so Main stays on one scale (ranks don't depend on the anchor). State on `/methods` that this fixes GPT-OSS's draft effect at zero, and add an anchor-swap refit to `verify_audit.py` |
| Draft-cluster bootstrap, unconditionally | Opus, Deepseek, Carbon | Drop the condition on a c5 check, which `draft_ladder.py` can't supply (2.3 row 36), and present the per-draft table as description, not as a stability test: 24 games over six drafts is four a draft. The method itself is test 2: Fable points out, from `rating.py:112-113`, that reweighting real games loses the width the current bootstrap was written to keep |
| A cap of budget + 1,024 at a 4,096 budget | Carbon | The principle: the cap is the one limit every provider enforces, so the admission rule is stated on realised thinking. Not the numbers: 80% of the cap reads as a higher effort on effort-based providers (2.3 row 18), and the budget is decision 4 |
| Publish every task input | Sol | As round one took it: an exact reconstruction from a pinned renderer, seed, input log and drafts, plus a fixture pack. Add the repo commit and the options hash per draft |
| Fewer models with more games | MiniMax, Sol | State the resolution on the board and in `/methods` (about ±160 on Main: tiers, not neighbours). The roster is decision 6 |

### 2.6 Recommended: not take

| Suggestion | From | Why not |
|---|---|---|
| Three drafts a model (or four) | Deepseek, Sol; Neon | The user chose six in round one. Its consequence is taken instead: four games a draft can't support a per-draft verdict |
| Bot mirrors on a shared pool of other competitors' drafts | Neon, Carbon | "The bot plays your team against you" is the rule a reader can check, and choosing the pool is a maintainer's choice of teams. Model mirrors already put every model on a rival's draft; the bot games' dependence on the model's own drafts is stated instead |
| Swapped-team duplicate games, sets hidden | Neon | Doubles the model-against-model games of the paid tier for a second form of what mirrors already measure |
| Retry at the same budget with a larger cap, or continue the cut-off reasoning | Deepseek | More room on the retry goes to exactly the models that overran, and continuation isn't available on every provider |
| Thinking off on every second attempt | Hydrogen | Reasoning-only API models reject it (Neon); decision 4 |
| Run the five-state probe three times and take the worst | Deepseek | Replaced by measuring on the check run's games |
| An unrated replay of the mirrors with random play on both sides, as a null | Sol | Chimps already gives the random-play floor on Mirror, and no claim in the plan rests on side or order effects |
| Call the exclusion "wall-clock or credit reset", not cost | MiniMax | The eight estimates span $30 to $210 and two flagships have no price; a cost cap is the user's standing constraint |
| One per-turn token total, split across the two attempts | MiniMax | It bounds spend, but the second attempt's cap would then differ by turn and by model, the kind of per-attempt difference this round is removing; decision 4 keeps both attempts identical |

### 2.7 Reviewer claims that did not hold

| Claim | From | What the source shows |
|---|---|---|
| Main weights battling about 75% and drafting 25% | Hydrogen, Carbon, Neon | By the plan's definitions Main = ½(play + draft) + ½ play = play + ½ draft: two to one, as Opus has it. Carbon's line "0.5(D+P) + 0.5P = 0.25D + 0.75P" is an arithmetic slip. The point that play counts twice stands |
| A joint fit lets all 42 games inform both numbers | Fable | With a free draft term per model the own-team games fix play + draft and the mirror games fix play, separately. Checked by this session on synthetic games (8 models, 3 bots): the joint fit and the two separate fits agree within 0.0001 Elo. Only a prior on the draft term would share information |
| `LocalLLMConfig` has no `vram_budget_gb` field | Hydrogen | `config.py:433` has it. It governs which two models stay loaded together, so the plan's use of it for context memory is still off |
| Max Damage always brings the first three | Neon, MiniMax | It has no `teampreview`; poke-env's default returns `random_teampreview` (`player.py:705`): a random three, unseeded |
| The smoke test against `heuristic` raises "has no team of its own yet" | Deepseek | That is the ladder's path. `battle` lends it the other player's team (`cli.py:444-445`): it runs, as an untold mirror |
| c5 draft indices can't be recovered from `draft_ladder.py` | MiniMax | The script finds the draft from the six shown at team preview. It stays ambiguous only where two drafts share six species |
| Batched Claude at temperature 1.0 against direct calls at 0.2 is a batch asymmetry | Hydrogen | Round one checked this (its 1.5, at `2ef4012`): Anthropic ignores the temperature on thinking calls either way. The difference is Claude with thinking against everyone else, which `temperature_sent` discloses |
| Stat Points are "by far the largest" error class; or "the rarest" | Deepseek, MiniMax; Fable | Both, in different units: 144 problem lines, in 4 of 144 drafts by 3 models (2.3 row 16) |

### 2.8 Disagreements a test decides

No vote settles these. Each names what to run.

| # | Question | Positions | Decided by |
|---|---|---|---|
| 1 | Which (budget, cap) pair holds across provider families, and what does each effort-based provider do at each ratio? | 8,192 in 16,384 (plan); 4,096 in 5,120 (Carbon); the cap alone as the rule (Opus) | The scratch run, measuring realised thinking, first-attempt truncation and cost per family, and a 20-turn local game at the chosen context. Not win rate |
| 2 | Which interval method is honest about six drafts? | Dirichlet by draft, always (Opus, Deepseek, Carbon); it loses width for unbeaten models and parametric can't show draft variance, so add a draft offset (Fable); specify one shared procedure for both ladders (Sol, Hydrogen, Neon) | A free synthetic test: known play and draft strengths, the planned schedule, coverage of each method's 95% interval |
| 3 | Should decision models' drafts be sampled? | Sample (plan); species only, at low temperature (Carbon, Neon); keep the argmax team and show duplicates, since six identical drafts are its honest sample (Fable) | Scratch drafts of six on three or four decision models at each setting: distinct teams, legality, and cents of cost. Then pre-register the setting |
| 4 | Do `Nature: Jolly` and a `Stat Points:` line pass Showdown's validator and then break or zero out in the Python loader (`loader.py:223-224`)? | Carbon read it so; nobody ran it | A unit test of the two strings through `validate_team` and `parse_smogon_team` |
| 5 | Do the new diagnostics fire on what c5's models actually wrote? | The tests check that prompt text is present (Opus, MiniMax) | Replay c5's 405 recorded draft answers through the new parser and diagnostics, offline and free |
| 6 | Do Gemini 4 Hydrogen and Neon honour the budget, and what do they cost? | Unknown; they are unregistered | Register them with list prices, then the smoke test. With the fallback gone the outcome is "admitted" or "not run" |

### 2.9 Decisions for the user

Each reverses or extends something the document picked or the user decided, so none is taken here.

| # | Question | For | This session's recommendation |
|---|---|---|---|
| **1** | **How drafting is shown.** (a) Keep Main as the headline, described as the mean of the two ladders (play counts in both halves), and add a Draft column: Own-Team minus Mirror, centred on the field, with its interval? Or make Own-Team ("the whole job") the headline? (b) Add a free draft league off the ladder: PokéChamp pilots both sides on competitors' drafts, as the Laya work did, so each team gets a rating with no model's play in it, and the three bots could meet each other on those drafts. No maintainer invents a team, but a bot plays a team that isn't its opponent's copy, which goes past your fixed decision | (a) Opus, Fable, Carbon, Neon, Deepseek, Sol, MiniMax. (b) Opus, Fable, Sol | **(a) Keep Main, drop the "50/50" wording, add Draft.** Main is the most precise single number (all 42 games, about ±160) and is what you chose. Draft answers your first goal directly; at these counts it is ±250 to ±315, so it separates only the extremes, and the column should say so. **(b) Yes, as an unrated diagnostic** labelled "draft quality in PokéChamp's hands": no API cost, and the only number that isolates the team. Its known bias (PokéChamp's taste, `config.yaml:866`) goes on the label |
| **2** | **Should PokéChamp see the shared sheet in mirrors?** The model is told the bot holds its exact sets; PokéChamp plays from revealed moves. Either give it the sets (a new pinned version, and a stronger bot) or keep it and say so beside the headline | Opus, Fable, Carbon, Neon, Sol, Hydrogen | **Give it the sets.** "Out-rates PokéChamp on the exact same team" should not rest on the model knowing more. If it turns out to be more than a small change, disclose instead |
| **3** | **Games a model spoils.** Count them as played and void only infrastructure failures, with a model past a published fault rate withdrawn as DNF? Or keep voiding, at 0.2 as the plan has it or 0.5 as c5 did? | Opus, Fable, Sol; MiniMax | **Count them.** On c5 the tighter threshold voids three more games and the failing side lost all three: small, but always in the failing model's favour, and it is the rule an auditor would question first. It also saves the replays |
| **4** | **Thinking budget, the fallback, and the second attempt.** (a) 4,096 in 8,192 as c5 played, or 8,192 in 16,384 as round one chose pending an ablation that can't decide it (2.3 row 29). The price, from the two reviewers who costed both: Carbon $48 to $75 against $80 to $135, Neon $41 against $51. The larger budget also needs more local context at fewer slots (this session's arithmetic, unverified: about 20,480 at half the slots, up to twice the local GPU hours). The smaller one leaves three models held at the budget (Nemotron on up to 60% of its turns) and earns a "Constraining" caveat under Section 3, which no reviewer rated a flag. (b) Drop the fallback you accepted in round one (provider-default reasoning if the Gemini 4 models ignore the budget)? (c) The second attempt at the same settings for everyone, or reduced thinking where the provider supports it? | (a) 4,096: Carbon; Fable notes it fits. (b) Hydrogen, Neon, Carbon, Opus, Fable, Deepseek, MiniMax. (c) all 8 | **(a) 4,096 in 8,192.** Half of c5's models never came near it, its cost and local setup are the ones c5 already ran, and your standing rule is that the cheaper choice wins. Publish each model's share of turns at the budget. **(b) Drop it**: it is the setting c5 left on 13 Oct. In its place one admission test for every model, this session's proposal: median realised thinking within 1.25× the budget, else pinned to an upstream that holds it, else not run. **(c) The same settings for everyone**: a compliant model never hits the cap at these numbers, so reduced thinking only rescues upstreams that overran |
| **5** | **The size of the pre-run test.** Five states can't carry a gate (2.1, question 3). Either about 20 fixed recorded states for every entrant (about a game and a half of turns: under $1 even for a model at $0.50 a game, and no game played), or measure on the check run's first real games (they count if the model passes; a flagship that fails has cost 6 to 12 games, $1.50 to $6, which round one's 1.4 turned down as wasted budget) | 20 states: Opus, MiniMax, Sol. Check-run games: Carbon, Deepseek, Fable | **20 fixed states as the gate**, the same ones for every model, then the check run as the first real games, as in c5. A model that breaks its published limits later is withdrawn as DNF |
| **6** | **Dollar cap, roster and counts.** No figure exists. Each on its own roster, the estimates run about $30 to $75 at c5's budget and $35 to $135 at 8,192; Opus reaches $140 to $210 by giving cheap models 120 games and pricing both Gemini 4 models at up to $0.50 a game. All spend recorded so far is $53.47 | All 8 | **A published cap of $60 at 4,096** ($100 if you choose 8,192 in decision 4) for games, drafts and probes. Keep 20 to 24 models and 42 games, split as: own-team 3 bridge games on three drafts plus 7 neighbour sets; mirror 6 PokéChamp, 2 Max Damage, 2 Chimps, 8 against models. 30 games (18 + 12) for a model at $0.25 a game or more, and one Gemini 4 model, not two, if they price above that. The "everyone" tier at three a pair, Bonsai and Ornith paired by neighbours |
| **7** | **Repaired drafts.** Six of c5's 144 drafts were repaired, MiniCPM's three with five filler Pokémon each: harness-chosen teams on a ladder that has no maintainer teams. Rate them with a flag and a sensitivity refit, or not at all? | Opus, Fable, Sol | **Don't rate a draft with a replaced Pokémon.** Normalise format on the harness side first so small models aren't lost to blank lines, allow item- or move-level fixes with a flag, and list a model with fewer than three legal drafts as "DNF (no legal team)" |

### 2.10 Second opinion: the plan's Antigravity session

At the user's request this session put 2.4 and 2.9 to the Antigravity session that wrote the plan (Gemini 4 Neon,
conversation `b8b7d665`), asking where it disagreed and what is not worth folding. Two exchanges: it pushed back on
five points, this session conceded two and sent three counter-proposals, and it accepted those with one change.
Still a proposal: the user decides.

**Agreed by both: fold**

| Change | Note |
|---|---|
| Every fix to text the plan has wrong: mirror note (bot and model texts), Max Damage (Mega, deterministic preview), repair (first-holder, seed by draft index, refuse a team still illegal), species options (witness sets, no species-locked items or off-species stones on either path), least-used draft rotation, least-broken team kept, pinned Showdown commit without `--depth 1`, citations | 2.4 as written |
| Plain column descriptions, no "50/50". Main table: Main, Mirror, Own-Team | **Changes decision 1(a):** Own-Team minus Mirror and its interval go on `/methods` or a Drafts view, not the main table. At ±250 to ±315 it would be read as signal (Antigravity's point; this session concedes) |
| Count games a model spoils; void infra failures only (two or more failed turns and over 10%); DNF past a published fault rate | Decision 3 |
| No provider-default fallback; no setting chosen by hand for any model | Decision 4(b) |
| No rating for a draft with a replaced Pokémon | Decision 7 |
| Freeze: fingerprint over prompt-writing code and scoring settings, per-model rules in `c6.json`, no amendments | 2.4 |
| Per-attempt record, `response.model` captured | 2.4 |
| Local context sized as prompt + budget + answer; the draft output cap stays above the battle cap | 2.4; Antigravity adds that 48 of 405 c5 draft attempts hit `length` at 8,192 |
| Scheduler per kind (`match_kind` through `Outcome`, `state.games()`, `set_teams`), bots on whatever the cost estimate | 2.4; Antigravity: without it the two ladders break at run time |
| Step 1 marks which species Mega Evolve | 2.4 |
| **Pre-run gate = the first real check-run games, for every entrant** | **Changes decision 5:** not 20 synthetic states. It is the path the model will play (cache, batch), costs about the same, needs no probe harness, and the games count if the model passes. Conditions, agreed: the games are bot mirrors, at least 40 non-forced decisions, thresholds published first, a failed model's games published and unrated |
| Decision drafts: Champions' build rules and stone filtering | Moves-before-nature dropped as an untested redesign |
| Site and export: correctness items only (three-rating schema, cost `None` not `0.0`, `—` for decision tokens, no rank for provisional models) | Head-to-head by kind and other views deferred |
| `verify_audit.py`: the independent twenty-line check; core tests only (fingerprint, rotation, repair, options, replay) | The rest of 2.4's test list dropped |
| $60 published cap; mirror split 6 PokéChamp, 2 Max Damage, 2 Chimps, 8 against models | Decision 6, except the count below |

**Agreed by both: defer past c6, or drop**

| Item | Instead |
|---|---|
| PokéChamp given the shared sets (decision 2) | One disclosure sentence beside any "out-rates PokéChamp" claim. A change to the search, and a new pinned version, is a risk before the freeze |
| Off-ladder PokéChamp-piloted draft league (decision 1b) | After c6, on its frozen drafts; nothing in c6 depends on it |
| Draft-cluster bootstrap (2.5) | c6 ships the current intervals with per-draft W–L and a leave-one-draft-out range, both as description; test 2 before any change |

**Agreed in the second exchange**

| Item | Agreed |
|---|---|
| Thinking in battles | (a) No setting chosen by hand for any model. (b) Budget 4,096 in a cap of 8,192, as c5. (c) No provider-default fallback; the second attempt at identical settings. (d) Before the freeze, a scratch measurement of realised thinking per upstream on registered models. (e) Then one of two pre-registered outcomes, the user's pick once the numbers exist (below) |
| Format normalisation in drafts | Two lossless rules only (a blank line before a `Name @ Item` header; a bare nature word read as `<word> Nature`), each attempt recording `normalised: true` and the raw answer, exported, kept apart from repair. The retry diagnostics stay |
| Games per model | Not a matter of fact: fewer games widen a model's interval without biasing its rating. Both options go to the user |

**Left for the user: two calls**

| # | Question | Options |
|---|---|---|
| a | After the scratch measurement: what happens to upstreams that ignore the thinking budget (in c5: DeepSeek Pro and Flash, MiniMax M3, Grok 4.7, Ling 3.1 Flash, 2.3 row 29)? | **Gate:** median realised thinking within 1.25× the budget, else pinned to an upstream that holds it, else not run. Cheapest; may drop those models. **Cap-only with disclosure:** no gate; each model's median and 90th-percentile thinking published beside its rating; a Section 3 caveat accepted. Antigravity's change, which this session accepts in principle: in this branch a 4,096 budget is not sent to the providers that would obey it while others run to about 7,000. This session's caveat, not put to Antigravity: sending no budget is provider-default reasoning under a cap, so providers' defaults then differ and thinking spend can roughly double; the measurement should compare "no budget" with "budget = cap − 1,024 for everyone" and keep whichever spreads realised thinking less, and local servers need a stated limit either way |
| b | Games per model under the $60 cap | 42 for everyone with a pre-registered 30 (18 + 12) for models at $0.25 a game or more (this session's preference), or one number for all, e.g. 36 (18 + 18) (Antigravity's preference) |

What c5 shows for call (a), since it played the same 4,096 in 8,192 with an identical second attempt (this session's
tally of `attempts` and `decision_source` on post-amendment turns, games voided by hand left out; **C**). Every
provider enforces the cap; what these upstreams ignore is the budget. A turn whose thinking fills the cap is cut off,
asked once more, and then plays the first legal move (`agents/base.py:150-156`).

| Model | Turns asked | Needed the second attempt | Played the default move |
|---|---|---|---|
| Ling 3.1 Flash | 100 | 47 | 26 (26%) |
| MiniMax M3 | 80 | 25 | 3 (3.8%) |
| DeepSeek V4 Pro | 92 | 7 | 0 |
| DeepSeek V4.1 Flash | 580 | 18 | 3 (0.5%) |
| Grok 4.7 | 71 | 1 | 0 |
| All models | 30,352 | 394 | 86 (0.3%) |

So four of the five mostly answer inside the cap: they think more than a compliant model and pay twice on the turns
they retry, and only Ling 3.1 Flash breaks down. The question in (a) is one of fairness and cost, not of lost turns.

On call (b), c5 already caps games by price tier (cheap 120, the priciest cheap models 60, mid 21 to 30;
`extra_games` in `config.yaml`), set and changed by hand during the run. A tiered count in c6 is the same practice
with the tier fixed by a published rule on the check run's measured cost per game, before game one.

**The user, 2026-12-06, on call (b):** "Go with your suggestion on number of games." So: 42 games for a model
under $0.20 a game, 30 (18 + 12) for the "very expensive" tier above it, the tier fixed by a published rule on the
check run's measured cost per game, before game one. On call (a): "I'm still undecided on the gate. How do other
epoch verified benchmarks deal with this issue?"

What Epoch's published reviews show for call (a) (read by this session on 2026-12-06 at
`epoch.ai/benchmarks/<name>/review`; the prose and limitations of five reviews, not every review, and none is a
head-to-head game with a per-turn thinking budget):

| Review | Verdict | How settings differed between models | How Epoch treated it |
|---|---|---|---|
| MazeBench v1.1 | Verified | Each model plays through its developer's own CLI "at the highest reasoning effort their harness offers"; no token limit; the operator decides when a run stops, so runs span 175 million to 2.2 billion tokens | "Uneven budgets" is named the main limitation and logged as a caveat. Each run's page shows harness, reasoning effort, tokens and cost |
| PostTrainBench v1.1 | Verified | Each model's native CLI; a fixed 10 hours on one GPU, no token limit; efforts differ (one model's High "burns almost double the tokens") | Reported as a finding |
| WeirdML v2 | Verified | One shared scaffold; about 5 runs a model, 2 for several expensive ones "due to the high cost" | An asterisk under statistical adequacy |
| Terminal-Bench 4.0.0 | Flawed, for scoring defects in 30 of 66 tasks | One model was cut off in 37 of 330 trials because a larger output setting "was not enabled"; one scaffold retried refusals and others didn't | Noted as an aside ("interesting to note"), not the reason for the verdict |
| SWE-Bench Pro | Flawed, for broken tasks (30% or more) | The leaderboard mixes runs capped at 50 turns with uncapped runs at 250 | Noted under the rubric; not the reason for the verdict |

No review read gates a model out for using more of a shared allowance, and none equalises what models actually
used. The pattern is one rule for everyone, each model's settings and token use published, and unevenness written
up as a limitation. The two Flawed verdicts rest on broken tasks. This supports "no gate, with disclosure" and the
tiered game count; it does not show how Epoch would rule on a ladder where extra thinking might win games, which is
what 2.4's "material model-specific advantage found" would turn on.

### 2.11 The user's answers (2026-12-06)

The user did not answer 2.9's seven decisions one by one. They asked for a second opinion from the Antigravity
session (2.10), asked two questions, and then gave two answers:

- On games per model: "Go with your suggestion on number of games."
- On the gate, after asking "How do other epoch verified benchmarks deal with this issue?" and reading the table
  in 2.10: "alrigh t go with your suggestion". The suggestion was: no gate; every model sent the same 4,096 budget
  and 8,192 cap; each model's realised thinking and cost published beside its rating.

- On the per-entrant ceiling, after the fold: "keep that, but exclude claude models from the cap since they are
  expensive but don't cost me anything since I have enough free credits". Written in the document as a rule about
  who pays (WS 2.3 item 4): credit-funded models are outside the $60 and the $10, disclosed as such, and otherwise
  treated like every other model.

Everything else in 2.10's "agreed" tables was taken by that go-ahead to fold, not item by item. Four of those
reverse or leave aside something the user chose in round one or that this record first recommended, and are named
here so they can be objected to: **4,096** in place of round one's 8,192; **no provider-default fallback**;
**games a model spoils are counted**, not voided at 0.2; **PokéChamp is not given the shared sets**, the asymmetry
is disclosed.

One point of 2.10 was overridden by the user's answer and not put back to Antigravity: its condition that a
cap-only rule send **no** budget. The budget is still sent to every model.

What the answers made stale in this record: 2.8 test 1 no longer decides the budget (the scratch measurement is for
disclosure, the draft request's effort and the cost estimate); 2.8 test 6's outcome is no longer "admitted or not
run" on compliance (the Gemini 4 models are admitted or not by the check run's fault rate and cost, like everyone);
2.8 test 2 is deferred with the bootstrap.

### 2.12 Where it went in the document

Section numbers are those of the revised `docs/plan-epoch-verified.md`.

| From | What | Where |
|---|---|---|
| Decision 1(a), as changed in 2.10; 2.4 "say what each column is" | Three numbers described as what they are; no "50/50"; `Own-Team − Mirror` off the main table | §1.3; WS 2.2 (table and item 5); WS 1.2 item 3 (`/methods`) |
| Decision 1(b), decision 2, 2.5 bootstrap | Deferred past c6; PokéChamp's asymmetry disclosed | §1.3; WS 2.2 item 1; WS 2.4 item 2 |
| Decision 3; 2.4 "infra void rule" | Spoiled games count; infra voids at two or more turns and over 10%; fault-rate DNF | WS 2.1 item 6; WS 2.3 item 3 |
| Decision 4 and the gate answer; 2.4 "per-model thinking settings", "local context" | 4,096 in 8,192; no fallback; nothing set by hand; identical second attempt; no gate, realised thinking published; context rule | WS 2.3 items 1 and 2; WS 2.1 items 2 and 6 |
| Decision 5, as changed in 2.10; 2.4 "pre-run test" | The check run's ten bot mirrors as the gate for every entrant | WS 2.3 item 3 |
| Decision 6 and the games answer; 2.4 "scheduler", "pre-register" | $60 cap; 42 or 30 games by tier at $0.20 a game; counts per kind; bots forced on; three-game sets; named bridges | WS 2.2 item 4; WS 2.3 item 4 |
| Decision 7; 2.4 "repair" | First-holder repair, seed by draft index, illegal teams refused; no rating for a draft with a replaced Pokémon | WS 2.1 item 4 |
| 2.4 "mirror note", "three sentences" | Two note texts; all six shared sets shown; the headline counts intervals clear of PokéChamp's | WS 2.2 items 2 and 5 |
| 2.4 "Max Damage" | Registry entry, Mega, deterministic preview, pinned version; Chimps seeded | WS 2.2 item 1 |
| 2.4 "Step 1", "Step 2", "answer extraction", "retries in drafting", as narrowed in 2.10 | Draft prompts; extraction; two lossless normalisations with a flag; least-broken team; cut-off and empty replies | WS 2.1 items 1 and 2 |
| 2.4 "species options" | Witness sets, the corrected Flip Turn fixture, Mega data, dead items dropped, options hash stored | WS 2.1 item 3 |
| 2.4 "decision drafts", as narrowed; 2.8 test 3 | Build rules and own-stone filtering; sampling decided by a scratch test | WS 2.1 item 7; §5 item 1 |
| 2.4 "per-attempt record" | Each attempt's finish reason, upstream, served model and thinking setting; `length` source | WS 1.1 item 1; WS 2.1 item 5 |
| 2.4 "freeze" | Wider fingerprint, per-model rules stored, no amendment, hashes published first, fetched Showdown commit | WS 2.1 item 5 |
| 2.4 "draft rotation" | Least-used draft, stable digest, owner apart from side | WS 2.4 item 1 |
| 2.4 "site and export", correctness items only | Three ratings under explicit keys; cost `None`; `—` for decision tokens; no rank for provisional; bot lines on Mirror only | WS 1.1 items 1, 2 and 4; WS 2.2 item 5 |
| 2.4 "`verify_audit.py`"; 2.5 anchor | Independent solver check, anchor-swap refit, composite recomputed; anchor stated on `/methods` | WS 1.2 items 3 and 4; WS 2.2 item 3 |
| 2.4 "tests", core only; 2.8 tests 4 and 5 | Fingerprint, rotation, repair, options, replay, `_reasoning_kwargs`; two drafted free models for the own-team smoke; a local game at the computed context; the c5 draft-answer replay; the loader check | §5 |
| 2.4 "citations"; 2.3 rows 5, 6, 31 to 38 | `speed_line`, `prior_draws`, `served_model`, the serve script, the batch heartbeat, the `--depth 1` clone | WS 1.1; WS 1.2 item 4; WS 2.1 items 5 and 6; WS 2.4 item 2 |
| 2.5 "publish every task input", "fewer models" | Replay path, fixture pack, options hash; the resolution stated | WS 1.1 item 1; WS 2.2 item 4; WS 1.2 item 3 |

**Not in the document, by 2.10 or by the answers:** head-to-head by kind and other new views; moves-before-nature
for decision drafts; the recovery and resume tests; the joint Play/Draft solver; the c5 draft-variance check with
`draft_ladder.py` (2.3 row 36: it can't supply it); the 20-state probe; any gate on realised thinking; 2.4's "decide
the budget on compliance" (the budget was decided by the user).

**Settled by this session while folding. No review and no answer covers these; they are proposals in the
document and the user should read them as such:**

| What | Value written | Why this value |
|---|---|---|
| Fault-rate threshold | Over 10% of non-forced decisions ending in a default move after the second attempt | The advisor's point: a first-attempt truncation gate would drop the models the user chose to keep (MiniMax M3 needed a second attempt on 31% of turns and defaulted on 3.8%). On c5, among models with 50 or more recorded turns in games not voided by hand, this number withdraws Ling 3.1 Flash (26%) and keeps the rest (next highest: MiniMax M3 at 3.8%) |
| When the gate is judged | After at least 40 non-forced decisions in the ten bot mirrors; `ladder.ceiling: {c6: 10}` | About four games at c5's median of 10 decisions a side |
| A model that passes the threshold later in the run | Withdrawn as DNF, its games published and left out of the fit | Otherwise the published threshold binds only in the first ten games |
| Per-entrant cost ceiling | $10, inside the $60 cap; admission in a published order; no admitted model's games cut short | 30 games at $0.25 to $0.33 a game. No reviewer gave a figure. **Kept by the user** (2.11) |
| Credit-funded models' game count | Still by price tier at list price (30 games at $0.20 a game or more) | The user exempted them from the dollar limits only. One count rule for everyone avoids a second difference between Claude and other flagships; 42 would cost no money and is the user's to choose |
| The 30-game tier's split | Own-team 3 bridge games + 5 sets = 18; mirror 6 + 2 + 2 bot games + one model pair = 12 | Keeps all ten bot mirrors, which are the check run |
| The free tier's count | Round robin at 3 a pair, so more than 42 | 2.9's decision 6 said so; "42 for everyone" is the paid tiers' target |
| Models with three to five legal drafts | Rotate over the drafts they have | Decision 7 only set the floor at three |
| The mirror note | Does not name the opponent; shows all six shared sets | 2.4 left both open |
| A served model that changes mid-run | The model's games stop; what it played stays rated; the row is marked incomplete | 2.4 asked for a rule and gave none |
| The draft request on effort-based providers | Same thinking setting as a battle turn; if 4,096 of 16,384 reads as a lower effort, send the battle pair's effort | 2.3 row 18; **V**, by the scratch measurement |
| Local context | The rule (prompt + cap, slots cut to fit) and the smoke test; no number | 2.9's "about 20,480" was unverified arithmetic for the 8,192 budget and is not used |
| Decision models' six drafts | Not decided: a scratch test, then pre-registered | 2.8 test 3 |


---

## 3. Implementation (2026-12-07): where the code departs from the plan

The plan was implemented on 2026-12-07 by the project's main session, with this session reading each step's diff
against the plan. Nothing here was decided by the user; each row is the implementing session's choice or this
session's correction, accepted on review. The plan's text has not been changed to match.

**State at the end of the day:** all workstreams built and uncommitted; 229 tests pass; `scripts/verify_audit.py`
passes; archived versions' rated, void and excluded counts equal the baseline taken before the first edit. No
`data/rulesets/c6.json`, no `c6` draft or game, no paid model called.

| Plan says | Code does | Why |
|---|---|---|
| `match_kind` defaults to `own_team` | No default: absent on games recorded before `c6` | An old game isn't labelled with a guess |
| `reasoning_sent` per player | `thinking_sent` per attempt | The name the game records use |
| The ruleset snapshot in every match file | A rules hash per match, the rules in `rulesets.json` | File size |
| Four ledger statuses | A fifth, `retracted`, for the pilot; `excluded_withdrawn` for a failed check run | The pilot games needed one |
| Reasoning traces inside match files | One `reasoning/<match id>.json` per match, counted by the audit | The site build ran out of memory |
| Top-level `models.json` fields from the main board only | From the main board, else the model's `home_board`, named in the row and on its page | Models that never played the main board had no figures |
| Batched cost normalised to list price, or tagged | List-price cost recorded per attempt at play time; tiers read list price, the budget test the bill | In `c6` the Anthropic and OpenAI models are batched in every game and would have been tiered by a half-price bill (this session's correction) |
| Build rules added to Step 1 | In the system prompt both draft steps share | Step 2 needs them too |
| A two-Pokémon example | With placeholder names, not real species | An example species steers picks |
| Hash the prompt-writing code | Nine whole files, the bots' source, the format's resolved rules, each model's thinking request as sent | The custom format and the thinking mapping were outside the first fingerprint (this session's correction) |
| Showdown pinned at a commit | Plus `server/showdown.patch` for the install's two chat-server changes | A clean install must reproduce the recorded hash |
| Served model compared with the model's first games | With the set of (upstream, served model) pairs of its check-run games | One model comes back under different strings from different upstreams |
| 3 bridge games + neighbour sets for every paid model | Bridges themselves take no neighbour sets: one own-team game against every other paid model | Exact counts for everyone else; a first version overshot by a set (this session's correction) |
| Main's interval recomputed by the audit | Checked to contain Main and lie within the two ladders' spans | An independent check can't have the same bootstrap draws |
| An own-team smoke game between two drafted free models | Not played | The second free endpoint was rate-limited twice; the synthetic end-to-end fixture covers the path |

**Proposals in `config.yaml`'s `c6` entry that no one has confirmed:** 8 neighbour sets for the slow local
models; provisional below 12 own-team or 10 mirror games; `effort_models: ["openai/", "google/"]` with drafts
sending the battle pair's effort (**V**, the paid scratch measurement).

**Left for the user** (the `c6` entry refuses to freeze until the first four are set): the roster and its order,
the three bridges, which models are credit-funded, the decision-model draft sampling setting, the models declared
"Not run (cost)" up front, whether to keep Showdown's two local changes, the submit page's sentence that a maker
cannot have a result withdrawn, the local context size (needs a local game), the paid scratch measurement, and
the launch switches (`play:`, the `benchmarks:` entry, archiving `c5`).

**Set on 2026-12-07, all reversible until the freeze.** The user: the order is cheapest first and the very
expensive tier is held "FOR NOW until we ensure everything is fine"; Gemini 4 Hydrogen is added; Gemini 4 Neon
and GPT-6.2 Sol only if they are not in that tier (estimated: Sol about $0.08 a game, in; Neon $0.17 to $0.26,
held). That gives 46 models, 40 playing and 6 held, where the plan said 20 to 24; `ladder simulate` on `c5`'s
costs puts the 40 at about $42 of the $60 cap. Taken as defaults after being put to the user twice without a
change: the three bridges (MiMo V2.6 Flash, Muse Spark 1.3, GLM 5.3 Flash), the three Claude models as
credit-funded, decision models drawing their six Pokémon and taking their top choice for sets, the three
proposals above, and the cap at $60 (at which Neon, Muse Wonder and Grok 4.7 would be "Not run (cost)" even
with the hold lifted).

**The local context size was not measured the way the plan says.** The plan asks for a local 20-turn game; the
two scratch games against a bot ended at 10 and 11 turns. The size is taken instead from `c5`'s single-attempt
records of the same local models, whose battle prompt has the same fingerprint as `c6`'s: the largest prompt is
9,282 tokens (Bonsai, turn 89), which with the 8,192 cap gives 20,480 with about 3,000 to spare. The draft size
(24,576) is from six scratch drafts under `c6`'s rules. **R**: the implementing session's report, not rechecked
here.

**The paid scratch measurement (2026-12-07; $0.78 of OpenRouter credit, single calls on recorded prompts, no games).** The user approved
it in the implementing session's window ("Yes to all"). **R** throughout: the implementing session's tables in
`tmp/c6-paid/report.md`.

| Question | Result | What it set |
|---|---|---|
| Does "medium" give `openai/` and Gemini the thinking `c5` saw? | Yes: GPT-6 Luna 194 median (c5 255), Gemini 3.8 Flash 660 (696) | `openai/` stays in `effort_models` |
| Is Gemma an effort model? | No: none of its upstreams takes an effort, only a token budget | The prefix `google/` narrows to `google/gemini`, by API style |
| Does the bigger draft cap raise an effort model's thinking? | Hydrogen's drafts think 2.6× its battles; Flash's do not | Drafts stay at medium. The test's own trigger ("roughly doubles") fired for Hydrogen and was not followed: families sent a budget rose as much (DeepSeek V4.1 Flash 1,242 to 3,915 and 7,270; Kimi K3 67 to 815 and 7,386), so it is the task, not the cap, and Hydrogen's draft median (3,140) is under the budget |
| Does a provider outside the list think less in drafts? | None of ten families fell to half its battle median | Nothing joins the list |
| Decision models' drafts | Six legal and distinct under the default; "top choice" differs by draft only because the options are shuffled per draft index | The default stays |
| Cost per game of the two new models | The test's uncached-call figure reads about 2× high against `c5`'s measured cost (ratios 0.46 to 0.58 on three models). Calibrated: GPT-6.2 Sol $0.10 to $0.125, Hydrogen $0.17 to $0.21 | Sol plays; Hydrogen's check run decides its tier |

Found on the way: Mercury Decide is gone from OpenRouter and leaves the roster; decision-model servers needed a
larger micro-batch (fixed in the Smooth Generator); and Ling 3.1 Flash and MiniMax M3 thought to the 16,384 cap
in both of their two draft calls (Gemma 2 of 4, MiMo V2.6 Flash 1 of 2). On `c5` those four accounted for 26 of
the 48 cut-off draft attempts and still ended with three legal drafts each. `c6` keeps its rule (identical
retries; fewer than three legal drafts is "DNF (no legal team)"), with three gaps closed in the code and the
plan (WS 2.2 item 4): a stub set counts as a replaced Pokémon, the set stage is skipped after replaced picks, and
drafting stops once three legal drafts are out of reach. MiMo V2.6 Flash is replaced as a bridge by GPT-6 Luna,
which had no cut-off draft attempt on `c5` or here.

**The rehearsal (2026-12-07; free players, a scratch frozen version).** Drafts, the freeze record, the check run,
the gate, both ladders, bridge and overflow games, the hold, a model that fails to draft, the export,
`verify_audit` and the site build ran end to end: 17 games in 9 waves, none void, no fault (**R**). It found that
Laya's runtime cut the newest part of a battle state that outgrew its 8,192 positions without the harness
recording it; a 71-turn game ended at that edge. Settled by this session, since it reverses no choice of the
user's: a model is never charged for the harness's context limit (plan WS 2.3). Such a turn is the new decision
source `context`, an infrastructure failure, and a game that outgrows the context is void and replayed.

**Cost (2026-12-07, at the user's request to cut cost without losing quality).** Taken as defaults: the two
GPT Sol models are batched (half price; about $4.20 of the cap, and a run of about 53 hours where it was 35), the
Claude models are not (they run on credits, so batching would only slow the run), and a batched model may not be
a bridge. Found and still to probe: on `c5` the OpenAI and Gemini models had no cached input at all (OpenAI's was
billed a write surcharge and never read; OpenRouter caches Gemini only at marked breakpoints, and only Claude's
were marked). Not taken: routing open models to their cheapest hosts, because the cheapest listings are mostly
lower-precision ones.

The cache probe (2026-12-08; $0.21, 50 single calls on recorded prompts, run by this session at the user's
request): marking breakpoints did nothing for Gemini 3.8 Flash and Gemini 4 Hydrogen (nothing cached or written
at 3,400 to 3,850 tokens), and an explicit breakpoint gave GPT-6 Luna no cache reads either, so neither is
adopted. A `session_id` kept Kimi K3's five turns on one upstream, where the third to fifth read 2,048 cached
tokens; without it they went to four upstreams and read 0 to 64. Adopted: every OpenRouter chat request of a
game carries one session id (each draft its own; batched requests none), recorded as used in each model's frozen
request and stated on `/methods`. Estimated saving $1 to $2 (**R**), from `c5`'s per-upstream cached shares.

**Found by dumping what the freeze would store (2026-12-08), each fixed before it.** Three roster models
(GPT-6.2 Sol, Gemini 4 Hydrogen, Gemini 4 Neon) had no stored settings because their registry entries were
inactive; the freeze now refuses a roster model that is inactive or has none. `c6` had no provider pin for the
Claude models, so "credit-funded" was only a label: the three are now routed to Anthropic alone, and the freeze
refuses a credit-funded model that isn't pinned to its funder. The Sols' drafts would have been batched; batching
is now battles only, and each model's stored draft request says so. Not carried into `c6`: the allow-list of
hosts that earlier versions gave DeepSeek V4.1 Flash to keep it inside the thinking budget, since `c6` has one
thinking rule and no per-model exception; the thinking tag reports what that costs it. A second rehearsal on the
changed code drafted and played its first waves cleanly, with a real OpenRouter model carrying the session id
(**R**).

## 4. The thinking tag (2026-12-07)

**State: taken on 2026-12-07.** Not a review round: one design question, put to four parties at the user's
request, then checked by the plan's Antigravity session. The answers are in `tmp/tag-consensus/` (not committed).

**The question.** The user asked whether, instead of any hand-made list of models the budget doesn't work for,
an automatic test could tag them, and thought a line at 1.25× the budget "probably too low". No review in rounds
one or two proposed a tag: on budget overruns they offered the gate (2.9, call a) or published numbers.

**Who answered.** This session (Fable); a Claude Opus agent; GPT-6.2 Sol through Hermes ($0.25 over three
runs); Antigravity conversation `ea1b9ab9`, which belongs to another project and answered from the brief and the
data alone; and afterwards the plan's own Antigravity session `b8b7d665`, on the signed text. Round one was blind
(no position, no number and not the user's lean in the brief); round two shared all four answers, the user's lean
and new bounds; a closing round put one rule text for signature.

**What the data showed first** (this session's tally on `c5`'s rated games, **C**):

- No model's median first-attempt thinking is above the budget, so a median rule tags nobody at any line. The
  test has to be a share of attempts over a line.
- Grok 4.7 has six single attempts with 8,798 to 16,441 reasoning tokens and finish reason `stop` (a seventh, 11,404, is in a game played under the
  earlier medium-effort request): its upstream
  does not count thinking toward the 8,192 cap. The plan's "the cap is the one limit every provider enforces" was
  wrong.
- `c5` stored the sum of a turn's two attempts, so per-attempt shares on `c5` are bounds. `runs/` narrows the
  lower bound: a first attempt cut off at the cap wrote 8,192 tokens, so its reasoning was at least 8,192 minus
  the visible text of both attempts together. That proves 29 of MiniMax M3's 31 cut-off first attempts were at
  6,144 or more, and only 3 of Ling 3.1 Flash's 33 (its visible text is long).

| Model (`c5`) | Attempts | At 5,120+ (1.25×), bounds | At 6,144+ (1.5×), bounds from the sums | At 6,144+, with the cut-off attempts |
|---|---|---|---|---|
| Ling 3.1 Flash | 117 | 18% to 48% | 4% to 34% | 7% to 34% |
| MiniMax M3 | 160 | 21% to 42% | 12% to 33% | 24% to 33% |
| Grok 4.7 | 72 | 19% to 21% | 14% to 15% | 14% to 15% |
| DeepSeek V4 Pro | 99 | 6% to 10% | 3% to 6% | 6% |
| DeepSeek V4.1 Flash | 636 | 5% to 8% | 2% to 5% | not narrowed |
| Solar Pro 4, Qwen 3.8 Flash, Nemotron 3.5 (held at the budget) | 546 to 1,073 | 0% to 1% | 0% to 1% | not narrowed |

**Where the four ended.**

| Point | Outcome | Who |
|---|---|---|
| Is the tag worth having | Yes, as a description fixed before game one; it feeds no rating, admission, withdrawal or schedule | All four, round one |
| Unit | Attempts, each with its own tokens, never summed | Fable, Opus, Antigravity; Sol held "decisions with any attempt over the line" and gave attempts as second choice |
| Line and share | 1.25× at 15% signed by all four (Opus as its second choice). 1.5× at 10% acceptable to Opus (first choice), Antigravity and Fable; refused by Sol ("misses repeated material overshoots below 6,144") | Closing round |
| Minimum sample | 100 attempts (Sol and Antigravity had 60) | Signed |
| Missing counts | Sol's bounds rule | Signed |
| Above the cap | Its own fact, any occurrence, no second badge | Signed |
| Refit without tagged models | One, preregistered, labelled exploratory, off the boards | Signed; Sol's label |
| Wording | Sol asked for "Frequent thinking above reference", so effort-sent models aren't said to have had a budget | Sol's one change |

The plan's Antigravity session signed with one change, taken: **battle attempts only**, since draft attempts run
under a 16,384 cap and would trip the above-the-cap note. It also asked that "not reported" be checked before the
sample, and found no conflict with the consensus of 6 December.

**The user's answer.** "Let's go with tagging models whose 20% of answers go over 1.5x". This pair was not put
to the parties: the line is Opus's and the share is higher than anyone proposed. On `c5` it tags MiniMax M3 (at
least 24%) and not Grok 4.7 (14% to 15%, measured), which carries the above-the-cap note instead; Ling 3.1 Flash
can't be placed (7% to 34%). So the two rules put to the parties tagged the same three `c5` models, and this one
tags one for certain: mostly the model whose first attempts are cut off at the cap, not the one that thinks
past the budget and still finishes.

**Where it went in the document**

| What | Where |
|---|---|
| The rule: 20% of rated, non-forced battle attempts at 6,144+ reasoning tokens, from 100 attempts; missing counts; running figure; the above-the-cap note; what it feeds | WS 2.3 item 1, a new point after "No gate on realised thinking" |
| The cap sentence corrected for Grok 4.7 | WS 2.3 item 1 |
| Each attempt's own token counts | WS 2.1, "Per-attempt record" |
| The four numbers (6,144, 20%, 100, 8,192) in the frozen scoring settings | WS 2.1, `current_rules()` |
| The tag's test, counts and coverage on `/methods` | WS 1.2, the `/methods` list |
| The exploratory refit | WS 1.2, `scripts/verify_audit.py` |
| One line in the summary of decisions | §1, "Thinking" |

**Settled by this session while folding, for the user to confirm:** the label. The signed text said "Thinks past
the budget"; with the line at 1.5× this session suggests "Thinks far past the budget: N% of battle answers used
6,144 or more thinking tokens", with "asked: 4,096-token budget" or "asked: medium effort" in the details, which
answers Sol's point without its wording. The label is site copy and is not frozen.

**The marker (2026-12-07).** The implementing session drew the tag as ∞ in the rating cell. Gemini 4 Neon, asked
for suggestions at the user's request, preferred Ψ or 💭 (∞ reads as "unlimited"), the label "Extended thinking"
(also the name of an Anthropic feature, so not taken), and moving the marker off the rating so it doesn't read as
an asterisk on the score. Asked which marker should sit beside the model name, the user answered: "∞ is good".
So: ∞, beside the model name, with this session's label, which the user did not change.

## 5. The c6 run and its end (2026-12-10 to 2026-12-13)

c6 was frozen and preregistered on 8 December (rules hash c1f106c7…, repo commit 148eb362) and started on 10 December
at 20:15. It ended by itself on 12 December at 18:58 with 716 rated games and 1 void, 28 models ranked, about $18.60
of games on OpenRouter. It was not finished: four faults in scheduling code, none in the frozen rules, stopped it
early. The driver exported and pushed the board as "run ended".

**The four faults** (C: each read in the run's log and in source by this session)

| # | What happened | Cause | State |
|---|---|---|---|
| 1 | From 02:41 on 11 Dec no API game played; models stopped at 8 games or never played, with nothing in the log | `play_set` still read the registry's c5 game caps (`max_games` 8 or 0) | Fixed in 07a61b8d: a version with a schedule has no registry cap |
| 2 | The run idled from about 13:45 to 18:42 on 11 Dec | A wave waited for its batched sets; the first GPT-6.1 Sol batch (3 requests) took 529 minutes | Fixed for c7: batched sets carry over waves |
| 3 | Nine models stopped at their 10 check-run games: Beam 1.0, Gemini 3.8 Flash, Kimi K3, Muse Spark Open, Sonnet 5.5, GPT-6.2 Sol, GPT-6.1 Sol, MiniMax M3, Gemini 4 Hydrogen | Admission keeps roster order and waited for Ling 3.1 Flash, which has no legal team and so never has a check run | Fixed for c7: a model that cannot play is passed over |
| 4 | Seven models stopped as "incomplete: served model changed", at 12 to 21 games: DeepSeek V4.1 Flash, Gemma 4 31B, GLM 5.3, GLM 5.3 Flash, MiMo V2.6 Flash, Qwen3.8 27B, Qwen3.8 Flash | The code compared (host, served model) for every model; the plan's rule (WS 2.1) judges the host only for a pinned model. The served model name never changed | c7 judges the name only; hosts are recorded |

Why the checks before the run missed them: `ladder simulate` and the monitor's projection loop the planner over game
counts and pass through neither `play_set` nor `gate.admit`; the pre-run simulation had the two no-legal-team models
removed from its roster by hand; both rehearsals used a scratch registry without c5's caps and a roster without a DNF
model or a batched one.

Also seen: Drex 1.5's local server failed its first start nearly every time and started on the retry; one void game
(Bonsai against Drex 1.5, two of Drex's eleven decisions failed for the infrastructure); of 455 batches the median
took 7.3 minutes and five took 168 to 529 minutes, mostly the first of a run.

**The user's decision (2026-12-13, given in the implementing session's window):** "Alright fix bugs and start c7. But
with a $20 budget only for now. We analyse the run and only later decide if there are any outstanding problems or
whatever to continue". c6 is archived as it stands; its games stay published as played.

**c7 as the implementing session reported the user's decisions** (R: not heard by this session):

- Served model: only a new served model name counts, and it pauses the model until the maintainer rules; hosts are
  recorded and published, not judged; a pinned model is still checked against its pins.
- Fresh drafts. GPT-6.3 Astra joins (held with the very expensive tier). Every model that can be batched is batched
  (OpenAI and Anthropic).
- The run pauses at every $20 for a look; the cap starts at $60 and can be lifted; models can be added later.
- Frozen in layers: the game rules whole, each model's settings at its first registration; roster, cap and pause are
  run settings outside the freeze. The fingerprint also covers request, batch, scoring and rating code.
- The fault rate is judged once, on a model's first games through its check run.

**Checked before c7's freeze (C):** 297 tests pass; `freeze_problems` is empty; c7's rules differ from c6's stored
rules only in what is listed above; no bridge is batched. **Settled before the freeze (R, the implementing session's probe and tests of 13 Dec):** a batched Claude Haiku 5.5
request pinned to Anthropic was accepted, billed to the Anthropic key (is_byok true, OpenRouter cost 0) and returned
its upstream, served model name and reasoning tokens; GPT-6 Luna Pro the same on OpenRouter's bill; the balance moved
by $0.0003. A roster model can be added at the end and never removed or moved (the code refuses); a model waiting on
the cap ends the run as a halt that publishes nothing; drafts count toward the first $20, which a rehearsal puts
after about 535 games with every playing model past its check run.

**c7 frozen (C):** stored on 2026-12-13 at 23:57 UTC by its first draft, on commit aeacf191 (rules hash 7966126d…,
46-model roster). This session's diff of the stored `data/rulesets/c7.json` against the pre-freeze dump shows one
difference, `rules_code`, from the implementing session's later edit to `results.py` (served-name rulings carry a
date and evidence), which is in that commit; per-model settings are identical.

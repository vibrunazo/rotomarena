Round two, 2026-12-06

Reviewer: Claude Fable 5.2. Plan read: `docs/plan-epoch-verified.md` as it stands. Each claim is tagged **(read)** when I
read it in source or data, **(inferred)** when I reasoned from what I read. Nothing was built or played. Draft counts
come from a read-only tally of the 48 files in `data/drafts/gen9championsrotomarenabssregmb/c5/` (aggregate counts
only); cost and rating figures from `site/src/data/models.json`. References: "§4, WS 2.2 item 3" is the plan's
section 4, Workstream 2.2, numbered item 3; "Rubric 2.1" is the rubric's item.

---

## 1. Is the dual ladder a good way to compare drafting, battling, bots and chance?

Partly. It answers "who plays better with the same six" and "who beats the bots" well enough. It does not give a
number for drafting, and the headline number is the hardest of the three to explain. All three are compatible with a
Verified verdict if the site describes them as what they are; three sentences in the plan currently describe them as
more than they are.

| Number | What it measures | What it can't tell | What a reader could wrongly conclude |
|---|---|---|---|
| **Own-Team Elo** | The whole job: draft, bring 3, play, against others doing the same, opponent's sets hidden. | Drafting apart from play. Anything about bots or chance (bots are absent, so the scale has no floor). | "A drafts better than B." "A is better than random." |
| **Mirror Elo** | Bring 3 and play when both sides hold the same six and the model knows every opposing set. Bots are on it. | (a) It is not draft-free: all 12 bot mirrors are on the model's *own* drafts, so a model that drafts teams a one-turn search pilots badly gains Mirror Elo by drafting. (b) Hidden-information play (scouting, inferring sets) is never exercised. (c) Against bots it is not a symmetric game, see below. | "N of M models out-rate PokéChamp" read off point ratings. "Below Chimps" as worse than random at Pokémon in general. |
| **Main (50/50)** | `(Own + Mirror) / 2`. Play is in both halves and drafting in one, so it is roughly play plus half the drafting effect. | Any comparison with bots or chance: bots show `—`, so the headline has neither a floor nor a reference point. | "Half drafting, half battling." The 50/50 is nominal: whichever column spreads wider across models decides the order. |

Findings behind the table:

- **Bot mirrors are not "identical open-team-sheet" games (§4, WS 2.2 item 2). (read)** The model is told
  "Its six are an exact copy of your team: the same Pokémon, items, abilities, moves and stat spreads"
  (`src/rotomarena/llm/prompts.py:385-391`). PokéChamp's search uses only the moves the opponent has revealed
  (`src/rotomarena/search/opponent_model.py:27-42`, `search/simulator.py:149`), and nothing under
  `src/rotomarena/search/` or `agents/pokechamp.py` reads `mirror_of`. This settles the plan's open note: PokéChamp
  uses the standard battle state. So the model plays with full knowledge and the bot without. The homepage line
  "out-rate PokéChamp in mirror battles (exact same team)" is true of the team and silent about the information.
  Either give the bots the same knowledge (PokéChamp can seed `opp.moves` from its own team in a mirror, a few lines)
  or say on `/methods` and beside the headline that the model sees the bot's sets.
- **No column answers "how good is this model at drafting" (§1.3; §4, WS 2.2 item 3). (inferred)** `Own − Mirror` is
  the nearest thing, and it differs by three things at once: drafting, hidden versus open information, and the
  anchor's own drafts. Both fits pin `gpt_oss_20b` at 1500, so the difference for a model is its draft effect minus
  GPT-OSS's, and GPT-OSS's first c5 draft ended repaired (`gpt_oss_20b.json`, `repairs`: "Toxicroak: item Life Orb
  replaced by Sitrus Berry") **(read)**. Its interval would be about ±250 (below).
- **One joint fit would give three numbers with plain meanings. (inferred)** Model each game as
  `P(i beats j) = σ(θ_i − θ_j + own·(δ_i − δ_j))`, where `own` is 1 in own-team games and 0 in mirrors, and bots
  have θ only. Then Play = θ, Draft = δ, and the headline can be θ + δ ("the result when the model does the whole
  job"). All 42 games inform both numbers instead of 24 and 18 separately, the bots sit on the same play scale as
  the headline's play half, and the 50/50 composite, if kept, is simply θ + δ/2. It is the existing Newton fit with
  extra columns (`src/rotomarena/rating.py:44-66`) and the same bootstrap. Limit: δ still absorbs the open versus
  hidden difference; say so.
- **A cheap, cleaner draft measure already exists in the repo. (read)** `scripts/laya/draft_ladder.py` rates teams
  with PokéChamp piloting both sides (`config.yaml:864-865`: "PokéChamp piloting both sides, 60 games a team"). It
  costs nothing, replays exactly, and invents no team. Its limit is recorded too: `config.yaml:866`, "it learned
  PokéChamp's taste, not teams Laya can win with". As a secondary column ("draft quality in PokéChamp's hands") it
  would be the only number that isolates the team. Whether a bot piloting two competitors' teams off the ladder sits
  inside the fixed decision "a bot plays a copy of its opponent's team" is the user's call.
- **Consequence of the fixed bot decision the document doesn't draw. (inferred)** Drafting has no chance baseline and
  no bot baseline. The goal asks how models compare "to random chance"; c6 answers that for play only. `/methods`
  should say so.
- **The anchor is a weak choice for both scales (§4, WS 2.2 item 3). (read)** On the c5 board GPT-OSS 20B is 1500 while the
  top entries are 2000-2300 and PokéChamp is 1722.5 (`models.json`, board `champions-bss-own-teams`). A model 500
  above the anchor wins about 95% of games against it, so those games carry about a fifth of the information of an
  even game. Ranks don't depend on the anchor, but every interval contains the anchor's own noise (`rating.py:106-107`
  subtracts `theta[anchor_i]` in each replicate). For the play scale PokéChamp is the better anchor: in-repo code an
  auditor can run, pinned by `agent_versions`, about 150 mirror games, and "Elo above PokéChamp" is the comparison
  the goal asks for. GPT-OSS is a quantized local model served through a script outside the repo (plan §1.2, row 1).
- **What 24 and 18 games can resolve. (read, then inferred)** c5 half-widths by rated games: 9 games about ±300
  (Grok 4.7: 1480.5-2087.8), 18 ±192 (Kimi K3), 21 ±174 (Luna Pro), 30 ±145 to ±193 (Opus ±148, Sonnet ±156,
  Gemini 3.8 Flash ±193), 90+ about ±115. So c6 gives roughly ±165 on Own-Team, ±180 on Mirror and ±120 to ±130 on
  Main. On the c5 board 27 of the 35 rated LLMs sit between 1500 and 1820. Forty-two games place a model in a band; they do not order
  neighbours. `ladder.precision` (100, `config.py:269-273`) was not reached by any neighbours-paired c5 model at 30
  games, so in c6 the game cap ends every paid schedule: drop the early stop and pre-register fixed counts.
- **The headline as worded would overstate (§4, WS 2.2 item 5). (read)** On the c5 board 15 entries have a point rating above
  PokéChamp's 1722.5; two have `ci_low` above its `ci_high` of 1822.1 (Gemini 4 Argon 2037.8, Gemini 3.8 Flash
  1842.7). c5's games are a different mix, so this is an illustration, but the ratio will recur. Count only models
  whose interval clears PokéChamp's, or print both counts.

---

## 2. Would the c6 drafting prompt and harness fix the earlier errors?

Mostly yes for the errors it targets, but the emphasis is off: the change given the most text (Stat Points) targets
the rarest error, and the commonest failure (cut-off answers) gets a retry that does nothing for the models that
were cut off most. Tally of c5: 144 drafts, 93 legal at the first attempt of both stages (the plan's figure holds),
138 legal in the end, 6 repaired, 405 attempt records. **(read)**

| Error the plan names (§4, WS 2.1) | In the c5 record (read) | Would the change catch it? |
|---|---|---|
| Rules hidden in Step 1, no Megas picked | 65 of 144 teams hold a Mega Stone; 16 of 48 entries have none on any team. | Yes for the sentence itself. Not fully: see "Step 1 still can't say which species Mega Evolve" below. |
| "Mega X" written as a pick | 7 rejected lines, all in one draft (`ling_3_0_tiny`, draft 2, attempts 1-3). | Yes. Tiny. |
| Stat Points mistaken for EVs | EV problems in 4 of 144 drafts, 3 models (`gpt_oss_20b` twice, `ling_3_0_tiny`, `minimax_m3_1_flash`). Step 2 already states 32/66 and shows `EVs: 32 Atk / 2 SpD / 32 Spe` (`draft.py:135-141`). | Probably, low yield. Diagnostic (d) is worth more than the callout: Showdown's own line, "has exactly 508 EVs, but this format does not restrict you to 510 EVs", appears 30 times and misleads. |
| Several `<team>` blocks, sets run together | Several `<team>` blocks in 4 drafts; fewer than six parsed in 8; merged sets (one Pokémon with 17-24 moves) in 3. `_tag` reads only the first block (`draft.py:187-189`). All three `minicpm5_2b` drafts ended as one real Pokémon plus five fillers. | Yes, this is the best-aimed diagnostic. Whether a 2.5B model follows it can't be known in advance. |
| Bare nature word | None. Every set of every accepted team has a "… Nature" line; the only nature error is `"timely" is an invalid nature` (one draft). | Nothing to catch. If kept, it must fire on *accepted* teams: an unreadable nature line is not a validator error, so the retry loop never sees it **(inferred)**. |
| Gen 9 staple items | 10 drafts, 7 models. Lines: Choice Specs 9, Rocky Helmet 9, Choice Band 4, Air Balloon 1, Weakness Policy 1, Assault Vest 1, Heavy-Duty Boots 0. The legal list is already in Step 2 (`draft.py:139-140`). | Partly. The plan's list names Heavy-Duty Boots (never seen) and omits two that were. Build the warning from the rejected item instead of a hand-picked list. |
| Answer cut off | 48 of 405 attempts ended `length` (42 build, 6 pick), 12 models: `ling_3_1_flash` 13, `minimax_m3` 7, `qwen3_8_flash` 7, `hy4_preview` 5, `gemma_4_31b` 4. "No team, cut off" is the commonest failure: 23 drafts. | The 16,384 cap: mostly yes. The reduced-reasoning retry: only where the provider obeys it (answer 3 below). |
| Empty reply with `stop` | 7 attempts: `gemini_4_argon` 5, `gemini_3_8_flash` 1, `solar_pro_4` 1. | Yes. Cap and record the free retries, or they are extra attempts for some providers only. |
| Cut-off reply wipes the earlier team | 4 attempts. `gpt_oss_20b` draft 1: Stat Points, item, cut off, Stat Points again, Item Clause, repaired. | Yes. "best/last valid" needs one definition; repair already takes the last attempt that had a team (`draft.py:334`). |
| `species_options.js` advertises illegal options | "Greninja (Greninja-Bond) does not exist in Gen 9" 2 lines, "Greninja can't learn Flip Turn" 2. Code matches the claim: every ability of the species minus bans (`species_options.js:23`), moves by `checkCanLearn` (`:24`). | Yes **(inferred; I did not run the script)**. |
| `repair_team.js` Item Clause bug | Mechanism confirmed: `usedItems` fills as slots are processed (`repair_team.js:34-36, 130`), so a repaired early slot takes Leftovers and a later legitimate holder loses it at `:79`. | Not as worded, see below. |
| Decision models: identical drafts, wrong Mega Stones | 6 of 11 decision entries drafted three identical teams (`drex_v1_5`, `drex_v2_0`, `gpt_6_luna_decisions`, `laya`, `pplx_decider_v1_1_27b`, `pplx_decider_v1_2`); the plan names one. | Stones: yes. Sampling: see "Other findings" 9. |
| Decision models: option-order bias from chunking (`laya`, `solar_decide_flash`) | Laya's three drafts are the same six (Rotom, Torkoal, Torterra, Scrafty, Sinistcha-Masterpiece, Simisear); Solar Decide Flash's all open Rotom, Tauros-Paldea-Blaze. Chunks are cut in list order and each sends one winner to a final (`llm/decisions.py:178-180, 189-193`). The list is in Showdown's species order, not alphabetical (`format_rules.js:20`). | Unclear **(inferred)**. A shuffle removes fixed chunk membership, but the record can't show chunking caused these picks. One seed for all drafts changes nothing between them; a seed per draft makes the six teams differ by the harness's dice, the same objection as finding 9. |

Corrections and gaps in the fix itself:

- **Step 1 already has more than the plan says. (read)** Singles, level 50 and bring-3 are in the system prompt
  (`draft.py:152-153, 163-164`), and Item Clause arrives through `{clauses}` (`format_rules.js:44-48`): 45 of 106
  pick-stage answers with visible reasoning mention it, including the plan's own witness, whose reasoning lists
  "Species Clause, Item Clause". What Step 1 lacks is Mega Evolution, no Terastallization, Stat Points and the item
  pool. It also says "Banned items: none" (`draft.py:45`, `format_rules.js:35-41`) while only a short list is legal.
  The same witness reads "Reg M-B" as "Mega Ban". Replace that line too.
- **Step 1 still can't say which species Mega Evolve. (inferred)** The plan prints each species' Mega Stone and Mega
  stats "directly under that species", which exists only in Step 2, after the six are fixed. Mark Mega-capable
  species in the legal list (stone and Mega typing). It is a rule, like the list itself.
- **The Item Clause repair fix as worded would strip every item. (inferred, `repair_team.js:79`)** The check is
  `usedItems.has(item)`. If all valid sets' items are loaded first, each set finds its own item "used". It needs a
  first-holder map or a count.
- **The record can't show whether a rejected move was advertised. (read)** 19 drafts had a rejected move (Tyranitar
  Swords Dance 5 lines, Incineroar Knock Off 3, Greninja Stone Edge 3). `_attempt_record` (`draft.py:230-233`) keeps
  the answer, not the options shown. c6 should store the options text or its hash per draft, or the next audit
  can't tell harness leaks from model memory either.
- **Decision drafts were never told about Mega Evolution or the absence of Tera. (read)** `draft_decisions.py:94`
  passes only the system prompt; that sentence lives in the Step 2 replacement (`draft.py:135-140`). Stat Points and
  the item pool reach them through the option lists (`draft_decisions.py:35-45, 134`), but nothing says what a Mega
  Stone is for, which fits the stones on the wrong species. Moving the rules into the system prompt fixes this as a
  side effect. Add it to the tests.

Errors that stay uncovered:

- **Item Clause repeats**: 5 drafts (`ling_3_0_tiny` 3, `gpt_oss_20b` 1, `ornith_1_5_35b_a3b` 1), one ending in
  repair. Already stated in c5; no new diagnostic.
- **A field in the wrong place**: `"limber" is an invalid item`, `sandveil`, `torrent` and three more (an ability
  written after `@`), in 2 drafts. No diagnostic.
- **Illegal picks from memory**: Tapu Koko 3, Ferrothorn 2, Heatran, Landorus-Therian, Mewtwo, Mew: 13 lines in 5
  drafts. A fair model error with exact feedback; nothing to fix, worth reporting per model.
- **Repaired teams are near-copies of each other. (read)** The repair seed is the model's name (`draft.py:299, 335`),
  so all three `minicpm5_2b` drafts got Mudsdale, Goodra, Bellibolt, Typhlosion-Hisui and Emboar. With six drafts a
  model that can't write the format fields six teams that are five-sixths the repair rule's choice. That is the one
  place maintainer-chosen Pokémon enter the ladder, and in c6 rivals and all three bots must also play them. A model
  with no legal draft could be listed "DNF (no legal team)" instead; at least seed by draft index.
- **The task statement is no longer true. (read)** "You will play this team yourself, against other players"
  (`draft.py:36-37`). In c6 three bots and rival models also play it, with every set known to both sides. A model
  told so might draft differently. Say it.

---

## 3. Are the 5-turn test and the retry fair and convincing? Is 42 games plus 6 drafts for 20-25 models realistic?

### Where the pre-run test treats providers differently (§4, WS 2.3 item 2)

1. **Five states cannot measure a 20% gate. (inferred)** "> 20%" of five turns means two or more. A model that truly
   truncates 10% of turns fails 8% of the time; one at 30% passes 53% of the time; one at 50% still passes 19%.
   Two of the five states are draft answers, under a different cap.
2. **Upstream routing decides the result. (read)** Compliance is a property of the upstream, not the model
   (`config.yaml:58-61`: four of DeepSeek's providers held the budget, four ran to the cap). Five requests sample one
   to three upstreams. Probe each upstream with `provider.only`, then pin the entry to those probed.
3. **Batched models are probed on a different path than they play. (read)** Batch endpoints have their own providers
   and prices (`config.yaml:667-668`: "charges ~10x more for input"). Probe through the batch path.
4. **Isolated states overstate cost for caching providers. (read)** Prompts are ordered for caching and Anthropic
   requests are cache-marked (`client.py:294-295`); five unrelated states get no cache hits. A cost gate applied to
   that projection is biased against exactly the batched flagships. `costs.py:12,46` (25 decisions, 2.2k prompt) is
   stale against c5's 6,000-token prompts (`config.yaml:278`); don't reuse it.
5. **Only paid models are probed.** Free and local entries meet the truncation rule in play only.
6. **Local models cannot fail the gate the way API models do. (read)** llama.cpp ends the thinking at the budget and
   lets the model answer (`local_servers.py:161-164`). An API model that overruns is cut and loses the turn. The same
   behaviour is survivable locally and disqualifying remotely.
7. **The cost gate has no number and no margin.** A projection good to ±50% decides entry at a hard line. Publish the
   figure before the probe, and decide on list price times tokens measured in the first six check-run games.

An auditor would accept "not run, over a published dollar cap". They would object to an exclusion that depends on
five samples, on which upstream answered, and on a projection method that favours non-caching providers.

### Where the retry treats providers differently (§4, WS 2.1 items 1 and 4)

1. **Budget-honouring upstreams**: `reasoning.max_tokens` is sent (`client.py:266`); a real second chance.
2. **Effort-based providers**: OpenRouter turns the number into an effort level (`config.yaml:126-127`). The plan
   leaves "`thinking_budget=1024` or `reasoning="low"`" open: two different interventions, chosen per model by whom?
3. **Providers that ignore controls**: no effect, billed twice. These were c5's truncators (`config.yaml:563-565`
   Ling 3.1 Flash "ignores every thinking control"; `:634` Hy4; `:727` Mistral Large 4; `:623` Step 5).
4. **Local models**: the budget is fixed when the server starts (`local_servers.py:163-164`, `client.py:259-260`);
   a request can only set `enable_thinking` and `reasoning_effort` (`client.py:272-279`). The retry as written
   doesn't exist for them.
5. **Batched models**: a retry is another batch round trip (about 8 minutes, `config.yaml:585`), and batched Claude
   drops the temperature (`batch.py:55-58`).
6. **Decision models**: no thinking, no cut-off, no retry.

Objections to expect: retried turns are played under a setting other than the disclosed one, and the plan exports
`reasoning_sent` per *player* (§3, WS 1.1 item 1), which can't record a per-attempt change. The gate counts only turns that
truncate "even after reduced-reasoning retry", so a model can be cut off on most first attempts, answer most of the
benchmark at low reasoning, pay double, and still be listed at the full budget. Fix: record the setting per attempt,
publish each model's share of turns answered on the reduced retry, and gate on the first-attempt rate.

Three more elicitation points in §4, WS 2.3 item 1. **(read)**

- **Local context doesn't close at 8,192.** c5 prompts reach about 6,000 tokens by turn 20 (`config.yaml:278`).
  With `--ctx-size 16384` and 8,192 of thinking, about 2,000 tokens remain for the answer at turn 20 and less after;
  a 16,384 output cap can never fit. Local models would play under a smaller effective cap than API models. At
  4,096 it fits.
- **The fallback branch returns to what c5 abandoned.** "provider-default reasoning" is the setting
  `config.yaml:125-128` records leaving: "providers read their own way (Sonnet thought 0 tokens, some spiralled to
  the cap)". And the choice between branches hinges on two models' behaviour.
- **The ablation can't show "zero gain at 8k".** $2-$4 buys a handful of games per arm; a win-rate difference needs
  about a hundred. It can measure compliance, truncation and cost. Decide on those, plus the share of c5 turns that
  reached 4,096 (free, from the data).

### Budget

Assumptions: cost per game is c5's from `models.json` (top level: all versions, batched and relayed turns left out
by `export/site.py:157-166`, so these are direct prices); a game is 10-19 model decisions; c6's larger budgets cost
1.0-1.5 times c5 for models that stay inside them and up to 2 times for those that don't. Gemini 4 Hydrogen, Gemini
4 Neon and GPT-6.2 Sol are not in `config.yaml` or `models.json`, so the repo holds no price or behaviour for them;
I price each like Gemini 4 Argon.

| Tier (example roster of 24) | Models | Games each | c5 $/game | Dollars at c5 rates |
|---|---|---|---|---|
| Local | GPT-OSS, Bonsai, Ornith, Ling Tiny, MiniCPM | 60-90 | 0 | 0 |
| Free API | Nemotron 3.5, MiniMax M3.1 Flash | 60-90 | 0 | 0 |
| Decision | four | about 80 | 0.0004-0.0032 | about 0.6 |
| Cheap, full round robin | Haiku, Luna, MiMo Flash, Gemma, DeepSeek Flash, GLM Flash | about 80 | 0.003-0.011 | about 3 |
| Mid | Gemini 3.8 Flash, Qwen Flash, Luna Pro | 42 | 0.014-0.033 | 2.6 |
| Expensive | Sonnet 5.5 (0.081), GPT-6.1 Sol (0.091) | 42 | | 7.2 (3.6 batched) |
| Very expensive | Opus 5.5 (0.265) | 42 | | 11.1 (5.6 batched) |
| Unknown price | Gemini 4 Hydrogen, Neon | 42 | assume 0.24 | about 20 |

- Games at c5 rates: about $35-$45. With c6's budgets: about **$35-$70**.
- Drafts: c5's 144 drafts cost $2.07 in all (my tally); at 16,384 and longer prompts, $3-$5.
- Ablation $2-$4 (the plan's), probes under $1, voids and retries about 5-10% (`meta.json`: 71 void of 2,948
  exported matches, all versions).
- **Whole run: about $45-$80.** For scale, every version so far sums to $53.47 in `models.json` (batched and relayed
  turns not counted).
- The lever is the roster, not the game count: each further model at $0.25-$0.30 a game (Grok 4.7, Muse Wonder,
  Qwen Max Prime, Argon) adds $10-$13 at c5 rates, up to $19 at c6's.

Wall clock, one machine:

- **GPU stream, the long pole.** Slow local models take about 25 s a turn (`config.yaml:254`); games run 15-19 model
  turns; two different local models never generate at once; Bonsai plays one game at a time (`config.yaml:365`) and
  the plan cuts Ornith to one. About 420 local sides at 8-12 minutes each: **60-90 hours**. At 6 games a pair for
  `everyone` models, 100-130.
- **API stream.** About 500 games at a few minutes (`ladder.py:322-323`), three at once: 15-25 hours.
- **Batched models.** About 8 minutes per turn, so about 2 hours per game or set. Fifteen sets in waves of three:
  about 10 hours per model, and `neighbours()` takes one model at a time (`ladder.py:426-429`): about 30 hours for
  three. A batched set against a local bridge holds the GPU stream for those 2 hours: about 12 hours of waiting.
  Use non-local bridges for batched models, or play those sets unbatched.
- **Total: about 100-150 wall-clock hours, 4-6 days of continuous running** (the streams overlap, and the GPU stream
  plus its waits on batched sets sets the length), close to c5's (drafts 12-13 Oct, export 21 Oct).

So it is realistic in dollars and in days. What 42 games does not buy is ordering within the pack (answer 1).

### Game counts I would run

Same 42 per paid model, better spent **(inferred)**:

- **Own-team, 24**: one game against each of three bridges (three different drafts), then seven sets of three against
  nearest neighbours. The plan's nine bridge games include six against opponents 500 or more below a flagship
  (about 95% expected), each worth a fifth of an even game. A model needs any chain to the anchor, not games with it.
- **Mirror, 18**: PokéChamp 6 (each draft once), Max Damage 2, Chimps 2, then four model pairs (8 games). Three games
  against Chimps cost what three informative games cost and say almost nothing about a model that wins them.
- **Models at $0.25 a game or more**: 30 is defensible (18 own, 12 mirror) with the wider interval shown. Bradley-Terry
  doesn't need equal counts; Epoch asks for error bars, not equal ones.
- **`everyone` models**: 3 games a pair, not 6, and mirror pairs by neighbours, not a full round robin. The plan
  doesn't say how many mirror pairs they play; that number sets the GPU hours.

---

## 4. Would c6 as written pass as Verified?

Probably, with caveats, if three things are closed before the freeze. I can't know how Epoch's reviewers weigh a
game ladder; the rubric was written with task sets in mind.

| Rubric item | Verdict as written | What earns it, or the gap |
|---|---|---|
| **Rubric 1 Reviewability** | Full is reachable; Partial as a floor | §3, WS 1.1 exports rules, seed, input log and per-turn tokens; WS 1.2 item 4 adds the local-model manifest. Gap: settings must be recorded per attempt, not per player. |
| **Rubric 2.1 Scoring** | Pass at risk | Deterministic simulator, replayable games, public scoring code. Risk 1: model-fault games are voided and replayed (finding 1 below). Risk 2: the bot mirrors' information asymmetry is described as symmetric. Risk 3: the draft task says "you will play this team yourself". |
| **Rubric 2.2 Consistency** | Pass if nothing changes mid-run | One version, exact key-set matching, pinned Showdown commit. Gaps: instruction text and scoring settings outside the fingerprint, and amendments not ruled out (finding 2). |
| **Rubric 2.3 Elicitation** | Pass | 16,384 cap, whole log, notes, second attempt, stated no-tools construct. Watch the local context arithmetic. |
| **Rubric 2.4 Bias** | Pass with a logged caveat | Realised thinking published per model. Exposure: the same budget is requested from all and enforced for some (8,192 versus up to 16,384); c6's rule for `thinking_exceptions` is unstated (finding 6). |
| Rubric 3 Elicitation adequacy | "Constraining", possibly "Sufficient" | The plan has no evidence either way beyond the small ablation. |
| Rubric 3 Scaffold fairness | "Mix of model-specific and common scaffolds" | Stated honestly in §1.3; LLM-only refit exported. |
| Rubric 3 Contamination | All tasks public, all transcripts public | Statement planned in §3, WS 1.2 item 3; fresh drafts and seeds. |
| Rubric 3 Human completability | "Not established" | Deferred on purpose (§4, WS 2.4 item 2). Acceptable. |
| Rubric 3 Score range | Floor on Mirror only (Chimps); no ceiling | Gap: Main and Own-Team have neither. State it. |
| Rubric 3 Statistical adequacy | 42 games and 6 drafts per model, error bars | Above the five recommended. Intervals omit draft variance unless WS 2.4 item 2 is carried out. |
| Rubric 3 Construct validity | "Partially measures stated capabilities" | Becomes "Measures" only if each column is described as in answer 1. |

**Overall: Verified is the likely outcome if** (1) a model's own failures can't remove its losses from the ratings,
(2) nothing a model reads and nothing that decides which games count can change inside c6 without the fingerprint
catching it, and (3) the three sentences that overstate are corrected: "identical open-team-sheet game", "(exact same
team)" as the whole story, and "every draft `1..6` plays equally". Item 1 is the one I would expect an auditor to flag.

---

## Other findings, most important first

1. **A 0.2 autopilot threshold deletes a model's worst games (§4, WS 2.1 item 4). (read, then inferred)** Any
   turn not decided by the model counts as autopilot (`results.py:50-56`); a game over the threshold is void
   (`results.py:59-74`); the round robin plays until the pair has its target of *valid* games (`ladder.py:548-551`,
   `118-125`). So a game in which the model failed often, which it probably lost, is dropped from the ratings. In
   the round robin it is replayed; for a capped or neighbours-paired model it is dropped and still charged to the
   cap (`ladder.py:225-231`). At 14 decisions a game, 0.2 means three failures. If failures were independent, a
   model failing 10% of its turns would have about 16% of its games voided; at 5%, 3%. The plan's change from 0.5 to
   0.2 makes this bite far more often. It favours flaky models and is a false positive under Rubric 2.1. Rate every
   game the model itself spoiled as it ended (the result exists), void and replay only for
   infrastructure failures, and withdraw a model as a whole ("DNF") past a pre-registered model-fault rate. At the
   least, export a refit with those games rated.
2. **The fingerprint misses text models read and settings that decide scoring (§4, WS 2.1 item 3). (read)** `current_rules()`
   hashes the ruleset fields, the two battle templates, the dex text and the draft templates (`rulesets.py:35-52`).
   Outside it:
   - the battle-state formatter, covered only by the integer `battle_state`: `mirror_note` (`prompts.py:385-391`) and
     `speed_line` (`prompts.py:52-73`), both of which c6 rewrites;
   - the retry messages (`direct_llm.py:21-22, 200-201, 251-253`) and the draft diagnostics, which are instructions
     written in code (`draft.py:199-217, 315-326`);
   - `species_options.js`, `format_rules.js`, `repair_team.js` and `custom_formats.js`;
   - temperature (`config.py:388`) and the local context size;
   - everything under `ladder:` that decides which games count (`max_autopilot`, `config.py:284`), plus the new
     infra threshold, the reduced-retry setting and the rotation rule.
   Hash the files, and move scoring settings into the recorded rules. Also: c5's split came from an amendment, which
   is a hand edit of `data/rulesets/c5.json:54-62` (no code under `src/` reads "amend"). The plan never says c6 has
   none. Say it, publish the hash of `data/rulesets/c6.json` and of every draft before game one, and have
   `verify_audit.py` check them.
3. **Draft rotation is balanced only on average (§4, WS 2.4 item 1). (inferred, worked by hand)**
   - `game // K_b` is 0 for every game the plan schedules (at most 6 a pair: `ladder.py:428`, `neighbour_repeats` 2),
     so within a pair the two indices keep a constant offset. That is a shifted diagonal.
   - Balance across pairs rests on the hash. With eight 3-game sets each draft is used Binomial(8, ½) times: 4 on
     average, and about 29% of drafts get 2 or fewer, or 6 or more. "every draft `1..6` plays equally" is not
     guaranteed.
   - Against bots, `g % 6` gives Max Damage and Chimps drafts 1-3 both times; drafts 4-6 never meet either.
   - Python's `hash()` of a string changes per process; `pair_hash` must be a fixed digest.
   Simpler and exact: play the model's least-used draft for that kind, ties broken by a fixed digest. The plan
   already records `draft_index`. The test in §5 checks "visits all" where it should check "equal within one".
4. **The interval method in §4, WS 2.4 item 2 contradicts the code's own reason. (read)** `rating.py:112-113` simulates
   from the fit because resampling real games gives no width to an unbeaten model. A Dirichlet reweighting of real
   outcomes has the same defect. The parametric bootstrap, in turn, cannot show draft variance at all, so the "free
   offline check on c5" needs its own method (per-draft effects, or an overdispersion test). Staying parametric:
   estimate a between-draft variance and draw a draft offset per replicate. And 24 games over 6 drafts is 4 a draft:
   a per-draft W-L of 3-1 against 1-3 is noise, so a "leave-one-draft-out range" will be read as signal. Fold the
   variance into the interval and label the table. Averaging the two ratings inside each replicate is the right
   way to get the composite's interval; the "lockstep" part is empty, since the two fits share no games.
5. **Counts and pairing are single numbers in the code the schedule relies on (§4, WS 2.2 items 3-4). (read)**
   `LadderState.games` (`ladder.py:85-90`), `games_played` (`:225-231`) and `AgentConfig.cap` (`config.py:402-404`)
   each hold one count per model. "24 own + 18 mirror" needs a cap per kind. `neighbours()` picks rivals and stops by
   one rating (`ladder.py:433-458`); the plan names Mirror Elo for mirror rivals but neither a rating nor a stop rule
   for own-team sets. `provisional_own` and `provisional_mirror` have no values. The "strong free/cheap API" bridge
   is unnamed, and free endpoints fail (`config.yaml:304`).
6. **c6's rule for per-model thinking settings is unstated (§4, WS 2.3 item 1). (read)** c5 has four exceptions, one of them
   Argon at "high" because it "barely thinks" (`config.yaml:137-149`). Tuning one model's setting until it performs
   is the rubric's "only a subset of models optimized". Give a rule every model passes through, and say whether a
   model the common setting doesn't fit is excepted or listed as not run.
7. **Max Damage isn't ready for Champions (§4, WS 2.2 item 1).** "already wired in `factory.py:290`" covers
   construction. It never Mega Evolves (`heuristic.py:60` passes only `terastallize`) and has no team-preview logic
   of its own (`heuristic.py:13-66`) **(read)**, so it presumably brings whatever the library default sends
   **(inferred; I did not read poke-env)**. Decide and document it, and pin it in `agent_versions` as PokéChamp is.
8. **A changed upstream model has no policy (§4, WS 2.1 item 3).** Logging `served_model` is right. Say what happens when it
   changes mid-run: the entry splits, or its earlier games retire. Otherwise one row can hold two models (Rubric 2.2).
9. **Sampling decision models' drafts handicaps them (§4, WS 2.1 item 5). (inferred)** Six drafts exist to average over a
   model's own draft variance. A deterministic drafter has none: six identical teams are its honest sample.
   Sampling at a temperature the maintainer picks makes its teams worse than its own best answer, by a parameter
   that then needs fingerprinting. Keep the argmax team, show the duplicates plainly, mark the per-draft table "one
   team".
10. **The smoke test's own-team game is a mirror (§5 item 3). (read)** `heuristic` has no draft, and `battle`
    then lends it the opponent's team (`cli.py:433-445`). Under "`mirror_of` iff `match_kind == "mirror"`" that game
    would be recorded own-team with a borrowed team. Use two drafted free models.
11. **Tests §5 lacks. (inferred)** All free:
    - a recovery test: simulate games from known strengths, check the fit and that the intervals cover;
    - a rotation balance test (equal within one per kind);
    - a fingerprint test: changing any prompt-bearing string or script changes the rules;
    - a replay test: one recorded game replayed from `seed` and `input_log` gives the same winner;
    - a resume test: kill mid-set, restart, same `draft_index` sequence;
    - a test of the model-versus-model mirror wording.
12. **`verify_audit.py` can't catch a solver bug (§3, WS 1.2 item 4).** It imports the solver it audits. Twenty
    independent lines (a logistic regression) on `outcomes.json` would. c6 leans on it for the composite.
13. **The mirror note needs new wording, and it is unfingerprinted (§4, WS 2.2 item 2). (read)** It says "a scripted control
    bot, not a language model" and "your team" (`prompts.py:390-391`). In a model-versus-model mirror on B's draft,
    both are false for A.
14. **Small source corrections. (read)** The speed verdict is `speed_line` at `prompts.py:52-73`, called at `:572-573`
    (the plan cites `549-573`). It ignores Choice Scarf, abilities, Tailwind and a Mega Evolution this turn, as the
    plan says. `scripts/serve_local_llamacpp.ps1` (§3, WS 1.2 item 4) is not in `scripts/`. §3, WS 1.1 item 1 says
    the provider-returned model is "logged in `client.py:383`"; that line stores `target_model`, the model asked
    for, so `served_model` is new work, as §4, WS 2.1 item 3 implies.

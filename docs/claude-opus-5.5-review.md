Round two, 2026-12-06

Review of `docs/plan-epoch-verified.md` (c6 design). "Source" = I read it in the repo; "inferred" = my reasoning, not
checked by running anything. Plan lines are cited as `plan:N`.

---

## Q1. The dual-ladder design (Main 50/50, Mirror Elo, Own-Team Elo)

**Short answer:** it answers "how well does a model play" and "how does it compare to PokéChamp, Max Damage and random"
reasonably well, on the Mirror column. It doesn't measure drafting on its own anywhere, and the headline Main is not
the 50/50 split of drafting and playing that its name suggests.

| Number | What it measures | What it can't | What a reader could wrongly conclude |
|---|---|---|---|
| **Own-Team Elo** (`plan:46,171`) | Draft plus piloting of the model's own teams, against other models' drafts plus piloting | Drafting on its own: a good pilot carries a weak team and a weak pilot wastes a good one. The repo has evidence that the pilot dominates: the same Laya RotomArena team rated 105th of 230 with PokéChamp piloting and 189th in Laya's own league (`config.yaml:864-868`, source) | "Model X drafts better than Y" from Own-Team alone; also comparing LLMs with decision models here, whose drafting is a menu of 9 preset spreads and pre-filtered items (`draft_decisions.py:35-45,134`, source) |
| **Mirror Elo** (`plan:45,171`) | Piloting with the team held equal; the only column with bots and Chimps on the same scale | Pure play. For a paid model about 12 of its ~18 mirror games are against bots (`plan:179`), and all of those use **the model's own draft** (`plan:216`; `ladder.py:286-291`, source). So Mirror includes the choice of a team the bot pilots badly, plus the model knowing its own team's plan. The information is also lopsided: the model is told the bot has an exact copy of its sets (`prompts.py:390-391`, source), but PokéChamp only models moves it has seen revealed, or placeholder attacks by type (`search/opponent_model.py:27-42`, source). Nothing in `agents/pokechamp.py` or `search/` reads `mirror_of`, and the search code reads only its own `battle.team` (`search/heuristics.py:158-171`, grep). As far as that code goes, it answers the plan's open "document whether PokéChamp reads opponent sets" (`plan:166`): **it does not** (`minimax.py` and `simulator.py` not read in full) | "X out-plays PokéChamp", when X may have drafted a team PokéChamp misplays, or used information the bot never had |
| **Main** (`plan:44,172`) | `(own + mirror)/2`. With own ≈ play + team and mirror ≈ play, Main ≈ play + ½·team, a 2:1 weighting: **about ⅔ piloting and ⅓ drafting**, not 50/50 (inferred). Its real weights also depend on how spread out each ladder is: the wider ladder dominates the average | Any win-probability meaning (an average of two Elo scales predicts no matchup); any bot or random reference, because bots show `—` (`plan:44`) | "Main weighs drafting and battling equally"; "a 1700 Main beats a 1500 Main 76% of the time"; that bots rank below every model because they have no Main |

- **Precision makes the split unreadable at the planned counts.** On c5's single ladder, 30 games gave about ±155 Elo
  (GLM 5.3 1498-1805, Sonnet 1557-1868), 20 games ±183 (Beam) and 90 games ±117 (Gemma) (`site/src/data/models.json`,
  board `champions-bss-own-teams`, source). At 24 own-team and 18 mirror games, each column will be about ±180-200,
  Main about ±135, and the gap Own minus Mirror about ±270 (inferred, treating the two as independent). The one
  comparison that would show drafting skill is noise for nearly every model. `ladder.precision` is 100
  (`meta.json` ladder), which no paid model reaches.
- **Consequence of the fixed decisions the plan doesn't state:** with no maintainer teams, drafting can't be compared
  with chance (there is no random-team floor), and bots can only appear on Mirror. "Compared to random chance" exists
  for piloting only.
- **Better design (my recommendation):** fit one additive logistic model on all games:
  `P(A beats B) = σ(play_A − play_B + team_tA − team_tB)`. In mirror games the team terms cancel, so they identify
  play. Own-team games then identify each draft's strength on the same Elo scale. That gives three columns that mean
  what they say: **Play** (bots and Chimps on the same scale), **Draft** (the mean strength of the model's 6 teams)
  and **Overall** = play + mean team, which is the own-team expectation and replaces an arbitrary 50/50. It is about
  20 lines on top of `rating.py`'s Newton solver (`rating.py:44-66`). An optional free extra: a bot-piloted team
  league (PokéChamp against PokéChamp on competitors' drafts, which the Laya work already did,
  `config.yaml:864-866`) measures Draft at no API cost. This one is the user's call. No maintainer invents a team
  there, but a bot would be playing a team that isn't its opponent's copy, and PokéChamp's taste is a known bias
  (`config.yaml:866`).
- **Epoch:** the dual ladder doesn't endanger Verified by itself. The risk is the "as described" bar: `/methods` and
  the site must call Own-Team "drafting and battling", and must not call Main "half drafting".

## Q2. The new c6 drafting prompt and harness: would it fix c5's errors?

Draft evidence comes from 10 c5 draft files I opened: Nemotron 3.5, MiniCPM5 2B, Ling 3.1 Flash, GPT-OSS 20B, Gemma 4,
Clef and Luna Decisions, plus costs only for Opus, Argon and Sol. That is not a random sample, so I project no rates
from it.

| c5 error (plan's list) | Evidence (source) | c6 change | Would it have caught it? |
|---|---|---|---|
| Mega Evolution, no Tera, Stat Points and the item pool absent from Step 1 | `draft.py:36-54` (Step 1 = system prompt + `PICK_PROMPT`); the Champions sentence only replaces `BUILD_PROMPT` text (`draft.py:135-140`) | Rules into `DRAFT_SYSTEM_PROMPT` (`plan:126`) | **Yes for the rules.** Two corrections. (1) **Item Clause is already in Step 1**: `format_rules.js:34-49` lists the format's clauses in the system prompt, and Nemotron's Step-1 reasoning quotes "Species Clause, Item Clause". The `plan:126`/§1.2 claim is wrong on that point. (2) Step 1 says **"Banned items: none"** (`draft.py:45`): `format_rules.js:36-43` only lists `-item:` bans, and Champions' small pool isn't expressed that way. Adding the pool isn't enough; that line has to go |
| Zero Megas picked by pre-Champions models | Nemotron reasoning: "megas aren't in Gen 9 anyway" | Rules in Step 1; each species' Mega Stone and Mega stats printed **in Step 2** (`plan:130`) | **Partly.** Step 1 is where species are chosen, and it still won't say which legal species have a Mega in Champions. The species list leaves out battle-only formes (`format_rules.js:21`). Annotate the Step-1 list ("Lucario (Mega: Lucarionite)") |
| 252-EV spreads | GPT-OSS draft 0 attempts 1 and 4, draft 1 attempt 1: "508 total Stat Points" | Stat Point callout and EV>32 diagnostic (`plan:128,133`) | **Likely yes** on the first attempt. Showdown's message was already clear, and GPT-OSS fixed it unaided in draft 1 |
| Gen 9 items | GPT-OSS draft 0 attempt 2: "Choice Band does not exist" | Staples warning (`plan:130`) | **Yes** |
| A cut-off reply erasing earlier fixes | GPT-OSS draft 0: attempt 2 had one problem left, attempt 3 cut off, attempt 4 back to 508 EVs. The retry carries only the latest answer (`draft.py:267-270,332`) | Keep the last valid team (`plan:131`) | **Yes**, if the kept team goes into the retry *message*. The final repair already takes the last non-empty team (`draft.py:334`), but the last one, not the least broken |
| Cut off at 8,192 tokens | Gemma: first build attempt of all 3 drafts was cut off, the retries finished; Ling 3.1: 13 cut-offs in 3 drafts (4 picks, 9 builds) | `draft_max_output_tokens: 16384` plus a retry at less thinking (`plan:132`) | **Gemma: yes. Ling: the cap probably yes; the reduced-thinking retry no,** since Ling ignores thinking controls (`config.yaml:563-566`). **Local models: no.** A 16,384-token output plus the prompt overflows a slot of either 12,288 tokens (today, `config.yaml:278`, passed as `--ctx` at `local_servers.py:157-158`) or the plan's 16,384 (`plan:194`). Their thinking budget is also fixed when the server starts (`local_servers.py:163-164`, `client.py:259-260`) |
| Empty `""`/`"\n"` replies ending in `stop` | Not seen in the files I opened | Retry with backoff without using up an attempt (`plan:132`) | Can't judge from my sample; the change is sound for drafting |
| Sets merged into one block | MiniCPM, all 3 drafts: six sets with no blank lines and bare "Jolly"; Showdown reads one Alcremie with 24 moves. The identical answer came back 4 times despite the exact message | Blank-line, multi-`<team>` and missing-Nature diagnostics (`plan:129,133`) | **The diagnosis fits; the fix probably won't work.** A 2B model ignored a precise message four times. Normalising the format on the harness side would work (split at each `X @ Y` header, add "Nature"). There's precedent in the lead parser accepting "MOVE: dragonite" (`direct_llm.py:189-190`) |
| Decision models' identical drafts | Luna Decisions: 3 byte-identical teams; Clef: drafts 1 and 2 have the same six species | Sample from the probabilities (`plan:150`) | **Yes.** The sampling temperature then becomes a scaffold setting only decision models have; pre-register it |
| Cross-species Mega Stones | Clef: Incineroar @ Pyroarite, Rotom-Wash @ Abomasite (also @ Light Ball). Every item is offered (`draft_decisions.py:134`) | Own stone only (`plan:149`) | **Yes for stones**; dead items like Light Ball stay |
| Illegal options (Greninja) | `species_options.js:23` filters abilities only by explicit bans | Validator filter (`plan:134`) | Plausible; not verifiable without running Showdown |
| Repair strips a valid later item | `repair_team.js:79-81,130` (confirmed: a repaired early slot takes Leftovers, and a later legal Leftovers is replaced) | Pre-fill `usedItems` (`plan:136`) | **Yes, but** pre-filling from every set would strip *both* holders of a genuine duplicate. Pre-fill with the first holder of each item only (inferred) |

**Errors c6 leaves uncovered:**
1. Decision models never saw the Champions build rules. Their drafting uses only `system_prompt(...)`
   (`draft_decisions.py:94`), and the Mega/Stat Point sentence lives in `BUILD_PROMPT`. Moving the rules into the
   system prompt fixes this as a side effect; the plan should say so.
2. The prompt says "You will play this team yourself, against other players" (`draft.py:37`, the same in
   `draft_decisions.py:50-52`). In c6 the team is also handed to the opponent in model-vs-model mirrors and to every
   bot. A drafter who knows that could draft differently: a team that is hard to pilot is an advantage in mirrors.
   For the task to be "as described", the prompt has to say how the team is used.
3. Repairs are seeded `seed=agent.name` for every draft (`draft.py:299,335`, `draft_decisions.py:162`). All three of
   MiniCPM's drafts got the **same five fillers** (Mudsdale, Goodra, Bellibolt, Typhlosion-Hisui, Emboar). With K=6,
   a model that can't format plays six near-identical teams that are mostly the maintainer's. See F4.
4. Nothing escalates when a retry returns the identical answer (MiniCPM's attempts 2-5).
5. `repaired` is a yes/no flag: GPT-OSS's single item swap and MiniCPM's five replaced Pokémon count the same. Record
   how many slots were replaced.

## Q3. Pre-run test, cut-off retry, and the budget

**Where providers are treated differently, and what an auditor would object to:**
1. **The thinking budget is still enforced by the upstream.** c6 keeps `thinking_budget` 8,192 inside a 16,384 cap
   (`plan:194`). Strict endpoints stop at 8k, while loose ones (c5: DeepSeek, MiniMax and Grok ran to 7k-16k,
   `plan:35`) get up to 16k, twice the thinking. Pinning compliant upstreams works only "where available". *Objection
   (2.4): uneven compute, the c5 defect halved but not gone.* Fix: make the **total cap the rule** (16,384 for everyone
   for thinking plus answer), keep the budget only as a hint, and report realised thinking per model (`plan:196`).
2. **What the budget means depends on the provider.** OpenRouter receives `reasoning.max_tokens` (`client.py:266`).
   Anthropic applies it as a hard budget; effort-based models get it converted to an effort level (`config.yaml:126-127`
   says so). By c5's own arithmetic, 50% of the cap reads as medium (`config.yaml:116-117`). So 8,192/16,384 stays
   medium, but **the ablation's 4,096/16,384 alternative would silently move GPT and Gemini to roughly "low"**, and a
   retry at 1,024 would mean "minimal" for them but exactly 1,024 tokens for Claude (inferred from the comments; I didn't
   check OpenRouter's mapping). *Objection (2.4): one rule, different resources per provider family.*
3. **The retry can't reach local models the same way.** `llama.cpp` fixes the budget at server start
   (`local_servers.py:163-164`, `client.py:259-260`). Per request, only the chat-template switches exist
   (`client.py:272-279`): `reasoning_effort` for GPT-OSS, `enable_thinking` on or off for Qwen-style models. So "less
   thinking" would be "low" for GPT-OSS, "none at all" for Qwen-style models, and impossible for the rest. Local
   models also have `ctx - prompt` of room, not 16,384 (`config.yaml:278`; the plan's `--ctx-size 16384` at `plan:194`
   leaves about 10k for output once a late game's ~6k prompt is in). *Objection (2.4/2.3): local models get a smaller
   cap and a harsher retry than API models.*
4. **Models that ignore the controls** (Ling 3.1, Hy4, Mistral, Step: `config.yaml:563-566,623,634,727`) get a retry
   that changes nothing: they are billed twice and cut off twice. *Objection: the rescue exists only for models whose
   provider honours the control. Acceptable if disclosed and the DNF rule is mechanical.*
5. **Empty replies:** the plan retries an empty `stop` reply only in drafting (`plan:132`), not in battles
   (`plan:146` triggers on `length` alone). A provider that signals a cut-off as an empty `stop` misses the battle
   retry that a provider sending `length` gets. *Objection: how the provider reports a cut-off decides whether the
   model gets a second chance.* Trigger on "no usable `<decision>`", whatever the finish reason.
6. **Batched models:** the probe presumably calls directly while play goes through the Batch API. Claude's
   temperature is dropped there (`batch.py:55-58`). A failed batch turns every waiting turn into an `api_error`
   (`batch.py:89-92`), so under the new ">10% infra voids the game" rule (`plan:147`) batched models lose more games to
   voids and replays. *Objection: the probe qualified a different endpoint than the one played, and voids land
   unevenly by provider.* Probe batched models through the batch path.
7. **The 5-state probe is a coin toss at the threshold.** There is one sample per state, and the gate is ">20%
   truncated" (`plan:199`), i.e. at least 2 of 5. A model with a true 10% rate fails 8% of the time; one with a true
   30% rate passes 53% of the time (binomial, inferred). On OpenRouter the five requests also sample the upstream mix.
   *Objection: exclusion decided by chance.* Fix: ~20 probe turns (still cents) and a pre-registered rule of one probe
   with no reruns.
8. **`thinking_exceptions`:** c5 had four (`config.yaml:137-149`); the plan doesn't say whether c6 allows any.
   Hand-made exceptions are "only a subset optimised" (2.4); none at all under-elicits Argon-like models (2.3). Fix: a
   mechanical, pre-registered rule applied by the probe, e.g. "a model whose median thinking at the budget is under X
   gets the effort level whose median is nearest the budget".
9. **The ablation is tuned on, and gated by, two named models** (`plan:193-195`). $2-4 of PokéChamp games can't show
   "zero gain at 8k" (detecting a 10-point win-rate change takes hundreds of games). *Objection (2.4): the global
   setting is chosen for a subset of models on evidence too thin to support it.* Decide on truncation and cost, not
   win rate.

What the auditor would accept: one uniform cap; per-model realised-thinking quantiles; the share of turns each model
played at reduced thinking; the probe's states, transcripts and rule published before any c6 game.

**Estimate of the whole run** (inferred; my assumptions):
- c5 cost per game is the `tier_cost_usd` field of `models.json` (taken as the c5 figure: tiers use the main
  benchmark's cost, `config.yaml:160-161`). The top-level `cost_per_game_usd` covers all versions.
- Batched models pay half, since c5's cost columns leave batched turns out (`plan:71`).
- c6 costs ×1.3 per game (twice the thinking budget, but most flagships thought well under 4k in c5: Opus 714 tokens
  a turn, Sol 212).
- Cheap and mid models play ~120 games (c5's caps: `config.yaml:461,500,743`); paid ones 42.
- Gemini 4 Hydrogen, Gemini 4 Neon and GPT-6.2 Sol **aren't in `config.yaml`**, so they have no price. I assume
  $0.25-0.50 a game for the two Geminis (Argon's $0.24 came at half launch price, `config.yaml:588`) and Sol 6.1's
  cost for Sol 6.2.

| Group (26 LLMs + 7 decision models) | c5 $/game | Games | c6 $ |
|---|---|---|---|
| 5 local + 2 free API | 0 | ~120 | 0 |
| 6 cheap (Haiku, Luna, MiMo Flash, GLM Flash, Muse Spark 1.3, Gemma) | 0.0035-0.0142 (mean 0.0077) | 120 | ~7 |
| 5 mid (DeepSeek Flash, Solar, Qwen Flash, GLM 5.3, MiMo Pro) | 0.011-0.022 | 120 | ~12 |
| 4 expensive direct (Gemini 3.8 Flash, Kimi K3, Muse Open, DeepSeek Pro) | 0.059-0.107 | 42 | ~17 |
| 4 batched (Opus, Sonnet, Sol 6.1, Sol 6.2) | 0.275/0.079/0.091 halved | 42 | ~15 |
| Gemini 4 Hydrogen + Neon | 0.25-0.50 (assumed) | 42 | 27-55 |
| 7 decision models | ≤0.003 | ~120 | ~2 |
| Drafts (6 per model; c5 Opus $0.06, Argon $0.02-0.07, Sol $0.02) and probes/ablation | | | ~15 |
| **Total, plus 15% voids and replays** | | | **~$110-140** (high case: thinking ×2, Geminis at $0.50: ~$210) |

**Wall clock** (inferred):
- **Games:** about 1,800. The everyone tier's own-team round robin is C(25,2)×3 = 900; paid own-team ~200; 33
  contestants × 12 bot mirrors = 396; model-vs-model mirrors ~300.
- **GPU stream:** ~600 local games. At 11 decisions a side (c5's turns per match), 30-45 s a local turn (Bonsai
  45 tok/s, "about 25 s a turn" for slow models, `config.yaml:254,365`) and the 1.6-2.4× batching gain
  (`config.yaml:267`), that's ~35-45 h.
- **API stream:** ~20 h, but `neighbours()` plays one model at a time (`ladder.py:429-477`). A batched turn waits ~8
  min (`batch.py:120`), so a batched game takes ~90 min. Four batched models × 14 sets come to **~84 h serially, or
  ~28 h** with the plan's 3-set waves (`plan:200`).
- **Total:** about **3-4 days of continuous running at best**. c5's 27-hour batch stall (`config.yaml:585-586`) and
  provider rests make **1-2 weeks of calendar time** realistic.

**If that doesn't fit**, the levers in order:
1. The two Gemini 4 flagships are about 30-45% of the spend: run one, or give each 30 games.
2. Everyone tier at 2 games a pair (900 → 600 own-team games: a third less GPU time and cheap/mid spend; about 48
   own-team games each, roughly ±150, since c5's 60-game models had ±130-141: DeepSeek Flash, Solar).
3. Paid models: 1 game against Chimps and 2 against Max Damage instead of 3 and 3 (they carry almost no
   information; the free models pin the bots down).
4. With the joint model from Q1, paid own-team can drop to 18 (3 per draft): about 33 games a paid model, each
   rating about as precise as c5's 30-game ±155.

What I'd run under a ~$80 cap: 6 drafts; paid models 18 own + 15 mirror (6 PokéChamp, 2 Max Damage, 1 Chimps, 6
model mirrors); the everyone tier at 2 a pair; one Gemini 4.

## Q4. Would c6 as written pass as Verified?

| Rubric item | Verdict as written | What earns it (plan) | Gap, or what flips it |
|---|---|---|---|
| **1 Reviewability** | **Full** (once Phase 1 lands) | Per-turn tokens, finish, upstream and served model, seeds, input logs, ruleset (`plan:64-68`); per-model settings table (`plan:102`); local-model manifest (`plan:110`); `verify_audit.py` (`plan:111`) | Export the **thinking setting of each attempt** (the reduced-thinking retry): `plan:67` lists `attempts` but no per-attempt `reasoning_sent`. Hydrogen, Neon and GPT-6.2 have no registry entries yet |
| **2.1 Scoring** | **Pass, at risk** | Step-1 rules (`plan:126`); separating infra from model failures (`plan:147`); draw semantics (`plan:106`) | (a) Voiding games where a *model* fell back >20% (`plan:147`; `results.py:59-74`) drops that model's worst games: a systematic bias (F1). (b) Games with repaired (maintainer-filled) teams (F4). (c) Mirror-vs-bot games favour bot-exploitable teams and lopsided information (Q1). Any of these near 20% of Epoch's 50-game sample flips it |
| **2.2 Consistency** | **Pass** | A fresh version, exact key-set equality (`plan:139`), pinned Showdown commit (`plan:138`), c5 and s4 archived | The amendment mechanism (`data/rulesets/c5.json:54-62`) isn't ruled out for c6 (F11). Upstream models can drift over 1-2 weeks; disclose `served_model` changes |
| **2.3 Elicitation** | **Pass** | 16k cap, 8k thinking, the whole log plus notes; no tools stated as the construct (`plan:103`); truncation DNF (`plan:199`) | Local models' effective cap is ctx minus prompt (Q3.3). Models that play many turns at reduced thinking are constrained, and the rate goes unreported |
| **2.4 Bias in setup** | **At risk: the item most likely to Flag** | Uniform budget, routing pins, realised-thinking export (`plan:194-196`) | Enforcement still depends on the upstream (Q3.1-3.4); `thinking_exceptions` policy unstated; a sampling temperature only for decision models (`plan:150`). It passes if the realised-thinking table shows no subset systematically above budget |
| 3 Elicitation adequacy | Unknown | Ablation (`plan:193`) | Underpowered: it can't show "sufficient" (Q3.9) |
| 3 Scaffold fairness | Mix of model-specific and common | `plan:47,104` | — |
| 3 Contamination | Environment 100% public; past teams public | `plan:105` | c5 drafts are public and Laya was trained on them (`config.yaml:863-868`): fresh drafts limit this |
| 3 Human completability | Not established | `plan:223` | Acceptable |
| 3 Score range | Floor = Chimps on Mirror only; none on Main or Own-Team | `plan:171` | State it |
| 3 Statistical adequacy | ≥5 runs met (42 games) | `plan:203` | Per draft, about 4 games each; Own minus Mirror ±270 (Q1) |
| 3 Construct validity | Partially measures | `plan:104` | Own-Team ≠ drafting; Main ≠ 50/50 (Q1) |

**Overall, as written:** more likely Verified than Flawed, but not secure. Section 1 should be Full. 2.2 and 2.3
pass. 2.4 is close to a coin flip: provider-dependent budget enforcement, carried over from c5 at half the spread,
will be judged on the realised-thinking table the plan itself promises (`plan:196`). 2.1 passes unless voided model
failures and repaired-team games together reach Epoch's 20% sample threshold. **What would secure it:** one uniform
output cap as the rule (F2), model fallbacks counted instead of voided (F1), the repair rule and sensitivity board
(F4), and Own-Team/Main described as what they measure (Q1).

---

## Other findings, most important first

**F1. Voiding games where a model is on autopilot biases the ratings, and the plan makes it stricter.** §2.1.4,
`plan:147`; `results.py:50-74`, `ladder.py:118`. Source plus inferred. `void_reason()` drops a game whenever either
side's non-model share exceeds `max_autopilot`, so a model's breakdowns never count as losses, and the opponent loses
a win it earned. Tightening from 0.5 to 0.2 removes more of the failing models' worst games. Fix: model-caused
fallbacks (`invalid`, `parse_error`, `length`) always count, playing the default move as now; only infra failures
void the game. Report the fallback rate in the `Fallback` column. Today `check_halt` (`ladder.py:202-216`) rests a
model after two voids; c6 needs the same trigger on fallback rate instead of voids.

**F2. Make one total output cap the rule.** §2.3.1, `plan:194-195`. Inferred from `client.py:258-280` and
`local_servers.py:157-164`. The primary/fallback switch hinges on whether Hydrogen and Neon honour `max_tokens`. The
fallback, "provider-default reasoning", is c5's medium-effort problem again: Sonnet thought 0 tokens and Qwen Flash
spiralled (`config.yaml:138-146`). A uniform `max_output_tokens` (with local ctx ≥ prompt + cap) is the one resource
every provider enforces. Keep the budget as a request, not as the rule.

**F3. The pair-hashed draft rotation doesn't balance draft use.** §2.4.1, `plan:213-215`. Inferred. For the 3-game
sets the plan uses, `game // K_b` is 0, so `idx_b - idx_a` is constant within a pair: the diagonal just shifts.
Across pairs, each set covers 3 consecutive drafts starting at a hash, so over 8 sets a draft's use varies roughly
from 2 to 6, not 4 each. "Every draft plays equally" (`plan:215`) doesn't hold. Fix: give each model's next game its
least-used draft so far (ties broken by hash), counted per `match_kind`. That is exact under the resumable,
two-stream scheduler too. The mirror rule "(g % 6) against a bot" (`plan:216`) also gives Max Damage and Chimps
drafts 0-2 only. Offset them (3-5) or use least-used.

**F4. Repaired teams are maintainer content, a consequence of the "no maintainer team" decision the plan doesn't
draw.** §1.3, §2.1.2; `repair_team.js:5-14,41-58`; `draft.py:297-302,333-338`. Source. Failed slots become the
middle of Random Battles sets, chosen by the harness: MiniCPM played 5 of 6 maintainer-chosen Pokémon in all three
c5 drafts. Epoch samples 50 games (rubric footnote 3). If p of drafts end up repaired, about 1−(1−p)² of own-team
games carry one; at p = 10% that's 19%. Pre-register in `/methods` that a repaired team is a scored model failure,
export the number of replaced slots per draft, and add a sensitivity board without games involving a replaced
Pokémon (the plan's "repaired-team sensitivity check", `plan:111`, should be defined this way). Vary the repair seed
per draft (Q2, uncovered item 3).

**F5. The smoke test's "vs heuristic (own_team)" is actually an untold mirror.** §5.3, `plan:242`;
`cli.py:433-445`, `config.yaml:912-913`, `factory.py:326-329`. Source. `heuristic` has no draft, so `battle` gives
it Nemotron's team. It has no `role: control`, so `mirror_of` isn't set and the model isn't told. The test can't
check `own_team` labelling or the mirror prompt. Use two free drafted models (Nemotron against MiniMax M3.1 Flash, or
a local model) for `own_team`.

**F6. The mirror note has to be rewritten for model-vs-model mirrors.** §2.2.2, `plan:166`; `prompts.py:390-391`.
Source. It says "a scripted control bot, not a language model", false in a model mirror. It is also shown to decision
models (`decision.py:82,104,125`). The new text changes `battle_prompt`'s fingerprint, so it belongs before the
freeze. Decide whether it names the opponent: knowing it faces Chimps changes optimal play.

**F7. Caps and scheduling are per version, not per ladder.** §2.2.3-2.2.4; `ladder.py:225-266,128-140,422-477`.
Source plus inferred. `games_played`, `game_cap` and `strongest_opponents` count all games together, so without
per-`match_kind` caps the own-team schedule can spend a model's mirror budget. In `ladder place` only (its sole caller,
`ladder.py:678`), `control_opponents()` skips the bots for models estimated over $2 a game (`ladder.py:134-139`,
`config.yaml:272`). That conflicts with "every contestant plays all 3 bots" (`plan:179`) for any model placed that
way. The round robin's `schedule()` includes the bots without that test. `neighbours()` is serial per model (`ladder.py:429`), the
wall-clock bottleneck in Q3.

**F8. Free bot-vs-bot mirror games would pin the bots down.** §2.2.4; `ladder.py:395-397`. Source plus inferred.
Control pairs are excluded because neither bot had a team (the 11 Oct crash). A competitor's draft could give
both bots a team, so PokéChamp, Max Damage and Chimps could play each other for nothing, tightening the reference
points the headline relies on (`plan:185`). **This is the user's call:** the bots would be playing a third party's
draft, not their opponent's copy, which goes beyond the fixed decision.

**F9. Anchor.** §2.2.3, `plan:169`. Inferred. Anchoring both ladders to `gpt_oss_20b` ties every rating to one local
server's uptime. For Mirror, PokéChamp ("free and deterministic", `pokechamp.py:22`, pinned in `agent_versions`) is
steadier, and it makes Mirror numbers comparable across versions. Rankings are anchor-invariant, Main included (only
a constant shift).

**F10. Leave-one-draft-out on ~4 games per draft is noise.** §2.4.2, `plan:221-222`. Inferred. Dropping 4 of 24
games moves a rating about ±40 Elo by chance, so the range will look like "depends on one draft" for everyone. Use
the draft-cluster bootstrap always; it is correct whether or not drafts vary. Don't make it conditional on a c5
check with only 3 drafts a model. Note that the current parametric bootstrap (`rating.py:112-120`) is what keeps a
small undefeated record's interval wide; a cluster bootstrap loses that, so keep the `prior_draws` regulariser and
say so.

**F11. The plan doesn't forbid amendments in c6.** §4, `plan:137-140`; `data/rulesets/c5.json:54-62`. Source. c5's
2.2 defect came from an in-version amendment. State that c6 takes none: any rule change is c7, and per-model changes
go through `settings_current` retirement only (`rulesets.py:61-82`).

**F12. Pre-registration gaps.** `plan:184,199,203`. Source. The values of `provisional_own` and `provisional_mirror`,
`max_projected_entry_usd`, the dollar budget, the stop rule if money runs out mid-run, and the decision-model
sampling temperature are all unset. Freeze them in `data/rulesets/c6.json` or `/methods` before the first game.

**F13. Hydrogen, Neon and GPT-6.2 Sol aren't in the registry.** §2.3, `plan:193,203`. Source (no match in
`config.yaml` or `src/`). Their price, endpoint behaviour and batch support are unknown. The plan's primary/fallback
switch (`plan:194-195`) depends on two models that haven't been added.

**F14. The tests check that text is present, not that it works.** §5.2, `plan:238`. Inferred. Add a free regression:
rerun the c5 drafts' failure cases (MiniCPM, GPT-OSS, Ling Tiny, Nemotron, all local or free) with the new prompts,
and pre-register first-attempt legality and slots replaced. Add a synthetic-data test of the rating step: known play
and team strengths should be recovered, which would catch F3 and Q1's weighting. Add unit tests of
`_reasoning_kwargs` and the reduced-thinking retry for each `api_style` (`client.py:258-280`), and a test that
`prompt + max_output_tokens ≤ local ctx`.

**F15. Headline wording.** §2.2.5, `plan:185`. Inferred. Count "out-rates PokéChamp" only where the CIs separate,
and say "among the models run". The cost-curated roster cuts off the top of the field (a consequence of the
"unaffordable models need not run" decision).

**F16. Part of §2.2.1 is already in place.** `plan:160-163`; `config.yaml:296-300,905-909`, `factory.py:290-291`.
Source. `pokechamp` and `random_ai` (display name "Chimps at the Zoo") are registered as controls; only the
`max_damage` entry is new. Chunked decision questions keep species in dex order (`format_rules.js:20`), and only
items and moves are alphabetical (`format_rules.js:52`, `species_options.js:25`). Shuffling (`plan:151`) turns the
bracket bias into noise; it doesn't remove it.

**F17. What c6 needs from Phase 1.** §3.1, `plan:111`. Inferred. `verify_audit.py` must recompute the composite (or
the joint model) and the cluster CIs, not just `compute_ratings`. `outcomes.json` needs `match_kind` and
`draft_index` (listed), plus the replaced-slot count (F4) and each turn's thinking setting (Q4, item 1).

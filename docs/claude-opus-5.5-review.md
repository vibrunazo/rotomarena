Round one, 2026-12-01

# Review of docs/plan-epoch-verified.md (Claude Opus 5.5)

Each finding gives the plan section it concerns, the source, and whether it was **read** in source/data or
**inferred**. "Read" for a runs/ fact means a count-mode grep or one opened turn, not a sweep of the directory.
Findings come most important first.

---

## 1. The plan over-diagnoses. Make the closed c5 run the review target and don't build c6 for the verdict (§1.2, §2, §6 Q1)

Under Rubric v1, only Section 1 (reviewability) and the four Section 2 items can produce **Flawed**. Section 3
(statistics, construct validity, human baseline, score range) is "not necessarily disqualifying"
(`docs/epoch-benchmark-review-rubric.md:85-87`). The plan's own axis column puts D4 ("Reporting Accuracy"), D6
("Construct Validity") and D7 ("Statistical Adequacy") outside Section 2, yet Track 1 spends most of its work
there (WS1.2, WS1.3) and Track 2 is built around them. Sorted by what actually gates the verdict:

| Gate | What would trip it today | Plan |
|---|---|---|
| "Interpreted as described" (verdict definition, rubric `:17`) | The site describes a different benchmark (finding 3) | D5, but undersized |
| 2.4 Bias | 13 relay games for the #1 model, undisclosed (11–2 if the plan's 14–0 API record holds; finding 4); providers ignoring the budget (finding 2) | D1, D3 |
| 2.2 Consistency | 32 rated pre-amendment games (`c5.json:54-63`); the "Overall" board pools two benchmarks under a third anchor (finding 8) | D2, D6a |
| 2.1 Scoring | Provider and harness failures scored as the model's own moves (finding 6) | **missing** |
| 1 Reviewability | Exclusions and per-game settings are not in the public data (finding 7) | **missed**: the plan rates it "Full" |

c5 is a finished dataset: commit `88a11ef` is "own-teams round robin, 2877 rated games overall (run ended)"
(read, git log). A closed run with frozen rules is the easiest thing to have reviewed. Cleaning it costs no API
money, and each fix can be checked against data that won't move. Recommendation on Q1: ship a **slimmed** Track 1
on c5 (findings 3–9), ask Epoch to review *Rotom Champ Bench c5* by name, and start c6 only when a rule has to
change. New models don't need c6: a frozen version accepts newcomers under the same rules, which is the whole
point of `register()` (`src/rotomarena/rulesets.py:85-101`). §2 ties c6 to "upcoming frontier onboarding such
as Gemini 4 Hydrogen/Neon", which conflates new models with new rules. (Read for the sources; the strategy is inferred.)

## 2. c6's elicitation policy brings back what c5 abandoned, and a higher cap widens the compute gap (§4 WS2.1, §6 Q5)

- **"Medium" effort is the setting c5 dropped on 13 Oct for exactly this reason.** `config.yaml:125-127`:
  "instead of medium effort, which providers read their own way (Sonnet thought 0 tokens, some spiralled to the
  cap)". The measurements behind it are at `config.yaml:138-149` and `docs/plan-c5.md:164-171`: Sonnet 0 tokens
  in 85 turns, Qwen3.8 Flash spiralling to 8,192, Argon barely thinking. WS2.1's "Deterministic
  provider-translation rule" gives budget APIs and local servers 8,192 tokens, and effort APIs whatever their
  provider means by "medium". That makes the budgets uneven by design, which is the 2.4 example "uneven compute/token budgets"
  (rubric `:78`). (Read.)
- **Caps are not enforced uniformly either, so raising one to 16,384 mostly helps the models that already
  overshoot.** I opened one untagged (post-amendment) Grok 4.7 game. Its recorded rules are
  `thinking_budget: 4096` and `max_output_tokens: 8192` (`:8-9` of the file below). On one turn the provider
  returned `completion_tokens: 11078`, `reasoning_tokens: 10991`, `finish_reason: "stop"`, `attempts: 1`,
  `upstream: "xAI"` (`runs/match_20261013_152616_Grok 4_7_vs_PokeChamp_g2/breadcrumbs.json:505-521`). Metrics
  are summed only across attempts (`src/rotomarena/agents/direct_llm.py:86-93`), so this is one call. xAI ignores
  both the budget and `max_tokens`. Under c6's rule, the models whose upstream enforces the budget would stop at
  8,192, while xAI-like upstreams run to whatever they choose; a 16k or 32k `max_tokens` doesn't bind them. The
  bigger cap fixes D3c (the verbose models that got cut off) without touching D3b (unequal thinking), and gives
  the non-compliant models more room. The plan's own figure, Grok reaching 16,441, is above c5's 8,192 cap. It
  should have flagged this, but it didn't. (Read for the one game; the plan's 16,441, 7,803 and 7,024–7,733
  maxima are not verified here.)
- **Cheaper, already-built alternative:** keep c5's single requested ceiling. Measure compliance per model in the
  smoke test (median, p95, max reasoning tokens, % over budget). Pin compliant upstreams with `provider_routing`,
  which is a per-model rule that already exists for exactly this (`config.yaml:58-61`,
  `src/rotomarena/rulesets.py:61-64`; DeepSeek V4.1 Flash precedent). Publish the compliance table. If the
  ceiling has to be truly uniform, enforce it in the harness: stream, and stop at N completion tokens, so the
  ceiling belongs to RotomArena and not to each provider. That also caps the cost of runaway turns (the Grok turn
  above cost $0.072). (Inferred.)
- **2.3 needs evidence, not a policy change.** The repo already holds a medium-vs-high ablation: 80 games,
  44 → 50 wins, "about one standard error", $2.24 (`docs/plan-c5.md:149-162`). The plan never cites it. Re-run it
  at c5's real setting (4,096 vs uncapped, 3–4 cheap compliant models, ~100 games against PokéChamp, a few
  dollars) and publish it. That is the direct answer to "substantially reduced performance compared to reasonable
  alternatives" (rubric `:73`). (Inferred.)
- **Q5:** neither 16k nor 32k. The cap is not the lever. Models that cannot keep to a budget (Hy4, Mistral
  Large 4, Step 5, Ling 3.1 Flash) go in a disclosed non-compliance list with their transcripts; they are not the
  reason to loosen everyone's rules.

## 3. The public description is wrong in more places than D5 lists, and that is the likeliest Flawed trigger (§1.2 D5, §3 WS1.4)

"Verified: the benchmark can broadly be interpreted as described" (rubric `:17`). A reviewer reads the paper and
FAQ first. Beyond D5's list (read in source):

- `site/src/pages/paper.mdx:73`: "All games are Generation 9 OverUsed singles on a local Pokémon Showdown
  server". `:75`: "Every language model plays every other one", false under c5's `pairing: neighbours`
  (`config.yaml:339,377,476`…). `:81-82`: "the events of the last three turns" (c5 shows the whole log).
  `:86`: "Reasoning effort is set to {r.reasoning}", which renders "medium" (`c5.json:7`), whereas c5 actually
  plays a 4,096-token budget. `:97-101`: a placement schedule (sparring partner, closest-rated model) that c5
  doesn't follow.
- `site/src/pages/faq.astro:25` says the same "medium" claim. `:29` says "There are 2 [teams] in use, and every
  pairing plays both". `:15` says the lineup is open weights on one GPU. `:7,16-17` name the anchor from
  `meta.ladder.anchor`, which is **Bonsai** (`config.yaml:252`), while the c5 board is pinned to **GPT-OSS 20B**
  (`config.yaml:219`).
- The paper's Results table and Figure 1 read the top-level `rating` of `models.json` (`paper.mdx:15-22,114-120`).
  The export fills that field from `boards[0]`, the pooled "Overall" board (`src/rotomarena/export/site.py:518-519`),
  so the paper's numbers are not the leaderboard's (finding 8).
- `site/src/pages/changelog.mdx` stops at s3 (`:14`).
- Relay play appears nowhere on the site: a grep for "relay", "Gemini app" and "by hand" over `site/src` finds
  nothing.

WS1.4's plan to pull the numbers "dynamically from `meta.rulesets[…]`" doesn't fix this: these lines are already dynamic, and they print the
wrong field. Fix: give c5 one factual **benchmark card** (task, format, version, exact settings, per-model
exceptions, pairing, anchor, exclusions, known limitations mapped onto Section 3), and point the paper and FAQ at
it. Keep the jokes. "We report bootstrap intervals for a random number generator" can stay, as long as the
factual sentences around it are true. This is the most verdict-relevant fix per hour of work. (Read; the fix is
inferred.)

## 4. Argon: void the relay games in place. Removing its exception hides its games and hits its opponents (§3 WS1.1.1, §1.3)

- Settled: the 13 relay games exist (count-mode grep of `"relay:gemini-app-max:gemini_4_argon"` over
  `runs/**/breadcrumbs.json`: 13 files). The plan's "13 of 30 non-void `c5` games" doesn't reconcile with its own
  "remaining 14 API matches" (13 + 14 = 27). `site/src/data/models.json:1082-1091` shows Argon at 27 rated games, 25–2.
  `config.yaml:595-597` says "its 18 played stand". The extra games are unsettled; my inference is that early
  Argon games played before its 13 Oct exception are excluded by `settings_current`.
- **Removing `gemini_4_argon: "high"` (WS1.1.1) silently unrates *and unpublishes* every Argon game.**
  Per-model rules are compared game by game (`src/rotomarena/rulesets.py:61-82`). Games that no longer match are
  dropped in `versions_state` (`src/rotomarena/ladder.py:112-117`), and the export writes only `state.matches`
  (`src/rotomarena/export/site.py:525-526`). The same goes for the "move to `runs/withdrawn/`" option:
  `load_matches` globs `*/breadcrumbs.json` one level deep (`src/rotomarena/results.py:32`). Either path keeps
  the data on disk but removes it from public view. Under §1.3's zero-deletion rule, the only path that keeps it
  auditable is `voided` set in place, which the export publishes as `void_reason` (`site.py:143`). (Read.)
- **Knock-on not drawn:** voiding the 13 relay games also removes them from the opponents' records. From the file
  names: GPT-6.1 Sol loses 4 (25 → 21), Gemini 3.8 Flash 4 (30 → 26), Muse Wonder 4 (13 → 9), MiMo V2.6 Flash 1.
  (Read: file names.)
- Whether to also withdraw Argon's 14 API games is a judgement call. The plan's reason, the "sole non-4096
  override", is weak: "high" was granted because Argon under-thinks at any budget (`config.yaml:141-143`), and at
  1,943 tokens a turn (`models.json:1054`, an all-version figure) it stays inside what others get. Keeping them
  with the exception disclosed is defensible. Withdrawing them is too. Either is fine once the relay games are
  void. "Recently abandoned by Google" has no source in the repo.

## 5. Track 1 as written removes four models from c5 entirely, and the plan doesn't say so (§3 WS1.1.2 + WS1.3.2, §6 Q6)

Every one of the 32 superseded games is against the anchor or PokéChamp (count-mode grep: 32 tags, matching the
plan's per-model split). Grok 4.7's nine c5 games are 3 vs GPT-OSS 20B (all tagged), 3 vs PokéChamp and 3 vs the
chimps (read: file names under `runs/`). DeepSeek V4 Pro has the same shape. Qwen3.8 Max Prime has its anchor and
PokéChamp games tagged. So voiding the superseded games (WS1.1.2) and then fitting without control games
(WS1.3.2) leaves Grok 4.7, DeepSeek V4 Pro, Qwen3.8 Max Prime and Nemotron 3 Ultra with **no own-team games and no
link to the anchor**: unrated, not merely provisional. That may be the right outcome, but Q6 ("Should models below
`provisional_games` be moved to a separate … table") assumes they still have ratings to show. Decide it
explicitly, and if they are to stay, budget the replacement games: 3–6 per model, not priced in the plan. Grok's
turns run up to $0.07 each (finding 2).

On Q6, my recommendation: keep every non-void game in the graph. Show models under `provisional_games` in a
separate, unnumbered table with their CIs. Don't show a model with no own-team link to the anchor at all. List it
in the derived DNF list (finding 18) with its games linked. (Inferred from read file names and tags.)

## 6. Missed 2.1 risk: provider and harness failures play the model's move and count against it (§1.2, absent)

A turn whose source is `api_error`, `timeout` or `error` plays the first legal move. The game is void only when
autopilot passes 50% (`src/rotomarena/results.py:50-56,70-73`; `config.yaml:269`). That is the rubric's
false-negative example "sandbox failure independent of the agent" (rubric `:55`). The all-version
`decision_sources` in `models.json` show it isn't rare: Drex v1.5 199 `api_error` turns (`:803`), Gemma 4 31B 126
(`:1125`), Nemotron 3 Ultra 122 (`:3850`), **the c5 anchor GPT-OSS 20B 108** (`:1872`), Gemini 3.8 Flash 41
(`:957`). The leaderboard then shows these under "Halluc." ("turns with no usable answer"): the column renders
`autopilot_rate` (`site/src/components/LeaderboardTable.astro:50,72`), so a provider's 502 is labelled the
model's hallucination. The client already retries 5xx and connection errors three times, and backs off on 429s
(`src/rotomarena/llm/client.py:289,338-352`). These are the failures left over after those retries. The c5 share
is **unmeasured** here, because these counts mix versions (D4). Measure it from `runs/`. Then:

1. Split autopilot into *model failures* (parse, invalid, cut-off) and *infrastructure failures*.
2. Retry infrastructure failures at the turn level (the battle waits; there is no clock), or void games where
   they pass a small threshold such as 10%.
3. Relabel the column.

If the c5 share is a few percent, scattered across models, it is a caveat. If it is concentrated in a few models,
it is a scoring defect for them. (Read for the code and counts; the c5 share is inferred as unknown.)

## 7. Reviewability is "Full" only for someone with the maintainer's disk; `verify_audit.py` can't check what matters (§1.2, §3 WS1.4.4)

- `runs/` is gitignored (`.gitignore`, "Match Runs" block). So the seeded input logs (`battle_log.json`) and the
  breadcrumbs, with per-turn `reasoning_tokens`, `finish_reason`, `upstream`, `attempts` and `first_try`, are
  not public. The plan's "exact seeded replay logs" (§1.2) are private.
- `match_record` exports no `tags` and no recorded `ruleset` (`src/rotomarena/export/site.py:118-146`). Turn
  entries carry only `total_tokens`, latency and cost (`:62-80`). A reviewer can't see which games were relayed,
  batched or superseded, or which thinking setting each player had.
- Games excluded by `same_rules` or `settings_current` are never exported (`ladder.py:112-117`, `site.py:525`).
  `verify_audit.py` "reads `site/src/data/`" and "recomputes every … void/exclusion count", but the excluded
  games aren't there to count. As specified, it would pass while proving nothing about exclusions.
- The plan's own D3 evidence (token maxima, % over budget) can't be reproduced from public data.
- Fix, cheaper than a standalone BT re-implementation: export per match `tags`, the recorded `ruleset`, and per
  turn `reasoning_tokens`, `finish_reason`, `upstream` and `attempts`. Add a per-board `outcomes` file listing
  *every* game of the version with its rated/excluded status and reason. Publish c5's `battle_log.json` seeds and
  input logs, or a compact form of them. The audit script can then reuse `rating.compute_ratings`; a parallel
  implementation in "stdlib + numpy" adds upkeep without adding trust.

Also, `git ls-files site/src/data/matches` tracks 2,948 files, not the plan's 3,009 (read; files on disk not
counted). (Read; fixes inferred.)

## 8. Per-model settings and the "Overall" board are disclosure and consistency issues the plan half-sees (§1.2 D4/D6a, §3 WS1.2–1.3)

- **Per-model settings aren't in the stored rules, and the site doesn't show them.** `data/rulesets/c5.json:12-14`
  lists only Sonnet's exception. The *current* exceptions (Argon "high", Qwen3.8 Flash and MiniMax M3 at 4,096)
  are exported, but only as the played ruleset in `site/src/data/meta.json:441-443` (written by `site.py:565`).
  Nothing renders them: the site's Rules table is per version (`site/src/components/LeaderboardBoard.astro:81-92`).
  Batch use (a `batch:` tag) and per-game settings aren't exported at all (finding 7). Rubric Section 1 asks for
  "harness/API settings used for each model" (rubric `:42`). Add one settings line per model page: requested
  thinking, cap, provider routing, batch, quantization, and upstreams seen. It's mostly rendering data that already
  exists, and probably the cheapest reviewability gain available. (Read.)
- **"Overall" is worse than cross-format pooling.** It is anchored at `ladder.anchor` = Bonsai
  (`src/rotomarena/config.py:538`, `config.yaml:252`). The c5 board is anchored at GPT-OSS 20B
  (`config.yaml:219`), so the same games carry two different absolute numbers on the site. That top-level number
  also feeds the paper (finding 3) and the "top model" finding (`site.py:220-228`). Agree with removing it. Also
  set `models.json` top-level fields from the main board, as WS1.2 proposes. The `aggregate_boards` flag is
  unnecessary: delete the code path (the user's standing preference is to replace old paths, not gate them).
  (Read; recommendation inferred.)
- **D4 is real but Section 3.** Model stats come from `all_versions` (`site.py:504-507`), including archived
  c1–c4. Fix it as WS1.2 says. One addition: the plan's own cost argument in WS2.1 (Sol 212, Sonnet 447 and Opus
  714 tokens per turn) quotes those same contaminated all-version figures (`models.json:1448,453,371`). (Read.)

## 9. Control bots: in c5, measure before removing; in c6, adopt fixed teams and make PokéChamp the anchor (§1.2 D6b, §3 WS1.3.2, §4 WS2.2, §6 Q2)

- D6b's "57%–67% of rated games" overstates the information involved. The three chimps games carry almost
  nothing for a model rated near 1,700 against the chimps' 1,109 (`models.json:4647-4648`); only a loss moves
  the fit. Most models have 3 PokéChamp games out of 30–150. The plan already ran a sensitivity check for decision
  models (WS1.3.3). Run the same check for controls: refit c5 without control games, publish the differences,
  and disclose. Excluding them outright, combined with finding 5, deletes models from the board and rewrites
  the headline "N of M models rate above PokéChamp" (`site/src/pages/index.astro:12-16,55-57`), all to fix a
  Section 3 item. (Inferred.)
- **A construct difference the plan misses:** against a control the model is told it faces a copy of its own
  team (`docs/plan-c5.md:224`), so it plays with full knowledge of the opposing sets. Grok's hidden reasoning in
  the turn above discusses exactly that. Control games measure play *with perfect information about the
  opposing team*, which is a different task from model-vs-model play. That argues for publishing them as a
  separate "play" diagnostic, which is what they are good for, and against pooling them in c6. (Read.)
- **c6:** `fixed_reference` is right. Two gaps, though:
  - `control_team` is already fingerprinted, hard-coded as `"opponent's"` (`src/rotomarena/rulesets.py:49`).
    Turning it into a field whose default is `"opponent"` breaks c5: `register()` would see a changed value and
    raise `RulesChanged` (`rulesets.py:96-100`, `c5.json:50`). The same applies to adding `temperature` with a
    non-None default (`rulesets.py:34-35`). New rule fields need `None` defaults, or a default that equals
    c5's stored string. (Read.)
  - No file under `data/teams/` has "champ" in its name (glob; `data/teams/smogon/index.json` not opened). If
    there are none, the "3–6 standard Champions BSS Regulation M-B teams" need a credited source. (Inferred.)
- **Make PokéChamp (pinned `agent_versions`) on the fixed team pool c6's anchor.** It is free and CPU-only, it
  can't be deprecated, it has no `api_error`s (GPT-OSS 20B has 108, finding 6), and it doesn't depend on a
  llama.cpp build or a GPU. That is a better fixed point than a quantized local LLM. (Inferred.)

## 10. Statistics: draft identity is recoverable now, and the r = 0.9 doesn't show what D7 needs (§1.2 D7, §4 WS2.3, §6 Q4)

- "cannot be changed retroactively" (§4 intro) is wrong for clustering. Game *g* of a pair plays draft
  `g mod n` for both sides (`src/rotomarena/teams/draft.py:344-348`, `ladder.py:645`). The match id ends in
  `_gN`, and the public log lists all six species at team preview (e.g.
  `site/src/data/matches/match_20261020_175643_GPT-6_1 Sol_vs_MiMo V2_6 Flash_g1.json:51-62`). The repo already
  attributes c5 games to drafts this way (`scripts/laya/draft_ladder.py:1-5,43-60`). (Read.)
- `docs/plan-c5.md:20`'s r = 0.9 is *between* models: good models build good teams. It says nothing about
  variance *within* a model across its three drafts, and only within-model variance inflates the CIs. The repo
  already has per-draft ladder records for c5, in `data/laya/draft_ladder.json`. That file is untracked. Its
  `within_model_r: 0.113` at `:6` correlates a PokéChamp league's team ratings with ladder records, so it is not a
  variance measure. But its per-draft W–L rows are exactly the input for one: e.g. Muse Spark Open's three drafts
  went 4–4, 4–4 and 5–3 (end of the file). (Read; whether the rows are homogeneous is a glance, not a test.)
- Recommendation: estimate the design effect on c5 now. Run a draft-level Bayesian bootstrap (Dirichlet weights
  over each model's drafts, so none gets weight 0; option (a) of Q4) next to the current parametric one, and
  publish the ratio. If the CIs barely widen, write a one-line caveat and move on. If they widen a lot, make the
  Dirichlet version the headline CI. No GLMM and no synthetic coverage study: they cost much, and Section 3 can't
  make the benchmark Flawed. (Inferred.)
- Human baseline (WS2.3.4): it is Section 3, so defer it. Under `engine: simulator` there are no logins
  (AGENTS.md §3), so a human can't join a c5/c6 game without new client work. Running PokéChamp on the public
  Showdown ladder would need Showdown's permission, and the ladder doesn't play RotomArena's custom format
  (`config.yaml:44-46`). (Inferred.)

## 11. "drafts: 5" plus the current rotation would leave drafts 4–5 nearly unplayed (§4 WS2.3.2)

The draft index restarts at 0 for every pair: `rounds(already_played, …)` with `already_played` counted per pair
(`src/rotomarena/ladder.py:602-605,612,638`), and both sides take the same index (`ladder.py:286-292`). With
3-game sets (the `_g1…_g3` sets in `site/src/data/matches/`), drafts 3 and 4 would play only in pairs that reach
a 4th or 5th game. Draft 0 is over-represented already in c5, wherever a cap cuts a set short. The claim that
pairings rise "from `3 × 3 = 9` to `5 × 5 = 25`" is also wrong: pairing is diagonal (draft *i* meets draft *i*),
so the count goes 3 → 5. If c6 does add drafts, offset each pair's start, e.g. by a hash of the pair, and pick
the opponent's index independently. Drafting is pennies, as the plan says, but *playing* five drafts enough to
learn anything multiplies games, and that cost is not estimated. (Read.)

## 12. There is no budget, which is the constraint that decides most of this (§4 throughout, §6 Q5–Q6)

The plan never prices c6. The levers it pulls all raise cost: a 16k cap (the non-compliant models are the
expensive per turn), `provisional_games: 24–25` (now 16, `config.yaml:268`), and `precision: 120`. On
`precision`: the setting exists with a default of 100 (`src/rotomarena/config.py:269-273`), not as a new field.
The observed half-widths at 30 games are already about ±150 (Opus `[1609, 1905]`, `models.json:399-404`), and a
draft-clustered CI would be wider still. Hitting ±120 therefore means roughly 45–60 games per neighbours-paired
model, 15–30 more than c5 gave them. At up to $0.20 a game (the "expensive" tier edge, `config.yaml:170`), that is
~$3–6 extra per expensive-tier model, and more for verbose models like Grok. Local models: a budget of 8,192 inside `--ctx-size 24576` doubles each
slot. Ornith already fits only 2 slots of 12,288 (`config.yaml:411`), and Bonsai runs at 45 tok/s
(`config.yaml:365`): an 8k-token turn takes ~3 minutes on the run's critical path. Add a cost and wall-clock
table before any c6 decision. (Read for the sources; the arithmetic is inferred.)

## 13. Decision models: one graph, a filter, and no three-way toggle (§3 WS1.3.3, §4 WS2.4, §6 Q3)

LLMs and decision models play each other. Refitting the LLM board on LLM-vs-LLM games only would discard every
game an LLM played against a decision model (how many per model was not counted here), and ratings would move
because of the schedule rather than skill. Keep one
Bradley-Terry graph, show a type badge (the export already carries `type`), and add a filter. Name the
scaffold difference in the benchmark card ("Mix of model-specific and common scaffolds" is an honest Section 3
answer). The headline r = 0.9962 has no script or data behind it in the repo, so it is unverified; publish it
with code or drop it. The `docs/TODO.md:6-39` descriptions A/B test is reasonable c6 work, but it isn't needed for
the verdict. (Inferred; the TODO was read.)

## 14. Consequences of the §1.3 constraints the document doesn't draw

- **No relay for rated games:** the relay feature is still a first-class path: `ladder relay` (`src/rotomarena/cli.py:675-695`),
  the dashboard's Relay panel (`src/rotomarena/dashboard/page.html:111-122`), `llm/relay.py`, and
  `tests/test_relay.py`. AGENTS.md says relay games are "rated, left out of cost figures". WS1.1.3 adds a guard
  in `void_reason`. The user's standing preference ("replace old code paths instead of keeping compatibility
  layers") points to removing the feature, or relabelling it as unrated exhibitions, and changing AGENTS.md.
  Otherwise a future session following AGENTS.md will play rated relay games. Also, the guard would apply only
  through `void_reason`; the `relay:` tags would still not be exported (finding 7). (Read.)
- **No ultra-premium models required:** fine for 2.4, but the site's "which model is best at Pokémon" framing
  (`paper.mdx:40-41`) then needs "among the models tested" wording. The price tier also systematically shapes
  each model's schedule. Expensive models are paired by `neighbours` after a 9-game placement against bots
  (`config.yaml:476,510,…`; `ladder.py:398-401`), so a larger share of their rating comes from control and
  anchor games. That correlation should be in the benchmark card. (Inferred.)
- **Zero deletion:** as finding 4 shows, two of the existing mechanisms (per-model rule changes and
  `runs/withdrawn/`) keep data on disk but take it off the public site. "Archived on disk" isn't "auditable".
  Make hand voiding in place the single retirement mechanism, and export everything (finding 7). (Read.)

## 15. Superseded games: void by hand, and skip the second mechanism (§3 WS1.1.2–1.1.3)

Voiding the 32 superseded games carries out what `docs/plan-c5.md:170-171` and `c5.json:61` already promised. The
cleanup is right. But WS1.1.3 *also* makes every `superseded:` tag auto-unrated in `void_reason`. That
redefines the documented amendment mechanism ("still counts until retired", `breadcrumbs.py:79-81`; AGENTS.md)
and leaves two sources of truth. Pick one: hand voiding, which is public through `void_reason`. Then the
`exclude_tags` parameter isn't needed either. Note that applying any c5 re-fit change (finding 9) to all c5
games at once is a scorer change, but a uniform one: log it in the changelog and it is not a 2.2 problem.
(Read; recommendation inferred.)

## 16. Scope: say which bench is under review, and freeze or archive Rotom Gen9 Bench (§1.2, §3 WS1.3.1)

s4 is a live, unarchived benchmark (`config.yaml:192-197`). It has 107 games (`docs/plan-c5.md:30`), one draft,
a 1,024 budget, and its own per-model effort exception (`muse_spark_1_3: "minimal"`, `config.yaml:41-42`). It
carries the same classes of issue the plan fixes for c5, and the plan never mentions it except as an Overall
ingredient. Either label it "paused, not maintained" and ask Epoch to review Rotom Champ Bench only, or put it
through the same cleanup. (Read; recommendation inferred.)

## 17. Missed 2.4 risk: upstream variance for open-weights models on OpenRouter (§1.2, §4 WS2.1.3)

Open-weights models without `provider_routing` are served by whichever upstream OpenRouter picks, and upstreams
can differ in quantization and in context and token handling (the plan cites Vending-Bench 2 being flagged for
"inconsistent provider token/context handling", §1.1). The `upstream` field is logged per turn
(`src/rotomarena/llm/client.py:385`), so a per-model breakdown of upstreams and results is a cheap check on
c5's existing data. Pin providers in c6 where results differ. (Read for the field; the risk is inferred.)

## 18. Smaller corrections

- D7: "`MatchPlayer.team` (`ladder.py:276`)". `MatchPlayer` is at `src/rotomarena/telemetry/breadcrumbs.py:28-35`,
  and `team` holds the team's *name* (`src/rotomarena/matchmaker/runner.py:114-117,204`). (Read.)
- §5 lists `tests/test_rulesets.py` as an existing file to extend, but it doesn't exist (`tests/` listing). The
  others are marked "(new)". The only rating coverage is three `compute_ratings` uses in `tests/test_ladder.py`.
  (Read.)
- WS2.1.3 says the provider-returned slug and the upstream are "already partially present". Settled: each turn
  records the *requested* slug (`model=target_model`) and OpenRouter's `upstream` (`src/rotomarena/llm/client.py:383,385`).
  The slug actually served (`response.model`) is not recorded. (Read.)
- WS1.1.4's hand-kept `excluded_reason` map duplicates data the export can derive: models with c5 games but no
  rated game, each with its void reasons. Derive the DNF list rather than maintaining it in `config.yaml`. The
  site already lists retired models (`LeaderboardBoard.astro:70-74`). (Inferred.)
- WS1.2.3's quantization badge: the model page already shows it (`site/src/pages/models/[id].astro:68`).
  Adding it to the leaderboard row is trivial and Section 3. (Read.)
- Not checked: the §1.2 licence claim (MIT-0 / CC0), `site/src/components/CostRatingChart.astro` line refs,
  `src/rotomarena/teams/draft_decisions.py:35-45,97-135`, and the plan's 26-model sensitivity numbers.

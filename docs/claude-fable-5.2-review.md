Round one, 2026-12-01

# Review of docs/plan-epoch-verified.md (Claude Fable 5.2)

Each finding names the plan's section, the source it rests on, and whether I **read** it in source or **inferred**
it. "Plan" always means docs/plan-epoch-verified.md as it is now. Paths under `runs/` are the maintainer's disk only
(`.gitignore:80`).

## A. What decides the verdict and the strategy

### 1. The pre-amendment games are more than the 32 tagged ones (D2 undercounts)
- **Plan:** §1.2 D2, Workstream 1.1 step 2 ("Void all 32 `superseded:medium-effort:*` matches").
- **Source (read):** the 32 tags are real: a search of `runs/*/breadcrumbs.json` finds exactly 32 files, split as
  the plan says (6 Qwen Max Prime, 6 Qwen 27B, 5 Nemotron 3 Ultra, 3 each for Grok, DeepSeek V4 Pro, MiMo Pro, GLM 5.3,
  Solar Pro 4). But the tag was set by hand for "the models it changes" (`config.yaml:128`), and untagged games
  from the same hours are still rated. Example: `runs/match_20261013_050228_GPT-OSS 20B_vs_Opus 5_5_g1/breadcrumbs.json`
  records `"version": "c5"`, `"reasoning": "medium"` and no `thinking_budget` (lines 5-9, 50-51), has no tags and
  `"voided": null` (line 869). A non-Anthropic game reads the same:
  `runs/match_20261013_034225_GPT-OSS 20B_vs_Kimi K3_g1/breadcrumbs.json` (lines 5, 7, 844). The same morning
  (match ids 13 Oct 02:01 to 09:51; the amendment is 17:13 UTC, `data/rulesets/c5.json:56`; that the ids are local
  time, three hours behind UTC, is **inferred** from the registration time at `c5.json:3`) also lists games of
  Muse Spark 1.3, GLM 5.3 Flash, GPT-6 Luna Pro, Haiku 5.5, GPT-6.1 Sol, Muse Wonder, Gemini 3.8 Flash, DeepSeek V4.1
  Flash, MiMo V2.6 Flash and GPT-6 Luna (directory listing of `runs/match_20261013_0*`; I opened only the two files
  above, so the others' version and void state are unchecked).
- **Why it matters:** the request changed for every OpenRouter model, not eight: before the amendment the client
  sent `{"effort": "medium"}`, after it `{"max_tokens": 4096}` (`src/rotomarena/llm/client.py:266`). This is rubric
  2.2's own example ("instructions changed without a version bump", rubric line 63), so the fix has to be complete
  to count. `same_rules` lets these games through because a rule a game did not record is not compared
  (`src/rotomarena/rulesets.py:104-107`).
- **Better:** exclude by what the game recorded, not by a hand tag: a c5 game whose `ruleset` has no
  `thinking_budget` is pre-amendment. Exempt only pairs where neither side's request could change (local models get
  `thinking_budget or max_output_tokens // 2`, which is 4,096 either way, `src/rotomarena/local_servers.py:163`;
  a model with a numeric exception from the start, which is Sonnet 5.5 alone, `data/rulesets/c5.json:12-14`;
  decision models; bots). Then count again; the per-model percentages in D2 will change. Which API models behaved
  the same before and after is **inferred** nowhere in source, so the mechanical rule is the defensible one.

### 2. The public record is thinner than §1.2 says; D1-D3 cannot be reproduced by an outside reviewer
- **Plan:** §1.2 "Reviewability (`Full`)" and "exact seeded replay logs (`battle_log.json`)"; Workstream 1.4 step 4.
- **Source (read):**
  - `runs/` is not in the repository (`.gitignore:80`). Seeds, input logs, per-game rules, tags and `voided` live
    only there.
  - The public match file is built by `match_record` (`src/rotomarena/export/site.py:129-146`). It carries the
    version id, players, void reason, public log and per-turn action, thought, hidden reasoning, total tokens,
    latency and cost (`site.py:67-79`). It does not carry `tags`, the game's recorded `ruleset`, reasoning tokens,
    `finish_reason`, the upstream provider (recorded at `client.py:375-385`), `attempts`, the seed, or the prompt.
  - A search of `site/src/data/matches/` for `relay:gemini` or `superseded:medium-effort` finds nothing, and no
    `.astro`, `.mdx` or `.ts` file under `site/src/` mentions relay, "by hand" or the Gemini app. Today the site
    gives no way to learn that 13 of the top model's games were typed into a chat app.
  - Games dropped by `settings_current` or `same_rules` never reach the export at all (`src/rotomarena/ladder.py:112-117`,
    `site.py:525`), and only `rules_mismatch` is counted in `meta.json` (`site.py:555`); the `superseded` count is not.
- **Consequence:** the plan's own evidence for D1, D2 and D3 (tags, reasoning-token maxima) comes from files a
  reviewer cannot see. `scripts/verify_audit.py`, which "reads `site/src/data/`", could not recompute the exclusions
  it is meant to check.
- **Better:** (a) export per match: tags, recorded rules, the reasoning setting actually sent per player, and per
  turn reasoning tokens, completion tokens, finish reason, upstream, attempts; (b) export one flat games table (id,
  version, players, score, void reason, tags, draft index, seed) so a reviewer loads the benchmark in one line;
  (c) publish `runs/` as a public dataset (no upload path for data exists yet; `hf/` holds model weights,
  `.gitignore:107-108`), which is also what "Zero data deletion" needs to mean anything outside one disk; (d) from c6, store each turn's prompt (today only
  the opt-in `ROTOMARENA_PROMPT_LOG`, `client.py:420-423`), since Epoch samples 50 tasks (rubric line 107) and a
  sampled game should show what the model was asked.

### 3. The Flawed-trigger table mixes rubric sections and ranks the biggest risk last
- **Plan:** §1.2 table heading "defects ... that would likely trigger a `Flawed` verdict today"; column "Rubric
  Axis Violated".
- **Source (read):** only Section 2's four items stop at Flawed (rubric lines 50-81). Statistical adequacy and
  construct validity are Section 3, "not necessarily disqualifying" (rubric line 87). "Reporting Accuracy /
  Transparency" (D4) and "Reviewability / Truthful Description" (D5) are not rubric axes.
- **My reading of what fails today, in order:**
  1. **D5 (docs).** Verified is defined as "can broadly be interpreted as described" (rubric line 17). The site
     describes another benchmark: "last three turns" (`site/src/pages/paper.mdx:82`), "Two fixed teams"
     (`paper.mdx:133`), "open-weights models ... plus two free sparring partners" (`site/src/pages/faq.astro:15`), a
     changelog ending at s3 (`site/src/pages/changelog.mdx:14`). This is the cheapest fix and the plan puts it in
     its last workstream.
  2. **D1 (relay) under 2.4**, plus the undisclosed-on-site point in finding 2.
  3. **D2 under 2.2**, with the wider count of finding 1.
  4. **D6a under 2.2, not construct validity:** "Leaderboard has incomparable results from different versions"
     (rubric line 64) is literal for the Overall board (`src/rotomarena/config.py:537-540`). It is a secondary tab:
     the default leaderboard is the bench's main board (`site/src/lib/data.ts:30-31`), so severity is moderate.
  5. **D3b/c under 2.3/2.4:** a real risk, but see finding 4 on whether c6 fixes it.
- **Overstated:** D7 and D6b/c as Flawed triggers (Section 3, caveats at worst). D3a: a disclosed exception that
  makes a model think "about what other models do at the default" (`config.yaml:141-143`) is equalising; the rubric
  asks that settings be disclosed (line 42) and that no "material model-specific advantage" exist (line 80).
  D4 is real (`site/src/data/models.json:4343-4354` shows `qwen3_8_27b` with `"quantization": "UD-Q4_K_M"`; cause at
  `site.py:424-428, 444-447, 504-505`) but it is a reporting bug.
- **Uncheckable:** §1.1's Vending-Bench 2 and ARC-AGI-3 failure reasons are not in the local rubric copy, which the
  plan gives as its reference. Either cite the review pages or drop the sentence; several of the plan's priorities
  (provider token handling) lean on it.

### 4. c6's elicitation policy returns to the rule the repo already abandoned, and does not fix D3b
- **Plan:** Workstream 2.1 ("`reasoning: "medium"` + `max_output_tokens: 16384` ... `thinking_budget: null`"), §6 Q5.
- **Source (read):** c5 started at medium effort and left it within a day because "providers read their own way
  (Sonnet thought 0 tokens, some spiralled to the cap)" (`config.yaml:125-127`): Sonnet 0 tokens in 85 turns
  (`config.yaml:138-140`), Qwen3.8 Flash at the cap on every turn (`config.yaml:144-146`), MiniMax M3 spiralling
  (`config.yaml:147-149`).
- **Problems:**
  - "Uniform effort target" is uniform in name only. The plan itself gives Anthropic a number (8,192), local servers
    a number, and others a label. That is D3b by design instead of by accident, and a reviewer reading 2.4's
    "uneven compute/token budgets" (rubric line 78) sees the same thing.
  - "Deterministic provider-translation rule (not ad-hoc model overrides)" is not implementable as described. The
    client knows an API style, not a model's reasoning protocol: every OpenRouter model takes one branch
    (`client.py:262-271`). A table keyed by model is `thinking_exceptions` under another name.
  - The 16,384 "safety ceiling" is not enforced by the endpoints that caused the trouble. In
    `runs/match_20261013_021740_GPT-OSS 20B_vs_Mistral Large 4_g2/breadcrumbs.json` (a c5 battle turn, so
    `max_tokens` 8192, `client.py:302-303`) one turn reports `reasoning_tokens` 10,923 with `finish_reason` "stop"
    and others 13,303 and 13,722 with "length". Reasoning beyond the cap that still finishes means the cap does not
    bound thinking there. The same holds for the plan's Grok figure of 16,441 under an 8,192 cap. So Q5's choice
    between 16,384 and 32,768 is not the real question, and per-turn cost is unbounded on those endpoints.
  - **Inferred:** for effort-based providers nothing changes ("Effort-based providers turn the number back into an
    effort level", `config.yaml:127`); c6's rule only loosens the endpoints that obeyed the budget.
- **Better:** keep c5's budget rule (most endpoints honour it, it bounds cost, it is already measured), and state
  the rule as what the harness sends, with achieved reasoning tokens per model as a leaderboard column and a flag
  "budget not enforced by provider". Raise only the answer ceiling if the existing data says cut-offs come from it.
  Answer Q5 from data already on disk before choosing any number: per model, the distribution of completion and
  reasoning tokens and the share of turns with `finish_reason` "length". Bound money with a per-game dollar stop that
  records a DNF, since a token cap cannot.
- **Also to check (inferred):** s4's note says "Meta's endpoint ignores reasoning.max_tokens" (`config.yaml:39-40`),
  and c5 has no exception for any Muse model (`config.yaml:137-149`). D3b's list has no Muse model. Either Meta
  enforces it now or D3b is incomplete for three models, one with a 120-game cap (`config.yaml:543-562, 612-621`).

### 5. Q1: fix c5 narrowly, and do not build c5-only machinery
- **Plan:** §2, §6 Q1.
- **Judgement (inferred from findings 1-4):** what earns Verified is Track 1's data rules, disclosure and
  documents. Track 2 is mostly Section 3 polish plus one policy (finding 4) that does not fix what it targets. So:
  - **Do on c5 now:** the methods page and corrected site text; exclusion by rule (findings 1, 10, 11); the export
    additions (finding 2); the D4 fix; the excluded-models table.
  - **Do not build for c5:** the control split inside `versions_state`, the provisional sub-table, the cluster
    bootstrap. They are keyed to rules c6 changes.
  - **A smaller change than Workstream 1.3 step 1:** Gen 9 OU "stays on hold" (`docs/plan-c5.md:5`) and has 107
    games. Mark `gen9ou-own-teams` `archived: true` (the field exists, `config.py:472-475`). Overall then holds c5
    alone (`config.py:537-540`) and the cross-format pooling is gone; the bench keeps its main board
    (`site.py:305-307` ignores `archived`). One more change is needed with it: Overall is pinned to `ladder.anchor`,
    Bonsai (`config.py:538`, `config.yaml:252`), and the c5 board to GPT-OSS 20B (`config.yaml:219`), and top-level
    ratings follow `boards[0]` (`site.py:518`), so the same games would show two scales. Skip the Overall board
    when it equals one benchmark. How the site's bench pages render a bench with no live board is **not checked**.
    This also answers which benchmark is put up for review: one, Rotom Champ Bench.
  - **Start c6 when a reason to replay exists** (new frontier models), not for the rubric.

### 6. The plan has no budget
- **Plan:** §4 as a whole.
- **Source (read):** a new version replays everything. Per-game costs on record run from about $0.02 (cheap tier,
  `config.yaml:540, 608`) to $0.26-$0.30 (`config.yaml:464, 596`). Doubling local context to 24,576 halves the
  slots that fit (**inferred**): Ornith already runs 2 slots at 12,288 because 4 "spilled out of VRAM"
  (`config.yaml:411`).
- **Needed before any c6 decision:** a table of models × games × expected cost under the proposed caps, the worst
  case for endpoints that ignore the cap (finding 4), drafting cost at the new draft count, and local run time.
  The maintainer's stated constraint is money; the plan should rank its c6 items by dollars.

## B. Further gaps in the diagnosis

### 7. Missing from the diagnosis: infrastructure failures are scored as the model's play
- **Plan:** not covered (§1.2 "Scoring & Environment Integrity" says there is no scoring ambiguity).
- **Source (read):** a turn that fails on a timeout or API error plays the default move and counts as autopilot
  like a model's own bad answer (`src/rotomarena/results.py:50-56`); the game is rated unless more than half of a
  side's turns were so (`results.py:70-73`, `config.yaml:269`). Exported totals (all versions, because of D4):
  Nemotron 3 Ultra 122 API errors in 726 turns, Drex v1.5 199 in 2,171, Gemma 4 31B 126 in 4,367, and the c5 anchor
  GPT-OSS 20B 108 in 4,108 (`site/src/data/models.json:3850, 803, 1125, 1872`). The c5-only shares are not
  checked.
- **Why it matters:** rubric 2.1 lists "sandbox failure independent of the agent" as a false negative (rubric line
  55). The anchor's own failures move every rating.
- **Better:** split autopilot into the model's faults (`parse_error`, `invalid`) and the harness's (`api_error`,
  `timeout`, `error`); void a game at a low threshold of the second kind (say any side over 10%); report both rates
  per board. This is a results-layer change and needs no new version if applied as a stated void rule to c6.

### 8. Missing: which upstream served each open-weights API model
- **Plan:** Workstream 1.2 acceptance ("`qwen3_8_27b` has `quantization: null`"), §1.2 D4.
- **Source (read):** only DeepSeek V4.1 Flash and the Claude models are pinned to providers (`config.yaml:150-155`).
  "Unquantized" for Qwen3.8 27B is a comment (`config.yaml:369`), with no routing rule behind it. The upstream is
  recorded per turn (`client.py:385`) and not exported.
- **Why it matters:** an unpinned open-weights model can be served by different hosts with different precision and
  limits from turn to turn, so `quantization: null` asserts something the harness does not control (**inferred**).
- **Better:** export the upstream mix per model and board; for c6 either pin providers for open-weights API models
  or show "served by: ..." beside the name. Replace `null` with "provider-served (see upstreams)".

### 9. Missing: the no-tools interface must be stated as the construct
- **Plan:** not covered.
- **Source (read):** models get what Showdown's interface shows and "No damage calcs or switch-in matchups"
  (`AGENTS.md:75`); c4 data had a one-turn calculator bot outranking 19 of 24 models (`docs/plan-c5.md:24`).
- **Why it matters:** rubric 2.3 lists "Lack of agentic environment where one would be natural to provide" (rubric
  line 71). Human players use a damage calculator. If the methods page does not say that single-request play from the
  player's view, without tools, is the thing measured, a reviewer can read it as under-elicitation.
- **Better:** one paragraph in the methods text. Do not add tools: the constraint is what makes the results
  interesting, and the rubric exempts constraints that are "the focus of the benchmark" (line 68).

## C. Where the proposed fixes misfire

### 10. Withdrawing Gemini 4 Argon: wrong order, an unverified reason, and uncounted side effects
- **Plan:** Workstream 1.1 step 1.
- **Source (read) and consequences:**
  - Removing `gemini_4_argon: "high"` from the exceptions makes every Argon game fail `settings_current`
    (`rulesets.py:76-82`), so they leave `state.matches` (`ladder.py:114-117`) and are no longer exported as match
    pages (`site.py:525`). The voiding step then acts on games the site has already dropped. That contradicts the
    plan's own "Zero data deletion ... documented in the changelog/site". Keep the exception as the record of how the
    games were played and exclude them by a void reason, which stays visible (`site.py:143`).
  - The alternative offered, moving runs to `runs/withdrawn/`, is not equivalent: `load_matches` reads one level
    deep (`results.py:32`), so moved games vanish from every export.
  - "recently abandoned by Google" and the void text "model deprecated by provider" have no support in the repo. The
    registry says the API games stopped for cost and batch latency ("unbatched it costs ~$0.26 a game",
    `config.yaml:595-597`). A void reason is a permanent public statement; write what the repo can back.
  - The arithmetic does not close: "13 of 30 non-void" leaves 17, the plan says "14 API games", and the registry says
    18 were played (`config.yaml:595`). Recount before publishing.
  - Opponents lose games too. The 13 relay games are 4 against GPT-6.1 Sol, 4 against Gemini 3.8 Flash, 4 against
    Muse Wonder and 1 against MiMo V2.6 Flash (read from the `runs/` file names). Muse Wonder is one of the plan's own
    under-sampled models (D7). The "Re-verify" list in step 2 covers only tagged models.
- **Better, if the endpoint still answers:** replay the 13 games through the API. At the registry's $0.26 a game
  that is about $3.40, and the board keeps its strongest entry with clean provenance. Withdraw only if the model
  really is gone, and say so with a source.

### 11. Voiding by editing raw records, and what it does to caps
- **Plan:** Workstream 1.1 steps 2-3; §2 ("no new `c5` games required").
- **Source (read):** the plan both rewrites `voided` in roughly 59 files under `runs/` and adds a tag rule to
  `void_reason`. `runs/` has no version control (`.gitignore:80`), so the edit leaves no trail. And a hand-voided game
  stops counting toward a model's cap (`ladder.py:225-231`). **Inferred:** the next ladder run then has room to
  replay them at cost (I did not trace the whole schedule): Qwen Max Prime, Grok 4.7 and DeepSeek V4 Pro each have
  a cap of 9 (`config.yaml:704-753`).
- **Better:** one mechanism. Exclude by rule in `void_reason` (finding 1's recorded-rules test plus the `relay:`
  tag), leave the raw files alone, and record the decision as an amendment in `data/rulesets/c5.json`, which is in
  git. Then decide on purpose whether the freed games are replayed, and put the cost in the plan.
- **Scope note:** the plan's tag list misses nothing today, but `batch:` is a third tag family
  (`src/rotomarena/agents/factory.py:284`) and stays rated; say so in the methods text.

### 12. More drafts will not be played, and the "9 pairings" do not exist
- **Plan:** Workstream 2.3 steps 1-3 ("unique opponent team-pairings from `3 × 3 = 9` to `5 × 5 = 25`"); §4 intro
  ("cannot be changed retroactively inside `c5`").
- **Source (read):** both sides of a game take the same game number (`ladder.py:645-646`, `ladder.py:287-292`), and
  the draft is that number modulo the count (`src/rotomarena/teams/draft.py:344-348`). So game g of a pair is always
  draft g against draft g: three pairings per pair, not nine. The number restarts per pair (`ladder.py:638`), and the
  round robin plays 3 games a pair (`src/rotomarena/cli.py:651`).
- **Consequences:**
  - With `drafts: 5` and 3 games a pair, drafts 4 and 5 are never played. Playing them needs 5 games a pair (two
    thirds more games) or a new rotation.
  - Because draft d only ever meets draft d, a model's team effect is confounded with its opponents' same-numbered
    teams. No estimator in Q4 can separate them on this design.
  - The draft index is recoverable for c5 (**inferred**): the team preview in each game's public log names the six
    Pokémon, which can be matched to the model's drafts in `site/src/data/drafts.json`. The match id's `_g<N>`
    suffix (`src/rotomarena/matchmaker/runner.py:83`) is a hint only: the same pair has repeated suffixes (two `_g1`
    games of Argon against Sol in `runs/`). So a draft-aware analysis of c5 is possible now, contrary to §4.
- **Better for c6:** rotate the two sides independently (for example each side's draft from a seeded shuffle keyed
  on the pair and game), balance draft use per model across its schedule, and record both indices. Decide the draft
  count from the games a model will actually play: a 9-game expensive model cannot sample 5 teams well.
- **Also:** "In `c5`, team strength correlates at `r = 0.9`" is c4 data, 8 teams piloted by PokéChamp
  (`docs/plan-c5.md:16, 20`), with the source's own caveat about a weak pilot (`docs/plan-c5.md:30-31`).

### 13. Control bots: excluding mirror games is right, but the cost and the headline are not drawn
- **Plan:** Workstream 1.3 step 2, Workstream 2.2, §6 Q2.
- **Agreement (inferred):** in a borrowed-team game PokéChamp is a different player every time (it pilots strong
  teams against strong models and weak ones against weak), so its c5 rating describes no fixed thing.
- **Problems:**
  - Expensive models are paired "neighbours": placement against the anchor and the control bots, then nearby models
    (`src/rotomarena/config.py:372-378`). Taking control games out of the fit removes most of their sample (the
    plan's own 57%-67%) and leaves them joined to the graph mainly through one local model. Reaching any threshold
    again costs paid games. The plan changes the counting and not the budget.
  - The replacement headline, "N of M models beat PokéChamp (>50% in mirror matches)", rests on about 3 games per
    model (`config.yaml:271`). A 2-1 record is not a finding. Show the record (W-L) per model and a pooled figure.
  - `control_team: Literal["opponent", "fixed_reference"] = "opponent"` does not match the stored value
    `"opponent's"` (`data/rulesets/c5.json:50`, `rulesets.py:49`), which Workstream 1.3 tests for. And a field with a
    default is fingerprinted for every version (`rulesets.py:35`), so fixed-team versions gain a key and
    `register` raises (`rulesets.py:96-100`). The repo's rule is "A rule left unset isn't recorded"
    (`rulesets.py:34`): make both new fields (`control_team`, `temperature`) optional with no default.
  - "3-6 standard Champions BSS Regulation M-B teams" has no source: the credited sample teams are Gen 9 OU
    (`AGENTS.md:20`). Hand-built teams invite the question of who tuned them.
- **Q2 verdict:** fixed reference teams for PokéChamp in c6, taken from frozen c5 drafts (already validated, public
  and credited to the models that built them; pick by a stated rule such as the median-rated models' first drafts).
  Keep the mirror as an unrated diagnostic for cheap models only. Drop Random AI for expensive models after one
  sanity game: the model's side of a "free" control game still bills its tokens.

### 14. The statistics work is larger than the rubric asks and aimed at the wrong lever
- **Plan:** Workstream 2.3 steps 3-4, §5 (`tests/test_rating.py`), §6 Q4.
- **Source (read):** statistical adequacy is Section 3 and asks for "≥ 5 runs/model" (rubric line 96). The current
  interval is a parametric bootstrap over games (`src/rotomarena/rating.py:112-120`).
- **Problems:** with 3 to 5 clusters per model no bootstrap is calibrated, and the design confounds team effects
  (finding 12). A two-stage bootstrap with a coverage simulation, or a mixed model, is weeks of work for a caveat.
  `precision: 120.0` is a larger number than today's default of 100 (`config.py:269-270`; `config.yaml` sets
  none); it applies to a wider, cluster-adjusted interval, so say which interval the stop rule reads and what it
  does to game counts and cost. The
  ratings of short undefeated records come largely from the prior of one virtual draw (`rating.py:44-47, 74`); that
  belongs in the methods text more than a new estimator does.
- **Q4 verdict:** none of (a), (b), (c). Report a leave-one-draft-out range beside the game-level interval (three
  refits with the existing fitter), show per-draft records on the model page, and state the limitation. It is honest,
  cheap, and it is content: a model's best and worst team is interesting to read.

### 15. Decision models: most of this already exists
- **Plan:** Workstream 1.3 step 3, Workstream 2.4, §6 Q3.
- **Source (read):** the table already has a System-1 filter that renumbers ranks (`site/src/components/LeaderboardTable.astro:26, 93-100`),
  and marks provisional models (`LeaderboardTable.astro:64-65`); only the rank number is shared
  (`LeaderboardTable.astro:12`).
- **Q3 verdict:** one fit. The plan's own check (r = 0.9962, at most 40 Elo) settles it. Default the filter to LLMs
  and give decision models their own rank numbers. Section 3's scaffold item has a status for exactly this ("Mix of
  model-specific and common scaffolds", rubric line 92). Cut Workstream 2.4's separate track.
- **Q6 verdict:** keep provisional models in the same table and the same fit, with no rank number and a dimmed
  interval. A second table is more interface for the same information.

### 16. Documentation: pulling numbers dynamically already happens and is already wrong
- **Plan:** Workstream 1.4 step 1 ("Pull all version/ruleset numbers dynamically ... so copy cannot silently drift").
- **Source (read):** both pages already read `meta.ruleset` (`faq.astro:8`, `paper.mdx:20`), and the result is
  "Reasoning effort is set to ${r.reasoning} wherever a provider supports it" (`faq.astro:25`), which prints
  "medium" for c5 while the client sends a 4,096 budget (`client.py:266`), because c5 stores both fields
  (`data/rulesets/c5.json:7, 52`). Drift comes from sentences, not numbers.
- **Also (read):** the stored rules show one thinking exception (`c5.json:12-14`) while four are configured
  (`config.yaml:137-149`); per-model rules are left out of the stored version by design (`rulesets.py:61-64`).
  `meta.json` exports both (`site.py:553, 565`), so the public record of per-model settings is only as good as the
  current config. Export a dated per-model settings table, with history.
- **Better:** add a dry `/methods` page generated per version from the stored rules plus the per-model table, and
  leave `paper.mdx` as the joke paper with its facts corrected. Rewriting the paper into a full methodology
  (step 1) costs the site its voice ("We report bootstrap intervals for a random number generator", `paper.mdx:169`)
  and still leaves prose to drift.

### 17. `verify_audit.py` cannot be both independent and exact
- **Plan:** Workstream 1.4 step 4, §5.
- **Source (read):** the intervals depend on a seeded generator, the sample count and the order of games
  (`rating.py:115-120`), and the order comes from a sorted directory listing of `runs/` (`results.py:32`). An
  independent script matches them exactly only by copying the code.
- **Better:** assert counts and records exactly, point ratings within 0.1, intervals within a stated tolerance.
  Pair it with the flat games table of finding 2.
- **Local servers (read):** the harness passes `--ctx`, `--slots`, `--reasoning auto --reasoning-budget` to the
  generator's wrapper (`local_servers.py:158-164`); the stock `llama-server` flags in step 4 are a translation that
  must be checked against the wrapper, which is outside this repo.

### 18. §5 has tests that cannot do what they say
- **Plan:** §5 items 1 and 3.
- **Source (read):** `tests/test_rulesets.py` and `tests/test_audit_repro.py` are not marked new and do not exist
  (`tests/` listing). The smoke game "`pokechamp` vs `heuristic` ... verify `draft_index` is recorded" has no
  drafted team: a control bot plays a borrowed or reference team, and a player without a draft raises
  (`ladder.py:273-275`). Use the free-model game for that check. `tests/test_relay.py` exists and the plan does not
  say what happens to it.

### 19. Human baseline: the relay panel is the tool; the live ladder is not available
- **Plan:** Workstream 2.3 step 4.
- **Source (read):** the Champions format is RotomArena's own copy (`config.yaml:44-46`), so there is no public
  ladder for it, and PokéChamp on a live ladder would be a different format. The relay queue already shows a person
  each turn's exact prompt and takes the answer (`client.py:316-318`, `AGENTS.md:46-47`).
- **Better:** a person playing through the relay panel sees what a model sees, which is the cleanest human
  baseline there is. Tag it as human, show it unranked. Section 3 accepts "Not established" (rubric line 94), so
  this is optional and cheap, not a c6 gate.

## D. Consequences of §1.3 the plan does not draw

- **No relay for rated games:** the `ladder relay` command, its tests and the instruction that relay games are
  "rated" (`AGENTS.md:46-47`) remain. Either repurpose relay as the human-baseline tool (finding 19) or remove it;
  the plan edits neither `AGENTS.md` nor the README. The registry comment promising Argon's remaining games by hand
  (`config.yaml:595-597`) also needs rewriting.
- **No ultra-premium models:** the excluded table needs a third category beside "failed" and "withdrawn": "not run,
  cost" for Fable 5.1 and Astra (`config.yaml:755-776`), so absence is not read as failure, and every "best model"
  sentence on the site must be scoped to the models tested. Workstream 1.1's criterion ("Every `active: false` model
  that attempted `c5`") is ambiguous for these two, which had smoke tests only.
- **Never deleting data:** today this holds on one disk. It needs the public archive of finding 2, an exported list
  of games retired by per-model rule changes (finding 2, last bullet), and no moves into `runs/withdrawn/`
  (finding 10).

## E. Facts settled against source

| Plan claim | Result |
|---|---|
| 32 `superseded:medium-effort` games, per-model split | Confirmed (read, `runs/`); but incomplete, finding 1 |
| 13 relay games incl. 1 hybrid | Confirmed (read, `runs/`): 12 files with the relay tag alone, 1 with both tags |
| "14 API games" for Argon | Not confirmed; inconsistent with "13 of 30" and with `config.yaml:595` |
| `qwen3_8_27b` shows `UD-Q4_K_M` | Confirmed (read, `site/src/data/models.json:4354`) |
| Returned model slug and upstream "already partially present in `llm_metrics`" | Settled: the upstream is recorded, the model field is the requested id, not the one returned (`client.py:383-385`) |
| Only Argon has a non-4096 exception in c5 | Confirmed (read, `config.yaml:137-149`) |
| `_board_rating` omits stats; top-level fields follow `boards[0]` | Confirmed (read, `site.py:395-405, 518`) |
| `MatchPlayer.team` does not identify the draft | Confirmed, it is a team name (`matchmaker/runner.py:113-117`); index recoverable from the log (inferred), finding 12 |
| Temperature 0.2 not fingerprinted | Confirmed (`config.py:72, 388`; absent from `rulesets.py:35-53`); there is also a per-agent override (`config.py:388`) |
| "MIT-0 / CC0 licensed" | Files present (`LICENSE:1`, `LICENSES/CC0-1.0.txt`); which data each covers not checked |
| `r = 0.9` in c5 | Wrong version: c4, 8 teams (`docs/plan-c5.md:16, 20`) |
| "3 × 3 = 9" team pairings | Wrong: 3 (finding 12) |
| Reasoning maxima per model (D3b), cutoff rates (D3c), CI widths (D7), r = 0.9962 | Not checked (would need a full pass over `runs/`) |
| "recently abandoned by Google" | No source in the repo |

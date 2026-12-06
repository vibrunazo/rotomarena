Round one, 2026-12-01

Findings on `docs/plan-epoch-verified.md`, most important first. Each finding names the
document section, the source file and line where one exists, and whether I read the claim in
source or inferred it. Data claims were checked by read-only aggregation over
`runs/*/breadcrumbs.json` and `site/src/data/*.json` ("aggregated from source").

## 1. The plan's severity triage is inverted: three of its seven "Flawed" defects are Section 3 caveats, and the two real Section 2 risks are buried in the same table.

Section: 1.2 ("Measured defects in `c5` that would likely trigger a `Flawed` verdict today")
Source: docs/epoch-benchmark-review-rubric.md:50, 58, 63-64, 76-80, 87, 93-97; read in source.

The rubric makes Section 2 a hard gate and Section 3 explicitly "not necessarily
disqualifying" (rubric:87). Against that:

- D1 (relay games rated) is the genuine verdict risk, for two rubric reasons the plan lists
  only as "Setup Bias / Consistency": Reviewability *Full* requires that "harness/API
  settings used for each model … are fully disclosed" (rubric:42), and a consumer app's
  hidden system prompts, memory and thinking budgets are not disclosable — those games make
  the benchmark's live leaderboard partly undisclosed. And 2.4's threshold is "material
  model-specific advantage" (rubric:80): 13 of `gemini_4_argon`'s 27 rated games were played
  through the Gemini app (aggregated from source; the plan says 13 of 30 non-void), i.e.
  about half of the #1 model's rating, concentrated in its only top-tier matches. That is
  the finding an Epoch reviewer writes first.
- D2 (superseded games rated) is a textbook 2.2: "Scorer, instructions, or ground truth
  changed without a version bump" / "incomparable results from different versions"
  (rubric:63-64). The 13 Oct amendment in `data/rulesets/c5.json` (`amendments[0]`, at
  2026-10-13T17:13:05) changed the elicitation mid-version and its own note says earlier
  games "still count until retired" — read in source. 2.2 has no 20% threshold; its
  threshold is the *presence* of incomparable results, so the 2-game share of 1,506 is no
  defence.
- D3(b) (budget enforcement variance) is a 2.4 "uneven compute/token budgets" case
  (rubric:78), verifiable in the data (see finding 5).
- D4 (export bleed) and D7 (CIs, under-sampled models) are Section 3 rows — "statistical
  adequacy" (rubric:96) and general accuracy — logged as caveats, not verdict flips. D5
  (stale docs) matters at the verdict-definition level ("broadly be interpreted as
  described", rubric:17) but is fixed by prose. D6 is construct validity (rubric:97) —
  caveat unless the leaderboard's claim is read as teambuilding+play, in which case the
  mirror-game share becomes a 2.1 "construct mismatch" for the low-game models (finding 10).

Consequence for strategy: the verdict-critical work is voiding D1+D2 games, disclosing D3,
and fixing D5. Everything else is quality. The plan does all of it, but it spends Track 2
capital on D6/D7 machinery that the rubric would accept as disclosed limitations. If effort
must be cut, cut from the bottom of that list, not the top.

## 2. The plan never maps the rubric's "≥ 20% of total score" threshold onto a ratings benchmark, and that mapping decides how bad D1/D2 actually are.

Section: 1.1 (item 1 under Section 2's criteria) and 1.2
Source: docs/epoch-benchmark-review-rubric.md:58, 106; read in source. No repo source.

Footnote 2 (rubric:106) is written for task benchmarks; for a Bradley-Terry leaderboard the
unit is undefined. Two readings give opposite verdicts for the same data: per-game, D2 is 32
of 1,506 rated games (~2%) and D1 is 13 (~1%) — trivial; per-model/per-headline, D1 is 48%
of the #1 model's rated games and D2 is 100% of `nemotron_3_ultra`'s (5 of 5 rated games
carry `superseded:medium-effort` tags — aggregated from source, matches the plan exactly).
Epoch will pick a reading; the review should not let them pick the harsh one unopposed. The
plan should state the reading it relies on (the model-level one is what matters for
interpretation — a reader trusts the top of the board) and why, in `paper.mdx`. Right now
the plan asserts Flawed-risk severity without doing the arithmetic its own rubric copy
prescribes.

## 3. First principles on Q1 (fix c5 or jump to c6): Track 1 is the whole verdict path; c6 is not needed for Verified, and §4's stated reason for c6 is contradicted by the plan's own Track 1.

Section: 2, 4 (opening), 6 (Q1)
Source: src/rotomarena/config.py:497-498 ("boards are views over them … recomputed on every
export"), src/rotomarena/rating.py:69-125 (ratings refit on every export); read in source.

Section 4 says c6 is needed to fix "three structural limitations that cannot be changed
retroactively inside `c5`" — but two of the three can be changed retroactively: ratings are
recomputed from stored matches on every export (config.py:497-498), so excluding mirror
games from the BT fit (Workstream 1.3's own change) and swapping the CI estimator are
retroactive by construction. Only the elicitation regime and the 3-draft sample are truly
frozen in c5's games. So the c5/c6 choice is not "clean up vs. real fix"; it is "how much
of D3/D7 to disclose rather than re-engineer".

My recommendation, given the standing constraints (finite budget, no relay, no ultra-premium
models): ship Track 1 as the reviewable state, with D3 disclosed in `paper.mdx` as an
observed provider-enforcement variance (it is measurable and small at the leaderboard level),
and treat c6 purely as the onboarding vehicle for new models. Two consequences the plan does
not draw: (a) §4's "keeping `c5` archived and untouched once `c6` launches" means the dense
board (1,506 rated games, meta.json `champions-bss-own-teams.rated_matches`) becomes an
archive exactly when an Epoch review would sample it — keep c5's board live and unarchived
until c6 has a comparable model slate and game count, or the review target silently becomes
a sparse new board; (b) a fresh c6 board scores far worse on Section 3 ("score range",
"statistical adequacy ≥ 5 runs/model", rubric:95-96) than a cleaned c5, so jumping to c6
before it is populated trades a passing review for a weak one.

## 4. Workstream 2.1's c6 elicitation policy is c5's abandoned 12 Oct design with a bigger cap; the fix that survives is honest declaration, not uniformity.

Section: 2.1 ("`c6` Elicitation Policy", and its "Why `c5`'s … failed empirically" list)
Source: config.yaml c5 block comments (lines ~100-112: "Medium effort for everyone (decided
12 Oct): 50% of an 8,192-token cap, so budget-based models (Claude) get a 4,096 ceiling and
effort-based ones (GPT-6, Gemini) medium" and the 13 Oct note that medium "providers read
their own way"); src/rotomarena/llm/client.py:258-276 (`_reasoning_kwargs` sends
`{"effort": …}` for OpenRouter unless a budget is set, else `{"max_tokens": budget}`);
read in source.

The proposed rule — `reasoning: "medium"` everywhere, budget-only APIs "receive the
documented 50% share `8192`" — is the 12 Oct translation policy (same "50% share" idea,
same per-protocol mapping) that c5 abandoned on 13 Oct precisely because effort levels are
provider-defined and budgets don't bind. Codifying the table helps auditability but does not
create uniformity, and the plan should stop implying it does. What actually fixes the
rubric problem is the other half of 2.1: record `reasoning_sent` per turn and describe the
benchmark's elicitation as "provider medium effort, per-model translation disclosed, actual
tokens reported" — then provider variance is by design and disclosable (Reviewability,
rubric:42) instead of a harness-vs-reality gap. The pre-registration smoke check and the
"no silent drops" rule are the right additions. One omission: `temperature` is currently a
per-provider field (config.py:72) with a per-agent override (config.py:388-389) and is
neither fingerprinted nor logged per turn; the plan fixes fingerprinting (finding 7) but
should also log the temperature actually sent, since per-agent overrides exist.

## 5. D3(b)'s empirical table is computed on a stated-but-narrow subset, understates the worst budget asymmetries, and one of its three "hard-clamp" claims is false in the data.

Section: 1.2, D3(b); 4 (Workstream 2.1 bullets); 6 (Q5)
Source: aggregated from `runs/*/breadcrumbs.json` (c5 turns, `llm_metrics.reasoning_tokens`,
`attempts`, `finish_reason`); read in source.

Recomputing on the plan's own subset (single-attempt turns, non-superseded, non-void) exactly
reproduces some claims: `grok_4_7` max 16,441 ✓, `minimax_m3` max 7,803 ✓,
`deepseek_v4_1_flash`/`deepseek_v4_pro` maxima 7,024/7,733 ✓, `nemotron_3_5_super_vl` max
4,095 ✓, `solar_pro_4` max 4,097 ✓. But:

- `qwen3_8_flash` does not "hard-clamp at 4k": its single-attempt max on the same subset is
  6,924 (0.6% of 1,070 turns over 4k). The plan's "(max 4,096)" is wrong.
- The subset excludes retry turns (`answer_attempts: 2`), which are exactly where the loose
  endpoints run wildest: retries reached 16,384 (`qwen3_8_flash`, `deepseek_v4_1_flash`) and
  17,506 (`minimax_m3`). The plan's "grok_4_7 reaches 16,441" is presented as the ceiling
  (Q5 reasons from "hit 16,441 … once"), but 17,506 and repeated 16,384s exist. For a 2.4
  "uneven compute/token budgets" argument, all turns count — a retry turn with 16k of
  reasoning is compute a clamped model never gets.
- The cutoff figures (hy4_preview 65.4%, mistral_large_4 23.1%, ling_3_1_flash 26.0%
  `finish_reason == "length"`) reproduce exactly ✓ (aggregated from source), but hy4 and
  mistral are 26 turns each from 2 games apiece (both games hand-voided; `step_5_preview`
  has zero c5 games — aggregated from source). Presenting 65.4% as a model characteristic
  without n=2 is the kind of number an auditor will recompute and distrust. Either give the
  denominators or move these to the DNF table as anecdotes.

Q5 answer: 16,384 is enough at medium effort (observed single-attempt maxima are ≤ 7,803
except one grok turn at 16,441); 32,768 doubles the worst-case spend for models that
already spiral (55% of `minimax_m3` turns exceed 4k — aggregated from source) with no
measured benefit. Pair 16,384 with the plan's DNF rule and a per-model spend cap instead.

## 6. A defect the plan's taxonomy misses: eight c5 games are silently excluded from the export with no tag, no void reason, and no disclosure — and the `runs/withdrawn/` option makes this worse.

Section: 1.2 (D-list), 1.3 ("Zero data deletion"), 3 (Workstream 1.1 item 4)
Source: src/rotomarena/rulesets.py:64 (`PER_MODEL_RULES`), 76-82 (`settings_current`),
src/rotomarena/ladder.py:112-117 (matches failing `settings_current` are dropped and merely
counted), src/rotomarena/results.py:28-42 (`load_matches` globs `runs/*/breadcrumbs.json`
one level deep); read in source. Counts aggregated from source.

Three `gemini_4_argon` vs `gpt_oss_20b` games (13 Oct, 13:23), three `minimax_m3` vs
`gpt_oss_20b` and two `qwen3_8_flash` vs `gpt_oss_20b` games exist in `runs/` but appear in
no export, no count, and no void list: they predate those models' `thinking_exceptions`
entries, so `settings_current` excludes them (the same mechanism that already keeps
`nemotron_3_ultra` at 5 rated games of 14 played). This is intentional per `AGENTS.md`
(changing one model's entry retires only its games) but invisible: no `voided` reason, no
tag, nothing on the site. The plan's `excluded_reason` catalog (Workstream 1.1 item 4)
covers *models* only. Under the plan's own auditability standard ("documented in the
changelog/site for full auditability"), these 8 games need an exported disclosure row too —
extend `verify_audit.py` and the Excluded table to cover per-model-rules exclusions, not
just DNF models and hand-voids.

Related, on the withdrawal option: `results.py:32` only globs `runs/*/breadcrumbs.json`, so
"move its runs to `runs/withdrawn/gemini_4_argon_c5/` following the existing
`laya_rotomarena_v1` precedent" removes those transcripts from `site/src/data/matches`
entirely (the laya precedent already did this — its 9 c5 games are absent from the export).
Zero-deletion says these records must stay "documented in the changelog/site"; on-disk-only
is not publicly inspectable. Prefer in-place hand-voiding (export writes every loaded match,
`export/site.py:525-526`), which keeps transcripts public with their reason.

## 7. §5's own test goal is impossible as specified: adding `temperature`/`control_team` to `current_rules()` breaks every stored version unless the rules files are back-amended.

Section: 2.1 (item 3), 2.2 (first bullet), 5 (item 1, `test_rulesets.py`)
Source: src/rotomarena/rulesets.py:96-100 (`register` raises `RulesChanged` on any key
difference, including a newly added key), 104-107 (`same_rules` only checks keys a game
recorded), 49 (`rules["control_team"] = "opponent's"` is hardcoded today),
data/rulesets/c5.json (`"control_team": "opponent's"`); read in source.

Concretely: the plan's new field is `Literal["opponent", "fixed_reference"]`, but every
stored ruleset records the literal `"opponent's"`; if `current_rules()` starts emitting
"opponent", `register()` refuses the next c1-c5 run ("give the new rules a new
ruleset.version"). Same for `temperature`, which is not a `RulesetConfig` field at all
(config.py:72 puts it on `ProviderConfig`, config.py:388-389 as an agent override) — adding
it to the dumped rules adds a key no stored file has. The existing amendment mechanism is
the right tool (c5.json's `amendments` array plus editing the stored `rules` dict, with
`same_rules` tolerating keys old games never recorded), and §5's "without breaking existing
stored c1–c5 ruleset checks" will only pass if every `data/rulesets/*.json` is amended the
same way `thinking_budget` was on 13 Oct. Spell that out in 2.1/2.2 or the first c5 replay
after the change fails at startup.

## 8. Withdrawing `gemini_4_argon`: voiding its 14 clean API games is the wrong trade, and the document's own arithmetic doesn't add up.

Section: 1.2 (D1), 3 (Workstream 1.1, "Dropping only Argon's 13 relay games leaves 14 API
games (14–0…)"), 6 (Q1 "preserves 1,450+ valid games")
Source: aggregated from `runs/*/breadcrumbs.json` and `site/src/data/models.json`; read in
source.

The numbers, reconciled: 30 games played (13 `relay:gemini-app-max` — one of them the
hybrid with both `relay:` and `relay-finished-by-api:turn7` tags), 27 rated (3 of the
13 Oct `gpt_oss_20b` games dropped by `settings_current`, finding 6), so "13 of 30 non-void
(43.3%)" and "leaves 14 API games" use different denominators silently (30 − 13 = 17, not
14). On the rated set the plan's breakdown is right: 6 PokéChamp (3 direct + 3 `batch:`),
3 Chimps, 3 GPT-OSS 20B, 2 Gemini 3.8 Flash = 14, of which 8 are own-team games, not the
stated "only 5 own-team games". Use one denominator and say which.

The trade itself: the 14 API games were played under uniform c5 rules and are as comparable
as any other c5 game. Voiding them discards clean evidence and perturbs every opponent's
record for no rubric gain — the relay games are the defect. Cleaner: void only the 13 relay
games (that alone kills the #1-with-hidden-harness problem), and let `excluded_reason` +
the Provisional/Withdrawn presentation handle the rest. Note the opponents' side of any
relay voiding, which the plan never draws: `gpt_6_1_sol`, `muse_wonder` and
`gemini_3_8_flash` each lose 4 rated games and `mimo_v2_6_flash` 1 (aggregated from
source) — `muse_wonder` drops from 13 to 9 games and further into the under-sampled band
D7 complains about. Also Q1's "preserves 1,450+ valid games" is 1,461 under the plan's own
void list minus argon's relay only, and 1,447 if the 14 API games go too (1,506 − 13 − 32
− 14): under 1,450. Finally, "gemini_4_argon, recently abandoned by Google" is not
settled by anything in the repo (config.yaml:588 shows only its 13 Oct launch pricing);
the withdrawal rationale should stand on the relay facts alone, which it can.

## 9. The 1.1 exclusion guardrail's tag prefix misses the hybrid tag; the hybrid-rateability policy is undecided.

Section: 3 (Workstream 1.1 item 3: `exclude_tags = ("relay:", "superseded:")`)
Source: aggregated from `runs/*/breadcrumbs.json` (the hybrid match carries both
`relay:gemini-app-max:gemini_4_argon` and `relay-finished-by-api:turn7:gemini_4_argon`);
read in source.

`"relay-finished-by-api:…"` does not start with `"relay:"`, so the guardrail catches this
game only because it also carries a pure relay tag. A future game tagged only
`relay-finished-by-api` would rate silently. Either match on `"relay"` (no colon) or, better,
decide the policy explicitly: a game whose first turns were produced through a consumer app
has irrecoverable hidden-harness turns (`TurnBreadcrumb` cannot tell which turns were
relayed except via the tag) and should never rate; if that is the rule, exclude
`relay`-prefixed tags generally and say so.

## 10. Q2 (fixed reference teams): keep control bots out of the headline BT permanently; fixed_reference is fine as a diagnostic but changes what "beat PokéChamp" means between versions.

Section: 3 (Workstream 1.3 item 2), 4 (Workstream 2.2), 6 (Q2)
Source: src/rotomarena/ladder.py:279-292 (control borrows the opponent's team at 286-291),
config.yaml:296-300 and 904-909 (PokéChamp and the chimps are `role: "control"`),
site/src/pages/index.astro:13-16 and 55-58 ("N of M models rate above PokéChamp"),
site/src/components/CostRatingChart.astro:15, 45, 114-119 (control dashed lines);
read in source.

The plan already contains the better answer in Workstream 1.3: mirror games measure play
only and belong in a diagnostics column; own-team games measure teambuilding+play. 2.2's
`fixed_reference` puts `pokechamp` back on the own-teams scale, but its rating then reflects
(hand-picked 3-6 team strength + bot play) — Q2 admits the confound, and with 3-6 frozen
teams the reference line drifts whenever the pool is rebuilt, version to version. Since the
whole point of controls is a *calibration instrument*, the stable design is: never fit BT
with control games (either kind), export both diagnostics (mirror win rate, and
fixed-reference win rate if c6 plays them), and ground the scale with anchors and the human
calibration instead. If c6 does play fixed-reference control games because they are cheap
rated sample (good for Section 3's runs/model), label them explicitly as "PokéChamp +
reference teams" and never let their rating set the "N of M models rate above PokéChamp"
headline — that copy (index.astro:55-58) currently means "out-rates on the shared own-teams
scale"; under 2.2 it would silently change meaning between c5 and c6 without saying so.

## 11. Q3 (decision models in the graph): keep one BT graph with separated display — the plan's own sensitivity check is the right test, but it needs to be computed and shipped, and the choice pre-registered.

Section: 3 (Workstream 1.3 item 3), 6 (Q3)
Source: src/rotomarena/teams/draft_decisions.py:35-45 (9 `CHAMPIONS_SPREADS` presets),
97-135 (sequential menu drafting), config.yaml:860, 878, 890 (`decision_max_options`
24/24/26), config.py:503-551 (boards); read in source.

The r = 0.9962 combined-vs-LLM-only claim is plausible from the game mix (decision models
are a minority of most LLMs' games) but I could not reproduce it without refitting, and the
plan ships no script for it — as written it is an unverified number in a document that
otherwise sources everything. It belongs in `scripts/verify_audit.py` (the plan says so for
`paper.mdx`, good) with its exact subset ("26 c5 LLMs with >= 10 LLM-vs-LLM games") stated
in the paper. My answer to Q3: one connected graph (data-efficient, and the games really
happen), default display LLMs-only with the System-1 tab one click away and the interface
tradeoffs documented — i.e. exactly Workstream 1.3 item 3 — and pre-register the choice in
the c6 ruleset docs so it cannot flip mid-benchmark. The deeper asymmetry is drafting, not
the fit: System-1 models build from bare names and preset spreads while LLMs get Showdown's
draft prompt — that belongs in the construct-validity caveat (rubric:97), which the plan
already drafts.

## 12. Q4 (cluster bootstrap): use the simple draft-level cluster bootstrap or the Bayesian variant; the mixed-effects model is over-engineering, and the plan's own evidence says sample size is the binding constraint.

Section: 4 (Workstream 2.3 item 3), 6 (Q4)
Source: src/rotomarena/rating.py:112-120 (parametric game-level bootstrap),
src/rotomarena/telemetry/breadcrumbs.py:28-35 (`MatchPlayer` has `team` as a name string),
src/rotomarena/matchmaker/runner.py:113-118 (team name recorded),
src/rotomarena/teams/draft.py:344-348 (`playable_team` rotates `index % len(records)`),
docs/plan-c5.md:15, 20; read in source.

D7 is correctly diagnosed: the bootstrap resamples games i.i.d. (rating.py:112-120) while
9-140 games reuse 3 teams, and no record says which draft a game used (the draft slot is
recoverable only via the set's game index, which matches don't store). But the fix should be
the boring one: record `draft_index` (2.3 item 1, correct as designed), then resample drafts
(cluster bootstrap) or use Rubin's Bayesian bootstrap over drafts so no draft gets weight
zero at K = 5. A Laplace-approximated GLMM is a lot of unverifiable machinery for a solo
maintainer — an auditor can check a cluster bootstrap in twenty lines; the plan's own
Monte-Carlo coverage test (§5 `test_rating.py`) matters more than which estimator. Also:
the r = 0.9 team-correlation is misattributed — 2.3 says "In c5, team strength correlates at
r = 0.9 with model rating (docs/plan-c5.md:20)" but plan-c5.md:15 states the measurement
comes "from c4's 741 rated games" (8 c4 teams, PokéChamp piloting both sides). c5's
equivalent is unmeasured; the direction is safe, the number is c4's. And `MatchPlayer.team`
is cited as "ladder.py:276" in D7; the field is `breadcrumbs.py:35`, ladder.py:276 is the
`parse_smogon_team` call — harmless but it is the field an auditor will look for.

## 13. Q6 (low-game models): keep their games in the BT fit and move the models to a separate unranked table — the plan's option one.

Section: 6 (Q6), 3 (Workstream 1.3 item 3)
Source: site/src/data/models.json (current CIs: e.g. `grok_4_7` 1,480.5-2,087.8 on 9
games); read in source.

Excluding them from the fit would delete real evidence about their opponents and distort
everyone else's ratings; keeping them inline as numbered ranks is what invites the
statistical-adequacy caveat (rubric:96). A separated "Provisional/Incomplete" table with
the games still fitted is the design that is both honest and lossless. The plan's 505-672
Elo CI range for these models checks out (grok's exported interval is ~607 wide).

## 14. Section 3 coverage gaps the plan never addresses: contamination, human completability on c5, score range, and reward-hacking of the scorer.

Section: whole document (absent); 4 (Workstream 2.3 item 4 is the only Section 3 work)
Source: docs/epoch-benchmark-review-rubric.md:93-95 (contamination, human completability,
score range rows), 56 (2.1 "reward-hackable environment" example);
src/rotomarena/results.py:15 (draw = 0.5), config.yaml `ladder.max_autopilot: 0.5` and
`games_per_set` (ladder block, lines 250-275); read in source (rubric); AGENTS.md
(custom formats are "one game, no timer") read in source.

- Contamination: the review form asks "% of tasks public, % of solutions public". Here the
  environment, damage formula and (since the site publishes every breadcrumb, including
  hidden reasoning) every played game are public by design. That is inherent to the domain
  and defensible, but it must be a stated paragraph ("public environment; fresh teams and
  seeds per version; published transcripts are future training data and we accept that"),
  not silence. The plan's `paper.mdx` rewrite (1.4) never mentions it.
- Human completability / score range: 2.3 item 4 schedules the human anchor for c6 only,
  and its "or run PokéChamp v4 on the live Showdown BSS ladder" alternative plays a
  different format (the c6 format is a RotomArena copy — AGENTS.md, `custom_formats.js` —
  not the cartridge ladder), so that calibration is approximate and should be labelled as
  such. Nothing stops the PokéChamp-ladder run from being done now as cheap c5 context.
- Reward-hacking / scoring robustness: 1.2 claims "no grader tampering" from the
  deterministic simulator (sim.py:8: "Battles are seeded, so a game replays exactly from its
  seed" — read in source), but the plan never asks whether the *rating* can be farmed:
  draws score 0.5 (results.py:15), a model that stalls or plays for draws accumulates
  rating cheaply, and the sim runs with no battle timer (AGENTS.md). I found no exploit and
  am not claiming one — but 2.1's rubric text names "reward-hackable environment" explicitly,
  so one paragraph assessing draw/stall/forfeit semantics is cheap insurance. If turn
  limits exist in the sim, cite them; if not, add one in c6 and note the absence as a c5
  caveat.

## 15. "Reviewability (Full)" is overclaimed today, by the plan's own evidence.

Section: 1.2 ("Where RotomArena already passes Epoch's rubric", Reviewability (Full))
Source: config.yaml `local_llm.gen: "D:/docs/assets/generator/gen.py"` (local_llm block,
lines ~277-280) — the local-model serving harness lives outside the repo; §3 Workstream 1.4
itself calls it "the private `local_llm.gen` script"; site/src/pages/paper.mdx:73, 82, 133
and site/src/pages/faq.astro:15 (stale docs, D5 confirmed — read in source);
docs/epoch-benchmark-review-rubric.md:42-44; read in source.

Full requires "harness/API settings used for each model … fully disclosed" (rubric:42).
Until 1.4's `scripts/serve_local_llamacpp.ps1` lands, local models' serving flags are not
public; while relay games are rated, one model's settings are unknowable even in principle;
and while `paper.mdx` still says "All games are Generation 9 OverUsed singles on a local
Pokémon Showdown server" (paper.mdx:73), the benchmark is not interpretable as described
(rubric:17). The honest current claim is Partial (→ still reviewable, just say so), Full
after Track 1. This is presentation, not substance — but a review that catches an inflated
self-assessment discounts the rest of the document.

## 16. Small factual and internal-consistency errors worth fixing before anything external reads this.

Section: 1.2, 2, 3 (Workstream 1.3 item 3), 4, 6 (Q1)
Source: as noted; read in source unless marked.

- "3,009 match transcripts (`site/src/data/matches/*.json`)" — the directory currently holds
  2,948 files (plus 55 in `site/src/data/retracted/`, total 3,003); `site/src/data/meta.json`
  says the export ran 2026-10-21. Whatever the count was at drafting time, re-run it before
  publication. (aggregated from source)
- "c5 (Champions BSS, 1,506 games" and "s4 … 107 games" ✓ exact (meta.json
  `rated_matches`), but §2's "without invalidating 1,500 existing matches" coexists with
  1.1's voiding of 45 + 14 = 59 of them; and Q1's "1,450+ valid games" is 1,447 if argon's
  API games go too (finding 8).
- Workstream 1.3's sensitivity check: "Comparing Combined … against LLM-only … yields
  Pearson `r = 0.9962`" — unreproducible as written (no script, no saved fit); see finding 11.
- §2 says the tracks make "c5 clean and audit-ready immediately" while §4 says the mirror/
  CI issues "cannot be changed retroactively inside `c5`" — they can (finding 3); tighten
  the wording so the two-track justification rests on elicitation and draft count only.
- 2.3's draft rotation formula "(game % n_drafts) + 1" matches
  teams/draft.py:344-348 ✓ (read in source), but the runner only has the set's game index —
  the plan's `draft_index` plumbing through `MatchRunner.run_single_battle()` is required,
  not optional, for the cluster bootstrap; say so.
- 2.3 sets `provisional_games: 24` / `precision: 120.0` while the ladder runs 16 / 100.0
  (site/src/data/meta.json `ladder`); fine as a change, just don't present 120 as current.

## 17. Answers to the six open questions, in one place.

Section: 6
Source: none (judgement), grounded in the findings above.

1. Track 1 first, c5 stays the review target (finding 3). c6 is for onboarding, not rescue.
2. Controls stay out of the headline BT; mirror and (if played) fixed-reference diagnostics
   are columns, not ratings (finding 10).
3. One BT graph, LLM-default display, System-1 tab, pre-registered (finding 11).
4. Draft-level cluster bootstrap (Bayesian variant acceptable); no GLMM (finding 12).
5. 16,384 with a per-model spend cap and the DNF rule; not 32,768 (finding 5).
6. Keep low-game models in the fit, separate unranked table (finding 13).

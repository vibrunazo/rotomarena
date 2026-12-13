# c7: what should change after c6 (brief for advisers)

RotomArena is an LLM benchmark: models draft Pokémon teams and play battles on Pokémon Showdown's simulator, and a
rating fit ranks them. c6 is its current version. It was built to meet Epoch AI's Benchmark Reviews rubric
(`docs/epoch-benchmark-review-rubric.md`) and is described in `docs/plan-epoch-verified.md`. c6's rules are frozen
(`data/rulesets/c6.json`, checked by `src/rotomarena/rulesets.py`) and were preregistered before game one
(`data/rulesets/c6.preregistration.json`, which pins a repo commit). The plan says "c6 takes no amendment. Any rule
change is c7." (`docs/plan-epoch-verified.md`, Workstream 2.1 item 5).

The fingerprint covers the c6 config entry, the per-model settings of roster models, and the code that writes prompt
text (`llm/prompts.py`, `agents/direct_llm.py`, `agents/decision.py`, `llm/decisions.py`, `teams/draft.py`,
`teams/draft_decisions.py`, and three JS helpers in `teams/`). It does not cover scheduling and scoring code:
`ladder.py`, `schedule.py`, `gate.py`, `results.py`, `cli.py`, `llm/batch.py`, `export/site.py`.

## What happened in c6

The run started on 10 Dec 2026 and ended on 12 Dec with "no model has games left to play": 717 games (716 rated, 1
void), $16.04 spent of a $60 cap. It ended that early for three reasons.

1. **Admission blocked.** `gate.admit` (`src/rotomarena/gate.py`) decides models in roster order and stops at the
   first one whose 10-game check run isn't done. Ling 3.1 Flash has no legal team (listed "DNF (no legal team)"), so
   it never plays a check run, and the nine models after it in the roster stayed at their check runs. A fix (pass
   over a model that can never play) is prepared as a patch and is not part of this question.
   `ladder simulate` did not catch it because the pre-run simulation was run with the no-team models removed from
   the roster by hand.
2. **Seven models stopped as "incomplete: served model changed".** `served_model_change` in
   `src/rotomarena/results.py` records the set of (upstream host, served model name) pairs a model's responses
   named in its first 10 games and stops it for good when a later game shows a pair outside the set. The seven
   (DeepSeek V4.1 Flash, Gemma 4 31B, GLM 5.3, GLM 5.3 Flash, MiMo V2.6 Flash, Qwen3.8 27B, Qwen3.8 Flash) are not
   pinned to a host on OpenRouter; each returned one model name throughout, and only the host changed. The plan's
   wording is narrower than the code: "(`served_model` or the pinned upstream differs from the model's first
   games)". Their 116 games stay rated. Changing the check now would break "c6 takes no amendment", so the current
   recommendation is to leave c6 as it is, disclose what the check does, and fix the rule in c7.
3. **Batched models.** Two models answer through OpenRouter's Batch API (hours per turn at worst; one c6 batch took
   529 minutes). A wave waited on its slowest batched set. A carry-over of batched sets across waves is prepared in
   scheduling code.

## The proposals so far, for c7

1. Only a different served model name stops a model; hosts are recorded and shown, not judged. If quantized copies
   matter, freeze an OpenRouter routing setting that only allows full or near-full precision hosts.
2. Say in the preregistration what is a rule (how games are played and scored, who is withdrawn: a change is a new
   version) and what is operations (scheduling, retries, logging: fixable mid-run, each fix in the changelog).
3. Generate each withdrawal rule's wording on /methods from the code's own settings, so the published rule and the
   code can't drift apart.
4. Before freezing, run the full schedule on the real roster and drafts with free models and no hand edits, until
   every model has been admitted.
5. Review every rule that stops a model for good and decide in advance whether each stop is final or recoverable.

The constraints: money is the main one (a run's cap is tens of dollars), each version costs a full new run, and
the benchmark wants Epoch's "Verified" status.

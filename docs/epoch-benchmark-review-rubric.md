# Epoch AI Benchmark Reviews — Rubric v1 (Local Reference Copy)

> **Source:** Epoch AI Benchmark Reviews documentation (retrieved `2026-12-01`)  
> - Overview: <https://epoch.ai/data/benchmark-reviews-documentation>  
> - Methodology (Rubric v1): <https://epoch.ai/data/benchmark-reviews-documentation/methodology>  
> - FAQ: <https://epoch.ai/data/benchmark-reviews-documentation/faq>  
> - Included benchmarks: <https://epoch.ai/data/benchmark-reviews-documentation/included-benchmarks>  
>
> *Stored locally in Markdown so offline/sandboxed LLM reviewers can read the exact Epoch AI rubric verbatim without relying on web access.*

---

## Overview

Epoch’s Benchmark Reviews are independent reviews conducted of external benchmarks. Each benchmark is labeled with one of the following verdicts:

- **Verified:** The benchmark can broadly be interpreted as described. Any errors that exist do not substantially affect the results.
- **Flawed:** The benchmark has one or more substantive flaws that users need to be aware of to accurately interpret results.
- **Not enough info:** There is not enough information to review the benchmark.
- **By Epoch:** Epoch does not review benchmarks it created due to conflict of interest.

---

## Methodology — Rubric v1

*Rubric v1. Epoch expects future revisions to account for new types of benchmark flaws.*

### Verdict Categories

| Verdict | Definition |
| --- | --- |
| **Verified** | Reviewability (Section 1) was judged as Full or Partial, and no score-affecting defect (Section 2) was severe enough to cross the quality threshold. All noted issues are logged as caveats in the review's Limitations section. |
| **Flawed** | Reviewability (Section 1) was judged as Full or Partial, but at least one score-affecting defect (Section 2) was severe enough to cross the quality threshold. |
| **Not enough info** | Required information was unavailable to review, so a Verified/Flawed label cannot be supported. |

---

### Section 1. Reviewability

| Level | Meaning | Status |
| --- | --- | --- |
| **Full** | All tasks and scoring logic inspectable,[1] and harness/API settings used for each model (reasoning effort, token/time limits, tool access, system prompts) are fully disclosed. | `[proceed to 2]` |
| **Partial** | A representative sample of tasks and scoring logic inspectable, with full harness/API settings disclosed. | `[proceed to 2]` |
| **Inadequate** | Limited, biased, or no inspectable tasks or scoring logic, harness/API settings undisclosed. | `[stop → NEI]` |

---

### Section 2. Scoring (Minimum Standard for Verified)

This is the **minimum standard required to be Verified**; failing **any** of these items results in a **Flawed** verdict (`Flag [stop → Flawed]`).

#### 2.1 Scoring
- **Examples:**
  - Essentially impossible to correctly answer as written (e.g., underspecified task, hidden requirement, missing file/tool)
  - False Negative (e.g., overly strict scorer, stale/incorrect ground truth, dependent on live external state that can drift, sandbox failure independent of the agent)
  - False Positive (e.g., lax scorer, reward-hackable environment, stated skill can be bypassed via a shortcut such as exploiting an error in the scoring logic or retrieving the answer from the harness/web)
  - Task egregiously doesn’t measure the claimed capability
- **Default threshold for Flawed:** Either errors affect `≥ 20%`[2] of the total score in the inspected sample,[3] or there is an issue that corrupts grading at scale.
- **Status options:** `Pass` | `Flag [stop → Flawed]` | `Not reviewed`

#### 2.2 Benchmark Consistency
- **Examples:**
  - Scorer, instructions, or ground truth changed without a version bump
- **Default threshold for Flawed:** Leaderboard has incomparable results from different versions.
- **Status options:** `Pass` | `Flag [stop → Flawed]` | `Not reviewed`

#### 2.3 Elicitation
- **Examples:** Model elicitation is extremely constraining and is not the focus of the benchmark:
  - Under-resourced relative to task size (token/turn/time limit, sandbox resources)
  - Poor context management
  - Lack of agentic environment where one would be natural to provide
  - Excessive non-voluntary termination for agentic benchmarks
- **Default threshold for Flawed:** Substantially reduced performance compared to reasonable alternatives for the tasks.
- **Status options:** `Pass` | `Flag [stop → Flawed]` | `Not reviewed`

#### 2.4 Bias in Evaluation Setup
- **Examples:**
  - Uneven compute/token budgets
  - Unfair scaffold choice (e.g., only a subset of models optimized)
- **Default threshold for Flawed:** Material model-specific advantage found.
- **Status options:** `Pass` | `Flag [stop → Flawed]` | `Not reviewed`

---

### Section 3. Evaluation Quality

This is the standard Epoch would like all benchmarks to meet, **but it is not necessarily disqualifying to omit or fail these items.**

| Question | Status Options |
| --- | --- |
| **Elicitation and resource adequacy:** Are the resources given to models (reasoning token/turn budget, tool access, etc.) sufficient for them to perform near their ceiling? | `Sufficient` / `Constraining` / `Unreasonably constraining` / `Unknown` / `Not reviewed` |
| **Scaffold fairness:** What scaffold does the leaderboard report? | `Shared common scaffold` / `Mix of model-specific and common scaffolds` / `Model-specific scaffolds` / `Not reviewed` |
| **Is there evidence/risk of contamination?** | As of review date: `—%` of tasks public, `—%` of solutions public / `Not reviewed` |
| **Has human completability been assessed?** | `All tasks` / `Representative set of tasks` / `Poor implementation (Unrepresentative set of tasks, unreasonable set of participants)` / `Not established` / `Not reviewed` |
| **Score range (if possible to estimate)** | `— floor, — ceiling` / `Not reviewed` |
| **Statistical adequacy:** how many runs/model (`≥ 5` recommended for error bars) | `— runs/model` / `Unknown` / `Not reviewed` |
| **Construct validity** | `Measures stated capabilities` / `Partially measures stated capabilities` / `Does not measure stated capabilities` / `Not reviewed` |

*For benchmarks with existing credible reviews, Epoch cites the external review rather than replicating the findings.*

---

### Official Footnotes

1. **Inspectability:** Either publicly or privately to reviewers under an NDA.
2. **20% Scoring Defect Threshold:** A benchmark is rated Flawed if scoring defects could affect `≥ 20%` of the benchmark’s full score. For benchmarks with equally weighted all-or-nothing tasks, the threshold corresponds to `≥ 20%` of tasks having defects. For benchmarks with partial scoring or unequal task weights, the threshold corresponds to `≥ 20%` of the total possible score affected by defects. For single-task benchmarks, the threshold is the reported score having defects that could affect it by `≥ 20%`.
3. **Sampling Protocol:** For benchmarks with `> 50` available tasks, Epoch samples a random set of 50 (stratified by category, when present). If the observed error rate is `15–25%`, Epoch expands the sample to 100. For benchmarks with `≤ 50` available tasks, all available tasks are assessed.

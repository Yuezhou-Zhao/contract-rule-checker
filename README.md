# Contract Rule Checker

A command line tool that checks NDA contracts against 17 rules with an LLM. For each rule it answers `compliant`, `violation` or `not_mentioned`, with a quote from the contract.

This project tries to improve on the first step of the auditor from my internship, run later on public data. All code and prompts here are new. The version built here is called v2. Below, "the auditor" means only that first step.

## Main result

**v2 did not reach its goal.** The goal was a violation F1 at least 5 points above the auditor. On the confirmation contracts there is no clear difference in F1.

- **Accuracy is higher on both sets.** This is accuracy over all three verdicts. It was not the main metric set in advance, so read it as a side result.
- **Cost per contract is about one fifth.** Both use the same model, the same reasoning effort and one call per rule. Most of the gap comes from shorter answers.

<!-- reference_summary -->
| | Comparison (100): auditor | v2 | Difference | Confirmation (80): auditor | v2 | Difference |
|---|---|---|---|---|---|---|
| **Violation F1** | 80.3% | 83.2% | +2.9 (-0.7 to +6.7), no clear difference | 78.9% | 78.5% | -0.4 (-4.8 to +3.8), no clear difference |
| Violation precision | 78.9% | 75.4% | -3.6 (-8.7 to +1.4), no clear difference | 72.6% | 70.0% | -2.5 (-8.2 to +3.1), no clear difference |
| Violation recall | 81.7% | 92.9% | +11.2 (+7.0 to +15.9), v2 higher | 86.5% | 89.3% | +2.8 (-1.2 to +6.9), no clear difference |
| Accuracy, all verdicts | 85.4% | 89.7% | +4.4 (+2.9 to +5.9), v2 higher | 83.7% | 89.0% | +5.3 (+3.6 to +7.0), v2 higher |
| Cost per contract | $0.0106 to $0.0109 | $0.0020 | v2 costs 18.8% to 19.3% | $0.0108 to $0.0112 | $0.0023 | v2 costs 20.5% to 21.1% |
| Mean output tokens per check | 1055 | 133 | 88.8% to 92.1% of the cost gap | 1073 | 134 | 89.9% to 93.5% of the cost gap |
<!-- end -->

Differences are v2 minus the auditor, in points, with paired 95% intervals from a bootstrap by contract. If an interval includes zero, the table says "no clear difference". This does not show that the two are equal.

The decision guide in v2 was chosen on the comparison set, so the results on that set are too optimistic. The confirmation set was opened only after v2 was frozen. v2 is the mean of 3 runs. The auditor ran once, and its own run-to-run noise is not in the intervals. Its cost is a range, because its saved answers do not show how many tokens were written to the cache.

## v2 against a simple prompt

E1 is a simple prompt: the statement, three definitions and two notes. v2 adds a short decision guide per rule (E2) and a quote check (E6).

**The guide did not show a better F1 than the simple prompt on the confirmation set.** There is no clear difference in violation F1, precision or recall, and the F1 of v2 is lower in this sample. Accuracy over all verdicts is higher for v2. This E1 run was added after the confirmation result was known.

E1 costs about the same as v2. So the lower cost against the auditor does not come from the guide.

<!-- confirmation_v2_vs_e1 -->
80 confirmation contracts, mean of 3 runs.

| | E1 | Final v2 | Difference, points (95% interval) | Reading |
|---|---|---|---|---|
| **Violation F1** | 80.8% | 78.5% | -2.3 (-6.2 to +1.5) | no clear difference |
| Violation precision | 72.9% | 70.0% | -2.8 (-8.0 to +2.1) | no clear difference |
| Violation recall | 90.6% | 89.3% | -1.3 (-5.0 to +2.3) | no clear difference |
| Accuracy, all verdicts | 86.0% | 89.0% | +3.0 (+1.4 to +4.6) | v2 higher |
| Recall, counting review | 90.6% | 90.6% | | |
| Errors per run | 0 | 0 | | |
| Cost per run | $0.18 | $0.18 | | |
<!-- end -->

On the comparison set, where the guide was chosen:

<!-- comparison_v2_vs_e1 -->
100 comparison contracts, mean of 3 runs.

| | E1 | Final v2 | Difference, points (95% interval) | Reading |
|---|---|---|---|---|
| **Violation F1** | 79.7% | 83.2% | +3.6 (+0.3 to +7.0) | v2 higher |
| Violation precision | 75.5% | 75.4% | -0.1 (-4.1 to +3.9) | no clear difference |
| Violation recall | 84.3% | 92.9% | +8.6 (+4.3 to +12.9) | v2 higher |
| Accuracy, all verdicts | 86.8% | 89.7% | +2.9 (+1.7 to +4.2) | v2 higher |
| Recall, counting review | 84.3% | 93.2% | | |
| Errors per run | 0 | 0 | | |
| Cost per run | $0.23 | $0.20 | | |
<!-- end -->

## What was kept and dropped

Each change was tested alone on the comparison set, with a rule set before the results. To be kept, E2 to E5 needed at least 2 more points of violation F1, a gain in at least 90% of bootstrap samples, and no large loss of recall or accuracy. E6 is a safety feature with its own rule: catch damaged quotes, with few false flags and little loss of F1.

<!-- steps -->
| Change | Compared with | Violation F1, points (95% interval) | Decision |
|---|---|---|---|
| E2: decision guide per rule | E1 | +3.4 (-0.0 to +6.9) | kept |
| E3: labeled examples | E2 | +0.1 (-1.4 to +1.6) | dropped |
| E4: majority vote of 3 runs | E2, single run | +0.5 (-0.3 to +1.4) | dropped |
| E5: stronger model where the runs disagree | E4 | +0.9 (-1.0 to +2.7) | dropped |
| E6: quote check without a model | E2 | +0.1 (-0.4 to +0.9) | kept |
<!-- end -->

"Kept" means that the change passed this rule. It does not mean that its interval excludes zero.

## Error analysis

False alarms and missed violations per run on the confirmation set, for the six rules with the most errors:

<!-- rules:confirmation_v2_vs_e1 -->
| Rule | False alarms, E1 | False alarms, v2 | Missed, E1 | Missed, v2 |
|---|---|---|---|---|
| nda-2 | 15.7 | 6.0 | 0.3 | 4.0 |
| nda-7 | 10.3 | 9.0 | 1.0 | 4.0 |
| nda-1 | 6.3 | 12.0 | 1.3 | 3.0 |
| nda-17 | 2.3 | 5.0 | 7.0 | 3.7 |
| nda-20 | 4.0 | 7.7 | 3.0 | 1.0 |
| nda-19 | 1.0 | 11.0 | 1.0 | 0.0 |
<!-- end -->

- **nda-19 (duties after the agreement ends):** v2 reads a fixed time limit as proof that no duty continues. The labels for such clauses are not consistent.
- **nda-1 (information must be identified):** v2 reads a broad definition as proof that information needs no marking.
- **nda-2 (only technical information):** the guide removes many false alarms, but v2 also misses more violations here.
- **nda-20 (keeping copies):** nearly the same "return everything on request" clause is labeled as a violation in one contract and as not mentioned in another.
- **nda-17 (making copies):** "no copies without consent" is a ban. The guide says so, and v2 misses fewer of these violations than E1, with a few more false alarms.
- **The quote check has a cost.** It stops changed numbers and removed negations, but most answers that it sends to review were correct.

nda-1 and nda-19 were known problems before the freeze. They were not changed, so that the confirmation test stayed fair.

## Limits

- Labels come from one dataset, and some are debatable. A better score means better agreement with these labels, not better legal advice.
- A few rules hold most of the violations, so F1 says little about the other rules.
- The quote check shows that a quote is real. It does not show that the quote supports the verdict.
- The model has no dated snapshot, so later runs may give different answers.
- The holdout set (123 contracts) was not opened. v2 showed no gain in F1 on the confirmation set, and the plan was to stop in that case.

## Data

[ContractNLI](https://stanfordnlp.github.io/contract-nli/) (Koreeda and Manning, 2021, CC BY 4.0). Only `train.json` is used. The data is not in this repository. Download the zip from that page, then:

```bash
unzip -j contract-nli.zip '*/train.json' -d data
```

The code checks the file against the SHA-256 in `splits.json`.

| Set | Contracts | Use |
|---|---|---|
| dev_draft | 60 | run prompt drafts, read errors |
| dev_examples | 60 | choose labeled examples |
| comparison | 100 | compare changes; never read while writing prompts |
| confirmation | 80 | check the frozen version |
| holdout | 123 | not opened |

`gates.json` locks the labels of later sets in code. `freeze.json` holds the hashes of the frozen version. Its commit hash is from before a change of the commit email; `commit_map.json` gives the new one.

## Use

```bash
uv sync
uv run pytest
export OPENAI_API_KEY=...
uv run python -m checker.cli run my_run --step e2 --set dev_draft --prompt guide_v2
uv run python -m checker.cli score my_run --set dev_draft --final --out my_scores
```

All runs share one cost ledger, with a limit per step and a total limit in code. A stopped run continues from the saved answers. The tables in this file and in [EXPERIMENT_LOG.md](EXPERIMENT_LOG.md) are filled by `python -m checker.cli log`. The answers and scores of v2 and E1 are in `runs/`. For the auditor, only totals are published.

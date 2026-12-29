# Experiment log

The tables are filled by `python -m checker.cli log` from the score files in `runs/scores/`. E1 is the simple prompt that later changes build on.

A change is kept only if, on the comparison set and averaged over runs, violation F1 rises by at least 2 points, at least 90% of bootstrap samples show a gain, violation recall falls by at most 2 points, and accuracy falls by at most 1 point.

## Smoke test (2026-12-28)

One contract. The first version got no cache hits, because this model caches only up to the end of a message. A cache breakpoint after the contract fixed it (`smoke.jsonl` is before, `smoke2.jsonl` is after). The answers in these files are not used in any result.

## E1: simple prompt (2026-12-28)

`gpt-6-luna`, medium reasoning, one call per rule. The model gets the contract, the statement, three definitions and two notes. It returns a verdict and a quote.

### Comparison set (reference for later changes)

<!-- e1_scores -->
Set: comparison, 100 contracts. Mean violation F1: **79.7%** (95% interval 75.8% to 83.2%). Verdicts that changed between runs: 7.6%.

| Run | F1 | Precision | Recall | Accuracy | Errors | Cost | Cost per check |
|---|---|---|---|---|---|---|---|
| e1_run1 | 80.8% | 76.8% | 85.1% | 87.2% | 0 | $0.236 | $0.00014 |
| e1_run2 | 78.7% | 75.5% | 82.2% | 86.4% | 0 | $0.211 | $0.00012 |
| e1_run3 | 79.5% | 74.2% | 85.6% | 86.6% | 0 | $0.239 | $0.00014 |

| Rule | Violations | Missed, per run | False alarms, per run | Accuracy |
|---|---|---|---|---|
| nda-1 | 20 | 2, 1, 1 | 5, 6, 7 | 89.0% |
| nda-2 | 79 | 0, 0, 0 | 13, 14, 15 | 86.0% |
| nda-3 | 2 | 1, 1, 1 | 1, 0, 0 | 80.3% |
| nda-4 | 0 | 0, 0, 0 | 0, 0, 0 | 94.3% |
| nda-5 | 2 | 1, 1, 0 | 6, 8, 8 | 84.7% |
| nda-7 | 23 | 2, 2, 1 | 13, 14, 14 | 78.3% |
| nda-8 | 0 | 0, 0, 0 | 0, 0, 0 | 98.3% |
| nda-10 | 1 | 0, 1, 0 | 0, 0, 0 | 79.7% |
| nda-11 | 1 | 1, 1, 0 | 0, 0, 0 | 94.7% |
| nda-12 | 0 | 0, 0, 0 | 0, 0, 0 | 94.3% |
| nda-13 | 0 | 0, 0, 0 | 0, 0, 0 | 96.0% |
| nda-15 | 0 | 0, 0, 0 | 4, 3, 5 | 87.7% |
| nda-16 | 1 | 1, 1, 1 | 0, 0, 0 | 76.3% |
| nda-17 | 21 | 10, 16, 15 | 1, 1, 1 | 69.3% |
| nda-18 | 0 | 0, 0, 0 | 0, 0, 0 | 98.3% |
| nda-19 | 3 | 3, 3, 3 | 1, 1, 1 | 84.0% |
| nda-20 | 49 | 9, 9, 7 | 8, 7, 9 | 83.7% |
<!-- end -->

### Draft set (for reading errors only)

<!-- e1_draft_scores -->
Set: dev_draft, 60 contracts. Mean violation F1: **82.4%** (95% interval 77.7% to 87.0%).

| Run | F1 | Precision | Recall | Accuracy | Errors | Cost | Cost per check |
|---|---|---|---|---|---|---|---|
| e1_draft | 82.4% | 77.1% | 88.5% | 88.3% | 0 | $0.137 | $0.00013 |

| Rule | Violations | Missed, per run | False alarms, per run | Accuracy |
|---|---|---|---|---|
| nda-1 | 19 | 2 | 0 | 95.0% |
| nda-2 | 44 | 0 | 10 | 83.3% |
| nda-3 | 0 | 0 | 0 | 73.3% |
| nda-4 | 0 | 0 | 0 | 91.7% |
| nda-5 | 4 | 2 | 5 | 86.7% |
| nda-7 | 18 | 0 | 9 | 83.3% |
| nda-8 | 0 | 0 | 0 | 98.3% |
| nda-10 | 0 | 0 | 0 | 85.0% |
| nda-11 | 0 | 0 | 0 | 90.0% |
| nda-12 | 0 | 0 | 0 | 96.7% |
| nda-13 | 0 | 0 | 0 | 95.0% |
| nda-15 | 0 | 0 | 1 | 93.3% |
| nda-16 | 0 | 0 | 0 | 91.7% |
| nda-17 | 12 | 3 | 3 | 81.7% |
| nda-18 | 0 | 0 | 0 | 93.3% |
| nda-19 | 2 | 2 | 0 | 78.3% |
| nda-20 | 23 | 5 | 4 | 85.0% |
<!-- end -->

## E2: decision guide per rule (2026-12-28)

The only change from E1 is a short guide for each rule, added at the end of the prompt. The guides were written from the 120 dev-write contracts only. Two drafts ran on the draft set, and the one with the higher violation F1 (draft 2) was frozen before the comparison runs. The draft set scores are too optimistic, because the guides were written from its errors.

One request in run 3 was refused by the provider as a possible policy violation, and the run stopped. The refused check had not been saved, so it was asked again when the run resumed, and it was answered. The prompt did not change. From then on, a refused prompt is saved as an error and is not asked again.

### Decision: E2 against E1

<!-- e2_vs_e1 -->
Set: comparison. New: e2_run1, e2_run2, e2_run3. Old: e1_run1, e1_run2, e1_run3. Decision: **keep**.

| Check | Result | |
|---|---|---|
| Violation F1, points | +3.4 (95% interval -0.0 to +6.9) | pass |
| Bootstrap samples with a gain | 97.5% | pass |
| Violation recall, points | +8.9 | pass |
| Accuracy, points | +3.5 | pass |
| Violation precision, points | -0.6 | not a check |
<!-- end -->

### Comparison set

<!-- e2_scores -->
Set: comparison, 100 contracts. Mean violation F1: **83.1%** (95% interval 79.3% to 86.5%). Verdicts that changed between runs: 3.9%.

| Run | F1 | Precision | Recall | Accuracy | Errors | Cost | Cost per check |
|---|---|---|---|---|---|---|---|
| e2_run1 | 83.0% | 74.9% | 93.1% | 90.1% | 0 | $0.207 | $0.00012 |
| e2_run2 | 83.0% | 74.2% | 94.1% | 90.2% | 0 | $0.203 | $0.00012 |
| e2_run3 | 83.3% | 75.7% | 92.6% | 90.4% | 0 | $0.204 | $0.00012 |

| Rule | Violations | Missed, per run | False alarms, per run | Accuracy |
|---|---|---|---|---|
| nda-1 | 20 | 2, 2, 2 | 16, 16, 12 | 80.3% |
| nda-2 | 79 | 2, 2, 2 | 8, 9, 7 | 89.0% |
| nda-3 | 2 | 1, 1, 1 | 1, 1, 1 | 91.0% |
| nda-4 | 0 | 0, 0, 0 | 1, 0, 1 | 93.3% |
| nda-5 | 2 | 0, 0, 0 | 4, 7, 5 | 89.0% |
| nda-7 | 23 | 1, 2, 2 | 12, 10, 12 | 81.7% |
| nda-8 | 0 | 0, 0, 0 | 0, 0, 0 | 99.3% |
| nda-10 | 1 | 0, 0, 0 | 0, 1, 1 | 84.0% |
| nda-11 | 1 | 1, 1, 0 | 0, 0, 0 | 97.3% |
| nda-12 | 0 | 0, 0, 0 | 0, 0, 0 | 94.0% |
| nda-13 | 0 | 0, 0, 0 | 0, 0, 0 | 95.3% |
| nda-15 | 0 | 0, 0, 0 | 0, 0, 0 | 96.3% |
| nda-16 | 1 | 1, 1, 1 | 0, 0, 0 | 90.0% |
| nda-17 | 21 | 5, 3, 4 | 3, 3, 3 | 91.0% |
| nda-18 | 0 | 0, 0, 0 | 0, 0, 0 | 92.3% |
| nda-19 | 3 | 0, 0, 0 | 7, 8, 7 | 82.3% |
| nda-20 | 49 | 1, 0, 3 | 11, 11, 11 | 87.7% |
<!-- end -->

### Draft 1 and draft 2 on the draft set

<!-- e2_draft1_scores -->
Set: dev_draft, 60 contracts. Mean violation F1: **84.8%** (95% interval 79.8% to 89.3%).

| Run | F1 | Precision | Recall | Accuracy | Errors | Cost | Cost per check |
|---|---|---|---|---|---|---|---|
| e2_draft1 | 84.8% | 76.0% | 95.9% | 90.5% | 0 | $0.128 | $0.00013 |

| Rule | Violations | Missed, per run | False alarms, per run | Accuracy |
|---|---|---|---|---|
| nda-1 | 19 | 0 | 12 | 76.7% |
| nda-2 | 44 | 0 | 6 | 88.3% |
| nda-3 | 0 | 0 | 0 | 90.0% |
| nda-4 | 0 | 0 | 0 | 91.7% |
| nda-5 | 4 | 0 | 3 | 91.7% |
| nda-7 | 18 | 1 | 6 | 83.3% |
| nda-8 | 0 | 0 | 0 | 96.7% |
| nda-10 | 0 | 0 | 0 | 90.0% |
| nda-11 | 0 | 0 | 0 | 95.0% |
| nda-12 | 0 | 0 | 0 | 98.3% |
| nda-13 | 0 | 0 | 0 | 93.3% |
| nda-15 | 0 | 0 | 0 | 100.0% |
| nda-16 | 0 | 0 | 0 | 96.7% |
| nda-17 | 12 | 0 | 2 | 95.0% |
| nda-18 | 0 | 0 | 0 | 90.0% |
| nda-19 | 2 | 2 | 3 | 73.3% |
| nda-20 | 23 | 2 | 5 | 88.3% |
<!-- end -->

<!-- e2_draft2_scores -->
Set: dev_draft, 60 contracts. Mean violation F1: **86.1%** (95% interval 81.6% to 90.2%).

| Run | F1 | Precision | Recall | Accuracy | Errors | Cost | Cost per check |
|---|---|---|---|---|---|---|---|
| e2_draft2 | 86.1% | 79.3% | 94.3% | 91.9% | 0 | $0.115 | $0.00011 |

| Rule | Violations | Missed, per run | False alarms, per run | Accuracy |
|---|---|---|---|---|
| nda-1 | 19 | 0 | 6 | 88.3% |
| nda-2 | 44 | 1 | 8 | 83.3% |
| nda-3 | 0 | 0 | 0 | 91.7% |
| nda-4 | 0 | 0 | 0 | 91.7% |
| nda-5 | 4 | 1 | 1 | 95.0% |
| nda-7 | 18 | 2 | 6 | 81.7% |
| nda-8 | 0 | 0 | 0 | 98.3% |
| nda-10 | 0 | 0 | 0 | 95.0% |
| nda-11 | 0 | 0 | 0 | 93.3% |
| nda-12 | 0 | 0 | 0 | 96.7% |
| nda-13 | 0 | 0 | 0 | 95.0% |
| nda-15 | 0 | 0 | 0 | 100.0% |
| nda-16 | 0 | 0 | 0 | 96.7% |
| nda-17 | 12 | 0 | 1 | 96.7% |
| nda-18 | 0 | 0 | 0 | 90.0% |
| nda-19 | 2 | 1 | 3 | 80.0% |
| nda-20 | 23 | 2 | 5 | 88.3% |
<!-- end -->

## E3: labeled examples (2026-12-28)

The only change from E2 is 3 or 4 labeled passages per rule, added after the guide. All passages come from the 60 dev_examples contracts, which are not used in any score. The code checks the source, label and exact words of each passage before a run. nda-2 has no compliant example, because the short compliant passages in dev_examples looked mislabeled. There was one draft, frozen before the runs.

The examples did not help enough, so E2 stays the best version. The examples file stays in the repository as a record.

### Decision: E3 against E2

<!-- e3_vs_e2 -->
Set: comparison. New: e3_run1, e3_run2, e3_run3. Old: e2_run1, e2_run2, e2_run3. Decision: **drop**.

| Check | Result | |
|---|---|---|
| Violation F1, points | +0.1 (95% interval -1.4 to +1.6) | fail |
| Bootstrap samples with a gain | 57.7% | fail |
| Violation recall, points | +0.2 | pass |
| Accuracy, points | +0.5 | pass |
| Violation precision, points | +0.1 | not a check |
<!-- end -->

### Comparison set

<!-- e3_scores -->
Set: comparison, 100 contracts. Mean violation F1: **83.2%** (95% interval 79.4% to 86.8%). Verdicts that changed between runs: 3.8%.

| Run | F1 | Precision | Recall | Accuracy | Errors | Cost | Cost per check |
|---|---|---|---|---|---|---|---|
| e3_run1 | 83.4% | 75.3% | 93.6% | 91.0% | 0 | $0.243 | $0.00014 |
| e3_run2 | 83.9% | 75.7% | 94.1% | 91.0% | 0 | $0.239 | $0.00014 |
| e3_run3 | 82.4% | 74.2% | 92.6% | 90.3% | 0 | $0.240 | $0.00014 |

| Rule | Violations | Missed, per run | False alarms, per run | Accuracy |
|---|---|---|---|---|
| nda-1 | 20 | 1, 1, 2 | 15, 15, 17 | 79.3% |
| nda-2 | 79 | 2, 2, 2 | 9, 9, 9 | 88.0% |
| nda-3 | 2 | 1, 1, 1 | 1, 0, 0 | 91.7% |
| nda-4 | 0 | 0, 0, 0 | 1, 0, 2 | 93.7% |
| nda-5 | 2 | 1, 0, 1 | 5, 6, 6 | 87.7% |
| nda-7 | 23 | 3, 2, 2 | 11, 11, 9 | 81.0% |
| nda-8 | 0 | 0, 0, 0 | 0, 0, 0 | 99.3% |
| nda-10 | 1 | 0, 0, 0 | 0, 0, 0 | 88.3% |
| nda-11 | 1 | 0, 0, 1 | 0, 0, 0 | 97.7% |
| nda-12 | 0 | 0, 0, 0 | 0, 0, 0 | 94.7% |
| nda-13 | 0 | 0, 0, 0 | 0, 0, 0 | 96.3% |
| nda-15 | 0 | 0, 0, 0 | 0, 0, 0 | 97.0% |
| nda-16 | 1 | 1, 1, 1 | 1, 1, 0 | 91.0% |
| nda-17 | 21 | 3, 4, 4 | 1, 1, 3 | 92.3% |
| nda-18 | 0 | 0, 0, 0 | 0, 0, 0 | 93.0% |
| nda-19 | 3 | 1, 1, 1 | 7, 8, 8 | 83.0% |
| nda-20 | 49 | 0, 0, 0 | 11, 10, 11 | 89.0% |
<!-- end -->

### Draft set

<!-- e3_draft1_scores -->
Set: dev_draft, 60 contracts. Mean violation F1: **85.2%** (95% interval 81.3% to 89.0%).

| Run | F1 | Precision | Recall | Accuracy | Errors | Cost | Cost per check |
|---|---|---|---|---|---|---|---|
| e3_draft1 | 85.2% | 77.7% | 94.3% | 91.2% | 0 | $0.136 | $0.00013 |

| Rule | Violations | Missed, per run | False alarms, per run | Accuracy |
|---|---|---|---|---|
| nda-1 | 19 | 0 | 6 | 88.3% |
| nda-2 | 44 | 0 | 8 | 86.7% |
| nda-3 | 0 | 0 | 1 | 88.3% |
| nda-4 | 0 | 0 | 0 | 96.7% |
| nda-5 | 4 | 2 | 0 | 93.3% |
| nda-7 | 18 | 1 | 6 | 83.3% |
| nda-8 | 0 | 0 | 0 | 96.7% |
| nda-10 | 0 | 0 | 0 | 90.0% |
| nda-11 | 0 | 0 | 0 | 95.0% |
| nda-12 | 0 | 0 | 0 | 96.7% |
| nda-13 | 0 | 0 | 0 | 91.7% |
| nda-15 | 0 | 0 | 0 | 100.0% |
| nda-16 | 0 | 0 | 0 | 96.7% |
| nda-17 | 12 | 1 | 2 | 91.7% |
| nda-18 | 0 | 0 | 0 | 91.7% |
| nda-19 | 2 | 1 | 5 | 75.0% |
| nda-20 | 23 | 2 | 5 | 88.3% |
<!-- end -->

## E4: majority vote (2026-12-28)

The vote joins the three saved E2 runs, so it needs no new calls. The verdict with at least 2 of 3 votes wins. If all three differ, the check goes to review. The vote is compared with the mean of its three single runs. It costs three times as much as one run.

The gain is too small, so a single E2 run stays the best version.

### Decision: vote against single E2 runs

<!-- e4_vs_e2 -->
Set: comparison. New: e4_vote. Old: e2_run1, e2_run2, e2_run3. Decision: **drop**.

| Check | Result | |
|---|---|---|
| Violation F1, points | +0.5 (95% interval -0.3 to +1.4) | fail |
| Bootstrap samples with a gain | 88.9% | fail |
| Violation recall, points | +0.3 | pass |
| Accuracy, points | +0.4 | pass |
| Violation precision, points | +0.7 | not a check |
<!-- end -->

### Comparison set

<!-- e4_scores -->
Set: comparison, 100 contracts. Mean violation F1: **83.6%** (95% interval 79.7% to 87.3%).

| Run | F1 | Precision | Recall | Accuracy | Errors | Cost | Cost per check |
|---|---|---|---|---|---|---|---|
| e4_vote | 83.6% | 75.6% | 93.6% | 90.6% | 0 | $0.613 | $0.00036 |

| Rule | Violations | Missed, per run | False alarms, per run | Accuracy |
|---|---|---|---|---|
| nda-1 | 20 | 2 | 13 | 82.0% |
| nda-2 | 79 | 2 | 8 | 89.0% |
| nda-3 | 2 | 1 | 1 | 91.0% |
| nda-4 | 0 | 0 | 0 | 95.0% |
| nda-5 | 2 | 0 | 5 | 90.0% |
| nda-7 | 23 | 1 | 12 | 82.0% |
| nda-8 | 0 | 0 | 0 | 99.0% |
| nda-10 | 1 | 0 | 0 | 85.0% |
| nda-11 | 1 | 1 | 0 | 97.0% |
| nda-12 | 0 | 0 | 0 | 94.0% |
| nda-13 | 0 | 0 | 0 | 96.0% |
| nda-15 | 0 | 0 | 0 | 97.0% |
| nda-16 | 1 | 1 | 0 | 91.0% |
| nda-17 | 21 | 4 | 4 | 90.0% |
| nda-18 | 0 | 0 | 0 | 93.0% |
| nda-19 | 3 | 0 | 7 | 82.0% |
| nda-20 | 49 | 1 | 11 | 88.0% |
<!-- end -->

## E5: stronger model on disagreements (2026-12-28)

`gpt-6.1-terra` answers only the checks where the three E2 runs did not all agree, with the same E2 prompt, one run. All other checks keep the vote. The plan compares this with the vote. The comparison with single E2 runs is extra information and is not used for the decision.

The gain is too small, so a single E2 run stays the best version.

### Decision: E5 against the vote

<!-- e5_vs_e4 -->
Set: comparison. New: e5_final. Old: e4_vote. Decision: **drop**.

| Check | Result | |
|---|---|---|
| Violation F1, points | +0.9 (95% interval -1.0 to +2.7) | fail |
| Bootstrap samples with a gain | 82.0% | fail |
| Violation recall, points | -0.5 | pass |
| Accuracy, points | +0.2 | pass |
| Violation precision, points | +1.8 | not a check |
<!-- end -->

### Extra: E5 against single E2 runs

<!-- e5_vs_e2 -->
Set: comparison. New: e5_final. Old: e2_run1, e2_run2, e2_run3. Decision: **drop**.

| Check | Result | |
|---|---|---|
| Violation F1, points | +1.4 (95% interval -0.0 to +2.9) | fail |
| Bootstrap samples with a gain | 97.1% | pass |
| Violation recall, points | -0.2 | pass |
| Accuracy, points | +0.6 | pass |
| Violation precision, points | +2.4 | not a check |
<!-- end -->

### Comparison set

<!-- e5_scores -->
Set: comparison, 100 contracts. Mean violation F1: **84.5%** (95% interval 80.4% to 88.2%).

| Run | F1 | Precision | Recall | Accuracy | Errors | Cost | Cost per check |
|---|---|---|---|---|---|---|---|
| e5_final | 84.5% | 77.4% | 93.1% | 90.9% | 0 | $0.813 | $0.00048 |

| Rule | Violations | Missed, per run | False alarms, per run | Accuracy |
|---|---|---|---|---|
| nda-1 | 20 | 2 | 12 | 83.0% |
| nda-2 | 79 | 2 | 7 | 90.0% |
| nda-3 | 2 | 1 | 1 | 91.0% |
| nda-4 | 0 | 0 | 0 | 95.0% |
| nda-5 | 2 | 0 | 5 | 89.0% |
| nda-7 | 23 | 2 | 10 | 82.0% |
| nda-8 | 0 | 0 | 0 | 99.0% |
| nda-10 | 1 | 0 | 0 | 87.0% |
| nda-11 | 1 | 1 | 0 | 97.0% |
| nda-12 | 0 | 0 | 0 | 94.0% |
| nda-13 | 0 | 0 | 0 | 96.0% |
| nda-15 | 0 | 0 | 0 | 96.0% |
| nda-16 | 1 | 1 | 0 | 90.0% |
| nda-17 | 21 | 5 | 1 | 92.0% |
| nda-18 | 0 | 0 | 0 | 92.0% |
| nda-19 | 3 | 0 | 8 | 83.0% |
| nda-20 | 49 | 0 | 11 | 89.0% |
<!-- end -->

## E6: quote checker (2026-12-28)

A check without a model: the quote must be in the contract word for word. It may join several passages, but each must be long enough, and no "not" may be missing next to a passage. A compliant or violation answer with a bad quote goes to review. A missing clause needs no quote. The checker was written with the draft set only and frozen before the comparison check.

The test damages every quote that passes the check, one change at a time: a number is changed, or a negation is removed. Each kind must reach 95%. False flags are counted among correct answers that have a quote.

The check shows that a quote is real. It does not show that the quote supports the verdict. It is a safety feature and is not meant to raise F1.

### Decision: E2 with the quote checker

<!-- e6_quotes -->
Set: comparison. Runs: e2_run1, e2_run2, e2_run3. Decision: **keep**.

| Check | Result | |
|---|---|---|
| Caught, changed number | 1139 of 1149 (99.1%) | pass |
| Caught, removed negation | 2290 of 2304 (99.4%) | pass |
| Correct answers sent to review | 27 of 2941 (0.9%) | pass |
| Violation F1, points | +0.1 | pass |
<!-- end -->

## Confirmation: frozen v2 (2026-12-28)

v2 was frozen in `records/freeze.json` before the first call. Final v2 means one run plus the quote check, and the results are the mean of 3 runs. This section reports v2 alone.

The score is lower than on the comparison set, where the guide was chosen. nda-1 and nda-19 give many false alarms here too. They were known before the freeze and were not changed.

- **nda-1:** the model reads a broad definition as proof that information needs no marking.
- **nda-19:** the model reads a fixed time limit as proof that no duty continues. Labels for such clauses are not consistent.
- **Quote check:** it sent 6 or 7 answers per run to review. Most of them were correct, and 2 per run were true violations.

<!-- confirmation_scores -->
Set: confirmation, 80 contracts. Mean violation F1: **78.5%** (95% interval 73.8% to 82.8%). With the quote check. Verdicts that changed between runs: 5.5%.

| Run | F1 | Precision | Recall | Accuracy | Errors | Cost | Cost per check |
|---|---|---|---|---|---|---|---|
| confirmation_run1 | 78.4% | 69.7% | 89.7% | 88.9% | 0 | $0.194 | $0.00014 |
| confirmation_run2 | 77.4% | 68.5% | 89.1% | 88.8% | 0 | $0.178 | $0.00013 |
| confirmation_run3 | 79.7% | 72.0% | 89.1% | 89.3% | 0 | $0.177 | $0.00013 |

| Rule | Violations | Missed, per run | False alarms, per run | Accuracy |
|---|---|---|---|---|
| nda-1 | 16 | 3, 3, 3 | 13, 14, 9 | 78.8% |
| nda-2 | 54 | 5, 3, 4 | 6, 6, 6 | 84.6% |
| nda-3 | 0 | 0, 0, 0 | 1, 1, 1 | 89.6% |
| nda-4 | 0 | 0, 0, 0 | 0, 0, 0 | 91.2% |
| nda-5 | 1 | 0, 0, 0 | 6, 5, 3 | 87.9% |
| nda-7 | 27 | 3, 4, 5 | 7, 9, 11 | 77.5% |
| nda-8 | 0 | 0, 0, 0 | 2, 1, 0 | 98.8% |
| nda-10 | 1 | 1, 1, 1 | 1, 1, 0 | 86.7% |
| nda-11 | 0 | 0, 0, 0 | 0, 0, 0 | 99.6% |
| nda-12 | 0 | 0, 0, 0 | 0, 0, 0 | 95.4% |
| nda-13 | 0 | 0, 0, 0 | 1, 1, 1 | 94.6% |
| nda-15 | 0 | 0, 0, 0 | 0, 1, 0 | 95.0% |
| nda-16 | 0 | 0, 0, 0 | 1, 0, 0 | 85.0% |
| nda-17 | 13 | 3, 5, 3 | 4, 6, 5 | 86.7% |
| nda-18 | 0 | 0, 0, 0 | 0, 0, 0 | 95.4% |
| nda-19 | 1 | 0, 0, 0 | 11, 11, 11 | 77.1% |
| nda-20 | 43 | 1, 1, 1 | 8, 8, 7 | 89.2% |
<!-- end -->

## Extra run: E1 on confirmation (2026-12-28)

This run was added after the confirmation result was known. It was not in the plan. E1 and v2 were not changed. It has 3 runs with a limit of $1, and nothing was decided or tuned from it.

There is no clear difference in violation F1, precision or recall. Accuracy over all verdicts is higher for v2. The gain in F1 that the guide showed on the comparison set, where it was chosen, did not appear here, and the F1 of v2 is lower in this sample.

E1 costs about the same as v2. So the lower cost against the auditor does not come from the guide.

### Confirmation set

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

### Comparison set, for reference

The guide was chosen on this set, so these results are too optimistic. This table uses final v2, with the quote check. The decision table in E2 uses single runs without it.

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

## v2 against the auditor from my internship (2026-12-28)

The reference is the first step of the auditor from my internship, run later on public data. Only its totals are published. The goal was a violation F1 at least 5 points higher. **It was not reached.** On the confirmation set there is no clear difference in F1.

Before confirmation, a gate asked for at least 2 points more F1 on the comparison set. v2 passed it, but the interval included zero. The gain did not appear on the confirmation set, so the holdout was not opened.

Accuracy over all three verdicts is higher on both sets, but it was not the main metric set in advance. Cost per contract is about one fifth. Both systems use the same model, the same reasoning effort and one call per rule. Most of the cost gap comes from shorter answers.

How to read the table:

- Differences are v2 minus the auditor, in points, with paired 95% intervals from a bootstrap by contract. If an interval includes zero, the table says "no clear difference". This does not show that the two are equal.
- The guide in v2 was chosen on the comparison set, so the results on that set are too optimistic. The confirmation set was opened only after v2 was frozen.
- v2 is the mean of 3 runs. The auditor ran once. Resampling contracts captures most of its run-to-run noise, but more runs would give a more precise estimate.
- The cost of the auditor is a range, because its saved answers do not show how many tokens were written to the cache.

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

## All changes in one table

To be kept, E2 to E5 needed at least 2 more points of violation F1, a gain in at least 90% of bootstrap samples, and no large loss of recall or accuracy. E6 is a safety feature with its own rule. "Kept" means that the change passed its rule. It does not mean that its interval excludes zero.

<!-- steps -->
| Change | Compared with | Violation F1, points (95% interval) | Decision |
|---|---|---|---|
| E2: decision guide per rule | E1 | +3.4 (-0.0 to +6.9) | kept |
| E3: labeled examples | E2 | +0.1 (-1.4 to +1.6) | dropped |
| E4: majority vote of 3 runs | E2, single run | +0.5 (-0.3 to +1.4) | dropped |
| E5: stronger model where the runs disagree | E4 | +0.9 (-1.0 to +2.7) | dropped |
| E6: quote check without a model | E2 | +0.1 (-0.4 to +0.9) | kept |
<!-- end -->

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

**False alarms on nda-1 and nda-19 rose with the guide.** This was known before the freeze. The two rules were not changed, so that the confirmation test stayed fair.

- **nda-19 (duties after the agreement ends):** v2 reads a fixed time limit as proof that no duty continues. The labels for such clauses are not consistent.
- **nda-1 (information must be identified):** v2 reads a broad definition as proof that information needs no marking.
- **nda-2 (only technical information):** the guide removes many false alarms, but v2 also misses more violations here.
- **nda-20 (keeping copies):** nearly the same "return everything on request" clause is labeled as a violation in one contract and as not mentioned in another.
- **nda-17 (making copies):** "no copies without consent" is a ban. The guide says so, and v2 misses fewer of these violations than E1, with a few more false alarms.
- **The quote check has a cost.** It stops changed numbers and removed negations, but most answers that it sends to review were correct.

## Limits

- Labels come from one dataset, and some are debatable. A better score means better agreement with these labels, not better legal advice.
- The auditor was built for Chinese contracts, and these contracts are in English.
- A few rules hold most of the violations, so F1 says little about the other rules.
- The quote check shows that a quote is real. It does not show that the quote supports the verdict.
- The model has no dated snapshot, so later runs may give different answers.
- The holdout set was not opened. v2 showed no gain in F1 over the auditor on the confirmation set, and the plan was to stop in that case.

## Data sets and files

Only `train.json` of ContractNLI is used. The code checks it against the SHA-256 in `splits.json`.

| Set | Contracts | Use |
|---|---|---|
| dev_draft | 60 | run prompt drafts, read errors |
| dev_examples | 60 | choose labeled examples |
| comparison | 100 | compare changes; never read while writing prompts |
| confirmation | 80 | check the frozen version |
| holdout | 123 | not opened |

`records/gates.json` locks the labels of later sets in code. `records/freeze.json` holds the hashes of the frozen version. Its commit hash is from before a change of the commit name and email; `records/commit_map.json` gives the new one. The answers and scores of v2 and E1 are in `runs/`. For the auditor, only totals are published.

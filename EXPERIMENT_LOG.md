# Experiment log

The tables are filled by `python -m checker.cli log` from the score files in `runs/`. E1 is the public baseline.

A change is kept only if, on the comparison set and averaged over runs, violation F1 rises by at least 2 points, at least 90% of bootstrap samples show a gain, violation recall falls by at most 2 points, and accuracy falls by at most 1 point.

## Smoke test (2026-12-28)

One contract. The first version got no cache hits, because this model caches only up to the end of a message. A cache breakpoint after the contract fixed it (`smoke.jsonl` is before, `smoke2.jsonl` is after). The answers in these files are not used in any result.

## E1: simple prompt (2026-12-28)

`gpt-6-luna`, medium reasoning, one call per rule. The model gets the contract, the statement, three definitions and two notes. It returns a verdict and a quote.

### Comparison set (reference for later changes)

<!-- e1_scores -->
Set: comparison, 100 contracts. Mean violation F1: **79.7%** (95% interval 75.8% to 83.3%). Verdicts that changed between runs: 5.6%.

| Run | F1 | Precision | Recall | Accuracy | Errors | Cost | Cost per check |
|---|---|---|---|---|---|---|---|
| e1_run1 | 80.8% | 76.8% | 85.1% | 87.2% | 0 | $0.236 | $0.00014 |
| e1_run2 | 78.7% | 75.5% | 82.2% | 86.4% | 0 | $0.211 | $0.00012 |

| Rule | Violations | Missed, per run | False alarms, per run | Accuracy |
|---|---|---|---|---|
| nda-1 | 20 | 2, 1 | 5, 6 | 89.0% |
| nda-2 | 79 | 0, 0 | 13, 14 | 86.5% |
| nda-3 | 2 | 1, 1 | 1, 0 | 80.0% |
| nda-4 | 0 | 0, 0 | 0, 0 | 94.5% |
| nda-5 | 2 | 1, 1 | 6, 8 | 84.0% |
| nda-7 | 23 | 2, 2 | 13, 14 | 78.5% |
| nda-8 | 0 | 0, 0 | 0, 0 | 98.0% |
| nda-10 | 1 | 0, 1 | 0, 0 | 79.5% |
| nda-11 | 1 | 1, 1 | 0, 0 | 94.5% |
| nda-12 | 0 | 0, 0 | 0, 0 | 94.5% |
| nda-13 | 0 | 0, 0 | 0, 0 | 95.5% |
| nda-15 | 0 | 0, 0 | 4, 3 | 89.0% |
| nda-16 | 1 | 1, 1 | 0, 0 | 75.5% |
| nda-17 | 21 | 10, 16 | 1, 1 | 70.5% |
| nda-18 | 0 | 0, 0 | 0, 0 | 98.5% |
| nda-19 | 3 | 3, 3 | 1, 1 | 84.5% |
| nda-20 | 49 | 9, 9 | 8, 7 | 83.5% |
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

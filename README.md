# Contract Rule Checker

A command line tool that checks NDA contracts against 17 rules with an LLM. For each rule it answers `compliant`, `violation` or `not_mentioned`, with a quote from the contract.

The main work is the evaluation: each change is tested alone, on contracts that were not read while writing it, and kept only if it passes a rule set in advance. The public baseline is E1, a simple prompt. Results are in [EXPERIMENT_LOG.md](EXPERIMENT_LOG.md).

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
| confirmation | 80 | check the final version |
| holdout | 123 | final result, one time |

`gates.json` locks the confirmation and holdout labels in code until each step is reached.

## Use

```bash
uv sync
uv run pytest
export OPENAI_API_KEY=...
uv run python -m checker.cli run e1_draft --step e1 --set dev_draft
uv run python -m checker.cli score e1_draft --set dev_draft --out e1_draft_scores
```

`checker.cli quotes` checks that each quote is really in the contract, and sends answers with a bad quote to review.

All runs share one cost ledger with a limit per step and a total limit of $29. A stopped run continues from the saved answers.

## Limits

- Labels come from one dataset, and some are debatable. A better score means better agreement with these labels, not better legal advice.
- The model has no dated snapshot, so later runs may give different answers.

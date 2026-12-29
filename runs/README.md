# Saved runs

- `answers/`: every model answer, one JSON object per line. `check_sample.json` is the run shown in the main README.
- `scores/`: scores and comparisons, made from the answers by `checker/cli.py`.

| Name | Run |
|---|---|
| `e1` | the simplest prompt |
| `e2` | adds a decision guide per rule |
| `e3` | adds labeled examples |
| `e4` | majority vote of the three `e2` runs |
| `e5` | a stronger model where the `e2` runs disagree |
| `e6` | the quote check |
| `confirmation` | the frozen version, v2, on the 80 confirmation contracts |
| `e1_confirmation` | the simplest prompt on the same 80 contracts |
| `reference_summary` | totals of the earlier auditor against v2 |
| `smoke` | first test calls, not used in any result |

`draft` files use the draft set. `a_vs_b` files compare two versions. Details are in [EXPERIMENT_LOG.md](../EXPERIMENT_LOG.md).

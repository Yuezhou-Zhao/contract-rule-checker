# Contract Rule Checker

[![tests](https://github.com/Yuezhou-Zhao/contract-rule-checker/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Yuezhou-Zhao/contract-rule-checker/actions/workflows/ci.yml)

Give it an NDA as a text file, and it checks the contract against 17 rules with an LLM (`gpt-6-luna`, medium reasoning). For each rule it answers compliant, violation or not mentioned, and quotes the contract text behind each compliant or violation answer.

Results on 80 unseen contracts:

<!-- headline -->
- **Accuracy up from 83.7% to 89.0%** against the [contract auditor from my internship](https://github.com/Yuezhou-Zhao/document-compliance-auditor) (its first step), on the same contracts.
- **About one fifth of the cost, with the same model:** $0.0023 per contract, down from about $0.011.
- **A quote check without a model caught 99% of damaged quotes:** 1,139 of 1,149 changed numbers and 2,290 of 2,304 removed negations. This was measured on a separate set of 100 contracts.
<!-- end -->

## Example

A real run on [an invented NDA](examples/sample_nda.txt), shortened to 5 of the 17 rules:

```bash
uv run python -m checker.cli check examples/sample_nda.txt
```

<!-- example -->
```text
compliant      Limited use
               > The Receiving Party shall use the Confidential Information only for the
                 Purpose.
not_mentioned  No reverse engineering
compliant      Return of confidential information
               > When this Agreement ends, the Receiving Party shall return or destroy
                 all Confidential Information and shall not keep any part of it.
violation      Permissible copy
               > The Receiving Party shall not copy the Confidential Information in any
                 form.
compliant      Survival of obligations
               > The duties in sections 2 and 3 continue for 3 years after it ends.

17 rules, 0 for review, $0.0016
```
<!-- end -->

## Results

80 contracts, 17 rules each:

<!-- result -->
| | Earlier auditor | This tool | Difference (95% interval) |
|---|---|---|---|
| Accuracy | 83.7% | 89.0% | +5.3 points (+3.6 to +7.0) |
| Violation F1 | 78.9% | 78.5% | -0.4 points (-4.8 to +3.8), no clear difference |
| Violation precision | 72.6% | 70.0% | -2.5 points (-8.2 to +3.1), no clear difference |
| Violation recall | 86.5% | 89.3% | +2.8 points (-1.2 to +6.9), no clear difference |
| Cost per contract | $0.0108 to $0.0112 | $0.0023 | 79% to 80% lower |
<!-- end -->

The earlier auditor is [an LLM contract checker from my internship](https://github.com/Yuezhou-Zhao/document-compliance-auditor). I ran its first step on the same public contracts, with the same model. The scores of this tool are the mean of 3 runs. The auditor ran once. Intervals are paired, by contract. The auditor's cost is a range, because its saved answers do not record cache writes.

Accuracy counts all three verdicts. The violation rows look only at violations: precision is how many reported violations are real, recall is how many real violations are found, and F1 combines the two.

## How it works

1. **One call per rule.** Each question is small and easy to check.
2. **Shared contract cache.** The contract comes first in the prompt, so the 17 calls reuse it at a lower price.
3. **Short structured answers.** The model returns only a verdict and a quote, as JSON with a fixed schema.
4. **Quote check.** Plain code looks for the quote in the contract, word for word. It catches changed numbers and a missing "not".
5. **Review.** An answer with a bad quote is marked for human review.

All calls share a budget with a hard limit in code, and a stopped run continues where it ended.

### Why it costs less

<!-- cost -->
An output token costs 50 times as much as a cached input token, so this tool asks only for a verdict and a quote, with no written explanation. It uses 134 output tokens per check, against 1,073 for the auditor. This is about 90% to 94% of the saving.
<!-- end -->

## How I tested it

- **Separate data sets** for writing prompts, for comparing changes and for the final check.
- **One change at a time,** with the rule for keeping it set before the results.
- **5 changes tested, 2 kept:** a short decision guide per rule, and the quote check. Labeled examples, majority voting and a stronger model for hard cases did not add enough.
- **Frozen before the final check.** The code stops if a frozen file changes.

<!-- guide -->
On the 80 unseen contracts, this tool has 3.0 points more accuracy than the simplest prompt (+1.4 to +4.6), at about the same cost. Violation F1 shows no clear difference.
<!-- end -->

All results, including what did not work, are in [EXPERIMENT_LOG.md](EXPERIMENT_LOG.md), where this tool is called v2.

## Limits

- The auditor was built for Chinese contracts, and these contracts are in English.
- Labels come from one dataset, and some are debatable.
- The quote check shows that a quote is real, not that it supports the verdict.
- This is not legal advice.

## Run it

**Check a contract.** This needs [uv](https://docs.astral.sh/uv/) and an OpenAI API key. The contract text is sent to OpenAI.

```bash
uv sync
export OPENAI_API_KEY=...
uv run python -m checker.cli check examples/sample_nda.txt
```

Use your own plain text file in place of the sample, which is an invented contract. Add `--json` for JSON output. All checks together stop at $1, a limit set in `checker/cli.py`.

**Recompute the scores for free.** The model answers are saved in `runs/answers/`, so this needs no API key. Download the data from the [ContractNLI](https://stanfordnlp.github.io/contract-nli/) page, then:

```bash
unzip -j contract-nli.zip '*/train.json' -d data
uv run python -m checker.cli score confirmation_run1 confirmation_run2 confirmation_run3 --set confirmation --final --out my_scores
```

**Run the tests:** `uv run pytest`

## Files

| Path | Content |
|---|---|
| `checker/` | the code: prompts, model calls, quote check, scoring, command line |
| `rules/` | the 17 rules and the decision guide for each rule |
| `runs/` | saved model answers and scores, see [runs/README.md](runs/README.md) |
| `examples/` | an invented NDA to try |
| `tests/` | tests, with no real model calls |
| `splits.json`, `dev_split.json`, `comparison_ids.json` | which contract is in which data set |
| `records/` | label locks and the record of the frozen version |

## Credit

The contract text in `runs/` and `rules/`, and the text of the 17 rules, come from [ContractNLI](https://stanfordnlp.github.io/contract-nli/) (Koreeda and Manning, 2021), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The passages are short excerpts, some with changed line breaks. This text stays under CC BY 4.0.

## License

The code is under the [MIT License](LICENSE). The ContractNLI text is not part of it.

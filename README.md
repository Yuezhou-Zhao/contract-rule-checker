# Contract Rule Checker

[![tests](https://github.com/Yuezhou-Zhao/contract-rule-checker/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Yuezhou-Zhao/contract-rule-checker/actions/workflows/ci.yml)

Give it an NDA, and it checks the contract against 17 rules with an LLM. For each rule it answers compliant, violation or not mentioned, and quotes the contract text behind each compliant or violation answer.

Results on 80 unseen contracts:

<!-- headline -->
- **Accuracy up from 83.7% to 89.0%** against the first step of my earlier internship auditor, on the same contracts.
- **About one fifth of the cost, with the same model:** $0.0023 per contract, down from about $0.011.
- **A quote check without a model caught 99% of damaged quotes:** 1,139 of 1,149 changed numbers and 2,290 of 2,304 removed negations. This was measured on a separate set of 100 contracts.
<!-- end -->

## Example

A real answer from the saved runs:

<!-- example -->
> **Rule:** The contract should state that: Receiving Party may retain some Confidential Information even after the return or destruction of Confidential Information.
>
> **Verdict:** `violation`
>
> **Quote:** "At Disclosing Party's request, the Recipient shall promptly return or destroy all Information disclosed by Disclosing Party and shall retain no copies."
<!-- end -->

## Results

80 contracts, 17 rules each:

<!-- result -->
| | Auditor, first step | v2 | Difference (95% interval) |
|---|---|---|---|
| Accuracy | 83.7% | 89.0% | +5.3 points (+3.6 to +7.0) |
| Violation F1 | 78.9% | 78.5% | -0.4 points (-4.8 to +3.8), no clear difference |
| Violation precision | 72.6% | 70.0% | -2.5 points (-8.2 to +3.1), no clear difference |
| Violation recall | 86.5% | 89.3% | +2.8 points (-1.2 to +6.9), no clear difference |
| Cost per contract | $0.0108 to $0.0112 | $0.0023 | 79% to 80% lower |
<!-- end -->

v2 is the version in this repository, as the mean of 3 runs. The auditor ran once. Intervals are paired, by contract. The auditor's cost is a range, because its saved answers do not record cache writes.

## How it works

1. **One call per rule.** Each question is small and easy to check.
2. **Shared contract cache.** The contract comes first in the prompt, so the 17 calls reuse it at a lower price.
3. **Short structured answers.** The model returns only a verdict and a quote, as JSON.
4. **Quote check.** Plain code looks for the quote in the contract, word for word. It catches changed numbers and a missing "not".
5. **Review.** An answer with a bad quote is marked for human review.

All calls share a budget with a hard limit in code, and a stopped run continues where it ended.

## How I tested it

- **Separate data sets** for writing prompts, for comparing changes and for the final check.
- **One change at a time,** with the rule for keeping it set before the results.
- **5 changes tested, 2 kept:** a short decision guide per rule, and the quote check. Labeled examples, majority voting and a stronger model for hard cases did not add enough.
- **Frozen before the final check.** The code stops if a frozen file changes.

All results, including what did not work, are in [EXPERIMENT_LOG.md](EXPERIMENT_LOG.md).

## Limits

- The auditor was built for Chinese contracts, and these contracts are in English.
- Labels come from one dataset, and some are debatable.
- The quote check shows that a quote is real, not that it supports the verdict.
- This is not legal advice.

## Run it

Download the data from the [ContractNLI](https://stanfordnlp.github.io/contract-nli/) page, then:

```bash
unzip -j contract-nli.zip '*/train.json' -d data
uv sync
uv run pytest
export OPENAI_API_KEY=...
uv run python -m checker.cli run my_run --step e2 --set dev_draft --prompt guide_v2 --limit 1
```

## Credit

The contract text in `runs/` and `rules/` comes from [ContractNLI](https://stanfordnlp.github.io/contract-nli/) (Koreeda and Manning, 2021), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The passages are short excerpts, some with changed line breaks. This text stays under CC BY 4.0.

## License

The code is under the [MIT License](LICENSE). The ContractNLI text is not part of it.

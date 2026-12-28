"""Command line: check one contract, and run and score the experiments."""
import argparse
import json
import os
import re
import tempfile
from collections import Counter
from pathlib import Path
from statistics import mean

from . import data, freeze
from .client import PRICES, STEP_LIMITS, Ledger, cost_of
from .pipeline import disagreements, escalate, read_rows, run, vote
from .quotes import Contract, check_answer, check_quote, damage, with_quote_check
from .score import compare, f1_interval, keep_checks, score, score_by_rule

RUNS = data.ROOT / "runs"
# These steps have their limits here, because client.py is frozen.
LIMITS = {**STEP_LIMITS, "e1_confirmation": 1.00, "check": 1.00}


def cmd_split(args):
    parts, comparison = data.make_dev_split()
    print({k: len(v) for k, v in parts.items()}, "comparison:", len(comparison["contract_ids"]))


def cmd_freeze(args):
    freeze.write()
    print((data.ROOT / "freeze.json").read_text())


def check_text(api, ledger, text, rules):
    """Check one contract with the frozen version. Returns one row per rule, in rule order."""
    dataset = {"documents": [{"id": 0, "text": text}], "labels": rules}
    with tempfile.TemporaryDirectory() as folder:
        rows = run(api, ledger, "check", freeze.MODEL, freeze.PROMPT, dataset, [0],
                   Path(folder) / "answers.jsonl")
    contract, out = Contract(text), []
    for rule_id, rule in rules.items():
        row = rows[0, rule_id]
        out.append({"rule_id": rule_id, "rule": rule["title"], "verdict": row["verdict"],
                    "quote": row["quote"], "cost": row["cost"],
                    "review": row["verdict"] == "error"
                    or bool(check_answer(row["verdict"], row["quote"], contract))})
    return out


def render_check(rows):
    lines = []
    for r in rows:
        lines.append(f"{r['verdict']:<14} {r['rule']}{'  [needs review]' if r['review'] else ''}")
        if r["quote"]:
            lines.append(f"{'':<14} > {' '.join(r['quote'].split())}")
    return "\n".join(lines + ["", f"{len(rows)} rules, {sum(r['review'] for r in rows)} for "
                              f"review, ${sum(r['cost'] for r in rows):.4f}"])


def cmd_check(args):
    """Check a contract from a plain text file."""
    import openai
    text = Path(args.file).read_text(encoding="utf-8")
    if not text.strip():
        raise SystemExit("The file is empty.")
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY first.")
    api = openai.OpenAI(max_retries=0, timeout=180)
    ledger = Ledger(RUNS / "ledger.sqlite", step_limits=LIMITS)
    rows = check_text(api, ledger, text, data.read_json("rules/rules.json"))
    print(json.dumps(rows, indent=1) if args.json else render_check(rows))


def cmd_run(args):
    import openai
    freeze.check(args.set, args.model, args.prompt)
    from .prompts import examples_text
    sets, dataset = data.contract_sets(), data.load_dataset()
    raw = examples_text(args.prompt)
    if raw:
        data.check_examples(json.loads(raw), dataset, sets, data.read_json("gates.json"))
    ledger = Ledger(RUNS / "ledger.sqlite", step_limits=LIMITS)
    api = openai.OpenAI(max_retries=0, timeout=180)  # ask() does the retries, so all are counted
    ids = sets[args.set][: args.limit]
    path = RUNS / f"{args.name}.jsonl"
    only = disagreements(read_rows(RUNS / f"{args.split_in}.jsonl")) if args.split_in else None
    rows = run(api, ledger, args.step, args.model, args.prompt, dataset, ids, path,
               args.workers, args.rules, only)
    errors = sum(r["verdict"] == "error" for r in rows.values())
    print(f"{path.name}: {len(rows)} rows, {errors} errors. Ledger: {ledger.spent()}")


def load_run(name, gold):
    """Return the saved rows of a run. A run that stopped early cannot be scored."""
    rows = read_rows(RUNS / f"{name}.jsonl")
    missing = len(gold.keys() - rows.keys())
    if missing:
        raise SystemExit(f"{name} is not complete: {missing} checks are missing. Resume it first.")
    return rows


def cmd_score(args):
    """Score saved runs and write the result to runs/<out>.json."""
    freeze.check(args.set)
    sets, dataset = data.contract_sets(), data.load_dataset()
    gold = data.load_gold(dataset, sets[args.set], sets, data.read_json("gates.json"))
    contracts = {d["id"]: Contract(d["text"]) for d in dataset["documents"]
                 if args.final and d["id"] in set(sets[args.set])}
    runs, report = [], {"final": args.final, "set": args.set, "contracts": len(sets[args.set]), "runs": {}}
    for name in args.names:
        rows = load_run(name, gold)
        runs.append(with_quote_check(rows, contracts) if args.final
                    else {k: r["verdict"] for k, r in rows.items()})
        n = len(rows)
        latency = sorted(r["latency"] for r in rows.values())
        report["runs"][name] = {
            **score(gold, runs[-1]),
            "cost": sum(r["cost"] for r in rows.values()),
            "cost_per_check": mean(r["cost"] for r in rows.values()),
            "cached_share": (sum(r["cached_tokens"] for r in rows.values())
                             / sum(r["input_tokens"] for r in rows.values())),
            "output_tokens_mean": mean(r["output_tokens"] for r in rows.values()),
            "output_tokens_max": max(r["output_tokens"] for r in rows.values()),
            "latency_mean": mean(latency), "latency_p95": latency[int(0.95 * n)],
            "models": sorted({str(r["model"]) for r in rows.values()}),
            "by_rule": score_by_rule(gold, runs[-1]),
        }
    keys = ("f1", "precision", "recall", "recall_with_review", "accuracy", "cost")
    report["mean"] = {k: mean(r[k] for r in report["runs"].values()) for k in keys}
    report["f1_interval"] = f1_interval(gold, runs)
    if len(runs) > 1:
        report["changed_between_runs"] = mean(
            len({v.get(k, "error") for v in runs}) > 1 for k in gold)
    (RUNS / f"{args.out}.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "runs"}, indent=1))


def cmd_vote(args):
    """Join saved runs by majority vote. No API calls."""
    runs = [read_rows(RUNS / f"{n}.jsonl") for n in args.runs]
    if any(r.keys() != runs[0].keys() for r in runs) or not runs[0]:
        raise SystemExit("The runs do not cover the same checks.")
    rows = [vote([r[k] for r in runs]) for k in sorted(runs[0])]
    (RUNS / f"{args.out}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    split = sum(len(set(r["votes"])) > 1 for r in rows)
    review = sum(r["verdict"] == "needs_review" for r in rows)
    print(f"{len(rows)} checks, {split} without full agreement, {review} sent to review")


def cmd_escalate(args):
    """Put the stronger model's answers into a vote file. No API calls."""
    rows = escalate(read_rows(RUNS / f"{args.vote}.jsonl"), read_rows(RUNS / f"{args.strong}.jsonl"))
    (RUNS / f"{args.out}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(f"{len(rows)} checks, {sum('decided_by' in r for r in rows)} decided by the strong model")


def cmd_quotes(args):
    """Check the quotes of saved runs, and send answers with a bad quote to review.

    It also damages every good quote (a changed number or a removed negation) and counts how
    many of these the check catches.
    """
    sets, dataset = data.contract_sets(), data.load_dataset()
    gold = data.load_gold(dataset, sets[args.set], sets, data.read_json("gates.json"))
    wanted = {c for c, _ in gold}
    contracts = {d["id"]: Contract(d["text"]) for d in dataset["documents"] if d["id"] in wanted}
    old, new, reasons = [], [], Counter()
    made, caught, quoted, flagged = Counter(), Counter(), 0, 0
    for name in args.runs:
        rows = load_run(name, gold)
        old.append({k: r["verdict"] for k, r in rows.items()})
        new.append(dict(old[-1]))
        for key, row in rows.items():
            if row["verdict"] not in ("compliant", "violation"):
                continue
            contract = contracts[key[0]]
            reason = check_answer(row["verdict"], row["quote"], contract)
            correct = row["verdict"] == gold[key]
            quoted += correct
            if reason:
                reasons[reason] += 1
                flagged += correct
                new[-1][key] = "needs_review"
                continue
            for kind, bad in damage(row["quote"]):
                made[kind] += 1
                caught[kind] += check_quote(bad, contract) is not None
    result = compare(gold, new, old)
    share = {k: caught[k] / made[k] for k in made}
    checks = {"catch": min(share.values()) >= 0.95, "false_flags": flagged / quoted <= 0.02,
              "f1_loss": result["gain"] >= -0.01 - 1e-9}
    report = {"kind": "quotes", "set": args.set, "runs_checked": args.runs, "damaged": dict(made),
              "caught": dict(caught), "caught_share": share, "correct_with_quote": quoted,
              "correct_flagged": flagged, "flagged_share": flagged / quoted,
              "flag_reasons": dict(reasons), "f1_after": mean(score(gold, v)["f1"] for v in new),
              "recall_with_review": mean(score(gold, v)["recall_with_review"] for v in new),
              **result, "checks": checks, "keep": all(checks.values())}
    (RUNS / f"{args.out}.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


def cmd_gate(args):
    """Compare the final v2 with a private reference file, with the same scoring code.

    The result goes to private/, which is not in git.
    """
    freeze.check(args.set)
    gates = data.read_json("gates.json")
    if not gates["e5_decided"]:
        raise SystemExit("The reference must not be scored before E5 is decided.")
    sets, dataset = data.contract_sets(), data.load_dataset()
    gold = data.load_gold(dataset, sets[args.set], sets, gates)
    contracts = {d["id"]: Contract(d["text"]) for d in dataset["documents"]
                 if d["id"] in set(sets[args.set])}
    reference = read_rows(data.ROOT / args.reference)
    if reference.keys() != gold.keys():
        raise SystemExit("The reference does not cover exactly the same checks.")
    old = {k: r["verdict"] for k, r in reference.items()}
    runs = [load_run(n, gold) for n in args.runs]
    single = [{k: r["verdict"] for k, r in rows.items()} for rows in runs]
    final = [with_quote_check(rows, contracts) for rows in runs]
    keys = ("f1", "precision", "recall", "recall_with_review", "accuracy", "errors")
    average = lambda vs: {k: mean(score(gold, v)[k] for v in vs) for k in keys}
    result = compare(gold, final, [old])
    tokens = [sum(r[k] for r in reference.values())
              for k in ("input_tokens", "cached_tokens", "output_tokens")]
    price = lambda written: cost_of(freeze.MODEL, tokens[0], tokens[1], written, tokens[2])
    report = {"set": args.set, "reference": average([old]), "v2_single": average(single),
              "v2_final": average(final), "final_against_reference": result,
              "single_against_reference": compare(gold, single, [old]),
              "reference_by_rule": score_by_rule(gold, old),
              "v2_final_by_rule": [score_by_rule(gold, v) for v in final],
              "cost_v2_per_run": mean(sum(r["cost"] for r in rows.values()) for rows in runs),
              # The reference file has no cache write count, so its cost is a range.
              "cost_reference": [price(0), price(tokens[0] - tokens[1])]}
    if args.set == "comparison":
        report["gate"] = result["gain"] >= 0.02 - 1e-9
    else:
        report["any_f1_gain"] = result["gain"] > 0
    (data.ROOT / "private").mkdir(exist_ok=True)
    (data.ROOT / "private" / f"{args.out}.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({k: v for k, v in report.items() if "by_rule" not in k}, indent=1))


def cmd_versions(args):
    """Compare final v2 with E1 on one set. This reports a difference and decides nothing."""
    freeze.check(args.set)
    sets, dataset = data.contract_sets(), data.load_dataset()
    gold = data.load_gold(dataset, sets[args.set], sets, data.read_json("gates.json"))
    contracts = {d["id"]: Contract(d["text"]) for d in dataset["documents"]
                 if d["id"] in set(sets[args.set])}
    e1_rows, v2_rows = ([load_run(n, gold) for n in names] for names in (args.e1, args.v2))
    e1 = [{k: r["verdict"] for k, r in rows.items()} for rows in e1_rows]
    single = [{k: r["verdict"] for k, r in rows.items()} for rows in v2_rows]
    final = [with_quote_check(rows, contracts) for rows in v2_rows]
    keys = ("f1", "precision", "recall", "recall_with_review", "accuracy", "errors")

    def side(verdicts, rows):
        scores = [score(gold, v) for v in verdicts]
        by_rule = [score_by_rule(gold, v) for v in verdicts]
        return {**{k: mean(s[k] for s in scores) for k in keys},
                "cost_per_run": mean(sum(r["cost"] for r in run.values()) for run in rows),
                "by_rule": {q: {k: [b[q][k] for b in by_rule] for k in ("fp", "fn")}
                            for q in by_rule[0]}}

    def difference(verdicts):
        r = compare(gold, verdicts, e1)
        return {"f1": [r["gain"], r["low"], r["high"]],
                **{k: [r["change"][k], *r["change_intervals"][k]] for k in r["change"]}}

    report = {"kind": "versions", "set": args.set, "contracts": len(sets[args.set]),
              "e1": side(e1, e1_rows), "v2_single": side(single, v2_rows),
              "v2_final": side(final, v2_rows), "difference": difference(final),
              "difference_single": difference(single)}
    (RUNS / f"{args.out}.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k.startswith("diff")}, indent=1))


def reference_totals(rows, gold):
    """Return only the totals that may be published. No rows, and no results per rule."""
    s = score(gold, {k: r["verdict"] for k, r in rows.items()})
    total = lambda k: sum(r[k] for r in rows.values())
    price = lambda written: cost_of(freeze.MODEL, total("input_tokens"), total("cached_tokens"),
                                    written, total("output_tokens"))
    contracts = len({c for c, _ in rows})
    fresh = total("input_tokens") - total("cached_tokens")
    return {**{k: s[k] for k in ("precision", "recall", "f1", "accuracy")},
            # The file has no cache write count, so the cost is a range.
            "cost_per_contract": [price(0) / contracts, price(fresh) / contracts],
            "input_tokens_mean": total("input_tokens") / len(rows),
            "output_tokens_mean": total("output_tokens") / len(rows)}


def cmd_summary(args):
    """Save the public summary of final v2 against the private reference files."""
    sets, dataset = data.contract_sets(), data.load_dataset()
    report = {"kind": "summary", "sets": {}}
    for set_name, v2_name in (("comparison", "e2_run"), ("confirmation", "confirmation_run")):
        freeze.check(set_name)
        gold = data.load_gold(dataset, sets[set_name], sets, data.read_json("gates.json"))
        contracts = {d["id"]: Contract(d["text"]) for d in dataset["documents"]
                     if d["id"] in set(sets[set_name])}
        reference = read_rows(data.ROOT / f"baseline_{set_name}.jsonl")
        if reference.keys() != gold.keys():
            raise SystemExit("The reference does not cover exactly the same checks.")
        runs = [load_run(f"{v2_name}{i}", gold) for i in (1, 2, 3)]
        final = [with_quote_check(rows, contracts) for rows in runs]
        scores = [score(gold, v) for v in final]
        rows = [r for run_rows in runs for r in run_rows.values()]
        v2 = {**{k: mean(s[k] for s in scores) for k in ("precision", "recall", "f1", "accuracy")},
              "cost_per_contract": sum(r["cost"] for r in rows) / len(runs) / len(contracts),
              "input_tokens_mean": mean(r["input_tokens"] for r in rows),
              "output_tokens_mean": mean(r["output_tokens"] for r in rows)}
        old = reference_totals(reference, gold)
        d = compare(gold, final, [{k: r["verdict"] for k, r in reference.items()}])
        saved = (old["output_tokens_mean"] - v2["output_tokens_mean"]) * 17 \
            * PRICES[freeze.MODEL]["output"] / 1e6
        gaps = [c - v2["cost_per_contract"] for c in old["cost_per_contract"]]
        report["sets"][set_name] = {
            "contracts": len(contracts), "reference": old, "v2_final": v2,
            "difference": {"f1": [d["gain"], d["low"], d["high"]],
                           **{k: [d["change"][k], *d["change_intervals"][k]] for k in d["change"]}},
            "cost_ratio": [v2["cost_per_contract"] / c for c in old["cost_per_contract"]],
            "share_of_gap_from_output": sorted(saved / g for g in gaps)}
    (RUNS / "reference_summary.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


def render_summary(report):
    pct = lambda x: f"{100 * x:.1f}%"
    pts = lambda x: f"{100 * x:+.1f}"
    a, b = report["sets"]["comparison"], report["sets"]["confirmation"]
    lines = [f"| | Comparison ({a['contracts']}): auditor | v2 | Difference | "
             f"Confirmation ({b['contracts']}): auditor | v2 | Difference |",
             "|---|---|---|---|---|---|---|"]
    for key, label in (("f1", "**Violation F1**"), ("precision", "Violation precision"),
                       ("recall", "Violation recall"), ("accuracy", "Accuracy, all verdicts")):
        cells = []
        for s in (a, b):
            d, low, high = s["difference"][key]
            cells += [pct(s["reference"][key]), pct(s["v2_final"][key]),
                      f"{pts(d)} ({pts(low)} to {pts(high)}), {reading(low, high)}"]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    cost, tokens = [], []
    for s in (a, b):
        low, high = s["reference"]["cost_per_contract"]
        cost += [f"${low:.4f} to ${high:.4f}", f"${s['v2_final']['cost_per_contract']:.4f}",
                 f"v2 costs {pct(min(s['cost_ratio']))} to {pct(max(s['cost_ratio']))}"]
        tokens += [f"{s['reference']['output_tokens_mean']:.0f}",
                   f"{s['v2_final']['output_tokens_mean']:.0f}",
                   f"{pct(s['share_of_gap_from_output'][0])} to "
                   f"{pct(s['share_of_gap_from_output'][1])} of the cost gap"]
    return "\n".join(lines + ["| Cost per contract | " + " | ".join(cost) + " |",
                              "| Mean output tokens per check | " + " | ".join(tokens) + " |"])


def reading(low, high):
    """An interval that includes zero shows no clear difference."""
    return "no clear difference" if low <= 0 <= high else "v2 higher" if low > 0 else "v2 lower"


def render_versions(r):
    pct = lambda x: f"{100 * x:.1f}%"
    pts = lambda x: f"{100 * x:+.1f}"
    lines = [f"{r['contracts']} {r['set']} contracts, mean of 3 runs.", "",
             "| | E1 | Final v2 | Difference, points (95% interval) | Reading |",
             "|---|---|---|---|---|"]
    for key, label in (("f1", "**Violation F1**"), ("precision", "Violation precision"),
                       ("recall", "Violation recall"), ("accuracy", "Accuracy, all verdicts")):
        d, low, high = r["difference"][key]
        lines.append(f"| {label} | {pct(r['e1'][key])} | {pct(r['v2_final'][key])} | "
                     f"{pts(d)} ({pts(low)} to {pts(high)}) | {reading(low, high)} |")
    e1, v2 = r["e1"], r["v2_final"]
    return "\n".join(lines + [
        f"| Recall, counting review | {pct(e1['recall_with_review'])} | "
        f"{pct(v2['recall_with_review'])} | | |",
        f"| Errors per run | {e1['errors']:.0f} | {v2['errors']:.0f} | | |",
        f"| Cost per run | ${e1['cost_per_run']:.2f} | ${v2['cost_per_run']:.2f} | | |"])


def render_rules(r):
    """Mean false alarms and missed violations per run, for the rules with the most errors."""
    e1, v2 = r["e1"]["by_rule"], r["v2_final"]["by_rule"]
    total = {q: sum(map(sum, (e1[q]["fp"], e1[q]["fn"], v2[q]["fp"], v2[q]["fn"]))) for q in e1}
    lines = ["| Rule | False alarms, E1 | False alarms, v2 | Missed, E1 | Missed, v2 |",
             "|---|---|---|---|---|"]
    for q in sorted(total, key=total.get, reverse=True)[:6]:
        lines.append(f"| {q} | " + " | ".join(
            f"{mean(x):.1f}" for x in (e1[q]["fp"], v2[q]["fp"], e1[q]["fn"], v2[q]["fn"])) + " |")
    return "\n".join(lines)


def render_headline(summary, quotes):
    """The three results at the top of the README."""
    pct = lambda x: f"{100 * x:.1f}%"
    s = summary["sets"]["confirmation"]
    old, new = s["reference"], s["v2_final"]
    low, high = old["cost_per_contract"]
    kinds = [f"{quotes['caught'][k]:,} of {quotes['damaged'][k]:,} {label}" for k, label in
             (("number", "changed numbers"), ("negation", "removed negations"))]
    return "\n".join([
        f"- **Accuracy up from {pct(old['accuracy'])} to {pct(new['accuracy'])}** against the "
        "contract auditor from my internship (its first step), on the same contracts.",
        f"- **About one fifth of the cost, with the same model:** "
        f"${new['cost_per_contract']:.4f} per contract, down from about ${mean((low, high)):.3f}.",
        f"- **A quote check without a model caught {100 * min(quotes['caught_share'].values()):.0f}% "
        f"of damaged quotes:** {kinds[0]} and {kinds[1]}. This was measured on a separate set of "
        "100 contracts."])


def render_result(summary):
    """The small confirmation table in the README."""
    pct = lambda x: f"{100 * x:.1f}%"
    pts = lambda x: f"{100 * x:+.1f}"
    s = summary["sets"]["confirmation"]
    old, new = s["reference"], s["v2_final"]
    lines = ["| | Earlier auditor | v2 | Difference (95% interval) |", "|---|---|---|---|"]
    for key, label in (("accuracy", "Accuracy"), ("f1", "Violation F1"),
                       ("precision", "Violation precision"), ("recall", "Violation recall")):
        d, low, high = s["difference"][key]
        note = ", no clear difference" if low <= 0 <= high else ""
        lines.append(f"| {label} | {pct(old[key])} | {pct(new[key])} | "
                     f"{pts(d)} points ({pts(low)} to {pts(high)}){note} |")
    low, high = old["cost_per_contract"]
    cut = sorted(1 - r for r in s["cost_ratio"])
    lines.append(f"| Cost per contract | ${low:.4f} to ${high:.4f} | "
                 f"${new['cost_per_contract']:.4f} | {100 * cut[0]:.0f}% to {100 * cut[1]:.0f}% lower |")
    return "\n".join(lines)


def render_cost(summary):
    """Why v2 costs less than the auditor."""
    s = summary["sets"]["confirmation"]
    old, new = (s[k]["output_tokens_mean"] for k in ("reference", "v2_final"))
    low, high = sorted(s["share_of_gap_from_output"])
    p = PRICES[freeze.MODEL]
    return (f"An output token costs {p['output'] / p['cached']:.0f} times as much as a cached input "
            f"token, so v2 asks only for a verdict and a quote, with no written explanation. It uses "
            f"{new:,.0f} output tokens per check, against {old:,.0f} for the auditor. This is about "
            f"{100 * low:.0f}% to {100 * high:.0f}% of the saving.")


def render_guide(r):
    """Final v2 against the simple prompt, in one sentence."""
    d, low, high = r["difference"]["accuracy"]
    f1 = reading(*r["difference"]["f1"][1:])
    return (f"On the {r['contracts']} unseen contracts, v2 has {100 * d:.1f} points more accuracy "
            f"than the simplest prompt ({100 * low:+.1f} to {100 * high:+.1f}), at about the same "
            f"cost. Violation F1 shows {f1}.")


EXAMPLE = ("confirmation_run1", (501, "nda-20"), "Receiving Party may retain some Confidential "
           "Information even after the return or destruction of Confidential Information.")


def render_example():
    """One real answer, copied from a saved run."""
    name, key, rule = EXAMPLE
    row = read_rows(RUNS / f"{name}.jsonl")[key]
    quote = " ".join(row["quote"].split())
    return (f"> **Rule:** The contract should state that: {rule}\n>\n"
            f"> **Verdict:** `{row['verdict']}`\n>\n> **Quote:** \"{quote}\"")


def render_steps(reports):
    """One row per experiment on the comparison set."""
    pts = lambda x: f"{100 * x:+.1f}"
    names = {"e2_vs_e1": ("E2: decision guide per rule", "E1"),
             "e3_vs_e2": ("E3: labeled examples", "E2"),
             "e4_vs_e2": ("E4: majority vote of 3 runs", "E2, single run"),
             "e5_vs_e4": ("E5: stronger model where the runs disagree", "E4"),
             "e6_quotes": ("E6: quote check without a model", "E2")}
    lines = ["| Change | Compared with | Violation F1, points (95% interval) | Decision |",
             "|---|---|---|---|"]
    for key, (label, other) in names.items():
        r = reports[key]
        lines.append(f"| {label} | {other} | {pts(r['gain'])} ({pts(r['low'])} to {pts(r['high'])}) | "
                     f"{'kept' if r['keep'] else 'dropped'} |")
    return "\n".join(lines)


def render_quotes(r):
    pct = lambda x: f"{100 * x:.1f}%"
    passed = lambda name: "pass" if r["checks"][name] else "fail"
    lines = [f"Set: {r['set']}. Runs: {', '.join(r['runs_checked'])}. "
             f"Decision: **{'keep' if r['keep'] else 'drop'}**.", "",
             "| Check | Result | |", "|---|---|---|"]
    for kind, label in (("number", "changed number"), ("negation", "removed negation")):
        lines.append(f"| Caught, {label} | {r['caught'][kind]} of {r['damaged'][kind]} "
                     f"({pct(r['caught_share'][kind])}) | {passed('catch')} |")
    return "\n".join(lines + [
        f"| Correct answers sent to review | {r['correct_flagged']} of {r['correct_with_quote']} "
        f"({pct(r['flagged_share'])}) | {passed('false_flags')} |",
        f"| Violation F1, points | {100 * r['gain']:+.1f} | {passed('f1_loss')} |"])


def cmd_compare(args):
    """Compare two sets of saved runs and apply the rule for keeping a change."""
    sets = data.contract_sets()
    gold = data.load_gold(data.load_dataset(), sets[args.set], sets, data.read_json("gates.json"))
    new, old = ([{k: r["verdict"] for k, r in load_run(n, gold).items()}
                 for n in names] for names in (args.new, args.old))
    result = compare(gold, new, old)
    checks = keep_checks(result)
    report = {"set": args.set, "new": args.new, "old": args.old, **result,
              "checks": checks, "keep": all(checks.values())}
    (RUNS / f"{args.out}.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


def render_compare(r):
    pts = lambda x: f"{100 * x:+.1f}"
    passed = lambda name: "pass" if r["checks"][name] else "fail"
    return "\n".join([
        f"Set: {r['set']}. New: {', '.join(r['new'])}. Old: {', '.join(r['old'])}. "
        f"Decision: **{'keep' if r['keep'] else 'drop'}**.", "",
        "| Check | Result | |", "|---|---|---|",
        f"| Violation F1, points | {pts(r['gain'])} (95% interval {pts(r['low'])} to "
        f"{pts(r['high'])}) | {passed('f1_gain')} |",
        f"| Bootstrap samples with a gain | {100 * r['share_positive']:.1f}% | "
        f"{passed('bootstrap')} |",
        f"| Violation recall, points | {pts(r['change']['recall'])} | {passed('recall')} |",
        f"| Accuracy, points | {pts(r['change']['accuracy'])} | {passed('accuracy')} |",
        f"| Violation precision, points | {pts(r['change']['precision'])} | not a check |"])


def render(report):
    """Turn a score or compare file into Markdown tables."""
    if report.get("kind") == "summary":
        return render_summary(report)
    if report.get("kind") == "versions":
        return render_versions(report)
    if report.get("kind") == "quotes":
        return render_quotes(report)
    if "checks" in report:
        return render_compare(report)
    pct = lambda x: f"{100 * x:.1f}%"
    low, high = report["f1_interval"]
    lines = [f"Set: {report['set']}, {report['contracts']} contracts. "
             f"Mean violation F1: **{pct(report['mean']['f1'])}** "
             f"(95% interval {pct(low)} to {pct(high)})."]
    if report.get("final"):
        lines[0] += " With the quote check."
    if "changed_between_runs" in report:
        lines[0] += f" Verdicts that changed between runs: {pct(report['changed_between_runs'])}."
    lines += ["", "| Run | F1 | Precision | Recall | Accuracy | Errors | Cost | Cost per check |",
              "|---|---|---|---|---|---|---|---|"]
    for name, r in report["runs"].items():
        lines.append(f"| {name} | {pct(r['f1'])} | {pct(r['precision'])} | {pct(r['recall'])} | "
                     f"{pct(r['accuracy'])} | {r['errors']} | ${r['cost']:.3f} | "
                     f"${r['cost_per_check']:.5f} |")
    runs = [r["by_rule"] for r in report["runs"].values()]
    lines += ["", "| Rule | Violations | Missed, per run | False alarms, per run | Accuracy |",
              "|---|---|---|---|---|"]
    for rule, first in runs[0].items():
        lines.append(f"| {rule} | {first['tp'] + first['fn']} | "
                     f"{', '.join(str(r[rule]['fn']) for r in runs)} | "
                     f"{', '.join(str(r[rule]['fp']) for r in runs)} | "
                     f"{pct(mean(r[rule]['accuracy'] for r in runs))} |")
    return "\n".join(lines)


def cmd_log(args):
    """Refill every <!-- name --> ... <!-- end --> block in the log and README from runs/name.json.

    "rules:name" gives the table per rule, and "steps" gives the table of all experiments.
    "headline", "result", "cost", "guide" and "example" are the parts of the README.
    """
    load = lambda name: json.loads((RUNS / f"{name}.json").read_text())

    def fill(match):
        name = match[1]
        if name == "steps":
            text = render_steps({n: load(n) for n in (
                "e2_vs_e1", "e3_vs_e2", "e4_vs_e2", "e5_vs_e4", "e6_quotes")})
        elif name == "headline":
            text = render_headline(load("reference_summary"), load("e6_quotes"))
        elif name == "result":
            text = render_result(load("reference_summary"))
        elif name == "cost":
            text = render_cost(load("reference_summary"))
        elif name == "guide":
            text = render_guide(load("confirmation_v2_vs_e1"))
        elif name == "example":
            text = render_example()
        elif name.startswith("rules:"):
            text = render_rules(load(name.removeprefix("rules:")))
        else:
            text = render(load(name))
        return f"<!-- {name} -->\n{text}\n<!-- end -->"

    for file in ("EXPERIMENT_LOG.md", "README.md"):
        path = data.ROOT / file
        path.write_text(re.sub(r"<!-- ([\w:]+) -->\n.*?<!-- end -->", fill, path.read_text(),
                               flags=re.S))


def main():
    parser = argparse.ArgumentParser(prog="checker")
    sub = parser.add_subparsers(required=True)
    p = sub.add_parser("check", help="check your own contract, from a plain text file")
    p.add_argument("file")
    p.add_argument("--json", action="store_true", help="print the answers as JSON")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("split", help="create the development split once")
    p.set_defaults(func=cmd_split)
    p = sub.add_parser("run", help="run a prompt over a set of contracts")
    p.add_argument("name")
    p.add_argument("--step", required=True)
    p.add_argument("--set", required=True)
    p.add_argument("--prompt", default="simple")
    p.add_argument("--model", default="gpt-6-luna")
    p.add_argument("--workers", type=int, default=20)
    p.add_argument("--limit", type=int, help="use only the first N contracts")
    p.add_argument("--rules", nargs="+")
    p.add_argument("--split-in", help="only the checks where this vote file has no full agreement")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("score", help="score saved runs against the labels")
    p.add_argument("names", nargs="+")
    p.add_argument("--set", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--final", action="store_true", help="apply the quote check first")
    p.set_defaults(func=cmd_score)
    p = sub.add_parser("freeze", help="freeze the final version once")
    p.set_defaults(func=cmd_freeze)
    p = sub.add_parser("vote", help="join saved runs by majority vote")
    p.add_argument("runs", nargs="+")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_vote)
    p = sub.add_parser("escalate", help="use the strong model where the runs disagreed")
    p.add_argument("vote")
    p.add_argument("strong")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_escalate)
    p = sub.add_parser("quotes", help="check the quotes of saved runs")
    p.add_argument("runs", nargs="+")
    p.add_argument("--set", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_quotes)
    p = sub.add_parser("compare", help="compare runs and apply the rule for keeping a change")
    p.add_argument("--new", nargs="+", required=True)
    p.add_argument("--old", nargs="+", required=True)
    p.add_argument("--set", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_compare)
    p = sub.add_parser("versions", help="compare final v2 with E1")
    p.add_argument("--v2", nargs="+", required=True)
    p.add_argument("--e1", nargs="+", required=True)
    p.add_argument("--set", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_versions)
    p = sub.add_parser("summary", help="save the public totals of the private reference")
    p.set_defaults(func=cmd_summary)
    p = sub.add_parser("gate", help="compare the final v2 with a private reference file")
    p.add_argument("runs", nargs="+")
    p.add_argument("--reference", required=True)
    p.add_argument("--set", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_gate)
    p = sub.add_parser("log", help="fill the tables in the log and README from score files")
    p.set_defaults(func=cmd_log)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

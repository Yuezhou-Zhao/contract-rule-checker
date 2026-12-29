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
from .report import fill_block, render_check
from .score import compare, f1_interval, keep_checks, score, score_by_rule

RUNS = data.ROOT / "runs"
ANSWERS, SCORES = RUNS / "answers", RUNS / "scores"
# These steps have their limits here, because client.py is frozen.
LIMITS = {**STEP_LIMITS, "e1_confirmation": 1.00, "check": 1.00}


def cmd_split(args):
    parts, comparison = data.make_dev_split()
    print({k: len(v) for k, v in parts.items()}, "comparison:", len(comparison["contract_ids"]))


def cmd_freeze(args):
    freeze.write()
    print((data.ROOT / freeze.PATH).read_text())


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


def cmd_check(args):
    """Check a contract from a plain text file."""
    import openai
    try:
        text = Path(args.file).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SystemExit(f"File not found: {args.file}")
    except (OSError, UnicodeDecodeError):
        raise SystemExit(f"Cannot read this as a plain text file: {args.file}")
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
        data.check_examples(json.loads(raw), dataset, sets, data.read_json("records/gates.json"))
    ledger = Ledger(RUNS / "ledger.sqlite", step_limits=LIMITS)
    api = openai.OpenAI(max_retries=0, timeout=180)  # ask() does the retries, so all are counted
    ids = sets[args.set][: args.limit]
    path = ANSWERS / f"{args.name}.jsonl"
    only = disagreements(read_rows(ANSWERS / f"{args.split_in}.jsonl")) if args.split_in else None
    rows = run(api, ledger, args.step, args.model, args.prompt, dataset, ids, path,
               args.workers, args.rules, only)
    errors = sum(r["verdict"] == "error" for r in rows.values())
    print(f"{path.name}: {len(rows)} rows, {errors} errors. Ledger: {ledger.spent()}")


def load_run(name, gold):
    """Return the saved rows of a run. A run that stopped early cannot be scored."""
    rows = read_rows(ANSWERS / f"{name}.jsonl")
    missing = len(gold.keys() - rows.keys())
    if missing:
        raise SystemExit(f"{name} is not complete: {missing} checks are missing. Resume it first.")
    return rows


def cmd_score(args):
    """Score saved runs and write the result to runs/scores/<out>.json."""
    freeze.check(args.set)
    sets, dataset = data.contract_sets(), data.load_dataset()
    gold = data.load_gold(dataset, sets[args.set], sets, data.read_json("records/gates.json"))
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
    (SCORES / f"{args.out}.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "runs"}, indent=1))


def cmd_vote(args):
    """Join saved runs by majority vote. No API calls."""
    runs = [read_rows(ANSWERS / f"{n}.jsonl") for n in args.runs]
    if any(r.keys() != runs[0].keys() for r in runs) or not runs[0]:
        raise SystemExit("The runs do not cover the same checks.")
    rows = [vote([r[k] for r in runs]) for k in sorted(runs[0])]
    (ANSWERS / f"{args.out}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    split = sum(len(set(r["votes"])) > 1 for r in rows)
    review = sum(r["verdict"] == "needs_review" for r in rows)
    print(f"{len(rows)} checks, {split} without full agreement, {review} sent to review")


def cmd_escalate(args):
    """Put the stronger model's answers into a vote file. No API calls."""
    rows = escalate(read_rows(ANSWERS / f"{args.vote}.jsonl"), read_rows(ANSWERS / f"{args.strong}.jsonl"))
    (ANSWERS / f"{args.out}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(f"{len(rows)} checks, {sum('decided_by' in r for r in rows)} decided by the strong model")


def cmd_quotes(args):
    """Check the quotes of saved runs, and send answers with a bad quote to review.

    It also damages every good quote (a changed number or a removed negation) and counts how
    many of these the check catches.
    """
    sets, dataset = data.contract_sets(), data.load_dataset()
    gold = data.load_gold(dataset, sets[args.set], sets, data.read_json("records/gates.json"))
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
    (SCORES / f"{args.out}.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


def cmd_gate(args):
    """Compare the final v2 with a private reference file, with the same scoring code.

    The result goes to private/, which is not in git.
    """
    freeze.check(args.set)
    gates = data.read_json("records/gates.json")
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
    gold = data.load_gold(dataset, sets[args.set], sets, data.read_json("records/gates.json"))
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
    (SCORES / f"{args.out}.json").write_text(json.dumps(report, indent=1) + "\n")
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
        gold = data.load_gold(dataset, sets[set_name], sets, data.read_json("records/gates.json"))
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
    (SCORES / "reference_summary.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


def cmd_compare(args):
    """Compare two sets of saved runs and apply the rule for keeping a change."""
    sets = data.contract_sets()
    gold = data.load_gold(data.load_dataset(), sets[args.set], sets, data.read_json("records/gates.json"))
    new, old = ([{k: r["verdict"] for k, r in load_run(n, gold).items()}
                 for n in names] for names in (args.new, args.old))
    result = compare(gold, new, old)
    checks = keep_checks(result)
    report = {"set": args.set, "new": args.new, "old": args.old, **result,
              "checks": checks, "keep": all(checks.values())}
    (SCORES / f"{args.out}.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


def cmd_log(args):
    """Refill the tables in the log and README from the saved score files."""
    for file in ("EXPERIMENT_LOG.md", "README.md"):
        path = data.ROOT / file
        path.write_text(re.sub(r"<!-- ([\w:]+) -->\n.*?<!-- end -->", fill_block, path.read_text(),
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

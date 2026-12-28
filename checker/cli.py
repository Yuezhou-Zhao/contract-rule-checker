"""Command line: split, run, score, log."""
import argparse
import json
import re
from collections import Counter
from statistics import mean

from . import data, freeze
from .client import STEP_LIMITS, Ledger, cost_of
from .pipeline import disagreements, escalate, read_rows, run, vote
from .quotes import Contract, check_answer, check_quote, damage, with_quote_check
from .score import compare, f1_interval, keep_checks, score, score_by_rule

RUNS = data.ROOT / "runs"
# The extra E1 run has its own limit here, because client.py is frozen.
LIMITS = {**STEP_LIMITS, "e1_confirmation": 1.00}


def cmd_split(args):
    parts, comparison = data.make_dev_split()
    print({k: len(v) for k, v in parts.items()}, "comparison:", len(comparison["contract_ids"]))


def cmd_freeze(args):
    freeze.write()
    print((data.ROOT / "freeze.json").read_text())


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
    """Refill every <!-- name --> ... <!-- end --> block in EXPERIMENT_LOG.md from runs/name.json."""
    path = data.ROOT / "EXPERIMENT_LOG.md"

    def fill(match):
        report = json.loads((RUNS / f"{match[1]}.json").read_text())
        return f"<!-- {match[1]} -->\n{render(report)}\n<!-- end -->"

    path.write_text(re.sub(r"<!-- (\w+) -->\n.*?<!-- end -->", fill, path.read_text(), flags=re.S))


def main():
    parser = argparse.ArgumentParser(prog="checker")
    sub = parser.add_subparsers(required=True)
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
    p = sub.add_parser("gate", help="compare the final v2 with a private reference file")
    p.add_argument("runs", nargs="+")
    p.add_argument("--reference", required=True)
    p.add_argument("--set", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_gate)
    p = sub.add_parser("log", help="fill the tables in EXPERIMENT_LOG.md from score files")
    p.set_defaults(func=cmd_log)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

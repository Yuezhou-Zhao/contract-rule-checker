"""Command line: split, run, score."""
import argparse
import json
from statistics import mean

from . import data
from .client import Ledger
from .pipeline import read_rows, run
from .score import f1_interval, score, score_by_rule

RUNS = data.ROOT / "runs"


def cmd_split(args):
    parts, comparison = data.make_dev_split()
    print({k: len(v) for k, v in parts.items()}, "comparison:", len(comparison["contract_ids"]))


def cmd_run(args):
    import openai
    ledger = Ledger(RUNS / "ledger.sqlite")
    api = openai.OpenAI(max_retries=0, timeout=180)  # ask() does the retries, so all are counted
    ids = data.contract_sets()[args.set][: args.limit]
    path = RUNS / f"{args.name}.jsonl"
    rows = run(api, ledger, args.step, args.model, args.prompt, data.load_dataset(), ids, path,
               args.workers, args.rules)
    errors = sum(r["verdict"] == "error" for r in rows.values())
    print(f"{path.name}: {len(rows)} rows, {errors} errors. Ledger: {ledger.spent()}")


def cmd_score(args):
    """Score saved runs and write the result to runs/<out>.json."""
    sets = data.contract_sets()
    gold = data.load_gold(data.load_dataset(), sets[args.set], sets, data.read_json("gates.json"))
    runs, report = [], {"set": args.set, "contracts": len(sets[args.set]), "runs": {}}
    for name in args.names:
        rows = read_rows(RUNS / f"{name}.jsonl")
        runs.append({k: r["verdict"] for k, r in rows.items()})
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
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("score", help="score saved runs against the labels")
    p.add_argument("names", nargs="+")
    p.add_argument("--set", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_score)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

"""Score any set of verdicts. The scorer never knows which system made them."""
import random
from collections import Counter, defaultdict
from statistics import mean

# The rule for keeping a change, set before any result. Values are shares, not points.
MIN_GAIN, MIN_SHARE, MAX_RECALL_DROP, MAX_ACCURACY_DROP = 0.02, 0.90, 0.02, 0.01
FIELDS = ("tp", "fp", "fn", "reviewed", "correct", "errors", "pairs")


def count(gold, verdicts):
    """Return counts per contract. A missing row is an error."""
    counts = defaultdict(Counter)
    for (contract, rule), label in gold.items():
        verdict = verdicts.get((contract, rule), "error")
        c = counts[contract]
        c["pairs"] += 1
        c["correct"] += verdict == label
        c["errors"] += verdict == "error"
        if label == "violation":
            c["tp" if verdict == "violation" else "fn"] += 1
            c["reviewed"] += verdict == "needs_review"
        elif verdict == "violation":
            c["fp"] += 1
    return counts


def ratio(a, b):
    return a / b if b else 0.0


def metrics(counts, contracts=None):
    t = Counter()
    for c in contracts if contracts is not None else counts:
        t.update(counts[c])
    return {
        "f1": ratio(2 * t["tp"], 2 * t["tp"] + t["fp"] + t["fn"]),
        "precision": ratio(t["tp"], t["tp"] + t["fp"]),
        "recall": ratio(t["tp"], t["tp"] + t["fn"]),
        "recall_with_review": ratio(t["tp"] + t["reviewed"], t["tp"] + t["fn"]),
        "accuracy": ratio(t["correct"], t["pairs"]),
        **{k: t[k] for k in FIELDS},
    }


def score(gold, verdicts):
    return metrics(count(gold, verdicts))


def score_by_rule(gold, verdicts):
    out = {}
    for rule in sorted({r for _, r in gold}, key=lambda r: int(r.split("-")[1])):
        out[rule] = score({k: v for k, v in gold.items() if k[1] == rule}, verdicts)
    return out


def interval(values):
    values = sorted(values)
    return values[int(0.025 * len(values))], values[int(0.975 * len(values)) - 1]


def compare(gold, new_runs, old_runs, samples=10_000, seed=0):
    """Paired difference in violation F1 (new - old), averaged over runs.

    The bootstrap draws whole contracts, and uses the same draw for both sides.
    """
    new, old = ([count(gold, v) for v in runs] for runs in (new_runs, old_runs))
    contracts = sorted({c for c, _ in gold})

    def gain(sample):
        return (mean(metrics(r, sample)["f1"] for r in new)
                - mean(metrics(r, sample)["f1"] for r in old))

    rng = random.Random(seed)
    draws = [gain(rng.choices(contracts, k=len(contracts))) for _ in range(samples)]
    low, high = interval(draws)
    change = {k: mean(metrics(r)[k] for r in new) - mean(metrics(r)[k] for r in old)
              for k in ("precision", "recall", "accuracy")}
    return {"gain": gain(contracts), "low": low, "high": high,
            "share_positive": sum(d > 0 for d in draws) / samples, "change": change}


def keep_checks(result):
    """Check each part of the rule. A change is kept only if every value is true."""
    slack = 1e-9  # so that a value exactly at the limit passes
    return {
        "f1_gain": result["gain"] >= MIN_GAIN - slack,
        "bootstrap": result["share_positive"] >= MIN_SHARE,
        "recall": result["change"]["recall"] >= -MAX_RECALL_DROP - slack,
        "accuracy": result["change"]["accuracy"] >= -MAX_ACCURACY_DROP - slack,
    }


def f1_interval(gold, runs, samples=10_000, seed=0):
    counts = [count(gold, v) for v in runs]
    contracts = sorted({c for c, _ in gold})
    rng = random.Random(seed)
    return interval([mean(metrics(r, s)["f1"] for r in counts)
                     for s in (rng.choices(contracts, k=len(contracts)) for _ in range(samples))])

"""Turn saved results into text: the output of `check`, and the tables in the log and README."""
import json
import textwrap
from statistics import mean

from . import data, freeze
from .client import PRICES

RUNS = data.ROOT / "runs"
WIDTH = 88  # longest line in the output of `check`
AUDITOR_URL = "https://github.com/Yuezhou-Zhao/document-compliance-auditor"


def render_check(rows):
    lines = []
    for r in rows:
        lines.append(f"{r['verdict']:<14} {r['rule']}{'  [needs review]' if r['review'] else ''}")
        if r["quote"]:
            lines += textwrap.wrap(" ".join(r["quote"].split()), WIDTH, break_long_words=False,
                                   break_on_hyphens=False, initial_indent=" " * 15 + "> ",
                                   subsequent_indent=" " * 17)
    return "\n".join(lines + ["", f"{len(rows)} rules, {sum(r['review'] for r in rows)} for "
                              f"review, ${sum(r['cost'] for r in rows):.4f}"])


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
        f"[contract auditor from my internship]({AUDITOR_URL}) (its first step), on the same contracts.",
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
    lines = ["| | Earlier auditor | This tool | Difference (95% interval) |", "|---|---|---|---|"]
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
            f"token, so this tool asks only for a verdict and a quote, with no written explanation. It uses "
            f"{new:,.0f} output tokens per check, against {old:,.0f} for the auditor. This is about "
            f"{100 * low:.0f}% to {100 * high:.0f}% of the saving.")


def render_guide(r):
    """Final v2 against the simple prompt, in one sentence."""
    d, low, high = r["difference"]["accuracy"]
    f1 = reading(*r["difference"]["f1"][1:])
    return (f"On the {r['contracts']} unseen contracts, this tool has {100 * d:.1f} points more accuracy "
            f"than the simplest prompt ({100 * low:+.1f} to {100 * high:+.1f}), at about the same "
            f"cost. Violation F1 shows {f1}.")


EXAMPLE_RULES = ("nda-4", "nda-11", "nda-16", "nda-17", "nda-19")


def render_example():
    """Part of a real `check` output, from the answers saved in runs/answers/check_sample.json."""
    rows = json.loads((RUNS / "answers" / "check_sample.json").read_text())
    total = render_check(rows).splitlines()[-1]
    shown = render_check([r for r in rows if r["rule_id"] in EXAMPLE_RULES]).splitlines()[:-1]
    return "\n".join(["```text", *shown, total, "```"])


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


def fill_block(match):
    """Return one <!-- name --> ... <!-- end --> block, filled from runs/scores/name.json.

    "rules:name" gives the table per rule, and "steps" gives the table of all experiments.
    "headline", "result", "cost", "guide" and "example" are the parts of the README.
    """
    name = match[1]
    load = lambda name: json.loads((RUNS / "scores" / f"{name}.json").read_text())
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

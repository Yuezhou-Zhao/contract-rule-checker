"""Prompts. The contract comes first so that the 17 rule checks can share the cache."""
import hashlib
import json
from pathlib import Path

VERDICTS = ("compliant", "violation", "not_mentioned")

CONTRACT = "Here is a contract.\n\n<contract>\n{text}\n</contract>\n\n"

SIMPLE = """Compare the contract with this statement:
The contract should state that: {hypothesis}

Choose one verdict:
- compliant: the contract supports the statement, directly or by clear implication.
- violation: the contract clearly says the opposite. A broad definition or a missing permission is not enough.
- not_mentioned: the contract is silent.

Notes:
- "Not without the other party's consent" counts as not allowed.
- Permission to use information for the agreed purpose is not a grant of rights.

Also copy the one passage that best supports your verdict, word for word. Use an empty quote for not_mentioned."""

ANSWER_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "rule_check",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "verdict": {"type": "string", "enum": list(VERDICTS)},
                "quote": {"type": "string"},
            },
            "required": ["verdict", "quote"],
            "additionalProperties": False,
        },
    },
}

GUIDED = SIMPLE + "\n\nDecision guide for this statement:\n{guide}"

EXAMPLES = GUIDED + "\n\nLabeled passages from other contracts (not from this contract):\n{examples}"

# Each prompt: its text, and the guide file it uses.
PROMPTS = {"simple": SIMPLE, "guide_v1": GUIDED, "guide_v2": GUIDED, "examples": EXAMPLES}
GUIDE_FILES = {"guide_v1": "guide_v1.json", "guide_v2": "guide_v2.json",
               "examples": "guide_v2.json"}
RULES = Path(__file__).resolve().parent.parent / "rules"


def guide_text(name):
    """Return the raw guide file of a prompt, or "" if the prompt has no guide."""
    return (RULES / GUIDE_FILES[name]).read_text() if name in GUIDE_FILES else ""


def examples_text(name):
    """Return the raw examples file, or "" if the prompt has no examples."""
    return (RULES / "examples.json").read_text() if "{examples}" in PROMPTS[name] else ""


def format_examples(items):
    return "\n".join(f'- "{e["passage"]}"\n  Verdict: {e["label"]}' for e in items)


def build_prompt(name, text, rule_id, hypothesis):
    """Return (contract part, question part)."""
    raw = guide_text(name)
    guide = json.loads(raw)[rule_id] if raw else ""
    raw = examples_text(name)
    examples = format_examples(json.loads(raw)[rule_id]) if raw else ""
    return CONTRACT.format(text=text), PROMPTS[name].format(
        hypothesis=hypothesis, guide=guide, examples=examples)


def prompt_hash(name):
    source = CONTRACT + PROMPTS[name] + repr(ANSWER_FORMAT) + guide_text(name) + examples_text(name)
    return hashlib.sha256(source.encode()).hexdigest()[:12]

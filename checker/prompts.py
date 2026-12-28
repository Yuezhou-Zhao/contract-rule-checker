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

PROMPTS = {"simple": SIMPLE, "guide_v1": GUIDED, "guide_v2": GUIDED}
RULES = Path(__file__).resolve().parent.parent / "rules"


def guide_text(name):
    """Return the raw guide file of a prompt, or "" if the prompt has no guide."""
    return (RULES / f"{name}.json").read_text() if "{guide}" in PROMPTS[name] else ""


def build_prompt(name, text, rule_id, hypothesis):
    """Return (contract part, question part)."""
    raw = guide_text(name)
    guide = json.loads(raw)[rule_id] if raw else ""
    return CONTRACT.format(text=text), PROMPTS[name].format(hypothesis=hypothesis, guide=guide)


def prompt_hash(name):
    source = CONTRACT + PROMPTS[name] + repr(ANSWER_FORMAT) + guide_text(name)
    return hashlib.sha256(source.encode()).hexdigest()[:12]

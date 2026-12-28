"""Prompts. The contract comes first so that the 17 rule checks can share the cache."""
import hashlib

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

PROMPTS = {"simple": SIMPLE}


def build_prompt(name, text, hypothesis):
    """Return (contract part, question part)."""
    return CONTRACT.format(text=text), PROMPTS[name].format(hypothesis=hypothesis)


def prompt_hash(name):
    source = CONTRACT + PROMPTS[name] + repr(ANSWER_FORMAT)
    return hashlib.sha256(source.encode()).hexdigest()[:12]

"""Model calls with a hard budget. Every parallel worker and process shares one ledger."""
import json
import random
import sqlite3
import time
from contextlib import closing

import httpx2
import openai

from .prompts import ANSWER_FORMAT, VERDICTS

TOTAL_LIMIT = 29.00
STEP_LIMITS = {
    "e1": 3.60, "e2": 4.30, "e3": 3.80, "e4": 1.40, "e5": 2.80,
    "confirmation": 5.40, "holdout": 7.70,
}
# Dollars per million tokens, from the OpenAI pricing page on 2026-12-28.
PRICES = {
    "gpt-6-luna": {"input": 0.10, "write": 0.125, "cached": 0.01, "output": 0.50},
    "gpt-6.1-terra": {"input": 1.00, "write": 1.25, "cached": 0.05, "output": 5.00},
}
MAX_OUTPUT_TOKENS = 8000
REASONING_EFFORT = "medium"
MAX_ATTEMPTS = 8


class BudgetExceeded(Exception):
    pass


def cost_of(model, input_tokens, cached_tokens, write_tokens, output_tokens):
    p = PRICES[model]
    fresh = input_tokens - cached_tokens - write_tokens
    return (fresh * p["input"] + write_tokens * p["write"] + cached_tokens * p["cached"]
            + output_tokens * p["output"]) / 1e6


class Ledger:
    """Reserve the worst case before a call, then replace it with the real cost."""

    def __init__(self, path, total_limit=TOTAL_LIMIT, step_limits=STEP_LIMITS):
        self.path, self.total_limit, self.step_limits = path, total_limit, step_limits
        with closing(self._open()) as db:
            db.execute("CREATE TABLE IF NOT EXISTS calls"
                       "(id INTEGER PRIMARY KEY, step TEXT, cost REAL, settled INTEGER)")

    def _open(self):
        return sqlite3.connect(self.path, timeout=60, isolation_level=None)

    def reserve(self, step, amount):
        with closing(self._open()) as db:
            db.execute("BEGIN IMMEDIATE")
            total = db.execute("SELECT COALESCE(SUM(cost), 0) FROM calls").fetchone()[0]
            used = db.execute(
                "SELECT COALESCE(SUM(cost), 0) FROM calls WHERE step = ?", (step,)).fetchone()[0]
            if total + amount > self.total_limit or used + amount > self.step_limits[step]:
                db.execute("ROLLBACK")
                raise BudgetExceeded(f"{step}: used ${used:.4f}, total ${total:.4f}")
            call_id = db.execute(
                "INSERT INTO calls(step, cost, settled) VALUES (?, ?, 0)", (step, amount)).lastrowid
            db.execute("COMMIT")
            return call_id

    def settle(self, call_id, cost):
        with closing(self._open()) as db:
            db.execute("UPDATE calls SET cost = ?, settled = 1 WHERE id = ?", (cost, call_id))

    def spent(self):
        with closing(self._open()) as db:
            return dict(db.execute("SELECT step, SUM(cost) FROM calls GROUP BY step"))


def parse_answer(content):
    """Return (verdict, quote), or raise ValueError."""
    data = json.loads(content or "")
    if not isinstance(data, dict) or data.get("verdict") not in VERDICTS:
        raise ValueError("bad verdict")
    return data["verdict"], str(data.get("quote", ""))


def never_sent(error):
    """True if the connection was never opened, so the call cannot be billed."""
    return isinstance(error.__cause__, (httpx2.ConnectError, httpx2.ConnectTimeout,
                                        httpx2.PoolTimeout))


def build_messages(contract, question):
    """Put a cache breakpoint after the contract, so all questions about it share the cache."""
    return [{"role": "user", "content": [
        {"type": "text", "text": contract, "prompt_cache_breakpoint": {"mode": "explicit"}},
        {"type": "text", "text": question}]}]


def is_flagged(error):
    """True if the provider refused this prompt. It is saved as an error and not asked again."""
    return isinstance(error, openai.BadRequestError) and (
        getattr(error, "code", None) == "invalid_prompt" or "usage policy" in str(error))


def is_retryable(error):
    if isinstance(error, openai.APIConnectionError):  # includes timeouts
        return True
    if isinstance(error, openai.RateLimitError):
        return getattr(error, "code", None) != "insufficient_quota"
    return isinstance(error, openai.InternalServerError)


def ask(api, ledger, step, model, contract, question, sleep=time.sleep):
    """Ask one question. Returns the fields to save. A bad answer is asked once more."""
    out = {"verdict": "error", "quote": "", "model": None, "n_calls": 0, "input_tokens": 0,
           "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0, "cost": 0.0, "latency": 0.0, "retries": [],
           "error": None}
    # A token covers at least 2 characters here, so this is above the real input size.
    size = (len(contract) + len(question)) // 2 + 500
    worst = cost_of(model, size, 0, size, MAX_OUTPUT_TOKENS)
    for attempt in range(MAX_ATTEMPTS):
        call_id = ledger.reserve(step, worst)
        start = time.monotonic()
        try:
            reply = api.chat.completions.create(
                model=model, messages=build_messages(contract, question),
                reasoning_effort=REASONING_EFFORT, max_completion_tokens=MAX_OUTPUT_TOKENS,
                response_format=ANSWER_FORMAT,
                extra_body={"prompt_cache_options": {"mode": "explicit"}})
        except openai.OpenAIError as error:
            # A lost connection may still be billed, so its reservation stays in the ledger.
            if not isinstance(error, openai.APIConnectionError) or never_sent(error):
                ledger.settle(call_id, 0.0)
            out["error"] = type(error).__name__
            if is_flagged(error):
                out["error"] = "flagged"
                return out
            if not is_retryable(error):
                if isinstance(error, openai.APIStatusError):
                    raise  # a bad request or key fails for every call, so stop the run
                return out
            cause = type(error.__cause__).__name__ if error.__cause__ else ""
            out["retries"].append(f"{out['error']}:{cause}")
            if attempt < MAX_ATTEMPTS - 1:
                sleep(min(60, 2 ** attempt) * random.uniform(0.5, 1.5))
            continue
        usage = reply.usage
        details = usage.prompt_tokens_details
        cached = (details.cached_tokens or 0) if details else 0
        written = (getattr(details, "cache_write_tokens", 0) or 0) if details else 0
        cost = cost_of(model, usage.prompt_tokens, cached, written, usage.completion_tokens)
        ledger.settle(call_id, cost)
        out["latency"] += round(time.monotonic() - start, 3)
        out["n_calls"] += 1
        out["model"] = reply.model
        out["input_tokens"] += usage.prompt_tokens
        out["cached_tokens"] += cached
        out["cache_write_tokens"] += written
        out["output_tokens"] += usage.completion_tokens
        out["cost"] += cost
        try:
            out["verdict"], out["quote"] = parse_answer(reply.choices[0].message.content)
            out["error"] = None
            return out
        except ValueError:
            out["error"] = f"bad_answer:{reply.choices[0].finish_reason}"
            if out["n_calls"] == 2:
                return out
    return out

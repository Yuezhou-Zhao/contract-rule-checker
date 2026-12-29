"""Freeze the final version. After this, a changed file stops the confirmation and holdout runs."""
import hashlib
import json
import subprocess

from . import data
from .client import MAX_OUTPUT_TOKENS, REASONING_EFFORT
from .prompts import prompt_hash

FILES = ["checker/prompts.py", "checker/client.py", "checker/pipeline.py", "checker/quotes.py",
         "checker/score.py", "checker/data.py", "rules/guide_v2.json", "splits.json",
         "dev_split.json", "uv.lock"]
MODEL, PROMPT, RUNS = "gpt-6-luna", "guide_v2", 3
# E1 may also run on confirmation, for one comparison added after the confirmation result.
E1_PROMPT, E1_HASH = "simple", "74a40e6e708a"
PATH = "records/freeze.json"
LOCKED_SETS = ("confirmation", "holdout")


def current():
    return {
        "final_v2": "One run plus the quote check. Results are averaged over 3 runs.",
        "model": MODEL, "reasoning_effort": REASONING_EFFORT,
        "max_output_tokens": MAX_OUTPUT_TOKENS, "runs": RUNS,
        "prompt": PROMPT, "prompt_hash": prompt_hash(PROMPT),
        "files": {f: hashlib.sha256((data.ROOT / f).read_bytes()).hexdigest() for f in FILES},
    }


def write():
    """Save the freeze with the hash of the commit that holds the frozen files."""
    path = data.ROOT / PATH
    if path.exists():
        raise FileExistsError("freeze.json already exists and must not change")
    git = lambda *a: subprocess.run(["git", *a], cwd=data.ROOT, capture_output=True, text=True,
                                    check=True).stdout.strip()
    if git("status", "--porcelain"):
        raise RuntimeError("Commit all files before the freeze")
    path.write_text(json.dumps({"code_commit": git("rev-parse", "HEAD"), **current()}, indent=1) + "\n")


def check(set_name, model=None, prompt=None):
    """Stop if a locked set is used with anything other than the frozen version."""
    if set_name not in LOCKED_SETS:
        return
    path = data.ROOT / PATH
    if not path.exists():
        raise data.LockedSplit(f"{set_name} needs a frozen version.")
    saved, now = json.loads(path.read_text()), current()
    changed = [k for k in now if k != "files" and saved[k] != now[k]]
    changed += [f for f in FILES if saved["files"].get(f) != now["files"][f]]
    if changed:
        raise data.LockedSplit(f"Changed after the freeze: {', '.join(changed)}")
    if (set_name, model, prompt) == ("confirmation", MODEL, E1_PROMPT):
        if prompt_hash(E1_PROMPT) != E1_HASH:
            raise data.LockedSplit("The E1 prompt has changed.")
        return
    if model not in (None, saved["model"]) or prompt not in (None, saved["prompt"]):
        raise data.LockedSplit("Only the frozen model and prompt may run on this set.")

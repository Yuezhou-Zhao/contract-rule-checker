"""Run one prompt over a set of contracts and save every answer as a JSONL row."""
import json
import threading
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from .client import ask
from .prompts import build_prompt, prompt_hash


def read_rows(path):
    """Return {(contract_id, rule_id): row}. A later row replaces an earlier one."""
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return {(r["contract_id"], r["rule_id"]): r for r in rows}


def vote(rows):
    """Join the answers of several runs to one check. No majority means review."""
    votes = [r["verdict"] for r in rows]
    verdict, n = Counter(votes).most_common(1)[0]
    if n <= len(rows) / 2:
        verdict = "needs_review"
    out = {"contract_id": rows[0]["contract_id"], "rule_id": rows[0]["rule_id"],
           "verdict": verdict, "votes": votes, "model": rows[0]["model"],
           "quote": next((r["quote"] for r in rows if r["verdict"] == verdict), "")}
    for key in ("n_calls", "input_tokens", "cached_tokens", "output_tokens", "cost"):
        out[key] = sum(r[key] for r in rows)
    out["latency"] = max(r["latency"] for r in rows)  # the runs can go in parallel
    return out


def disagreements(voted):
    """Return the checks where the runs did not all agree."""
    return {k for k, r in voted.items() if len(set(r["votes"])) > 1}


def escalate(voted, strong):
    """Use the stronger model's answer where the runs disagreed, and the vote elsewhere."""
    out = []
    for key in sorted(voted):
        row = dict(voted[key])
        if key in disagreements({key: row}):
            s = strong[key]
            row.update(verdict=s["verdict"], quote=s["quote"], decided_by=s["requested_model"],
                       latency=row["latency"] + s["latency"])
            for k in ("n_calls", "input_tokens", "cached_tokens", "output_tokens", "cost"):
                row[k] += s[k]
        out.append(row)
    return out


def needs_answer(row):
    return row is None or (row["verdict"] == "error" and row["error"] != "flagged")


def run(api, ledger, step, model, prompt_name, dataset, contract_ids, path, workers=20,
        rules=None, only=None):
    """Check all rules, or only the given (contract, rule) pairs.

    Finished rows are skipped, so a stopped run can resume.
    """
    done = read_rows(path)
    phash = prompt_hash(prompt_name)
    if any(r["prompt_hash"] != phash or r["requested_model"] != model for r in done.values()):
        raise ValueError(f"{path.name} was made with another prompt or model")
    texts = {d["id"]: d["text"] for d in dataset["documents"]}
    rules = rules or sorted(dataset["labels"])
    todo = {}
    for c in contract_ids:
        left = [r for r in rules if needs_answer(done.get((c, r)))
                and (only is None or (c, r) in only)]
        if left:
            todo[c] = left
    lock = threading.Lock()
    path.parent.mkdir(parents=True, exist_ok=True)

    def one(contract_id, rule_id):
        hypothesis = dataset["labels"][rule_id]["hypothesis"]
        contract, question = build_prompt(prompt_name, texts[contract_id], rule_id, hypothesis)
        answer = ask(api, ledger, step, model, contract, question)
        row = {"contract_id": contract_id, "rule_id": rule_id, **answer,
               "requested_model": model, "prompt": prompt_name, "prompt_hash": phash}
        with lock, path.open("a") as f:
            f.write(json.dumps(row) + "\n")
        return contract_id

    # The first rule of a contract fills the cache. The other rules start after it.
    with ThreadPoolExecutor(workers) as pool:
        first = {pool.submit(one, c, left[0]) for c, left in todo.items()}
        rest, pending = set(), set(first)
        try:
            while pending:
                finished, pending = wait(pending, return_when=FIRST_COMPLETED)
                for f in finished:
                    contract_id = f.result()
                    if f in first:
                        new = {pool.submit(one, contract_id, r) for r in todo[contract_id][1:]}
                        rest |= new
                        pending |= new
        except BaseException:
            pool.shutdown(wait=True, cancel_futures=True)
            raise
    return read_rows(path)

"""Load ContractNLI, the splits, and the labels. Labels of locked splits cannot be read."""
import hashlib
import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LABELS = {
    "Entailment": "compliant",
    "Contradiction": "violation",
    "NotMentioned": "not_mentioned",
}
SPLIT_SEED = 20261228


class LockedSplit(Exception):
    pass


def read_json(name):
    return json.loads((ROOT / name).read_text())


def load_dataset():
    """Return the train file, after checking its hash."""
    raw = (ROOT / "data" / "train.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != read_json("splits.json")["sha256"]:
        raise ValueError("data/train.json does not match the SHA-256 in splits.json")
    return json.loads(raw)


def contract_sets():
    """Return every named set of contract IDs."""
    sets = {k: list(v) for k, v in read_json("splits.json")["splits"].items()}
    sets.update(read_json("dev_split.json")["splits"])
    sets["comparison"] = read_json("comparison_ids.json")["contract_ids"]
    return sets


def check_unlocked(contract_ids, splits, gates):
    ids = set(contract_ids)
    if ids & set(splits["holdout"]) and not gates["holdout_approved"]:
        raise LockedSplit("Holdout labels are locked until the user approves the final run.")
    if ids & set(splits["confirmation"]) and not gates["config_frozen"]:
        raise LockedSplit("Confirmation labels are locked until the config is frozen.")


def load_gold(dataset, contract_ids, splits, gates):
    """Return {(contract_id, rule_id): label} for unlocked contracts only."""
    check_unlocked(contract_ids, splits, gates)
    wanted = set(contract_ids)
    return {
        (doc["id"], rule): LABELS[a["choice"]]
        for doc in dataset["documents"]
        if doc["id"] in wanted
        for rule, a in doc["annotation_sets"][0]["annotations"].items()
    }


def check_examples(examples, dataset, sets, gates):
    """Examples must come from dev_examples, with the true label and the exact words."""
    allowed = sets["dev_examples"]
    gold = load_gold(dataset, allowed, sets, gates)
    texts = {d["id"]: " ".join(d["text"].split()) for d in dataset["documents"]}
    for rule, items in examples.items():
        if not 2 <= len(items) <= 4:
            raise ValueError(f"{rule} needs 2 to 4 examples")
        for e in items:
            c = e["contract_id"]
            if c not in allowed or gold[c, rule] != e["label"] or e["passage"] not in texts[c]:
                raise ValueError(f"Bad example: {rule}, contract {c}")


def shingles(text, size=5):
    words = re.findall(r"\w+", text.lower())
    return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}


def group_similar(texts, threshold=0.5):
    """Group contracts whose 5-word shingles overlap (Jaccard) at or above the threshold."""
    ids = sorted(texts)
    sets = {i: shingles(texts[i]) for i in ids}
    parent = {i: i for i in ids}

    def find(i):
        while parent[i] != i:
            i = parent[i]
        return i

    for n, a in enumerate(ids):
        for b in ids[:n]:
            union = len(sets[a] | sets[b])
            if union and len(sets[a] & sets[b]) / union >= threshold:
                parent[find(a)] = find(b)
    groups = {}
    for i in ids:
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def split_groups(groups, sizes, seed=SPLIT_SEED):
    """Put whole groups into parts of exact size. Large groups are placed first."""
    order = sorted(groups)
    random.Random(seed).shuffle(order)
    order.sort(key=len, reverse=True)  # stable, so equal sizes stay shuffled
    parts = {name: [] for name in sizes}
    for group in order:
        room = {n: sizes[n] - len(parts[n]) for n in sizes}
        name = max(room, key=room.get)
        if room[name] < len(group):
            raise ValueError("Groups do not fit the requested sizes")
        parts[name] += group
    return {name: sorted(ids) for name, ids in parts.items()}


def make_dev_split():
    """Create dev_split.json and comparison_ids.json once. Uses contract text only, not labels."""
    for name in ("dev_split.json", "comparison_ids.json"):
        if (ROOT / name).exists():
            raise FileExistsError(f"{name} already exists and must not change")
    dataset, splits = load_dataset(), read_json("splits.json")["splits"]
    dev = set(splits["development"])
    texts = {d["id"]: d["text"] for d in dataset["documents"] if d["id"] in dev}
    parts = split_groups(
        group_similar(texts), {"dev_draft": 60, "dev_examples": 60, "dev_check": 60}
    )
    dev_split = {
        "seed": SPLIT_SEED,
        "note": "dev_draft + dev_examples = dev-write. Do not read dev_check while writing prompts.",
        "splits": parts,
    }
    comparison = {
        "source": "ContractNLI train.json",
        "note": "40 screening contracts + 60 dev_check contracts.",
        "contract_ids": sorted(splits["screening"] + parts["dev_check"]),
    }
    (ROOT / "dev_split.json").write_text(json.dumps(dev_split, indent=1) + "\n")
    (ROOT / "comparison_ids.json").write_text(json.dumps(comparison, indent=1) + "\n")
    return parts, comparison

import json
import threading
from types import SimpleNamespace as NS

import httpx2
import openai
import pytest

from checker import cli, client, data, freeze, pipeline, prompts, report
from checker.quotes import Contract, check_answer, check_quote, damage, with_quote_check
from checker.score import compare, keep_checks, score

GATES = {"e5_decided": False, "config_frozen": False, "holdout_approved": False}
SPLITS = {"confirmation": [2], "holdout": [3]}


def dataset(ids=(1, 2, 3)):
    notes = {"nda-1": {"choice": "Contradiction", "spans": [0]},
             "nda-2": {"choice": "NotMentioned", "spans": []},
             "nda-3": {"choice": "Entailment", "spans": [0]}}
    return {"documents": [{"id": i, "text": f"contract {i}",
                           "annotation_sets": [{"annotations": notes}]} for i in ids],
            "labels": {r: {"hypothesis": f"H {r}"} for r in notes}}


class FakeAPI:
    """Returns the given replies in order, then repeats the last one."""

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kw):
        self.prompts.append(kw["messages"][0]["content"])  # [contract, question]
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return NS(model="fake-model", choices=[NS(finish_reason="stop", message=NS(content=reply))],
                  usage=NS(prompt_tokens=1000, completion_tokens=100,
                           prompt_tokens_details=NS(cached_tokens=600, cache_write_tokens=300)))


GOOD = json.dumps({"verdict": "violation", "quote": "x"})


def api_error(kind, status, message="no"):
    request = httpx2.Request("POST", "http://test")
    return kind(message, response=httpx2.Response(status, request=request), body=None)


def lost_connection(cause):
    error = openai.APIConnectionError(request=httpx2.Request("POST", "http://test"))
    error.__cause__ = cause
    return error


@pytest.fixture
def ledger(tmp_path):
    return client.Ledger(tmp_path / "ledger.sqlite")


def ask(api, ledger):
    return client.ask(api, ledger, "e1", "gpt-6-luna", "c", "q", sleep=lambda s: None)


# Labels

def test_locked_splits_cannot_be_read():
    for contract in (2, 3):
        with pytest.raises(data.LockedSplit):
            data.load_gold(dataset(), [1, contract], SPLITS, GATES)
    with pytest.raises(data.LockedSplit):
        data.load_gold(dataset(), [3], SPLITS, {**GATES, "config_frozen": True})
    assert data.load_gold(dataset(), [1], SPLITS, GATES) == {
        (1, "nda-1"): "violation", (1, "nda-2"): "not_mentioned", (1, "nda-3"): "compliant"}


def test_split_keeps_similar_contracts_together():
    text = "one two three four five six seven eight nine ten"
    texts = {1: text, 2: text + " eleven", 3: "a b c d e f g", 4: "h i j k l m n"}
    groups = data.group_similar(texts)
    assert sorted(map(sorted, groups)) == [[1, 2], [3], [4]]
    parts = data.split_groups(groups, {"a": 2, "b": 2})
    assert sorted(parts["a"] + parts["b"]) == [1, 2, 3, 4]
    assert any({1, 2} <= set(p) for p in parts.values())


def test_saved_split_is_valid():
    splits = data.read_json("splits.json")["splits"]
    parts = data.read_json("dev_split.json")["splits"]
    ids = data.read_json("comparison_ids.json")["contract_ids"]
    assert sorted(sum(parts.values(), [])) == sorted(splits["development"])
    assert len(ids) == len(set(ids)) == 100
    assert set(ids) == set(splits["screening"]) | set(parts["dev_check"])


# Scoring

def test_score_counts():
    gold = {(1, "nda-1"): "violation", (1, "nda-2"): "violation", (1, "nda-3"): "violation",
            (1, "nda-4"): "violation", (2, "nda-1"): "compliant", (2, "nda-2"): "not_mentioned"}
    verdicts = {(1, "nda-1"): "violation", (1, "nda-2"): "needs_review", (1, "nda-3"): "error",
                (2, "nda-1"): "violation", (2, "nda-2"): "not_applicable"}
    s = score(gold, verdicts)  # (1, nda-4) is missing
    assert (s["tp"], s["fp"], s["fn"], s["errors"]) == (1, 1, 3, 2)
    assert s["precision"] == 0.5 and s["recall"] == 0.25 and s["recall_with_review"] == 0.5
    assert s["f1"] == pytest.approx(1 / 3) and s["accuracy"] == pytest.approx(1 / 6)


def test_compare_is_paired():
    gold = {(c, "nda-1"): "violation" for c in range(20)}
    good = dict.fromkeys(gold, "violation")
    half = {k: "violation" if k[0] % 2 else "compliant" for k in gold}
    same = compare(gold, [half], [half], samples=200)
    assert same["gain"] == same["low"] == same["high"] == 0
    better = compare(gold, [good, good], [half], samples=200)
    assert better["gain"] == pytest.approx(1 / 3) and better["share_positive"] == 1


def test_keep_rule_needs_every_check():
    good = {"gain": 0.02, "share_positive": 0.90, "change": {"recall": -0.02, "accuracy": -0.01}}
    assert all(keep_checks(good).values())
    for bad in ({"gain": 0.019}, {"share_positive": 0.89},
                {"change": {"recall": -0.021, "accuracy": 0}},
                {"change": {"recall": 0, "accuracy": -0.011}}):
        assert not all(keep_checks({**good, **bad}).values())


def test_vote():
    def rows(*verdicts):
        return [{"contract_id": 1, "rule_id": "nda-1", "verdict": v, "quote": f"q-{v}",
                 "model": "m", "n_calls": 1, "input_tokens": 10, "cached_tokens": 5,
                 "output_tokens": 2, "cost": 0.1, "latency": t} for t, v in enumerate(verdicts)]
    out = pipeline.vote(rows("compliant", "violation", "violation"))
    assert (out["verdict"], out["quote"], out["latency"]) == ("violation", "q-violation", 2)
    assert out["cost"] == pytest.approx(0.3) and out["n_calls"] == 3
    out = pipeline.vote(rows("compliant", "violation", "not_mentioned"))
    assert (out["verdict"], out["quote"]) == ("needs_review", "")


def test_escalate_changes_only_disagreements():
    base = {"quote": "", "n_calls": 3, "input_tokens": 1, "cached_tokens": 0,
            "output_tokens": 1, "cost": 0.1, "latency": 1.0}
    voted = {(1, "nda-1"): {**base, "verdict": "compliant", "votes": ["compliant"] * 3},
             (1, "nda-2"): {**base, "verdict": "compliant",
                            "votes": ["compliant", "violation", "compliant"]}}
    assert pipeline.disagreements(voted) == {(1, "nda-2")}
    strong = {(1, "nda-2"): {**base, "verdict": "violation", "n_calls": 1, "requested_model": "s"}}
    same, changed = pipeline.escalate(voted, strong)
    assert same["verdict"] == "compliant" and "decided_by" not in same
    assert (changed["verdict"], changed["n_calls"], changed["cost"]) == ("violation", 4, 0.2)


def test_run_can_be_limited_to_some_checks(ledger, tmp_path):
    api = FakeAPI(GOOD)
    pipeline.run(api, ledger, "e1", "gpt-6-luna", "simple", dataset(), [1, 2],
                 tmp_path / "r.jsonl", only={(1, "nda-2"), (2, "nda-3")})
    assert len(api.prompts) == 2


def test_freeze_blocks_changes(tmp_path, monkeypatch):
    for f in freeze.FILES:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text((data.ROOT / f).read_text())
    monkeypatch.setattr(data, "ROOT", tmp_path)
    freeze.check("comparison")  # not a locked set
    with pytest.raises(data.LockedSplit):
        freeze.check("confirmation")  # no freeze yet
    (tmp_path / freeze.PATH).parent.mkdir()
    (tmp_path / freeze.PATH).write_text(json.dumps(freeze.current()))
    freeze.check("confirmation", freeze.MODEL, freeze.PROMPT)
    freeze.check("confirmation", freeze.MODEL, "simple")  # the one exception
    for set_name, prompt in (("holdout", "simple"), ("confirmation", "guide_v1")):
        with pytest.raises(data.LockedSplit):
            freeze.check(set_name, freeze.MODEL, prompt)
    (tmp_path / "rules/guide_v2.json").write_text("{}")
    with pytest.raises(data.LockedSplit):
        freeze.check("holdout")


def test_reading_of_intervals():
    assert report.reading(-0.01, 0.05) == report.reading(0.0, 0.05) == "no clear difference"
    assert report.reading(0.01, 0.05) == "v2 higher" and report.reading(-0.05, -0.01) == "v2 lower"


def test_reference_summary_has_totals_only():
    gold = {(1, "nda-1"): "violation", (1, "nda-2"): "compliant"}
    rows = {k: {"verdict": v, "input_tokens": 100, "cached_tokens": 50, "output_tokens": 10}
            for k, v in gold.items()}
    assert set(cli.reference_totals(rows, gold)) == {
        "precision", "recall", "f1", "accuracy", "cost_per_contract", "input_tokens_mean",
        "output_tokens_mean"}


def test_readme_table_marks_unclear_differences():
    side = {"accuracy": 0.8, "f1": 0.8, "precision": 0.8, "recall": 0.8}
    summary = {"sets": {"confirmation": {
        "reference": {**side, "cost_per_contract": [0.010, 0.011]},
        "v2_final": {**side, "cost_per_contract": 0.002},
        "difference": {"accuracy": [0.05, 0.01, 0.09], "f1": [0.0, -0.04, 0.04],
                       "precision": [0.0, -0.1, 0.1], "recall": [0.0, -0.1, 0.1]},
        "cost_ratio": [0.2, 0.18]}}}
    lines = report.render_result(summary).splitlines()
    assert "no clear difference" not in next(x for x in lines if x.startswith("| Accuracy"))
    assert "no clear difference" in next(x for x in lines if x.startswith("| Violation F1"))
    assert lines[-1].endswith("80% to 82% lower |")


# Quotes

TEXT = """3.1 The Recipient shall not copy any Confidential Infor-
mation for five (5) years after the date of disclosure.
7
3.2 The Recipient may keep one archive copy of the documents for legal purposes."""


def test_good_quotes_pass():
    contract = Contract(TEXT)
    for quote in ("The Recipient shall not copy any confidential information for five (5) years",
                  "shall  not copy any\nConfidential Information",
                  "The Recipient shall not copy any Confidential Information ... "
                  "may keep one archive copy of the documents",
                  "archive copy"):
        assert check_quote(quote, contract) is None, quote


def test_bad_quotes_fail():
    contract = Contract(TEXT)
    for quote in ("The Recipient shall copy any Confidential Information for five (5) years",
                  "copy any Confidential Information for five (5) years",
                  "The Recipient shall not copy any Confidential Information for five (6) years",
                  "The Recipient shall not copy any Confidential Information for six (5) years",
                  "The Recipient may share the information", ""):
        assert check_quote(quote, contract), quote


def test_missing_clause_needs_no_quote():
    contract = Contract(TEXT)
    assert check_answer("not_mentioned", "", contract) is None
    assert check_answer("violation", "", contract) == "empty"


def test_damage():
    assert damage("shall not wait five (5) days") == [
        ("negation", "shall  wait five (5) days"), ("number", "shall not wait six (5) days"),
        ("number", "shall not wait five (6) days")]


def test_quote_check_sends_bad_quotes_to_review():
    rows = {(1, "nda-1"): {"verdict": "violation", "quote": "shall not copy any"},
            (1, "nda-2"): {"verdict": "violation", "quote": "made up words"},
            (1, "nda-3"): {"verdict": "not_mentioned", "quote": ""}}
    assert list(with_quote_check(rows, {1: Contract(TEXT)}).values()) == [
        "violation", "needs_review", "not_mentioned"]


# Prompts

def test_guides_cover_every_rule_and_only_add_text():
    for name in ("guide_v1", "guide_v2"):
        guides = json.loads(prompts.guide_text(name))
        assert len(guides) == 17
        contract, question = prompts.build_prompt(name, "T", "nda-7", "H")
        assert (contract, question[: question.index("\n\nDecision guide")]) == \
            prompts.build_prompt("simple", "T", "nda-7", "H")
        assert guides["nda-7"] in question


def test_examples_only_add_text_to_the_guide_prompt():
    items = json.loads(prompts.examples_text("examples"))
    assert len(items) == 17
    old = prompts.build_prompt("guide_v2", "T", "nda-7", "H")
    new = prompts.build_prompt("examples", "T", "nda-7", "H")
    assert new[0] == old[0] and new[1].startswith(old[1])
    assert all(e["passage"] in new[1] for e in items["nda-7"])


def test_bad_examples_are_refused():
    sets = {**SPLITS, "dev_examples": [1]}
    good = {"contract_id": 1, "label": "violation", "passage": "contract 1"}
    data.check_examples({"nda-1": [good, good]}, dataset(), sets, GATES)
    for bad in ({"contract_id": 4}, {"label": "compliant"}, {"passage": "other words"}):
        with pytest.raises(ValueError):
            data.check_examples({"nda-1": [good, {**good, **bad}]}, dataset(), sets, GATES)


# Budget and calls

def test_budget_limits(tmp_path):
    ledger = client.Ledger(tmp_path / "l.sqlite", total_limit=1.0, step_limits={"a": 0.6, "b": 9})
    first = ledger.reserve("a", 0.5)
    with pytest.raises(client.BudgetExceeded):
        ledger.reserve("a", 0.2)  # step limit
    with pytest.raises(client.BudgetExceeded):
        client.Ledger(ledger.path, 1.0, {"b": 9}).reserve("b", 0.6)  # shared total limit
    ledger.settle(first, 0.1)
    ledger.reserve("a", 0.2)
    assert ledger.spent()["a"] == pytest.approx(0.3)


def test_step_limits_fit_the_total():
    assert sum(client.STEP_LIMITS.values()) <= client.TOTAL_LIMIT + 1e-9 < 30


def test_answer_and_cost(ledger):
    out = ask(FakeAPI(GOOD), ledger)
    assert (out["verdict"], out["quote"], out["model"]) == ("violation", "x", "fake-model")
    assert out["cost"] == pytest.approx((100 * 0.10 + 300 * 0.125 + 600 * 0.01 + 100 * 0.5) / 1e6)
    assert ledger.spent()["e1"] == pytest.approx(out["cost"])


def test_rate_limit_is_retried_and_free(ledger):
    out = ask(FakeAPI(api_error(openai.RateLimitError, 429), GOOD), ledger)
    assert out["verdict"] == "violation" and len(out["retries"]) == 1
    assert ledger.spent()["e1"] == pytest.approx(out["cost"])


def test_lost_connection_keeps_its_reservation_if_it_may_be_billed(ledger):
    out = ask(FakeAPI(lost_connection(httpx2.ConnectError("x")), GOOD), ledger)
    assert ledger.spent()["e1"] == pytest.approx(out["cost"])  # never sent, so free
    ask(FakeAPI(lost_connection(httpx2.ReadError("x")), GOOD), ledger)
    assert ledger.spent()["e1"] > 0.004


def test_bad_answer_is_asked_once_more_then_error(ledger):
    out = ask(FakeAPI("not json"), ledger)
    assert (out["verdict"], out["n_calls"]) == ("error", 2)
    assert ledger.spent()["e1"] == pytest.approx(out["cost"])


def test_bad_request_stops_the_run(ledger):
    with pytest.raises(openai.BadRequestError):
        ask(FakeAPI(api_error(openai.BadRequestError, 400)), ledger)


def test_flagged_prompt_is_an_error_and_is_not_asked_again(ledger, tmp_path):
    flagged = api_error(openai.BadRequestError, 400, "flagged ... violating our usage policy")
    api, path = FakeAPI(flagged, GOOD), tmp_path / "run.jsonl"
    args = (ledger, "e1", "gpt-6-luna", "simple", dataset(), [1], path)
    rows = pipeline.run(api, *args)
    assert sorted(r["verdict"] for r in rows.values()) == ["error", "violation", "violation"]
    pipeline.run(api, *args)
    assert len(api.prompts) == 3


def test_incomplete_run_cannot_be_scored(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "ANSWERS", tmp_path)
    (tmp_path / "r.jsonl").write_text('{"contract_id": 1, "rule_id": "nda-1"}\n')
    assert cli.load_run("r", {(1, "nda-1"): "violation"})
    with pytest.raises(SystemExit):
        cli.load_run("r", {(1, "nda-1"): "violation", (1, "nda-2"): "violation"})


def test_run_resumes_and_puts_contract_first(ledger, tmp_path):
    api, path = FakeAPI(GOOD), tmp_path / "run.jsonl"
    args = (ledger, "e1", "gpt-6-luna", "simple", dataset())
    assert len(pipeline.run(api, *args, [1], path)) == 3
    assert len(pipeline.run(api, *args, [1, 2], path)) == 6
    assert len(api.prompts) == 6  # contract 1 was not asked again
    start = prompts.CONTRACT.format(text="contract 1")
    first_parts = [p[0] for p in api.prompts]
    assert sum(p["text"] == start and "prompt_cache_breakpoint" in p for p in first_parts) == 3


def test_run_refuses_a_mixed_file(ledger, tmp_path):
    path = tmp_path / "run.jsonl"
    pipeline.run(FakeAPI(GOOD), ledger, "e1", "gpt-6-luna", "simple", dataset(), [1], path)
    with pytest.raises(ValueError):
        pipeline.run(FakeAPI(GOOD), ledger, "e1", "gpt-6.1-terra", "simple", dataset(), [1], path)


def test_check_one_contract(ledger):
    ledger.step_limits = cli.LIMITS
    text = "The Receiving Party shall return all copies. It shall not keep any part of them."
    rules = {k: v for k, v in data.read_json("rules/rules.json").items()
             if k in ("nda-1", "nda-16", "nda-20")}
    reply = lambda verdict, quote: json.dumps({"verdict": verdict, "quote": quote})

    class ByRule(FakeAPI):
        def create(self, **kw):
            question = kw["messages"][0]["content"][1]["text"]
            self.replies = [reply("not_mentioned", "")]
            if rules["nda-16"]["hypothesis"] in question:
                self.replies = [reply("compliant", "shall return all copies")]
            if rules["nda-20"]["hypothesis"] in question:
                self.replies = [reply("violation", "It shall keep any part of them")]
            return super().create(**kw)

    lock, api = threading.Lock(), ByRule("")
    create = api.create

    def one_at_a_time(**kw):
        with lock:
            return create(**kw)

    api.chat.completions.create = one_at_a_time
    rows = cli.check_text(api, ledger, text, rules)
    assert [(r["rule_id"], r["verdict"], r["review"]) for r in rows] == [
        ("nda-1", "not_mentioned", False), ("nda-16", "compliant", False),
        ("nda-20", "violation", True)]  # this quote dropped a "not"
    assert "3 rules, 1 for review" in report.render_check(rows)


def test_rules_file_covers_every_guide():
    rules = data.read_json("rules/rules.json")
    assert rules.keys() == data.read_json("rules/guide_v2.json").keys()
    assert all(r["title"] and r["hypothesis"] for r in rules.values())


def test_check_reports_a_bad_file_in_one_line(tmp_path, monkeypatch):
    binary = tmp_path / "contract.pdf"
    binary.write_bytes(b"\xff\xfe\x00")
    for path, message in ((tmp_path / "none.txt", "File not found"),
                          (binary, "Cannot read this as a plain text file")):
        monkeypatch.setattr("sys.argv", ["checker", "check", str(path)])
        with pytest.raises(SystemExit) as stop:
            cli.main()
        assert stop.value.code == f"{message}: {path}"


def test_check_output_wraps_long_quotes():
    quote = "The Receiving Party shall not share any part of it. " * 6
    row = {"rule": "Limited use", "verdict": "violation", "quote": quote, "review": False, "cost": 0}
    lines = report.render_check([row]).splitlines()
    assert max(map(len, lines)) <= report.WIDTH
    assert " ".join(" ".join(lines[1:-2]).split()) == "> " + quote.strip()  # no word is lost

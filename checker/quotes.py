"""Check that a quote is really in the contract. Uses no model.

A quote may join several passages. Each passage must be in the contract word for word, and it
must be long enough. If a "not" was dropped next to a passage, the check fails.
"""
import re

MIN_WORDS = 5  # shortest passage allowed when a quote joins several passages
MAX_PASSAGES = 6
NEGATIONS = {"not", "no", "never", "nor", "neither", "none", "without", "cannot"}
NUMBER_WORDS = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                "fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty "
                "seventy eighty ninety hundred").split()
WORD = re.compile(r"[^\W_]+")


def clean(text):
    """Join words split by a hyphen, and drop apostrophes. Case is ignored."""
    text = re.sub(r"(?<=[^\W\d_])[-\u00ad\u2010\u2011]\s*(?=[^\W\d_])", "", text)
    return re.sub(r"['\u2019\u2018]", "", text).lower()


class Contract:
    def __init__(self, text):
        self.text = clean(text)
        found = list(WORD.finditer(self.text))
        self.words = [m.group() for m in found]
        self.spans = [m.span() for m in found]
        self.places = {}
        for i, word in enumerate(self.words):
            self.places.setdefault(word, []).append(i)

    def longest(self, words):
        """Return (length, start positions) of the longest beginning of words in the contract."""
        starts, n = self.places.get(words[0], []), 1
        if not starts:
            return 0, []
        while n < len(words):
            longer = [s for s in starts
                      if s + n < len(self.words) and self.words[s + n] == words[n]]
            if not longer:
                break
            starts, n = longer, n + 1
        return n, starts

    def same_sentence(self, left, right):
        """True if no full stop, semicolon or colon is between two neighbor words."""
        return not re.search(r"[.;:]", self.text[self.spans[left][1]: self.spans[right][0]])

    def drops_negation_before(self, start):
        return (start > 0 and self.words[start - 1] in NEGATIONS
                and self.same_sentence(start - 1, start))

    def drops_negation_after(self, end):
        return (end < len(self.words) and self.words[end] in NEGATIONS
                and self.same_sentence(end - 1, end))


def check_quote(quote, contract):
    """Return None if the quote is fine, or a short reason."""
    words = WORD.findall(clean(quote))
    if not words:
        return "empty"
    position, passages = 0, 0
    while position < len(words):
        n, starts = contract.longest(words[position:])
        whole = n == len(words)
        if n < MIN_WORDS and not whole:
            return "not_in_contract"
        last = position + n == len(words)
        good = [s for s in starts if not contract.drops_negation_before(s)
                and (last or not contract.drops_negation_after(s + n))]
        if not good:
            return "dropped_negation"
        position, passages = position + n, passages + 1
    return None if passages <= MAX_PASSAGES else "too_many_passages"


def check_answer(verdict, quote, contract):
    """A missing clause has no quote, so only compliant and violation are checked."""
    return check_quote(quote, contract) if verdict in ("compliant", "violation") else None


def with_quote_check(rows, contracts):
    """Return the final verdicts: an answer with a bad quote goes to review."""
    return {k: "needs_review" if check_answer(r["verdict"], r["quote"], contracts[k[0]])
            else r["verdict"] for k, r in rows.items()}


def damage(quote):
    """Return (kind, damaged quote) pairs: each number changed, and each negation removed."""
    out = []
    for m in re.finditer(r"\d+|[^\W\d_]+", quote):
        word, low = m.group(), m.group().lower()
        if word.isdigit():
            new, kind = str(int(word) + 1), "number"
        elif low in NUMBER_WORDS:
            new, kind = NUMBER_WORDS[(NUMBER_WORDS.index(low) + 1) % len(NUMBER_WORDS)], "number"
        elif low in NEGATIONS:
            new, kind = "", "negation"
        else:
            continue
        out.append((kind, quote[: m.start()] + new + quote[m.end():]))
    return out

"""Independent batch calculation of the local metric conventions on small fixtures."""

import csv
import math
import unicodedata

import pytest
from transaudit.config import ROOT
from transaudit.metrics import Corpus


def _tokens(text):
    word = ""
    for char in text:
        if char.isalnum() or char == "_":
            word += char
        else:
            if word:
                yield word
                word = ""
            if not char.isspace():
                yield char
    if word:
        yield word


def _matches(pairs, n):
    """Materialize windows and consume each matching reference occurrence once."""
    matches = hypotheses = references = 0
    for ref, hyp in pairs:
        available = list(zip(*(ref[i:] for i in range(n))))
        references += len(available)
        for gram in zip(*(hyp[i:] for i in range(n))):
            hypotheses += 1
            if gram in available:
                matches += 1
                available.remove(gram)
    return matches, hypotheses, references


def _independent(pairs):
    pairs = [
        (unicodedata.normalize("NFC", ref), unicodedata.normalize("NFC", hyp))
        for ref, hyp in pairs
        if ref.strip()
    ]
    words = [(list(_tokens(ref)), list(_tokens(hyp))) for ref, hyp in pairs]
    counts = [_matches(words, n) for n in range(1, 5)]
    _, length, target = counts[0]
    bleu = 0
    if length:
        rates = [m / h for m, h, _ in counts if h]
        penalty = 1 if length >= target else math.exp(1 - target / length)
        bleu = 100 * penalty * math.prod(rates) ** (1 / len(rates))

    def compact(s):
        return [c for c in s if not c.isspace()]

    chars = [(compact(ref), compact(hyp)) for ref, hyp in pairs]
    counts = [_matches(chars, n) for n in range(1, 7)]
    used = [(m, h, r) for m, h, r in counts if h and r]
    precision_sum = sum(m / h for m, h, _ in used)
    recall_sum = sum(m / r for m, _, r in used)
    chrf = 0
    if precision_sum and recall_sum:
        chrf = 500 / (len(used) * (1 / precision_sum + 4 / recall_sum))
    return dict(bleu=round(bleu, 4), chrf=round(chrf, 4), corpus_pairs=len(pairs))


def _check(pairs):
    actual = Corpus()
    for ref, hyp in pairs:
        actual.add(ref, hyp)
    assert actual.results() == _independent(pairs)


@pytest.mark.parametrize("model", ["model_a", "model_b", "model_c"])
def test_demo_metric_parity(model):
    with (ROOT / "examples/sample.csv").open(encoding="utf-8-sig", newline="") as f:
        _check([(row["reference_en"], row[model]) for row in csv.DictReader(f)])


@pytest.mark.parametrize(
    "pairs",
    [
        [("X", ""), (" ", "ignored")],
        [("one two", "one two"), ("two", "two")],
        [("A a a!", "A a a a!"), ("A a a a!", "A")],
        [("Caf\u00e9\u2003_7?", "Cafe\u0301 _7?"), ("wait 5.2 minutes", "wait 5,2 minutes")],
    ],
)
def test_metric_parity(pairs):
    _check(pairs)

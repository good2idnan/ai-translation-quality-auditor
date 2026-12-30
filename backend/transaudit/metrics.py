"""Small streaming single-reference corpus metrics with explicit conventions."""

import hashlib
import json
import math
import random
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from statistics import mean, quantiles, stdev
from typing import Any

SIGNATURE = "transaudit/1 | NFC | case-sensitive | BLEU-4 Unicode words+punctuation, effective order, unsmoothed | chrF2 char 1-6, no spaces, effective order"


def fingerprint(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def source_key(source: str) -> str:
    return fingerprint(" ".join(unicodedata.normalize("NFKC", source).casefold().split()))


def cohort(rows: Iterable[dict]) -> str:
    # Keep IDs in the pairing key so repeated sources are handled correctly.
    return fingerprint(sorted((r["id"], fingerprint([r["source"], r["reference"]])) for r in rows))


def _ngrams(seq: Sequence, n: int) -> Counter:
    return Counter(seq[i : i + n] for i in range(len(seq) - n + 1))


class Corpus:
    def __init__(self):
        self.count = 0
        self.words = [[0, 0, 0] for _ in range(4)]
        self.chars = [[0, 0, 0] for _ in range(6)]

    def add(self, reference: str, hypothesis: str) -> None:
        if not reference.strip():
            return
        self.count += 1
        ref, hyp = (unicodedata.normalize("NFC", x) for x in (reference, hypothesis))
        for stats, a, b in (
            (
                self.words,
                tuple(re.findall(r"\w+|[^\w\s]", ref)),
                tuple(re.findall(r"\w+|[^\w\s]", hyp)),
            ),
            (self.chars, "".join(ref.split()), "".join(hyp.split())),
        ):
            for n, s in enumerate(stats, 1):
                s[0] += max(0, len(a) - n + 1)
                s[1] += max(0, len(b) - n + 1)
                if n <= min(len(a), len(b)):
                    s[2] += sum((_ngrams(a, n) & _ngrams(b, n)).values())

    def results(self) -> dict:
        if not self.count:
            return dict(bleu=None, chrf=None, corpus_pairs=0)
        r, h, _ = self.words[0]
        precisions = [m / b for _, b, m in self.words if b]
        bleu = 0.0
        if h and all(precisions):
            bleu = 100 * math.exp(min(0, 1 - r / h) + mean(math.log(p) for p in precisions))
        used = [(m / b, m / a) for a, b, m in self.chars if a and b]
        p = mean(a for a, _ in used) if used else 0
        recall = mean(b for _, b in used) if used else 0
        chrf = 500 * p * recall / (4 * p + recall) if p and recall else 0
        return dict(bleu=round(bleu, 4), chrf=round(chrf, 4), corpus_pairs=self.count)


def _counts(corpus: Corpus) -> tuple[int, ...]:
    # Cache one flat vector per source, so resampling never re-tokenizes the text.
    return (corpus.count, *(n for stats in corpus.words + corpus.chars for n in stats))


def _pooled_scores(totals: Iterable[int]) -> dict:
    """Rebuild a corpus from summed counts, preserving per-sentence clipping."""
    pooled = Corpus()
    values = iter(totals)
    pooled.count = next(values)
    for order in pooled.words + pooled.chars:
        order[:] = next(values), next(values), next(values)
    return pooled.results()


def _bootstrap(rows: list[dict], old: dict, new: dict, pairs: int) -> dict:
    """Paired percentile intervals for the observed reference-covered sources."""
    groups: dict[str, tuple[Corpus, Corpus]] = {}
    # Token F1 is stored to four decimal places. Sum integer units for order independence.
    token_delta: Counter[str] = Counter()
    for row in rows:
        key = row["id"]
        group, after = new[key]
        before = old[key][1]
        a, b = before["reference_overlap"], after["reference_overlap"]
        if a is None and b is None:
            continue
        if a is None or b is None or not row["reference"].strip():
            raise ValueError("Reference coverage differs. Re-evaluate both revisions.")
        if group not in groups:
            groups[group] = Corpus(), Corpus()
        for stats, candidate in zip(groups[group], (before, after)):
            stats.add(row["reference"], candidate["text"])
        token_delta[group] += round(b * 10000) - round(a * 10000)

    if sum(a.count for a, _ in groups.values()) != pairs:
        raise ValueError("Reference counts disagree with the report summary.")
    seed = 42
    info = dict(method="paired-source-percentile-v1", seed=seed, source_groups=len(groups))
    if len(groups) < 2:
        return dict(**info, resamples=0, ci95=None)
    rng = random.Random(seed)
    population = [
        (_counts(groups[g][0]), _counts(groups[g][1]), token_delta[g]) for g in sorted(groups)
    ]
    deltas: dict[str, list[float]] = {"bleu": [], "chrf": [], "overlap": []}
    for _ in range(1000):
        before_counts, after_counts, token_diffs = zip(*rng.choices(population, k=len(population)))
        left = _pooled_scores(map(sum, zip(*before_counts)))
        right = _pooled_scores(map(sum, zip(*after_counts)))
        for metric in ("bleu", "chrf"):
            deltas[metric].append(right[metric] - left[metric])
        deltas["overlap"].append(sum(token_diffs) / (10000 * left["corpus_pairs"]))
    intervals = {}
    for metric, values in deltas.items():
        cutoffs = quantiles(values, n=40, method="inclusive")
        intervals[metric] = [round(cutoffs[0], 4), round(cutoffs[-1], 4)]
    return dict(**info, resamples=len(deltas["bleu"]), ci95=intervals)


def paired(baseline: dict, current: dict, left: str, right: str, *, bootstrap: bool = False) -> dict:
    """Match by ID and reject changed source, reference, methods and scoring policy."""
    for run, model in [(baseline, left), (current, right)]:
        if (
            run["status"] != "complete"
            or len(run["results"]) != run["total"]
            or model not in run["models"]
        ):
            raise ValueError("Select a completed run and a valid model.")
    if baseline["config"].get("domain", {}).get("id", "healthcare") != current["config"].get(
        "domain", {}
    ).get("id", "healthcare"):
        raise ValueError("Choose evaluations from the same domain.")
    if baseline["config"]["rules"] != current["config"]["rules"]:
        raise ValueError("Use identical rule versions, glossary, checks and weights.")
    for key in ("corpus_metrics", "reference_metric"):
        if baseline["config"].get(key) != current["config"].get(key):
            raise ValueError("Metric settings differ. Evaluate both revisions with the same metrics.")
    digest = cohort(current["results"])
    if cohort(baseline["results"]) != digest:
        raise ValueError("Source, reference or IDs differ. Use the same frozen cohort.")

    def collect(run, model):
        index = {}
        for row in run["results"]:
            group = source_key(row["source"])
            c = next(c for c in row["candidates"] if c["model"] == model)
            if row["id"] in index:
                raise ValueError("Duplicate row ID.")
            index[row["id"]] = (group, c)
        return index

    old, new = collect(baseline, left), collect(current, right)
    changed = []
    clusters = {}
    worse = better = critical_added = critical_removed = 0
    for key, (group, c) in new.items():
        b = old[key][1]
        diff = c["score"] - b["score"]
        clusters.setdefault(group, []).append(diff)
        before = {f["code"] for f in b["flags"]}
        after = {f["code"] for f in c["flags"]}
        bc = any(f["severity"] == "critical" for f in b["flags"])
        ac = any(f["severity"] == "critical" for f in c["flags"])
        critical_added += ac and not bc
        critical_removed += bc and not ac
        worse += diff < 0
        better += diff > 0
        if diff or before != after:
            changed.append(
                dict(id=key, delta=diff, added=sorted(after - before), removed=sorted(before - after))
            )
    n = len(old)
    delta = sum(sum(v) for v in clusters.values()) / n
    ci = None
    if len(clusters) > 1:
        # Sandwich standard error for paired means, clustered by normalized source.
        se = stdev(sum(d - delta for d in v) for v in clusters.values()) * math.sqrt(len(clusters)) / n
        ci = [round(max(-100, delta - 1.96 * se), 3), round(min(100, delta + 1.96 * se), 3)]
    metrics = {}
    for k in ("bleu", "chrf", "overlap"):
        v0 = baseline["summary"][left].get(k)
        v1 = current["summary"][right].get(k)
        metrics[k] = round(v1 - v0, 4) if v0 is not None and v1 is not None else None
    result = dict(
        cohort=digest,
        metric_signature=current["config"].get("corpus_metrics"),
        reference_pairs=current["summary"][right].get("corpus_pairs"),
        rules_sha256=fingerprint(current["config"]["rules"]),
        baseline_run=baseline["id"],
        current_run=current["id"],
        baseline=left,
        model=right,
        rows=n,
        source_groups=len(clusters),
        improved=better,
        regressed=worse,
        tied=n - better - worse,
        new_critical=critical_added,
        resolved_critical=critical_removed,
        mean_delta=round(delta, 4),
        approximate_ci95=ci,
        metric_deltas=metrics,
        changes=sorted(changed, key=lambda c: c["delta"]),
    )
    if bootstrap:
        if (
            result["metric_signature"] != SIGNATURE
            or current["config"].get("reference_metric") != "token_f1_v1"
        ):
            raise ValueError("Re-evaluate both revisions with current metrics to estimate intervals.")
        if result["reference_pairs"] != baseline["summary"][left].get("corpus_pairs"):
            raise ValueError("Reference coverage differs. Re-evaluate both revisions.")
        result["bootstrap"] = _bootstrap(current["results"], old, new, result["reference_pairs"])
    return result

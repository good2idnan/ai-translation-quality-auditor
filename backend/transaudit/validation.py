"""Score frozen observations against external adjudication, never against the reference string."""

from collections import Counter, defaultdict
from math import sqrt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .metrics import cohort, fingerprint, source_key

Category = Literal[
    "Completeness",
    "Currency",
    "Date",
    "Duration",
    "Length",
    "Numbers",
    "Percentage",
    "Polarity",
    "Repetition",
    "Terminology",
    "Time",
    "Unit",
    "Untranslated",
    "Omission",
    "Unsupported addition",
    "Mistranslation",
    "Other",
]
Rating = dict[Category, Literal["critical", "major", "minor"]]
PROTOCOL = "ar-en-validation/1"


class Annotation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str
    model: str
    candidate_sha256: str
    group: str = Field(min_length=1, max_length=256, pattern=r"\S")
    first: Rating | None = None
    second: Rating | None = None
    final: Rating | None = None


class Labels(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    protocol: Literal["ar-en-validation/1"]
    cohort: str
    annotations: list[Annotation] = Field(min_length=1, max_length=100000)


def template(rows: list[dict], per_stratum: int | None = None) -> Labels:
    buckets = defaultdict(list)
    for r in rows:
        for c in r["candidates"]:
            item = Annotation(
                id=r["id"],
                model=c["model"],
                candidate_sha256=fingerprint(c["text"]),
                group=source_key(r["source"]),
            )
            buckets[(bool(c["flags"]), bool(r["reference"].strip()), not c["text"].strip())].append(
                item
            )
    selected = []
    for bucket in buckets.values():
        selected.extend(sorted(bucket, key=lambda x: fingerprint([x.id, x.model]))[:per_stratum])
    return Labels(
        protocol=PROTOCOL,
        cohort=cohort(rows),
        annotations=sorted(selected, key=lambda x: (x.id, x.model)),
    )


def split(group: str) -> str:
    return "held_out" if int(fingerprint([PROTOCOL, group])[:8], 16) % 5 == 0 else "development"


def rate(n: int, d: int) -> float | None:
    return round(n / d, 5) if d else None


def interval(n: int, d: int) -> list[float] | None:
    if not d:
        return None
    p = n / d
    z = 1.96
    center = p + z * z / (2 * d)
    shift = z * sqrt((p * (1 - p) + z * z / (4 * d)) / d)
    return [round(max(0, min(1, (center + sign * shift) / (1 + z * z / d))), 5) for sign in (-1, 1)]


def binary(pairs) -> dict:
    counts = Counter((bool(gold), bool(pred)) for gold, pred in pairs)
    tp, fp, fn, tn = (
        counts[pair] for pair in [(True, True), (False, True), (True, False), (False, False)]
    )
    return dict(
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        precision=rate(tp, tp + fp),
        recall=rate(tp, tp + fn),
        f1=rate(2 * tp, 2 * tp + fp + fn),
        precision_ci95=interval(tp, tp + fp),
        recall_ci95=interval(tp, tp + fn),
    )


def agreement(pairs: list[tuple[dict, dict]]) -> dict:
    n = len(pairs)
    yes_a = sum(bool(a) for a, _ in pairs)
    yes_b = sum(bool(b) for _, b in pairs)
    agree = sum(bool(a) == bool(b) for a, b in pairs)
    expected = yes_a * yes_b + (n - yes_a) * (n - yes_b)
    return dict(
        pairs=n,
        exact_matches=sum(a == b for a, b in pairs),
        binary_agreement=rate(agree, n),
        kappa=rate(agree * n - expected, n * n - expected),
        disagreements=sum(a != b for a, b in pairs),
    )


def _rating(flags: list[dict]) -> dict:
    levels = {"minor": 1, "major": 2, "critical": 3}
    result = {}
    for f in flags:
        k = f["category"]
        if levels[f["severity"]] > levels.get(result.get(k), 0):
            result[k] = f["severity"]
    return result


def predictions(c: dict) -> dict:
    rule = _rating(c["flags"])
    all_flags = c["flags"] + c["suggestions"]
    result = {"rules": rule, "combined": _rating(all_flags)}
    if c["semantic"] == "Completed":
        result["judge"] = _rating(c["suggestions"])
        result["rules_on_judged"] = rule
        result["combined_on_judged"] = result["combined"]
    if c["status"] in {"confirmed", "dismissed", "no error"}:
        result["reviewed"] = _rating(
            [f for f in all_flags if f["status"] == "confirmed"] + c["review"].get("missed", [])
        )
        result["rules_on_reviewed"] = rule
        result["combined_on_reviewed"] = result["combined"]
    return result


def _performance(items: list, method: str) -> dict:
    evaluated = [(a, g, p[method]) for a, g, p, _ in items if method in p]
    categories = sorted({k for _, g, v in evaluated for k in g.keys() | v.keys()})
    missed = [
        dict(id=a.id, model=a.model, category=k)
        for a, g, p in evaluated
        for k, s in g.items()
        if s == "critical" and p.get(k) != "critical"
    ]
    return dict(
        n=len(evaluated),
        coverage=rate(len(evaluated), len(items)),
        overall=binary((g, v) for _, g, v in evaluated),
        categories={k: binary((k in g, k in v) for _, g, v in evaluated) for k in categories},
        critical_misses=missed,
        critical_miss_count=len(missed),
    )


def validate(rows: list[dict], labels: Labels) -> dict:
    if cohort(rows) != labels.cohort:
        raise ValueError("Labels belong to a different source or reference cohort.")
    lookup = {
        (r["id"], c["model"]): (source_key(r["source"]), c) for r in rows for c in r["candidates"]
    }
    sources = {}
    seen = set()
    votes = []
    partitions = {"development": [], "held_out": []}
    unresolved = []
    for a in labels.annotations:
        key = (a.id, a.model)
        if key in seen or key not in lookup:
            raise ValueError("Duplicate or unknown source/model annotation.")
        seen.add(key)
        source, c = lookup[key]
        if a.candidate_sha256 != fingerprint(c["text"]):
            raise ValueError("Candidate text changed. Relabel the new revision.")
        if sources.setdefault(source, a.group) != a.group:
            raise ValueError("The same normalized source must use one group across models and IDs.")
        if a.first is None or a.second is None:
            if a.final is not None:
                raise ValueError("Two independent decisions are required before adjudication.")
            continue
        votes.append((a.first, a.second))
        if a.final is None and a.first != a.second:
            unresolved.append(dict(id=a.id, model=a.model))
            continue
        gold = a.first if a.final is None else a.final
        partitions[split(a.group)].append((a, gold, predictions(c), c["score"]))
    eligible = sum(map(len, partitions.values()))
    result = dict(
        protocol=PROTOCOL,
        cohort=labels.cohort,
        labels_sha256=fingerprint(labels.model_dump()),
        total=len(lookup),
        sampled=len(seen),
        resolved=eligible,
        coverage=rate(eligible, len(lookup)),
        agreement=agreement(votes),
        unresolved=unresolved,
    )
    for name, items in partitions.items():
        result[name] = dict(
            n=len(items),
            groups=len({a.group for a, _, _, _ in items}),
            flagged=sum(bool(p["rules"]) for _, _, p, _ in items),
            methods={
                method: _performance(items, method)
                for method in (
                    "rules",
                    "judge",
                    "rules_on_judged",
                    "combined_on_judged",
                    "combined",
                    "reviewed",
                    "rules_on_reviewed",
                    "combined_on_reviewed",
                )
            },
        )
    dev = partitions["development"]
    result["calibration"] = None
    if len({bool(g) for _, g, _, _ in dev}) == 2:
        # Optimize only on development labels, using the lower threshold to break ties.
        options = [
            (binary((g, score <= t) for _, g, _, score in dev), t) for t in sorted({x[3] for x in dev})
        ]
        fit, cutoff = max(options, key=lambda x: x[0]["f1"] or 0)
        test = partitions["held_out"]
        result["calibration"] = dict(
            at_or_below=cutoff,
            development=fit,
            held_out=binary((g, score <= cutoff) for _, g, _, score in test) if test else None,
        )
    return result

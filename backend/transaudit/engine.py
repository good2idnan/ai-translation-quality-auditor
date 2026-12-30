"""Pure bilingual rules and lexical comparison. No provider or storage dependencies."""

import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Literal, Protocol

from .quantities import differences

VERSION = "ar-en/1.0"
CHECKS = (
    "blank",
    "quantities",
    "polarity",
    "terminology",
    "script",
    "repetition",
    "length",
    "reference",
)
Severity = Literal["critical", "major", "minor"]


@dataclass(frozen=True)
class Finding:
    code: str
    category: str
    severity: Severity
    source: str | None
    target: str | None
    explanation: str
    method: str = "rules"
    version: str = VERSION
    suggestion: str | None = None
    status: str = "unreviewed"


@dataclass
class Rules:
    glossary: dict[str, list[list[str]]]
    weights: dict[str, int] = field(default_factory=lambda: dict(critical=40, major=15, minor=5))
    checks: tuple[str, ...] = CHECKS
    version: str = VERSION
    weight_version: str = "penalty/1"


class ReferenceMetric(Protocol):
    name: str

    def compare(self, reference: str, target: str) -> float: ...


class TokenOverlap:
    name = "token_f1_v1"

    def compare(self, reference: str, target: str) -> float:
        a, b = (Counter(re.findall(r"\w+", x.casefold())) for x in (reference, target))
        return round(2 * sum((a & b).values()) / max(1, sum(a.values()) + sum(b.values())), 4)


AR_NEG = re.compile(
    r"(?<!\w)[وف]?(?:لا(?!\s+سيما)|لم|لن|ليس[ت]?|بدون|ما\s+(?:عندي|فيه?|حضر|جاء|وصل(?:ني|نا)?|قدرت|حسيت|لقيت|كان|عطوني)|مو|مافي|مافيه)(?!\w)"
)
EN_NEG = re.compile(
    r"\b(?:no(?!\s+(?:doubt|wonder))|not(?!\s+(?:only|just))|never|nothing|nobody|without|none|painless|pain[- ]free)\b|n['’]t\b",
    re.I,
)
AR_TEXT = re.compile(r"[ء-ي]{2,}(?:\s+[ء-ي]{2,})*")
REPEAT = re.compile(r"\b((?:[\w’'-]+\s+){1,5}[\w’'-]+)[\s,.!?]+\1\b", re.I)


def near(text: str, hit: re.Match, pattern: re.Pattern) -> str | None:
    start = max(0, hit.start() - 40)
    end = min(len(text), hit.end() + 22)
    for cue in pattern.finditer(text, start, end):
        region = text[min(cue.start(), hit.start()) : max(cue.end(), hit.end())]
        if not re.search(r"[,;،.?!]|\b(?:but|لكن|and|وكانت)\b", region, re.I):
            return region
    return None


def deduplicate(findings: list[Finding]) -> list[Finding]:
    return list({(f.code, f.source, f.target): f for f in findings}.values())


def score(flags: list[Finding], weights: dict[str, int]) -> int:
    if any(f.code == "blank" for f in flags):
        return 0
    return max(0, 100 - sum(weights[f.severity] for f in deduplicate(flags) if f.method == "rules"))


class Engine:
    def __init__(self, rules: Rules, metric: ReferenceMetric | None = None):
        self.rules = rules
        self.metric = metric or TokenOverlap()
        self.concepts = [
            (
                name,
                re.compile(r"(?<!\w)[وفب]?(?:ال)?(?:" + "|".join(map(re.escape, ar)) + r")(?!\w)"),
                re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, en)) + r")(?!\w)", re.I),
                en[0],
            )
            for name, (ar, en) in rules.glossary.items()
        ]

    def flags(self, source: str, target: str) -> list[Finding]:
        checks = self.rules.checks
        if not target.strip():
            return [
                Finding("blank", "Completeness", "critical", source, None, "Translation is missing.")
            ]
        flags = []
        if "quantities" in checks:
            for key, a, b in differences(source, target):
                flags.append(
                    Finding(
                        key + "_mismatch",
                        "Numbers" if key == "number" else key.title(),
                        "critical"
                        if key in {"unit", "currency", "time", "date", "duration", "number"}
                        else "major",
                        a,
                        b,
                        f"Check {key} values and counts. Formatting or a conversion may explain the difference.",
                    )
                )
        if "script" in checks and (m := AR_TEXT.search(target)):
            flags.append(
                Finding(
                    "arabic_remaining",
                    "Untranslated",
                    "minor",
                    None,
                    m[0],
                    "Arabic script remains. Check for names or quotations.",
                )
            )
        repeated = REPEAT.search(target) if "repetition" in checks else None
        if repeated:
            flags.append(
                Finding(
                    "repeated_phrase",
                    "Repetition",
                    "minor",
                    None,
                    repeated[0],
                    "A phrase appears twice in succession.",
                )
            )
        missing = False
        polarity = False
        for name, ar, en, suggestion in self.concepts:
            a, b = ar.search(source), en.search(target)
            if a and not b:
                missing = "terminology" in checks
                if "terminology" in checks:
                    flags.append(
                        Finding(
                            "missing_" + name,
                            "Terminology",
                            "major",
                            a[0],
                            None,
                            "Possible missing concept. Check synonyms and context.",
                            suggestion=suggestion,
                        )
                    )
            if a and b and name == "pain" and "polarity" in checks:
                an, bn = near(source, a, AR_NEG), near(target, b, EN_NEG)
                if bool(an) != bool(bn):
                    polarity = True
                    flags.append(
                        Finding(
                            "pain_polarity",
                            "Polarity",
                            "critical",
                            an or a[0],
                            bn or b[0],
                            "Pain may have changed from present to absent or vice versa.",
                        )
                    )
        if "polarity" in checks and not polarity and not missing:
            arneg, eneg = AR_NEG.search(source), EN_NEG.search(target)
            if bool(arneg) != bool(eneg) and not re.search(r"(?:لا بأس|ليس فقط|مو بس)", source):
                flags.append(
                    Finding(
                        "negation",
                        "Polarity",
                        "major",
                        arneg[0] if arneg else None,
                        eneg[0] if eneg else None,
                        "Negation appears on only one side. Check its scope.",
                    )
                )
        n, m = len(source.split()), len(target.split())
        if (
            "length" in checks
            and not repeated
            and not missing
            and ((n >= 7 and m / n < 0.45) or (m >= 12 and m / max(1, n) > 3.5))
        ):
            flags.append(
                Finding(
                    "length_outlier",
                    "Length",
                    "minor",
                    source[:120],
                    target[:120],
                    "Unusual word-count ratio. Check for omitted or added material.",
                )
            )
        return deduplicate(flags)

    def evaluate(self, source: str, target: str, reference: str = "") -> dict:
        flags = self.flags(source, target)
        metric = (
            self.metric.compare(reference, target)
            if reference.strip() and "reference" in self.rules.checks
            else None
        )
        return dict(
            score=score(flags, self.rules.weights),
            reference_overlap=metric,
            flags=[
                dict(asdict(f), deduction=100 if f.code == "blank" else self.rules.weights[f.severity])
                for f in flags
            ],
            semantic="Not run",
            suggestions=[],
        )

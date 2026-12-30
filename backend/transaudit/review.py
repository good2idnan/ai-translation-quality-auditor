import re
from collections import Counter
from typing import Iterable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .engine import Severity


class ReviewText(BaseModel):
    @field_validator("*", check_fields=False)
    @classmethod
    def valid_text(cls, value):
        if isinstance(value, str) and re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", value):
            raise ValueError("Remove unsupported control characters.")
        return value


class Missed(ReviewText):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    category: Literal[
        "Omission", "Unsupported addition", "Mistranslation", "Polarity", "Terminology", "Other"
    ]
    severity: Severity
    explanation: str = Field(min_length=1, max_length=1000, pattern=r"\S")


class Review(ReviewText):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decisions: dict[str, Literal["confirmed", "dismissed", "unsure"]] = Field(default_factory=dict)
    missed: list[Missed] = Field(default_factory=list, max_length=20)
    no_error: bool = False
    notes: str = Field("", max_length=5000)
    correction: str = Field("", max_length=10000)

    @model_validator(mode="after")
    def consistent(self):
        if self.no_error and (
            self.missed or self.correction or any(x != "dismissed" for x in self.decisions.values())
        ):
            raise ValueError("No error conflicts with corrections, open decisions or missed errors.")
        return self


def findings(c: dict) -> list[dict]:
    return c["flags"] + c["suggestions"]


def status(c: dict) -> str:
    review = c["review"]
    if review.get("no_error"):
        return "no error"
    if any(f["status"] == "unsure" for f in findings(c)):
        return "unsure"
    if any(f["status"] == "unreviewed" for f in findings(c)):
        return "unreviewed"
    if review.get("missed") or any(f["status"] == "confirmed" for f in findings(c)):
        return "confirmed"
    if review.get("correction"):
        return "corrected"
    return "dismissed" if findings(c) else "unreviewed"


def apply_review(c: dict, review: Review, now: str) -> None:
    flags = findings(c)
    if not set(review.decisions).issubset({str(i) for i in range(len(flags))}):
        raise ValueError("Unknown finding index.")
    data = review.model_dump()
    if review.no_error:
        data["decisions"] = {str(i): "dismissed" for i in range(len(flags))}
    for i, flag in enumerate(flags):
        flag["status"] = data["decisions"].get(str(i), "unreviewed")
    c["review"] = dict(data, updated=now)
    c["status"] = status(c)


def summarize(rows: Iterable[dict], models: list[str]) -> dict:
    from .metrics import Corpus

    corpora = {m: Corpus() for m in models}
    result = {
        m: dict(
            rows=0,
            blank=0,
            flagged=0,
            critical=0,
            categories=Counter(),
            flags=0,
            unreviewed=0,
            confirmed=0,
            confirmed_rows=0,
            reviewed=0,
            score=0,
            references=0,
            overlap=0,
            judge_completed=0,
            judge_failures=0,
            judge_flags=0,
            unsure=0,
        )
        for m in models
    }
    for row in rows:
        for c in row["candidates"]:
            s = result[c["model"]]
            flags = c["flags"]
            s["rows"] += 1
            s["blank"] += not c["text"].strip()
            s["flagged"] += bool(flags)
            s["critical"] += any(f["severity"] == "critical" for f in flags)
            s["flags"] += len(flags)
            s["categories"].update(f["category"] for f in flags)
            s["score"] += c["score"]
            s["judge_completed"] += c["semantic"] == "Completed"
            s["judge_failures"] += c["semantic"] not in (
                "Completed",
                "Not run",
                "Cancelled",
                "Skipped blank",
            )
            s["judge_flags"] += len(c["suggestions"])
            if c["reference_overlap"] is not None:
                if "reference" in row:
                    corpora[c["model"]].add(row["reference"], c["text"])
                s["references"] += 1
                s["overlap"] += c["reference_overlap"]
            s["unreviewed"] += sum(f["status"] == "unreviewed" for f in findings(c))
            s["unsure"] += sum(f["status"] == "unsure" for f in findings(c))
            errors = sum(f["status"] == "confirmed" for f in findings(c)) + len(
                c["review"].get("missed", [])
            )
            s["confirmed"] += errors
            s["confirmed_rows"] += bool(errors)
            s["reviewed"] += c["status"] not in ("unsure", "unreviewed")
    for model, s in result.items():
        s.update(corpora[model].results())
        s["score"] = round(s["score"] / s["rows"], 2) if s["rows"] else None
        s["overlap"] = round(s["overlap"] / s["references"], 4) if s["references"] else None
    return result

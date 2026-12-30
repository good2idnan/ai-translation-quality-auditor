"""Generate bounded-memory, Unicode-preserving audit snapshots."""

import csv
import json
from pathlib import Path
from typing import Iterable

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import PRODUCT, VERSION
from .review import findings
from .service import describe
from .store import Run, Store, records


def safe(value):
    if isinstance(value, (dict, list, tuple)):
        value = json.dumps(value, ensure_ascii=False)
    if isinstance(value, str) and (
        value.strip().lstrip("\ufeff").lstrip().startswith(("=", "+", "-", "@"))
        or value.startswith(("\t", "\r", "\n"))
    ):
        return "'" + value
    return value


ROW = [
    "run_id",
    "row",
    "id",
    "model",
    "source_ar",
    "reference_en",
    "target_en",
    "heuristic_score",
    "token_f1",
    "semantic",
    "review_status",
]
FLAG = [
    "code",
    "category",
    "severity",
    "source_evidence",
    "target_evidence",
    "explanation",
    "method",
    "version",
    "suggestion",
    "status",
    "deduction",
]
REVIEW = ["correction", "notes", "updated", "no_error", "decisions", "missed"]


def details(rows: Iterable[dict], rid: str):
    for row in rows:
        for c in row["candidates"]:
            base = [
                rid,
                row["position"],
                row["id"],
                c["model"],
                row["source"],
                row["reference"],
                c["text"],
                c["score"],
                c["reference_overlap"],
                c["semantic"],
                c["status"],
            ]
            flags = [
                list(
                    f.get(key)
                    for key in (
                        "code",
                        "category",
                        "severity",
                        "source",
                        "target",
                        "explanation",
                        "method",
                        "version",
                        "suggestion",
                        "status",
                        "deduction",
                    )
                )
                for f in findings(c)
            ]
            for item in c["review"].get("missed", []):
                flags.append(
                    [
                        "missed",
                        item["category"],
                        item["severity"],
                        None,
                        None,
                        item["explanation"],
                        "human",
                        VERSION,
                        None,
                        "confirmed",
                        0,
                    ]
                )
            review = [c["review"].get(key) for key in REVIEW]
            yield base, flags, review


def excel(path: Path, meta: dict, rows: Iterable[dict]) -> None:
    book = Workbook(write_only=True)
    summary, translations, issues, reviews, settings = [
        book.create_sheet(k) for k in ("Summary", "Translations", "Findings", "Reviews", "Run settings")
    ]

    def write(sheet, values):
        sheet.append([safe(x) for x in values])

    def header(sheet, columns: list[str], line: int = 1):
        sheet.freeze_panes = f"B{line+1}"
        sheet.sheet_view.showGridLines = False
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.row_dimensions[line].height = 25
        cells = []
        for i, title in enumerate(columns, 1):
            width = (
                64
                if title
                in {
                    "source_ar",
                    "reference_en",
                    "target_en",
                    "correction",
                    "explanation",
                    "Value",
                    "notes",
                }
                else 38
                if title
                in {"run_id", "categories", "source_evidence", "target_evidence", "missed", "model"}
                else max(16, len(title) + 4)
            )
            sheet.column_dimensions[get_column_letter(i)].width = width
            cell = WriteOnlyCell(sheet, value=title)
            cell.font = Font(name="Calibri", bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="383CA7")
            cell.alignment = Alignment(vertical="center")
            cells.append(cell)
        if line == 2:
            sheet.append([PRODUCT, "Heuristic screening only", meta["id"]])
        sheet.append(cells)

    first = next(iter(meta["summary"].values()))
    header(summary, ["model", *first], 2)
    for model, data in meta["summary"].items():
        write(summary, [model, *data.values()])
    header(translations, ROW)
    header(issues, ROW[:4] + FLAG)
    header(reviews, ROW[:4] + REVIEW)
    header(settings, ["Field", "Value"])
    domain = meta["config"].get("domain", {})
    write(settings, ["domain", domain.get("label", "Healthcare")])
    if domain.get("focus"):
        write(settings, ["judge_focus", domain["focus"]])
    for k, v in meta.items():
        if k != "summary":
            write(settings, [k, v])
    for base, flags, review in details(rows, meta["id"]):
        write(translations, base)
        for flag in flags:
            write(issues, base[:4] + flag)
        if review[2]:
            write(reviews, base[:4] + review)
    book.save(path)


def export(store: Store, rid: str, path: Path, summary_only: bool = False) -> None:
    with store.session() as db:
        run = db.get(Run, rid)
        meta = dict(product=PRODUCT, version=VERSION, **describe(run))
        rows = (dict(position=r.position, revision=r.revision, **r.payload) for r in records(db, rid))
        if path.suffix == ".xlsx":
            excel(path, meta, rows)
        elif path.suffix == ".csv":
            with path.open("w", encoding="utf-8-sig", newline="") as out:
                writer = csv.writer(out)
                writer.writerow(
                    ROW
                    + FLAG
                    + REVIEW
                    + [
                        "file_sha256",
                        "rule_version",
                        "checks",
                        "weight_version",
                        "weights",
                        "judge_settings",
                        "reference_metric",
                        "model_rows",
                        "reference_pairs",
                        "judge_completed",
                        "domain",
                    ]
                )
                for base, flags, review in details(rows, rid):
                    for flag in flags or [[None] * len(FLAG)]:
                        rules = meta["config"]["rules"]
                        writer.writerow(
                            map(
                                safe,
                                base
                                + flag
                                + review
                                + [
                                    run.digest,
                                    rules["version"],
                                    rules["checks"],
                                    rules["weight_version"],
                                    rules["weights"],
                                    run.config.get("judge"),
                                    run.config["reference_metric"],
                                    run.summary[base[3]]["rows"],
                                    run.summary[base[3]]["references"],
                                    run.summary[base[3]]["judge_completed"],
                                    run.config.get("domain", {}).get("id", "healthcare"),
                                ],
                            )
                        )
        else:
            with path.open("w", encoding="utf8") as out:
                if summary_only:
                    json.dump(meta, out, ensure_ascii=False, indent=2)
                    return
                out.write(json.dumps(meta, ensure_ascii=False)[:-1] + ',"results":[')
                for i, row in enumerate(rows):
                    if i:
                        out.write(",")
                    json.dump(row, out, ensure_ascii=False)
                out.write("]}")

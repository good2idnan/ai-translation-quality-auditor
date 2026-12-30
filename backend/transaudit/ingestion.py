"""Validate the workbook before handing content to the mapping layer."""

import csv
import hashlib
import re
from dataclasses import dataclass
from io import BytesIO, StringIO
from pathlib import Path
from typing import Iterator
from zipfile import ZipFile

from defusedxml import ElementTree as XML
from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict, Field

from .config import Settings


class InvalidDataset(ValueError):
    pass


class Mapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str
    id: str | None = None
    reference: str | None = None
    models: list[str] = Field(min_length=1)


@dataclass(frozen=True)
class Row:
    id: str
    source: str
    reference: str
    translations: dict[str, str]


@dataclass
class Table:
    digest: str
    headers: list[str]
    records: list[tuple[int, list[str]]]

    def preview(self) -> dict:
        return dict(
            headers=self.headers,
            count=len(self.records),
            rows=[r for _, r in self.records[:5]],
            digest=self.digest,
            suggested=[h for h in self.headers if valid_model(h)],
        )

    def map(self, mapping: Mapping, config: Settings) -> list[Row]:
        fields = [
            x for x in [mapping.source, mapping.id, mapping.reference, *mapping.models] if x is not None
        ]
        if len(fields) != len(set(fields)):
            raise InvalidDataset("Assign each column to only one role.")
        for key in fields:
            if key not in self.headers:
                raise InvalidDataset(f"Missing column: {key}. Check your mapping.")
        if len(mapping.models) > config.max_models:
            raise InvalidDataset(f"Choose up to {config.max_models} models.")
        for key in mapping.models:
            if not valid_model(key):
                raise InvalidDataset(f"Column {key} is reserved for metadata.")
        ids = set()
        result = []
        for n, record in self.records:
            data = dict(zip(self.headers, record))
            key = data[mapping.id] if mapping.id else str(len(result) + 1)
            if not key.strip() or key.strip() in ids:
                raise InvalidDataset(f"Row {n}: blank or duplicate ID.")
            ids.add(key.strip())
            if not data[mapping.source].strip():
                raise InvalidDataset(f"Row {n}: missing Arabic source ({mapping.source}).")
            result.append(
                Row(
                    key,
                    data[mapping.source],
                    data.get(mapping.reference, ""),
                    {model: data[model] for model in mapping.models},
                )
            )
        return result


def valid_model(header: str) -> bool:
    normalized = re.sub(r"([a-z])([A-Z])", r"\1_\2", header).lower()
    parts = set(re.findall(r"[a-z0-9]+", normalized))
    return not parts.intersection(
        "id ids source reference ref references rowid sourcear referenceen reviewernotes oldscore referencescore humanreference notes note reviewer review score scores rating status metadata comment comments gold label labels accuracy bleu comet chrf".split()
    ) and header.strip().casefold() not in {
        "arabic",
        "english reference",
        "المصدر",
        "المرجع",
        "رقم",
        "ملاحظات",
        "__proto__",
        "constructor",
        "prototype",
    }


def _excel(raw: bytes, cfg: Settings) -> Iterator[list[str]]:
    with ZipFile(BytesIO(raw)) as archive:
        files = archive.infolist()
        if len({f.filename for f in files}) != len(files):
            raise InvalidDataset("Workbook contains duplicate files.")
        if len(files) > 500 or sum(f.file_size for f in files) > cfg.expanded_bytes:
            raise InvalidDataset("Workbook exceeds the expanded file limit.")
        for f in files:
            lower = f.filename.lower()
            if lower.endswith(".bin") or "vbaproject" in lower:
                raise InvalidDataset("Macros and embedded objects are not allowed.")
            if lower == "[content_types].xml" and b"macroenabled" in archive.read(f).lower():
                raise InvalidDataset("Macros are not allowed.")
            if lower.startswith("xl/worksheets/") and lower.endswith(".xml"):
                with archive.open(f) as stream:
                    for _, elem in XML.iterparse(stream):
                        if elem.tag.split("}")[-1] == "f":
                            raise InvalidDataset("Formula cell detected. Paste values only.")
                        if elem.tag.endswith("}row") and int(elem.get("r", "0")) > 100000:
                            raise InvalidDataset("Remove unused spreadsheet rows.")
                        elem.clear()
    book = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    try:
        sheet = book.worksheets[0]
        sheet.reset_dimensions()
        for row in sheet.iter_rows():
            if any(c.data_type == "f" for c in row):
                raise InvalidDataset("Formula cell detected. Paste values only.")
            yield [str(c.value) if c.value is not None else "" for c in row]
    finally:
        book.close()


def parse(raw: bytes, filename: str, cfg: Settings) -> Table:
    if len(raw) > cfg.max_bytes:
        raise InvalidDataset(f"File exceeds {cfg.max_bytes} bytes.")
    ext = Path(filename).suffix.lower()
    if ext not in {".csv", ".xlsx"}:
        raise InvalidDataset("Select a UTF-8 CSV or XLSX file.")
    headers = []
    records = []
    try:
        rows = (
            csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
            if ext == ".csv"
            else _excel(raw, cfg)
        )
        for n, row in enumerate(rows, 1):
            if not any(s.strip() for s in row):
                continue
            for col, value in enumerate(row, 1):
                if len(value) > cfg.max_chars or re.search(
                    r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", value
                ):
                    raise InvalidDataset(
                        f"Row {n}, column {col}: exceeds {cfg.max_chars} characters or contains a control character."
                    )
            if not headers:
                if len(row) > 128:
                    raise InvalidDataset("Keep at most 128 columns.")
                for col, h in enumerate(row, 1):
                    h = h.strip()
                    if not h or h.casefold() in {k.casefold() for k in headers} or len(h) > 120:
                        raise InvalidDataset(
                            f"Column {col}: use a unique, nonblank header up to 120 characters."
                        )
                    headers.append(h)
                continue
            if ext == ".xlsx" and len(row) < len(headers):
                row += [""] * (len(headers) - len(row))
            if len(row) != len(headers):
                raise InvalidDataset(f"Row {n}: expected {len(headers)} columns, found {len(row)}.")
            if len(records) >= cfg.max_rows:
                raise InvalidDataset(f"Maximum of {cfg.max_rows} data rows exceeded.")
            records.append((n, row))
    except InvalidDataset:
        raise
    except Exception as exc:
        raise InvalidDataset(
            "Cannot read dataset. Check CSV quoting, UTF-8 or workbook format."
        ) from exc
    if not records:
        raise InvalidDataset("Provide a header and at least one data row.")
    return Table(hashlib.sha256(raw).hexdigest(), headers, records)

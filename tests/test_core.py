import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from openpyxl import Workbook
from transaudit.config import ROOT, Settings
from transaudit.engine import Engine, Finding, Rules, deduplicate, score
from transaudit.ingestion import InvalidDataset, Mapping, parse

settings = Settings(_env_file=None)
engine = Engine(Rules(json.loads(settings.glossary.read_text("utf8"))))


def codes(a, b):
    return [f.code for f in engine.flags(a, b)]


@pytest.mark.parametrize(
    ("source", "target", "expected"),
    [
        ("حسنا", " ", "blank"),
        ("ممتاز", "Very جيد", "arabic_remaining"),
        ("الخدمة", "good service good service", "repeated_phrase"),
        ("ما عندي ألم", "I have pain", "pain_polarity"),
        ("عندي ألم", "I don't have pain", "pain_polarity"),
        ("ما عندي ألم", "Nothing hurts.", None),
        ("بدون ألم", "Painless", None),
        ("لا يوجد موعد", "There is an appointment", "negation"),
        ("لم يرد", "He replied.", "negation"),
        ("مو راضي", "I'm happy.", "negation"),
        ("ليس عندي تأمين", "I have insurance.", "negation"),
        ("بدون حجز", "Without booking", None),
        ("لا بأس", "Fine", None),
        ("ليس فقط", "Not only", None),
        ("ما عندي ألم", "I don’t have pain.", None),
        ("الخدمة", "Service isn't great.", "negation"),
        ("لم يأت", "He never came.", None),
        ("٥ ملغ", "5 mg", None),
        ("٥ ملغ", "5 g", "unit_mismatch"),
        ("٥ ملغ", "5", "unit_mismatch"),
        ("١٬٢٥٠٫٥٠ ريال", "SAR 1,250.5", None),
        ("۵۰٪", "50 percent", None),
        ("٨٠٪", "8%", "percentage_mismatch"),
        ("٥ و٥", "5", "number_mismatch"),
        ("٢ ٣", "3 2", None),
        ("١٤:٣٠", "2:30 pm", None),
        ("١٤:٣٠", "2:30 am", "time_mismatch"),
        ("٠٣/٠٤/٢٠٢٦", "04/03/2026", "date_mismatch"),
        ("٣٠ ريال", "USD 30", "currency_mismatch"),
        ("ساعة واحدة", "one hour", None),
        ("ساعتين", "two hours", None),
        ("طبيبة", "physician", None),
        ("المكان نظيف وهادئ", "It was spotless and peaceful.", None),
        ("الخدمة كانت جيدة في المكان طوال فترة وجودي", "Fine", "length_outlier"),
        ("نعم", "Yes, this is absolutely true and we all know it already by now", "length_outlier"),
    ],
)
def test_detectors(source, target, expected):
    assert codes(source, target) == ([expected] if expected else [])


def test_score():
    f = Finding("a", "test", "critical", None, None, "test")
    flags = [f, f]
    assert len(deduplicate(flags)) == 1 and score(flags, engine.rules.weights) == 60
    assert score(flags, dict(critical=30)) == 70
    assert engine.evaluate("ألم ١ و٢ ٥ ملغ ١٠٪ ١٥:٠٠", "No pain 3 4 5 g 2% 14:00")["score"] == 0
    assert engine.evaluate("نعم", "")["score"] == 0
    assert engine.evaluate("نعم", "Yes", "yes!")["reference_overlap"] == 1


def test_samples():
    def raw(ext):
        return (ROOT / f"examples/sample.{ext}").read_bytes()

    table = parse(raw("csv"), "a.csv", settings)
    assert table.records == parse(raw("xlsx"), "a.xlsx", settings).records
    gold = json.loads((Path(__file__).parent / "fixtures/gold.json").read_text())
    rows = table.map(
        Mapping(
            source="source_ar", models=table.preview()["suggested"], id="id", reference="reference_en"
        ),
        settings,
    )
    assert len(rows) >= 50 and len(rows[0].translations) == 3 and not rows[3].reference
    r = rows[0]
    for m, t in r.translations.items():
        result = engine.evaluate(r.source, t, r.reference)
        assert result["semantic"] == "Not run"
        assert codes(r.source, t) == (gold[r.id][m] if m != "model_c" else [])
        assert all(
            (not f["source"] or f["source"] in r.source) and (not f["target"] or f["target"] in t)
            for f in result["flags"]
        )


@pytest.mark.parametrize("content", ["a,A\n1,2", "a,\n1,2", "a,b\n1,2,3", 'a,b\nx,"bad', "a,b\n"])
def test_invalid_header(content):
    with pytest.raises(InvalidDataset):
        parse(content.encode(), "a.csv", settings)


def test_bom_mapping_and_limits():
    raw = '\ufefforiginal,e4b,v31,reviewer_notes,old_score\n"مرحبا,\nهلا",,Yes,x,5\n,,,,'.encode()
    table = parse(raw, "a.csv", settings)
    assert table.preview()["suggested"] == ["original", "e4b", "v31"]
    rows = table.map(Mapping(source="original", models=["e4b", "v31"]), settings)
    assert rows[0].id == "1" and rows[0].source == "مرحبا,\nهلا" and not rows[0].translations["e4b"]
    for models in [["reviewer_notes"], ["old_score"], ["e4b", "e4b"], ["original"], ["x"]]:
        with pytest.raises(InvalidDataset):
            table.map(Mapping(source="original", models=models), settings)
    for opts in [{"max_bytes": 1}, {"max_chars": 4}, {"max_rows": 1}]:
        with pytest.raises(InvalidDataset):
            parse(raw + b"\nx,x,x,x,x", "a.csv", Settings(**opts))
    with pytest.raises(InvalidDataset):
        table.map(Mapping(source="original", models=["v31", "e4b"]), Settings(max_models=1))
    for data in ["1,,x", "1,s,x\n1,t,y", ",s,x"]:
        with pytest.raises(InvalidDataset):
            parse(("id,s,m\n" + data).encode(), "a.csv", settings).map(
                Mapping(id="id", source="s", models=["m"]), settings
            )


def test_excel_safety():
    book = Workbook()
    sheet = book.active
    sheet.append(["source_ar", "a"])
    sheet.append(["مرحبا", "=1+1"])
    buf = BytesIO()
    book.save(buf)
    with pytest.raises(InvalidDataset, match="Formula"):
        parse(buf.getvalue(), "a.xlsx", settings)
    with pytest.raises(InvalidDataset, match="expanded"):
        parse(buf.getvalue(), "a.xlsx", Settings(expanded_bytes=50))
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr("xl/vbaProject.bin", "fake")
    with pytest.raises(InvalidDataset, match="Macros"):
        parse(buf.getvalue(), "a.xlsx", settings)

import csv
import json
import subprocess
from io import BytesIO, StringIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import func, select
from transaudit.api import create_app
from transaudit.config import ROOT, Settings
from transaudit.store import Record

API = "/api/v1"
models = ["model_a", "model_b", "model_c"]
mapping = dict(source="source_ar", reference="reference_en", id="id", models=models)
sample = ROOT / "examples/sample.csv"


@pytest.fixture
def client(tmp_path):
    with TestClient(
        create_app(
            Settings(_env_file=None, database_url=f"sqlite:///{tmp_path.as_posix()}/test.db", batch=5)
        )
    ) as c:
        yield c


def upload(c, raw=None, name="sample.csv", config=mapping, **extra):
    response = c.post(
        API + "/runs",
        files={"file": (name, raw or sample.read_bytes())},
        data={"mapping": json.dumps(config), **extra},
    )
    assert response.status_code == 202, response.text
    return API + "/runs/" + response.json()["id"]


@pytest.mark.parametrize(
    ("domain", "source", "translation", "concept"),
    [
        ("general", "تأخير", "delay", "delay"),
        ("healthcare", "العملية", "surgery", "surgery"),
        ("finance", "الفاتورة", "invoice", "invoice"),
        ("legal", "العقد", "agreement", "contract"),
        ("ecommerce", "الشحن", "shipping", "shipping"),
        ("hospitality", "الحجز", "reservation", "booking"),
        ("government", "جواز السفر", "passport", "passport"),
    ],
)
def test_builtin_domains(client, domain, source, translation, concept):
    settings = client.get(API + "/settings").json()
    profile = settings["domains"][domain]
    data = f"ar,good,bad\n{source},{translation},Other\n".encode()
    url = upload(client, data, config=dict(source="ar", models=["good", "bad"]), domain=domain)
    run = client.get(url + "/export/json").json()
    assert run["config"]["domain"] == dict(id=domain, label=profile["label"], focus=profile["focus"])
    assert run["config"]["rules"]["glossary"] == profile["glossary"]
    good, bad = run["results"][0]["candidates"]
    assert good["score"] == 100
    assert [flag["code"] for flag in bad["flags"]] == ["missing_" + concept]
    assert bad["score"] == 85


def test_domain_isolation_and_comparison(client):
    data = "ar,en\nالعملية,The transaction\n".encode()
    config = dict(source="ar", models=["en"])
    default = upload(client, data, config=config)
    finance = upload(client, data, config=config, domain="finance")
    assert client.get(default).json()["config"]["domain"]["id"] == "healthcare"
    assert client.get(default).json()["summary"]["en"]["flags"] == 1
    assert client.get(finance).json()["summary"]["en"]["flags"] == 0
    history = client.get(API + "/runs").json()["items"]
    assert {run["domain_label"] for run in history} == {"Healthcare", "Finance"}
    assert all("config" not in run for run in history)
    result = client.get(
        finance + "/regression", params=dict(baseline=default.split("/")[-1], left="en", right="en")
    )
    assert result.status_code == 422 and "same domain" in result.json()["detail"]


def test_custom_glossary_reports_and_cli(client, tmp_path):
    data = "ar,en\nاللغة,C++\nاللغة,language\nاللغة,C\n".encode()
    terms = json.dumps([dict(ar="لغة", en="C++ | language")])
    url = upload(
        client, data, config=dict(source="ar", models=["en"]), domain="custom", custom_glossary=terms
    )
    result = client.get(url + "/export/json").json()
    assert [r["candidates"][0]["score"] for r in result["results"]] == [100, 100, 85]
    assert result["results"][2]["candidates"][0]["flags"][0]["suggestion"] == "C++"
    assert result["config"]["rules"]["glossary"] == {"term_001": [["لغة"], ["C++", "language"]]}
    assert "domain" not in client.get(url + "?blind=true").json()["config"]
    rows = csv.DictReader(StringIO(client.get(url + "/export/csv").content.decode("utf-8-sig")))
    assert {row["domain"] for row in rows} == {"custom"}
    sheet = load_workbook(BytesIO(client.get(url + "/export/xlsx").content))["Run settings"]
    assert dict(sheet.values)["domain"] == "Custom glossary"
    src, path, dst = tmp_path / "dataset.csv", tmp_path / "terms.json", tmp_path / "out"
    src.write_bytes(data)
    path.write_text(terms, encoding="utf8")
    subprocess.run(
        [
            "transaudit",
            "compare",
            "--dataset",
            str(src),
            "--source",
            "ar",
            "--models",
            "en",
            "--domain",
            "custom",
            "--glossary",
            str(path),
            "--out",
            str(dst),
        ],
        check=True,
    )
    assert json.loads((dst / "report.json").read_text("utf8"))["summary"] == result["summary"]


@pytest.mark.parametrize(
    "options",
    [
        {"domain": "other"},
        {"domain": "general", "custom_glossary": "[]"},
        {"domain": "custom"},
        {"domain": "custom", "checks": "blank", "custom_glossary": '[{"ar":"لغة","en":"language"}]'},
        *[
            dict(domain="custom", custom_glossary=raw)
            for raw in (
                "bad",
                "[]",
                "{}",
                "[null]",
                '[{"ar":5,"en":null}]',
                '[{"ar":"a","en":"Hello"}]',
                '[{"ar":"لغة","en":"language|"}]',
                json.dumps([dict(ar="لغة", en="a" * 81)]),
                json.dumps([dict(ar="لغة", en="language")] * 2),
                json.dumps([dict(ar="لغة" + str(i), en="language") for i in range(51)]),
            )
        ],
    ],
)
def test_invalid_domain_input_creates_no_run(client, options):
    response = client.post(
        API + "/runs",
        files={"file": ("test.csv", sample.read_bytes())},
        data={"mapping": json.dumps(mapping), **options},
    )
    assert response.status_code == 422
    assert client.get(API + "/runs").json()["total"] == 0


def test_regression_intervals(client):
    url = upload(client)
    params = dict(baseline=url.split("/")[-1], left="model_a", right="model_b")
    assert "bootstrap" not in client.get(url + "/regression", params=params).json()
    r = client.get(url + "/regression", params=dict(**params, bootstrap=True))
    assert r.status_code == 200
    data = r.json()
    assert data["reference_pairs"] == data["bootstrap"]["source_groups"] == 39
    assert data["bootstrap"]["ci95"]["chrf"][1] < 0


def test_workflow(client, tmp_path):
    c = client
    assert c.get("/health").json()["status"] == "ok"
    raw = c.get(API + "/sample").content
    preview = c.post(API + "/preview", files={"file": ("sample.csv", raw)}).json()
    assert len(preview["rows"]) == 5
    url = upload(c, (ROOT / "examples/sample.xlsx").read_bytes(), "demo.xlsx")
    run = c.get(url).json()
    assert run["status"] == "complete" and run["processed"] == 52
    assert c.get(API + "/runs").json()["total"] == 1
    assert c.get(url + "/rows?offset=50").json()["items"][0]["position"] == 51
    assert (
        c.get(url + "/rows?severity=critical&category=Duration&model=model_b&different=true").json()[
            "total"
        ]
        >= 1
    )
    assert c.get(url + "/rows?q=الطبيب").json()["total"] >= 1
    dst = tmp_path / "cli"
    subprocess.run(
        ["transaudit", "compare", "--dataset", str(sample), "--models", *models, "--out", str(dst)],
        check=True,
    )
    assert json.loads((dst / "summary.json").read_text("utf8"))["summary"] == run["summary"]
    assert len(json.loads((dst / "report.json").read_text("utf8"))["results"]) == 52
    assert run["summary"]["model_b"]["blank"] > 0
    assert run["summary"]["model_b"]["rows"] == 52
    blind = c.get(url + "/rows?blind=true&limit=1")
    assert not any(m in blind.text + c.get(url + "?blind=true").text for m in models)
    assert blind.json() == c.get(url + "/rows?blind=true&limit=1").json()
    alias = run["aliases"]["model_b"]
    body = dict(
        model=alias,
        blind=True,
        revision=1,
        review=dict(
            decisions={"0": "confirmed", "1": "dismissed"}, notes="checked", correction="Two hours."
        ),
    )
    assert c.put(url + "/rows/1/review", json=body).status_code == 200
    assert c.put(url + "/rows/1/review", json=body).status_code == 409
    row = c.get(url + "/rows?limit=1").json()["items"][0]
    b = row["candidates"][1]
    assert b["review"]["notes"] == "checked" and "one hour" in b["text"]
    assert c.get(url).json()["summary"]["model_b"]["score"] == run["summary"]["model_b"]["score"]
    body.update(
        revision=2,
        model=run["aliases"]["model_c"],
        review={
            "missed": [
                dict(category="Unsupported addition", severity="major", explanation="Extra sentence.")
            ]
        },
    )
    assert c.put(url + "/rows/1/review", json=body).is_success
    body["review"]["no_error"] = True
    assert c.put(url + "/rows/1/review", json=body).status_code == 422
    body.update(revision=3, model=run["aliases"]["model_a"], review={"no_error": True})
    assert c.put(url + "/rows/1/review", json=body).is_success
    assert c.get(url + "/rows?status=no%20error").json()["total"] == 1
    report = c.get(url + "/export/json").json()
    assert report["summary"]["model_c"]["confirmed"] == 1
    excel = load_workbook(BytesIO(c.get(url + "/export/xlsx").content), read_only=True)
    assert excel.sheetnames == ["Summary", "Translations", "Findings", "Reviews", "Run settings"]
    assert len(list(excel["Reviews"].values)) == 4
    assert len(list(excel["Translations"].values)) == 157
    assert c.delete(url).status_code == 409
    assert c.delete(url + "?confirm=true").status_code == 204
    assert c.get(url).status_code == 404
    with c.app.state.auditor.store.session() as db:
        assert db.scalar(select(func.count()).select_from(Record)) == 0


def test_twenty_and_injection(client):
    c = client
    url = upload(
        c,
        ("source_ar,m1,m2,m3\n" + "مرحبا,=2+2,+x,@test\n" * 20).encode(),
        config=dict(source="source_ar", models=["m1", "m2", "m3"]),
    )
    data = c.get(url + "/export/json").json()
    assert sum(len(r["candidates"]) for r in data["results"]) == 60
    assert data["results"][0]["candidates"][0]["text"] == "=2+2"
    rows = list(csv.DictReader(StringIO(c.get(url + "/export/csv").content.decode("utf-8-sig"))))
    assert len(rows) == 60 and rows[0]["target_en"] == "'=2+2"
    sheet = load_workbook(BytesIO(c.get(url + "/export/xlsx").content))["Translations"]
    assert sheet.cell(2, 7).value == "'=2+2" and sheet.cell(2, 7).data_type == "s"
    assert c.post(API + "/preview", files={"file": ("bad.csv", b"a,a\n1,2")}).status_code == 422
    assert c.get(API + "/runs", headers={"origin": "https://example.org"}).status_code == 403
    assert c.get(API + "/runs", headers={"host": "example.org"}).status_code == 400

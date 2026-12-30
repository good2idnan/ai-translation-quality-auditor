"""Regression coverage for local configuration, interruptions and revised reviews."""

import json

import pytest
from fastapi.testclient import TestClient
from transaudit.api import create_app
from transaudit.config import Settings
from transaudit.engine import Engine, Rules
from transaudit.ingestion import Mapping, parse
from transaudit.review import Review
from transaudit.service import Auditor, Run
from transaudit.store import Store


@pytest.mark.parametrize(
    "source,target",
    [
        ("ما وصلني الرد", "I did not receive a reply."),
        ("ما قدرت أشوف", "I couldn't see."),
        ("ما كان فيه أحد", "Nobody was there."),
    ],
)
def test_dialect_scope(source, target):
    engine = Engine(Rules({}))
    assert not engine.flags(source, target)
    assert engine.flags(source, "I was there.")[0].code == "negation"


def test_docs_and_disabled_judge(tmp_path):
    cfg = Settings(
        _env_file=None,
        database_url="sqlite:///" + (tmp_path / "docs.db").as_posix(),
        judge_enabled=False,
    )
    with TestClient(create_app(cfg)) as c:
        assert c.get("/openapi.json").status_code == 200
        doc = c.get("/docs")
        assert "/api/v1/preview" in doc.text and "https://" not in doc.text
        response = c.post(
            "/api/v1/runs",
            files={"file": ("a.csv", "s,m\nمرحبا,Hi".encode())},
            data={"judge": "true", "mapping": json.dumps({"source": "s", "models": ["m"]})},
        )
        assert response.status_code == 422
        assert c.get("/api/v1/runs").json()["total"] == 0


def test_restart_revise_and_cancel(tmp_path):
    cfg = Settings(_env_file=None, database_url="sqlite:///" + (tmp_path / "audit.db").as_posix())
    table = parse("ar,e4b\nما عندي ألم,I have pain.\n".encode(), "a.csv", cfg)
    mapping = Mapping(source="ar", models=["e4b"])
    a = Auditor(Store(cfg.database_url), cfg)
    run, rows = a.prepare(table, mapping, "local.csv")
    a.process(run, rows)
    alias = run.aliases["e4b"]
    a.review(run.id, 1, alias, 1, Review(decisions={"0": "confirmed"}), True)
    a.store.engine.dispose()
    a = Auditor(Store(cfg.database_url), cfg)
    with a.store.session() as db:
        saved = db.get(Run, run.id)
        assert saved.aliases == run.aliases
        assert saved.summary["e4b"]["confirmed_rows"] == 1
    a.review(run.id, 1, alias, 2, Review(decisions={"0": "unsure"}), True)
    with a.store.session() as db:
        s = db.get(Run, run.id).summary["e4b"]
        assert s["unsure"] == 1 and s["reviewed"] == s["confirmed_rows"] == 0
    run, rows = a.prepare(table, mapping, "local.csv")
    a.jobs[run.id].set()
    a.process(run, rows)
    with a.store.session() as db:
        assert db.get(Run, run.id).status == "cancelled"
    a.store.engine.dispose()


def test_methods_independent():
    e = Engine(Rules({"doctor": [["الطبيب"], ["doctor"]]}, checks=("blank", "polarity")))
    result = e.evaluate("لم يحضر الطبيب", "He came.", "He didn't come.")
    assert result["flags"][0]["code"] == "negation" and result["reference_overlap"] is None
    assert result["semantic"] == "Not run"


def test_no_raw_feedback_in_logs(tmp_path, caplog):
    caplog.set_level("INFO")
    cfg = Settings(_env_file=None, database_url="sqlite:///" + (tmp_path / "logs.db").as_posix())
    service = Auditor(Store(cfg.database_url), cfg)
    run, rows = service.prepare(
        parse("s,m\nمثال,private synthetic string".encode(), "a.csv", cfg),
        Mapping(source="s", models=["m"]),
        "t.csv",
    )
    service.process(run, rows)
    assert "private synthetic string" not in caplog.text
    assert run.id in caplog.text
    service.store.engine.dispose()

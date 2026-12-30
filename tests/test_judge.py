"""Scripted provider responses test validation only and do not measure model quality."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from transaudit.api import create_app
from transaudit.config import ROOT, Settings
from transaudit.ingestion import Mapping, parse
from transaudit.judges import PROMPT_VERSION, OllamaJudge, configured
from transaudit.service import Auditor
from transaudit.store import Run, Store, records

CFG = Settings(_env_file=None, judge_enabled=True, judge_model="fixture-only")
table = parse((ROOT / "examples/sample.csv").read_bytes(), "sample.csv", CFG)
_, (key, source, reference, a, b, c) = table.records[0]
fixture = dict(
    category="unsupported_addition",
    severity="major",
    source=None,
    target="The hospital was very clean.",
    explanation="This sentence is unsupported by the source.",
)


def provider(response):
    def handle(req):
        assert req.url.host == "127.0.0.1"
        if req.url.path == "/api/show":
            return httpx.Response(200, json={"details": {"format": "gguf"}})
        body = json.loads(req.content)
        assert "tools" not in body and "model_c" not in req.content.decode()
        assert set(json.loads(body["messages"][1]["content"])) == {"source", "reference", "translation"}
        return httpx.Response(200, json={"done": True, "message": {"content": json.dumps(response)}})

    return OllamaJudge(CFG, httpx.MockTransport(handle))


def test_regression_c_fixture():
    state, flags = provider({"issues": [fixture]}).evaluate(source, c, reference)
    assert state == "Completed" and flags[0]["deduction"] == 0
    assert flags[0]["source"] is None and flags[0]["version"] == PROMPT_VERSION


@pytest.mark.parametrize(
    "issue",
    [
        {"target": "invented"},
        {"severity": "excellent"},
        {"source": "absent"},
        {"target": None},
        {"explanation": ""},
        {"category": "diagnosis"},
    ],
)
def test_bad_evidence(issue):
    assert provider({"issues": [{**fixture, **issue}]}).evaluate(source, c, reference) == (
        "Invalid output",
        [],
    )


@pytest.mark.parametrize(
    "code,state",
    [
        (302, "Service unavailable"),
        (404, "Model missing"),
        (500, "Service unavailable"),
        (0, "Timeout"),
        (200, "Local model unverified"),
    ],
)
def test_failures(code, state):
    def handle(req):
        if not code:
            raise httpx.ReadTimeout("fixture")
        return httpx.Response(
            code, headers={"Location": "https://example.org"}, json={"remote_host": "example.org"}
        )

    assert OllamaJudge(CFG, httpx.MockTransport(handle)).evaluate(source, c, "") == (state, [])


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org:11434",
        "https://127.0.0.1:11434",
        "http://127.0.0.1:3/x",
        "http://127.0.0.1:0",
        "http://127.0.0.1:3@host",
    ],
)
def test_configuration(url):
    assert not configured(Settings(judge_url=url, judge_enabled=True, judge_model="x"))
    assert not configured(Settings(judge_enabled=True, judge_model="test:cloud"))
    assert not configured(Settings(_env_file=None))


def test_opt_in_and_persistence(tmp_path):
    cfg = CFG.model_copy(update={"database_url": f"sqlite:///{tmp_path.as_posix()}/a.db"})
    with TestClient(create_app(cfg)) as client:
        client.app.state.auditor.judge = provider({"issues": [fixture]})

        def upload(opt):
            res = client.post(
                "/api/v1/runs",
                files={"file": ("a.csv", ("s,m\n" + source + ',"' + c + '"\n').encode())},
                data={"judge": opt, "mapping": json.dumps({"source": "s", "models": ["m"]})},
            )
            return client.get("/api/v1/runs/" + res.json()["id"] + "/export/json").json()

        off = upload("false")
        on = upload("true")
        assert off["summary"]["m"]["judge_completed"] == 0
        assert on["summary"]["m"]["judge_flags"] == 1
        assert on["summary"]["m"]["score"] == off["summary"]["m"]["score"] == 100
        assert on["config"]["judge"]["model"] == "fixture-only"


def test_cancel_preserves_rules():
    store = Store("sqlite://")
    svc = Auditor(store, CFG)
    one = parse("s,m,n\nمرحبا,hi,hello\n".encode(), "a.csv", CFG)
    run, rows = svc.prepare(one, Mapping(source="s", models=["m", "n"]), "example", judge=True)

    class Cancelling:
        def evaluate(self, *args):
            svc.jobs[run.id].set()
            return "Timeout", []

    svc.judge = Cancelling()
    svc.process(run, rows)
    with store.session() as db:
        obj = db.get(Run, run.id)
        assert obj.status == "cancelled" and obj.summary["m"]["judge_failures"] == 1
        assert obj.summary["m"]["score"] == obj.summary["n"]["score"] == 100
        assert next(records(db, run.id)).payload["candidates"][1]["semantic"] == "Cancelled"

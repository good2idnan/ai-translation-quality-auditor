"""Local model discovery, explicit selection and audit provenance."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from transaudit.api import create_app
from transaudit.config import Settings
from transaudit.judges import DiscoveryError, local_models, picker_available

MODELS = "/api/v1/judge/models"
RUNS = "/api/v1/runs"


def settings(tmp_path, **options):
    return Settings(_env_file=None, database_url=f"sqlite:///{tmp_path.as_posix()}/test.db", **options)


def upload(client, model=None, *, enabled=True):
    data = {"judge": str(enabled), "mapping": json.dumps({"source": "src", "models": ["out"]})}
    if model is not None:
        data["judge_model"] = model
    return client.post(
        RUNS, files={"file": ("example.csv", "src,out\nمرحبا,Hello\n".encode())}, data=data
    )


@pytest.fixture
def ollama(monkeypatch):
    requests = []
    tags = [
        {"name": "second:4b", "size": 4000},
        {"model": "first:latest"},
        {"name": "second:4b"},
        {"name": "large:cloud"},
        {"name": "hosted", "remote_host": "external"},
        {"name": "alias"},
        {"name": "embedding"},
        {"name": "deleted"},
        {"name": "../unsafe"},
        {"name": "http://example.org"},
        None,
    ]

    def respond(self, req):
        assert req.url.host == "127.0.0.1" and req.url.port == 11434
        body = json.loads(req.read()) if req.method == "POST" else {}
        requests.append((req.url.path, body.get("model")))
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": tags})
        if req.url.path == "/api/show":
            assert set(body) == {"model"}
            name = body["model"]
            assert name in {"first:latest", "second:4b", "alias", "embedding", "deleted"}
            if name == "deleted":
                return httpx.Response(404)
            return httpx.Response(
                200,
                json={
                    "details": {"format": "gguf"},
                    "capabilities": ["embedding" if name == "embedding" else "completion"],
                    "remote_model": "remote" if name == "alias" else None,
                },
            )
        assert req.url.path == "/api/chat"
        return httpx.Response(200, json={"done": True, "message": {"content": '{"issues":[]}'}})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", respond)
    return requests, tags


def test_inventory_and_per_run_choice(tmp_path, ollama):
    calls, _ = ollama
    cfg = settings(tmp_path, judge_enabled=True, judge_model="first")
    with TestClient(create_app(cfg)) as c:
        info = c.get(MODELS)
        assert info.status_code == 200
        assert info.json() == {
            "models": [{"name": "first:latest", "size": None}, {"name": "second:4b", "size": 4000}],
            "default": "first:latest",
        }
        assert not any(path == "/api/chat" for path, _ in calls)
        for model in ["second:4b", "first:latest"]:
            run = upload(c, model)
            assert run.status_code == 202, run.text
            url = RUNS + "/" + run.json()["id"]
            report = c.get(url + "/export/json").json()
            assert report["config"]["judge"]["model"] == model
            assert report["summary"]["out"]["judge_completed"] == 1
            assert model not in c.get(url + "?blind=true").text
        assert [m for path, m in calls if path == "/api/chat"] == ["second:4b", "first:latest"]
        assert cfg.judge_model == "first"


def test_local_opt_in_and_stale_choice(tmp_path, ollama):
    calls, tags = ollama
    cfg = settings(tmp_path)
    with TestClient(create_app(cfg)) as c:
        info = c.get("/api/v1/settings").json()
        assert info["judge_picker"] and not info["judge"]
        assert upload(c, enabled=False).status_code == 202
        assert upload(c, "second:4b", enabled=False).status_code == 422
        assert upload(c).status_code == 422
        assert calls == []
        assert upload(c, "second:4b").status_code == 202
        assert not cfg.judge_enabled and not cfg.judge_model
        calls.clear()
        for name in [
            "alias",
            "embedding",
            "not-installed",
            "large:cloud",
            "http://external",
            "deleted",
        ]:
            assert upload(c, name).status_code == 422
        tags.clear()
        assert c.get(MODELS).json()["models"] == []
        assert upload(c, "second:4b").status_code == 422
        assert not any(path == "/api/chat" for path, _ in calls)
        assert c.get(RUNS).json()["total"] == 2


@pytest.mark.parametrize("options", [{"judge_enabled": False}, {"judge_url": "https://example.org"}])
def test_operator_lock(tmp_path, ollama, options):
    with TestClient(create_app(settings(tmp_path, **options))) as c:
        assert c.get(MODELS).status_code == 403
        assert upload(c, "second:4b").status_code == 422
        assert ollama[0] == []
    assert not picker_available(settings(tmp_path, team_file=tmp_path / "roster"))
    assert picker_available(settings(tmp_path, team_file=tmp_path / "roster", judge_enabled=True))


@pytest.mark.parametrize("code", [0, 200, 302, 500])
def test_unavailable_or_invalid_inventory(tmp_path, code):
    def respond(req):
        assert req.url.path == "/api/tags"
        if not code:
            raise httpx.ReadTimeout("private error")
        return httpx.Response(code, headers={"Location": "https://example.org"}, json={"models": None})

    with pytest.raises(DiscoveryError, match="Ollama"):
        local_models(settings(tmp_path), transport=httpx.MockTransport(respond))


def test_inventory_failure_does_not_block_rules(tmp_path, monkeypatch):
    def offline(self, request):
        raise httpx.ConnectError("private error")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", offline)
    with TestClient(create_app(settings(tmp_path))) as c:
        assert c.get(MODELS).status_code == 503
        response = upload(c, "second:4b")
        assert response.status_code == 503 and "private" not in response.text
        assert upload(c, enabled=False).status_code == 202

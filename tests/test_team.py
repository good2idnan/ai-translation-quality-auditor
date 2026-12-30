import json
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from transaudit.access import COOKIE, Access, Member, issue
from transaudit.api import create_app
from transaudit.config import Settings
from transaudit.operations import copy_database, retention
from transaudit.store import Assignment, Record, Run, Store, Vote

API = "/api/v1"


def config(tmp_path):
    return Settings(
        _env_file=None, database_url=f"sqlite:///{tmp_path.as_posix()}/test.db", team_file=None
    )


def start(c):
    response = c.post(
        API + "/runs",
        files={
            "file": ("private.csv", "ar,engine_x\nلا يوجد ألم,There is pain.\nشكرا,Thanks.".encode())
        },
        data={"mapping": json.dumps(dict(source="ar", models=["engine_x"]))},
    )
    assert response.status_code == 202, response.text
    url = API + "/runs/" + response.json()["id"]
    assert c.get(url).json()["status"] == "complete"
    return url


@pytest.fixture
def team(tmp_path):
    cfg = config(tmp_path)
    cfg.team_file = tmp_path / "team.json"
    users = {
        "owner": "manager",
        "alice": "reviewer",
        "ben": "reviewer",
        "cara": "adjudicator",
        "dan": "reviewer",
        "other": "manager",
    }
    keys = {
        name: issue(
            cfg.team_file,
            Member(name=name, workspace="south" if name == "other" else "north", role=role),
        )
        for name, role in users.items()
    }
    with TestClient(create_app(cfg)) as c:

        def login(name):
            c.post(API + "/logout")
            assert c.post(API + "/login", json={"key": keys[name]}).json()["role"] == users[name]
            assert keys[name] not in cfg.team_file.read_text()

        yield c, login


def test_sessions_and_fail_closed(team, tmp_path):
    c, login = team
    assert c.get(API + "/runs").status_code == 401
    assert c.get(API + "/judge/models").status_code == 401
    login("alice")
    assert c.get(API + "/judge/models").status_code == 403
    c.post(API + "/logout")
    assert c.post(API + "/login", json={"key": "invalid"}).status_code == 401
    login("owner")
    assert c.get(API + "/session").json()["member"]["name"] == "owner"
    old = c.cookies[COOKIE]
    who, _ = c.app.state.access.sessions[old]
    c.app.state.access.sessions[old] = who, 0
    assert c.get(API + "/settings").status_code == 401
    login("owner")
    saved = c.cookies[COOKIE]
    c.post(API + "/logout")
    assert c.get(API + "/runs", headers={"cookie": f"{COOKIE}={saved}"}).status_code == 401
    with pytest.raises(FileNotFoundError):
        Access(tmp_path / "missing.json", 60)
    for workspace in ("local", "north"):
        with pytest.raises(ValueError):
            issue(tmp_path / "team.json", Member(name="owner", workspace=workspace, role="manager"))


def test_tenant_boundaries(team):
    c, login = team
    login("owner")
    url = start(c)
    rid = url.split("/")[-1]
    login("other")
    assert c.get(API + "/runs").json()["total"] == 0
    assert c.get(API + "/activity").json() == []
    assert len(c.get(API + "/team/members").json()) == 1
    for part in ["", "/rows", "/export/json", "/labels", "/panel"]:
        assert c.get(url + part).status_code == 404
    for part in ["/validation", "/cancel"]:
        assert c.post(url + part).status_code == 404
    assert (
        c.put(
            url + "/rows/1/review", json=dict(model="engine_x", revision=1, review=dict(no_error=True))
        ).status_code
        == 404
    )
    assert c.delete(url + "?confirm=true").status_code == 404
    own = start(c)
    assert (
        c.get(
            own + "/regression", params=dict(baseline=rid, left="engine_x", right="engine_x")
        ).status_code
        == 404
    )
    login("owner")
    assert c.get(API + "/runs").json()["total"] == 1
    assert c.get(own).status_code == 404


def test_independent_adjudication(team):
    c, login = team
    login("owner")
    url = start(c)
    rid = url.split("/")[-1]
    endpoint = API + "/team/tasks/" + rid
    panel = dict(first="alice", second="ben", adjudicator="cara")
    assert c.post(url + "/panel", json={**panel, "second": "alice"}).status_code == 422
    assert c.post(url + "/panel", json=panel).status_code == 201
    assert c.post(url + "/panel", json=panel).status_code == 409
    login("dan")
    assert c.get(API + "/team/tasks").json() == []
    assert c.get(endpoint).status_code == 404
    for person in ["alice", "ben"]:
        login(person)
        for part in [
            "/runs",
            "/activity",
            "/team/members",
            f"/runs/{rid}/labels?panel=true",
            f"/runs/{rid}/export/json",
        ]:
            assert c.get(API + part).status_code == 403
        item = c.get(endpoint)
        assert all(
            s not in item.text
            for s in ("private.csv", "engine_x", "opinions", "alice", "sensitive note")
        )
        alias = item.json()["alias"]
        for i in (1, 2):
            rating = {"Polarity": "critical"} if person == "alice" and i == 1 else {}
            ballot = dict(position=i, alias=alias, rating=rating, comment="sensitive note")
            assert c.post(endpoint, json=ballot).status_code == 201
            assert c.post(endpoint, json=ballot).status_code == 409
        assert c.get(endpoint).json() == {"remaining": 0}
        login("cara")
        if person == "alice":
            assert c.get(endpoint).json() == {"remaining": 0}
            assert c.post(endpoint, json=ballot).status_code == 409
    conflict = c.get(endpoint).json()
    assert conflict["remaining"] == 1 and conflict["position"] == 1
    assert conflict["opinions"][0]["comment"] == "sensitive note"
    assert "alice" not in json.dumps(conflict)
    login("owner")
    assert c.get(url + "/panel").json()["unresolved"] == 1
    assert c.post(url + "/validation").json()["resolved"] == 1
    login("cara")
    assert (
        c.post(
            endpoint, json=dict(position=1, alias=alias, rating={"Polarity": "critical"})
        ).status_code
        == 201
    )
    login("owner")
    assert c.get(url + "/panel").json()["adjudicated"] == 1
    labels = c.get(url + "/labels?panel=true")
    assert "sensitive note" not in labels.text
    result = c.post(url + "/validation").json()
    assert result["resolved"] == 2 and result["agreement"]["disagreements"] == 1
    assert c.post(url + "/validation", files={"file": ("f.json", labels.content)}).json() == result
    assert c.post(url + "/validation", files={"file": ("f.json", b"{}")}).status_code == 422
    assert c.delete(url + "?confirm=true").status_code == 204
    log = c.get(API + "/activity")
    assert "sensitive note" not in log.text and "شكرا" not in log.text
    assert log.json()[0]["action"] == "run.deleted"
    assert sum(e["action"] == "panel.decision" for e in log.json()) == 5
    with c.app.state.auditor.store.session() as db:
        for table in (Assignment, Vote, Record):
            assert db.scalar(select(func.count()).select_from(table)) == 0


def concurrent_reviews(cfg):
    with TestClient(create_app(cfg)) as c:
        url = start(c)

        def save(n):
            return c.put(
                url + "/rows/1/review",
                json=dict(model="engine_x", revision=1, review=dict(no_error=True, notes=str(n))),
            ).status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            assert sorted(pool.map(save, range(4))) == [200, 409, 409, 409]
        assert c.get(url + "/rows").json()["items"][0]["revision"] == 2
        assert c.delete(url + "?confirm=true").status_code == 204
        with c.app.state.auditor.store.session() as db:
            assert db.scalar(select(func.count()).select_from(Record)) == 0


def test_simultaneous_edits(tmp_path):
    concurrent_reviews(config(tmp_path))


def test_recovery_retention(tmp_path):
    cfg = config(tmp_path)
    with TestClient(create_app(cfg)) as c:
        url = start(c)
        second = start(c)
        with c.app.state.auditor.store.session() as db:
            db.get(Run, url.split("/")[-1]).created = "2000-01-01"
            db.get(Run, second.split("/")[-1]).status = "running"
            db.commit()
    backup = tmp_path / "backup.db"
    restored = tmp_path / "restored.db"
    copy_database(tmp_path / "test.db", backup)
    with pytest.raises(FileExistsError):
        copy_database(tmp_path / "test.db", backup)
    assert retention(cfg, "other", 1, True)["ids"] == []
    assert retention(cfg, "local", 1, False)["ids"] == [url.split("/")[-1]]
    with TestClient(create_app(cfg)) as c:
        assert c.get(url).is_success
        assert c.get(second).json()["status"] == "interrupted"
    assert retention(cfg, "local", 1, True)["ids"] == [url.split("/")[-1]]
    with TestClient(create_app(cfg)) as c:
        assert c.get(url).status_code == 404
        assert c.get(second).is_success
    copy_database(backup, restored)
    with TestClient(
        create_app(cfg.model_copy(update={"database_url": f"sqlite:///{restored.as_posix()}"}))
    ) as c:
        assert c.get(url + "/rows").json()["total"] == 2


def upgrade_old_db(cfg):
    with TestClient(create_app(cfg)) as c:
        url = start(c)
    engine = create_engine(cfg.database_url)
    # Construct a v2 database only in a fresh test schema.
    with engine.begin() as conn:
        for table in ("votes", "assignments", "activity"):
            conn.execute(text("DROP TABLE " + table))
        conn.execute(text("DROP INDEX ix_workspace_runs"))
        conn.execute(text("ALTER TABLE runs DROP COLUMN workspace"))
        conn.execute(text("DELETE FROM transaudit_versions WHERE version=3"))
    engine.dispose()
    with TestClient(create_app(cfg)) as c:
        assert c.get(url + "/rows").json()["total"] == 2
        assert c.get(API + "/activity").json() == []
        assert c.delete(url + "?confirm=true").is_success
    Store(cfg.database_url).engine.dispose()


def test_upgrade_sqlite(tmp_path):
    upgrade_old_db(config(tmp_path))


@pytest.mark.skipif(
    not os.getenv("TRANSAUDIT_TEST_POSTGRES_URL"), reason="No disposable PostgreSQL service configured"
)
def test_postgresql(tmp_path):
    url = make_url(os.environ["TRANSAUDIT_TEST_POSTGRES_URL"])
    assert url.drivername == "postgresql+psycopg"
    schema = "test_" + uuid4().hex
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("CREATE SCHEMA " + schema))
    try:
        cfg = config(tmp_path)
        cfg.database_url = url.update_query_dict(
            {"options": "-csearch_path=" + schema}
        ).render_as_string(hide_password=False)
        upgrade_old_db(cfg)
        concurrent_reviews(cfg)
    finally:
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA " + schema + " CASCADE"))
        engine.dispose()

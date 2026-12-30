"""Local team credentials. Only random high-entropy access keys are accepted."""

import hashlib
import json
import os
import secrets
import time
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

Role = Literal["manager", "reviewer", "adjudicator"]
COOKIE = "transaudit_session"
NAME = r"^[A-Za-z][A-Za-z0-9_-]{1,39}$"


class Member(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    workspace: str = Field(pattern=NAME)
    name: str = Field(pattern=NAME)
    role: Role


class Identity(Member):
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class Login(BaseModel):
    key: str = Field(min_length=1, max_length=128)


LOCAL = Member(workspace="local", name="local", role="manager")


def digest(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def roster(path: Path) -> list[Identity]:
    members = TypeAdapter(list[Identity]).validate_json(path.read_bytes())
    if (
        not members
        or len({(m.workspace, m.name) for m in members}) != len(members)
        or len({m.digest for m in members}) != len(members)
        or any(m.workspace == "local" for m in members)
    ):
        raise ValueError(
            "Invalid team file. Use distinct users and keys and reserve 'local' for single-user mode."
        )
    return members


def issue(path: Path, member: Member) -> str:
    if member.workspace == "local":
        raise ValueError("Use a workspace name other than local.")
    path.parent.mkdir(parents=True, exist_ok=True)
    members = roster(path) if path.exists() else []
    if any((m.workspace, m.name) == (member.workspace, member.name) for m in members):
        raise ValueError("User already exists.")
    secret = secrets.token_urlsafe(32)
    members.append(Identity(**member.model_dump(), digest=digest(secret)))
    temp = path.with_suffix(".new")
    with temp.open("x", encoding="utf8") as out:
        os.chmod(temp, 0o600)
        json.dump([m.model_dump() for m in members], out, indent=2)
    temp.replace(path)
    return secret


class Access:
    def __init__(self, path: Path | None, ttl: int):
        self.enabled = path is not None
        self.members = (
            {m.digest: Member(workspace=m.workspace, name=m.name, role=m.role) for m in roster(path)}
            if path
            else {}
        )
        self.sessions: dict[str, tuple[Member, float]] = {}
        self.ttl = ttl
        self.lock = Lock()

    def identify(self, request: Request) -> Member | None:
        if not self.enabled:
            return LOCAL
        session = self.sessions.get(request.cookies.get(COOKIE, ""))
        return session[0] if session and session[1] > time.monotonic() else None

    def login(self, data: Login, response: Response) -> Member:
        who = self.members.get(digest(data.key))
        if not who:
            raise HTTPException(401, "Invalid access key.")
        now = time.monotonic()
        sid = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions = {k: v for k, v in self.sessions.items() if v[1] > now}
            if len(self.sessions) >= 1000:
                raise HTTPException(429, "Session limit reached.")
            self.sessions[sid] = (who, now + self.ttl)
        response.set_cookie(
            COOKIE, sid, httponly=True, samesite="strict", max_age=self.ttl, path="/api/v1"
        )
        return who

    def logout(self, request: Request, response: Response):
        with self.lock:
            self.sessions.pop(request.cookies.get(COOKIE, ""), None)
        response.delete_cookie(COOKIE, path="/api/v1")


def current(request: Request) -> Member:
    who = request.app.state.access.identify(request)
    if who is None:
        raise HTTPException(401, "Sign in with a local access key.")
    return who


def manager(request: Request) -> Member:
    who = current(request)
    if who.role != "manager":
        raise HTTPException(403, "Manager access required.")
    return who

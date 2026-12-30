"""A single-process SQLAlchemy store. Each row is an optimistic concurrency boundary."""

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import JSON, ForeignKey, Integer, String, create_engine, event, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.pool import StaticPool

from .access import Member


class Base(DeclarativeBase):
    pass


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace: Mapped[str] = mapped_column(String(40), default="local", server_default="local")
    name: Mapped[str] = mapped_column(String(200))
    created: Mapped[str] = mapped_column(String(40))
    digest: Mapped[str] = mapped_column(String(64))
    config: Mapped[dict] = mapped_column(JSON)
    aliases: Mapped[dict] = mapped_column(JSON)
    total: Mapped[int]
    processed: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(30), default="running")
    summary: Mapped[dict] = mapped_column(JSON, default=dict)


class Record(Base):
    __tablename__ = "records"
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {"version_id_col": revision}


class Assignment(Base):
    __tablename__ = "assignments"
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    first: Mapped[str] = mapped_column(String(40))
    second: Mapped[str] = mapped_column(String(40))
    adjudicator: Mapped[str] = mapped_column(String(40))


class Vote(Base):
    __tablename__ = "votes"
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    model: Mapped[str] = mapped_column(String(120), primary_key=True)
    user: Mapped[str] = mapped_column(String(40), primary_key=True)
    rating: Mapped[dict] = mapped_column(JSON)
    comment: Mapped[str] = mapped_column(String(1000))
    created: Mapped[str] = mapped_column(String(40))


class Activity(Base):
    __tablename__ = "activity"
    id: Mapped[int] = mapped_column(primary_key=True)
    workspace: Mapped[str] = mapped_column(String(40), index=True)
    actor: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(48))
    run_id: Mapped[str] = mapped_column(String(32))
    created: Mapped[str] = mapped_column(String(40))
    details: Mapped[dict] = mapped_column(JSON)


def log_action(db: Session, who: Member, action: str, rid: str, **details):
    db.add(
        Activity(
            workspace=who.workspace,
            actor=who.name,
            action=action,
            run_id=rid,
            created=datetime.now(timezone.utc).isoformat(),
            details=details,
        )
    )


def initial_schema(connection):
    Base.metadata.create_all(connection)


def add_history_index(connection):
    connection.execute(text("CREATE INDEX ix_runs_created ON runs (created)"))


def add_team_tables(connection):
    if "workspace" not in {c["name"] for c in inspect(connection).get_columns("runs")}:
        connection.execute(
            text("ALTER TABLE runs ADD COLUMN workspace VARCHAR(40) NOT NULL DEFAULT 'local'")
        )
    Base.metadata.create_all(connection)
    connection.execute(text("CREATE INDEX ix_workspace_runs ON runs (workspace,created)"))


MIGRATIONS = [initial_schema, add_history_index, add_team_tables]


class Store:
    def __init__(self, url: str):
        parsed = make_url(url)
        options = {}
        if parsed.get_backend_name() == "sqlite":
            if parsed.database in (None, "", ":memory:"):
                options["poolclass"] = StaticPool
            else:
                Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
            options["connect_args"] = {"check_same_thread": False, "timeout": 15}
        self.engine = create_engine(url, hide_parameters=True, **options)
        if parsed.get_backend_name() == "sqlite":

            @event.listens_for(self.engine, "connect")
            def pragmas(dbapi, record):
                dbapi.execute("PRAGMA foreign_keys=ON")

        with self.engine.begin() as conn:
            conn.execute(
                text("CREATE TABLE IF NOT EXISTS transaudit_versions (version INTEGER PRIMARY KEY)")
            )
            version = conn.scalar(text("SELECT COALESCE(MAX(version),0) FROM transaudit_versions"))
            if version > len(MIGRATIONS):
                raise RuntimeError("Database requires a newer application.")
            for i, step in enumerate(MIGRATIONS, 1):
                if i > version:
                    step(conn)
                    conn.execute(text("INSERT INTO transaudit_versions VALUES (:v)"), dict(v=i))

    def session(self) -> Session:
        return Session(self.engine, expire_on_commit=False)


def records(db: Session, rid: str) -> Iterator[Record]:
    query = select(Record).where(Record.run_id == rid).order_by(Record.position)
    yield from db.scalars(query.execution_options(yield_per=50))

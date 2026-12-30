"""Validation, revision matching and independent, blinded team assessments."""

from datetime import datetime, timezone
from typing import get_args

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .access import Member, current, manager
from .metrics import paired
from .service import describe
from .store import Activity, Assignment, Record, Run, Vote, log_action, records
from .validation import Category, Labels, Rating, template, validate


class Panel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first: str
    second: str
    adjudicator: str


class Ballot(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    position: int = Field(ge=1)
    alias: str
    rating: Rating
    comment: str = Field(default="", max_length=1000)


def scoped(db: Session, rid: str, who: Member) -> Run:
    run = db.get(Run, rid)
    if not run or run.workspace != who.workspace:
        raise HTTPException(404, "Evaluation not found.")
    if run.status != "complete":
        raise HTTPException(409, "Wait for a complete evaluation.")
    return run


def assigned(db: Session, rid: str, who: Member) -> tuple[Run, Assignment]:
    run = scoped(db, rid, who)
    panel = db.get(Assignment, rid)
    if not panel or not (
        (who.role == "reviewer" and who.name in (panel.first, panel.second))
        or (who.role == "adjudicator" and who.name == panel.adjudicator)
    ):
        raise HTTPException(404, "Assignment not found.")
    return run, panel


def indexed(db: Session, rid: str) -> dict:
    return {
        (v.position, v.model, v.user): v for v in db.scalars(select(Vote).where(Vote.run_id == rid))
    }


def pending(panel: Assignment, who: Member, votes: dict, i: int, model: str) -> bool:
    if (i, model, who.name) in votes:
        return False
    if who.role == "reviewer":
        return True
    a, b = [votes.get((i, model, name)) for name in (panel.first, panel.second)]
    return bool(a and b and a.rating != b.rating)


def panel_labels(db: Session, run: Run, rows: list[dict]) -> Labels:
    panel = db.get(Assignment, run.id)
    if not panel:
        raise HTTPException(409, "Assign the review team first.")
    votes = indexed(db, run.id)
    labels = template(rows)
    positions = {r["id"]: i for i, r in enumerate(rows, 1)}
    for a in labels.annotations:
        for role, user in [
            ("first", panel.first),
            ("second", panel.second),
            ("final", panel.adjudicator),
        ]:
            vote = votes.get((positions[a.id], a.model, user))
            if vote:
                setattr(a, role, vote.rating)
    return labels


def research_routes(app: FastAPI) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    def session():
        return app.state.auditor.store.session()

    def report(db: Session, rid: str, who: Member) -> dict:
        run = scoped(db, rid, who)
        return dict(**describe(run), results=[r.payload for r in records(db, rid)])

    @router.get("/runs/{rid}/regression")
    def compare(
        rid: str,
        baseline: str,
        left: str,
        right: str,
        bootstrap: bool = False,
        who: Member = Depends(manager),
    ):
        with session() as db:
            before = report(db, baseline, who)
            after = before if rid == baseline else report(db, rid, who)
        try:
            return paired(before, after, left, right, bootstrap=bootstrap)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get("/runs/{rid}/labels")
    def labels(
        rid: str,
        panel: bool = False,
        per_stratum: int | None = Query(None, ge=1, le=5000),
        who: Member = Depends(manager),
    ):
        with session() as db:
            run = scoped(db, rid, who)
            rows = [r.payload for r in records(db, rid)]
            data = panel_labels(db, run, rows) if panel else template(rows, per_stratum)
            log_action(db, who, "labels.exported", rid, panel=panel, count=len(data.annotations))
            db.commit()
            return JSONResponse(
                data.model_dump(),
                headers={"Content-Disposition": f'attachment; filename="labels-{run.id[:8]}.json"'},
            )

    @router.post("/runs/{rid}/validation")
    def validation(rid: str, file: UploadFile | None = None, who: Member = Depends(manager)):
        with session() as db:
            run = scoped(db, rid, who)
            rows = [r.payload for r in records(db, rid)]
            try:
                if file:
                    limit = app.state.auditor.cfg.expanded_bytes
                    raw = file.file.read(limit + 1)
                    if len(raw) > limit:
                        raise HTTPException(413, "Label file exceeds the expanded size limit.")
                    labels = Labels.model_validate_json(raw)
                else:
                    labels = panel_labels(db, run, rows)
                result = validate(rows, labels)
                result.update(run=rid, rule_version=run.config["rules"]["version"])
                log_action(
                    db,
                    who,
                    "validation.completed",
                    rid,
                    resolved=result["resolved"],
                    labels=result["labels_sha256"],
                )
                db.commit()
                return result
            except ValidationError as exc:
                issue = exc.errors(include_input=False)[0]
                raise HTTPException(
                    422,
                    "Invalid labels at "
                    + ".".join(map(str, issue["loc"]))
                    + ". Check the template and category spelling.",
                ) from exc
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc

    @router.get("/activity")
    def activity(
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
        who: Member = Depends(manager),
    ):
        with session() as db:
            events = db.scalars(
                select(Activity)
                .where(Activity.workspace == who.workspace)
                .order_by(Activity.id.desc())
                .limit(limit)
                .offset(offset)
            )
            return [
                dict(
                    id=e.id,
                    actor=e.actor,
                    action=e.action,
                    created=e.created,
                    run_id=e.run_id,
                    details=e.details,
                )
                for e in events
            ]

    @router.get("/team/members")
    def members(who: Member = Depends(manager)):
        return [m for m in app.state.access.members.values() if m.workspace == who.workspace]

    @router.post("/runs/{rid}/panel", status_code=201)
    def assign(rid: str, data: Panel, who: Member = Depends(manager)):
        with session() as db:
            scoped(db, rid, who)
            eligible = {m.name: m.role for m in members(who)}
            if (
                data.first == data.second
                or eligible.get(data.first) != "reviewer"
                or eligible.get(data.second) != "reviewer"
                or eligible.get(data.adjudicator) != "adjudicator"
            ):
                raise HTTPException(
                    422, "Choose two distinct reviewers and one adjudicator in this workspace."
                )
            db.add(Assignment(run_id=rid, **data.model_dump()))
            log_action(db, who, "panel.assigned", rid, **data.model_dump())
            try:
                db.commit()
            except IntegrityError as exc:
                raise HTTPException(409, "This assignment is already frozen.") from exc
            return data

    @router.get("/runs/{rid}/panel")
    def status(rid: str, who: Member = Depends(manager)):
        with session() as db:
            run = scoped(db, rid, who)
            p = db.get(Assignment, rid)
            if not p:
                return None
            rows = [r.payload for r in records(db, rid)]
            annotations = panel_labels(db, run, rows).annotations
            return dict(
                first=p.first,
                second=p.second,
                adjudicator=p.adjudicator,
                total=len(annotations),
                first_done=sum(a.first is not None for a in annotations),
                second_done=sum(a.second is not None for a in annotations),
                unresolved=sum(
                    a.first is not None
                    and a.second is not None
                    and a.first != a.second
                    and a.final is None
                    for a in annotations
                ),
                adjudicated=sum(a.final is not None for a in annotations),
            )

    @router.get("/team/tasks")
    def tasks(who: Member = Depends(current)):
        with session() as db:
            assignments = db.execute(
                select(Run, Assignment)
                .join(Assignment, Assignment.run_id == Run.id)
                .where(Run.workspace == who.workspace)
                .order_by(Run.created.desc())
            )
            return [
                dict(id=r.id, created=r.created, total=r.total * len(r.aliases))
                for r, p in assignments
                if (who.role == "reviewer" and who.name in (p.first, p.second))
                or (who.role == "adjudicator" and who.name == p.adjudicator)
            ]

    @router.get("/team/tasks/{rid}")
    def next_task(rid: str, who: Member = Depends(current)):
        with session() as db:
            run, panel = assigned(db, rid, who)
            votes = indexed(db, rid)
            remaining = 0
            target = None
            for i in range(1, run.total + 1):
                for model in sorted(run.aliases, key=run.aliases.get):
                    if pending(panel, who, votes, i, model):
                        remaining += 1
                        if target is None:
                            target = (i, model)
            if target is None:
                return {"remaining": 0}
            i, model = target
            row = db.get(Record, (rid, i)).payload
            text = next(c["text"] for c in row["candidates"] if c["model"] == model)
            response = dict(
                remaining=remaining,
                position=i,
                alias=run.aliases[model],
                source=row["source"],
                reference=row["reference"],
                text=text,
                categories=get_args(Category),
            )
            if who.role == "adjudicator":
                response["opinions"] = [
                    dict(rating=v.rating, comment=v.comment)
                    for v in (votes[i, model, panel.first], votes[i, model, panel.second])
                ]
            return response

    @router.post("/team/tasks/{rid}", status_code=201)
    def vote(rid: str, data: Ballot, who: Member = Depends(current)):
        with session() as db:
            run, panel = assigned(db, rid, who)
            model = next((m for m, alias in run.aliases.items() if alias == data.alias), None)
            if model is None or data.position > run.total:
                raise HTTPException(404, "Unknown candidate.")
            votes = {
                (v.position, v.model, v.user): v
                for v in db.scalars(
                    select(Vote).where(
                        Vote.run_id == rid, Vote.position == data.position, Vote.model == model
                    )
                )
            }
            if not pending(panel, who, votes, data.position, model):
                raise HTTPException(409, "Already submitted or not awaiting adjudication.")
            db.add(
                Vote(
                    run_id=rid,
                    position=data.position,
                    model=model,
                    user=who.name,
                    rating=data.rating,
                    comment=data.comment,
                    created=datetime.now(timezone.utc).isoformat(),
                )
            )
            log_action(
                db, who, "panel.decision", rid, position=data.position, alias=data.alias, role=who.role
            )
            try:
                db.commit()
            except IntegrityError as exc:
                raise HTTPException(409, "Decision already recorded.") from exc
            return {"saved": True}

    return router

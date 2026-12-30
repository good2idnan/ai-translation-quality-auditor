"""Versioned HTTP boundary. A single application process owns local jobs."""

from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    FastAPI,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.orm.exc import StaleDataError
from starlette.background import BackgroundTask
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import PRODUCT, VERSION
from .access import Access, Login, Member, manager
from .config import ROOT, Settings
from .docs import documentation
from .domains import DEFAULT_DOMAIN, MAX_LENGTH, MAX_TERMS
from .engine import CHECKS
from .exports import export
from .ingestion import InvalidDataset, Mapping, parse
from .judges import DiscoveryError, configured, local_models, picker_available
from .research_api import research_routes
from .review import Review, summarize
from .service import Auditor, anonymize, describe, matches
from .store import Record, Run, Store, log_action, records


class Decision(BaseModel):
    model: str
    revision: int = Field(ge=1)
    blind: bool = False
    review: Review


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.access = Access(cfg.team_file, cfg.session_seconds)
        store = Store(cfg.database_url)
        app.state.auditor = Auditor(store, cfg)
        with store.session() as db:
            db.execute(update(Run).where(Run.status == "running").values(status="interrupted"))
            for run in db.scalars(select(Run).where(Run.status == "judging")):
                run.status = "cancelled"
                run.summary = summarize((r.payload for r in records(db, run.id)), list(run.aliases))
            db.commit()
        yield
        store.engine.dispose()

    app = FastAPI(title=PRODUCT, version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
    api = APIRouter(prefix="/api/v1", dependencies=[Depends(manager)])

    @app.get("/api/v1/session")
    def identity(request: Request):
        access = app.state.access
        return dict(enabled=access.enabled, member=access.identify(request))

    @app.post("/api/v1/login")
    def login(data: Login, response: Response):
        return app.state.access.login(data, response)

    @app.post("/api/v1/logout")
    def logout(request: Request, response: Response):
        app.state.access.logout(request, response)
        return {"signed_out": True}

    def service() -> Auditor:
        return app.state.auditor

    @app.middleware("http")
    async def local(request: Request, call_next):
        origin = request.headers.get("origin")
        if (
            origin and origin != f"{request.url.scheme}://{request.headers.get('host')}"
        ) or request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Same-origin requests only."}, 403)
        if request.method in {"POST", "PUT"}:
            path = request.url.path.rstrip("/")
            limit = 1024 * 1024
            if path in {"/api/v1/preview", "/api/v1/runs"}:
                limit = cfg.max_bytes + 65536
            elif path.endswith("/validation"):
                limit = cfg.expanded_bytes + 65536
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or len(length) > 16 or int(length) > limit:
                return JSONResponse(
                    {"detail": "Upload exceeds request limit or lacks Content-Length."}, 413
                )
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; object-src 'none'; style-src 'self' 'unsafe-inline'; base-uri 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(InvalidDataset)
    async def invalid(request, exc):
        return JSONResponse({"detail": str(exc)}, 422)

    @app.exception_handler(DiscoveryError)
    async def unavailable(request, exc):
        return JSONResponse({"detail": str(exc)}, 503)

    @app.exception_handler(RequestValidationError)
    async def validation(request, exc):
        return JSONResponse({"detail": exc.errors()[0]["msg"]}, 422)

    @app.get("/docs", response_class=HTMLResponse, include_in_schema=False)
    def docs():
        return documentation(app.openapi())

    @app.get("/health")
    def health():
        return {"status": "ok", "version": VERSION}

    @api.get("/settings")
    def settings_info():
        return dict(
            checks=CHECKS,
            weights=cfg.model_dump(include={"critical", "major", "minor"}),
            limits=cfg.model_dump(
                include={"max_bytes", "max_rows", "max_models", "max_chars", "batch"}
            ),
            glossary=service().glossary,
            domains=service().domains,
            glossary_limits=dict(terms=MAX_TERMS, length=MAX_LENGTH),
            judge=configured(cfg),
            judge_picker=picker_available(cfg),
        )

    @api.get("/judge/models")
    def judge_models():
        if not picker_available(cfg):
            raise HTTPException(403, "Local model selection is disabled on this server.")
        models = local_models(cfg)
        names = {item["name"] for item in models}
        default = cfg.judge_model if configured(cfg) else ""
        if default and ":" not in default and default not in names:
            default += ":latest"
        return dict(models=models, default=default if default in names else None)

    @api.get("/sample")
    def sample():
        return FileResponse(ROOT / "examples/sample.csv", filename="sample.csv")

    @api.get("/sample/labels")
    def sample_labels():
        return FileResponse(ROOT / "examples/synthetic-labels.json", filename="synthetic-labels.json")

    def uploaded(file: UploadFile):
        return parse(file.file.read(cfg.max_bytes + 1), file.filename or "", cfg)

    @api.post("/preview")
    def preview(file: UploadFile):
        return uploaded(file).preview()

    @api.post("/runs", status_code=202)
    def start(
        file: UploadFile,
        background: BackgroundTasks,
        mapping: str = Form(...),
        checks: str = Form(",".join(CHECKS)),
        judge: bool = Form(False),
        judge_model: str | None = Form(None, max_length=255),
        domain: str = Form(DEFAULT_DOMAIN, max_length=32),
        custom_glossary: str | None = Form(None, max_length=56000),
        who: Member = Depends(manager),
    ):
        try:
            parsed = Mapping.model_validate_json(mapping)
        except ValidationError as exc:
            raise InvalidDataset(
                "Check the mapping. Select an Arabic column and at least one model."
            ) from exc
        if service().jobs:
            raise HTTPException(409, "Wait for the current evaluation to finish.")
        run, rows = service().prepare(
            uploaded(file),
            parsed,
            Path(file.filename).name,
            tuple(checks.split(",")),
            judge,
            who,
            judge_model=judge_model,
            domain=domain,
            custom_glossary=custom_glossary,
        )
        background.add_task(service().process, run, rows)
        return describe(run)

    @api.get("/runs")
    def history(
        offset: int = Query(0, ge=0),
        limit: int = Query(25, ge=1, le=100),
        who: Member = Depends(manager),
    ):
        with service().store.session() as db:
            runs = db.scalars(
                select(Run)
                .where(Run.workspace == who.workspace)
                .order_by(Run.created.desc())
                .offset(offset)
                .limit(limit)
            )
            return dict(
                total=db.scalar(
                    select(func.count()).select_from(Run).where(Run.workspace == who.workspace)
                ),
                items=[
                    {k: v for k, v in describe(r).items() if k not in {"config", "aliases"}}
                    | {"domain_label": r.config.get("domain", {}).get("label", "Healthcare")}
                    for r in runs
                ],
            )

    def lookup(rid: str, who: Member) -> Run:
        with service().store.session() as db:
            run = db.get(Run, rid)
            if not run or run.workspace != who.workspace:
                raise HTTPException(404, "Evaluation not found.")
            return run

    @api.get("/runs/{rid}")
    def get_run(rid: str, blind: bool = False, who: Member = Depends(manager)):
        return describe(lookup(rid, who), blind)

    @api.get("/runs/{rid}/rows")
    def results(
        rid: str,
        q: str = "",
        model: str = "",
        severity: str = "",
        category: str = "",
        status: str = "",
        different: bool = False,
        blind: bool = False,
        offset: int = Query(0, ge=0),
        limit: int = Query(10, ge=1, le=100),
        sort: Literal["position", "score", "flags"] = "position",
        desc: bool = False,
        who: Member = Depends(manager),
    ):
        run = lookup(rid, who)
        with service().store.session() as db:
            if not any((q, model, severity, category, status, different)) and sort == "position":
                order = Record.position.desc() if desc else Record.position
                subset = db.scalars(
                    select(Record)
                    .where(Record.run_id == rid)
                    .order_by(order)
                    .offset(offset)
                    .limit(limit)
                )
                return dict(
                    total=run.processed,
                    items=[
                        dict(
                            position=r.position,
                            revision=r.revision,
                            **(anonymize(r.payload, run.aliases) if blind else r.payload),
                        )
                        for r in subset
                    ],
                )
            selected = []
            for record in records(db, rid):
                row = record.payload
                if blind:
                    row = anonymize(row, run.aliases)
                if matches(row, q, model, severity, category, status, different):
                    subset = [c for c in row["candidates"] if not model or c["model"] == model]
                    value = (
                        record.position
                        if sort == "position"
                        else min(c["score"] for c in subset)
                        if sort == "score"
                        else sum(len(c["flags"]) for c in subset)
                    )
                    selected.append((value, record.position))
            selected.sort(key=lambda item: item[0], reverse=desc)
            items = []
            for _, position in selected[offset : offset + limit]:
                r = db.get(Record, (rid, position))
                items.append(
                    dict(
                        position=position,
                        revision=r.revision,
                        **(anonymize(r.payload, run.aliases) if blind else r.payload),
                    )
                )
            return dict(total=len(selected), items=items)

    @api.put("/runs/{rid}/rows/{position}/review")
    def save(rid: str, position: int, data: Decision, who: Member = Depends(manager)):
        lookup(rid, who)
        try:
            return service().review(
                rid, position, data.model, data.revision, data.review, data.blind, who
            )
        except (ValueError, StaleDataError) as exc:
            raise HTTPException(
                409, "Review conflict. Reload the row and check your selections."
            ) from exc

    @api.post("/runs/{rid}/cancel")
    def cancel(rid: str, who: Member = Depends(manager)):
        lookup(rid, who)
        job = service().jobs.get(rid)
        if job is None:
            raise HTTPException(409, "This run is not active.")
        job.set()
        with service().store.session() as db:
            log_action(db, who, "run.cancel_requested", rid)
            db.commit()
        return {"status": "cancelling"}

    @api.delete("/runs/{rid}", status_code=204)
    def delete(rid: str, confirm: bool = False, who: Member = Depends(manager)):
        run = lookup(rid, who)
        if not confirm or rid in service().jobs:
            raise HTTPException(409, "Confirm deletion after processing stops.")
        with service().store.session() as db:
            log_action(db, who, "run.deleted", rid)
            db.delete(run)
            db.commit()

    @api.get("/runs/{rid}/export/{kind}")
    def download(rid: str, kind: Literal["json", "csv", "xlsx"], who: Member = Depends(manager)):
        run = lookup(rid, who)
        if not run.summary or run.status in {"running", "judging"}:
            raise HTTPException(409, "No completed summary available.")
        with NamedTemporaryFile(suffix="." + kind, delete=False) as tmp:
            path = Path(tmp.name)
        try:
            export(service().store, rid, path)
            with service().store.session() as db:
                log_action(db, who, "run.exported", rid, format=kind)
                db.commit()
            return FileResponse(
                path, filename=f"transaudit-{rid[:8]}.{kind}", background=BackgroundTask(path.unlink)
            )
        except Exception:
            path.unlink(missing_ok=True)
            raise

    app.include_router(api)
    app.include_router(research_routes(app))
    root = ROOT / "frontend/dist"
    if (root / "index.html").is_file():
        app.mount("/", StaticFiles(directory=root, html=True), name="workspace")
    return app


app = create_app()

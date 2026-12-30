import json
import logging
import secrets
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
from threading import Event, Lock
from uuid import uuid4

from sqlalchemy import update
from sqlalchemy.orm.attributes import flag_modified

from .access import LOCAL, Member
from .config import Settings
from .domains import DEFAULT_DOMAIN, catalog, select_domain
from .engine import CHECKS, Engine, Rules
from .ingestion import InvalidDataset, Mapping, Row, Table
from .judges import PROMPT_VERSION, Judge, OllamaJudge, configured, local_models, picker_available
from .metrics import SIGNATURE, cohort
from .review import Review, apply_review, findings, summarize
from .store import Record, Run, Store, log_action, records

log = logging.getLogger("transaudit")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def describe(run: Run, blind: bool = False) -> dict:
    base = dict(
        id=run.id, total=run.total, status=run.status, processed=run.processed, created=run.created
    )
    if blind:
        aliases = sorted(run.aliases.values())
        return dict(
            base,
            models=aliases,
            aliases={m: m for m in aliases},
            name="Blind evaluation",
            summary={run.aliases[m]: run.summary[m] for m in sorted(run.summary, key=run.aliases.get)},
            config={"judge": {"processed": run.config.get("judge", {}).get("processed", 0)}},
        )
    return dict(
        base,
        name=run.name,
        digest=run.digest,
        config=run.config,
        summary=run.summary,
        models=run.config["mapping"]["models"],
        aliases=run.aliases,
    )


def anonymize(row: dict, aliases: dict) -> dict:
    data = deepcopy(row)
    for c in data["candidates"]:
        c["model"] = aliases[c["model"]]
    data["candidates"].sort(key=lambda c: c["model"])
    return data


class Auditor:
    def __init__(self, store: Store, settings: Settings, judge: Judge | None = None):
        self.judge = judge
        self.lock = Lock()
        self.store = store
        self.cfg = settings
        self.glossary = json.loads(settings.glossary.read_text("utf8"))
        self.domains = catalog(self.glossary)
        self.jobs: dict[str, Event] = {}

    def prepare(
        self,
        table: Table,
        mapping: Mapping,
        name: str,
        checks: tuple[str, ...] = CHECKS,
        judge: bool = False,
        actor: Member = LOCAL,
        *,
        judge_model: str | None = None,
        domain: str = DEFAULT_DOMAIN,
        custom_glossary: str | None = None,
    ) -> tuple[Run, list[Row]]:
        if "blank" not in checks or set(checks) - set(CHECKS):
            raise InvalidDataset("Choose supported checks and include blank detection.")
        profile, glossary = select_domain(self.domains, domain, custom_glossary, checks)
        if judge_model is not None:
            if not judge or not picker_available(self.cfg):
                raise InvalidDataset("Enable the local judge before choosing a model.")
            if not local_models(self.cfg, selected=judge_model):
                raise InvalidDataset(
                    "This model is unavailable. Refresh models and select a local model."
                )
        elif judge and not configured(self.cfg):
            raise InvalidDataset("Local judge is disabled or misconfigured.")
        rows = table.map(mapping, self.cfg)
        rules = Rules(glossary, self.cfg.model_dump(include={"major", "minor", "critical"}), checks)
        aliases = [f"Candidate {chr(65+i)}" for i in range(len(mapping.models))]
        secrets.SystemRandom().shuffle(aliases)
        run = Run(
            id=uuid4().hex,
            workspace=actor.workspace,
            created=now(),
            name=name[:200],
            total=len(rows),
            digest=table.digest,
            config=dict(
                domain=profile,
                rules=asdict(rules),
                mapping=mapping.model_dump(),
                reference_metric="token_f1_v1",
                corpus_metrics=SIGNATURE,
                cohort=cohort(dict(id=r.id, source=r.source, reference=r.reference) for r in rows),
            ),
            aliases=dict(zip(mapping.models, aliases)),
        )
        if judge:
            run.config["judge"] = dict(
                model=judge_model or self.cfg.judge_model, version=PROMPT_VERSION, processed=0
            )
        with self.lock:
            if self.jobs:
                raise InvalidDataset("An evaluation is already active.")
            with self.store.session() as db:
                db.add(run)
                log_action(db, actor, "run.started", run.id, rows=run.total)
                db.commit()
            self.jobs[run.id] = Event()
        return run, rows

    def semantic_pass(self, run: Run, event: Event) -> None:
        # Use the verified choice captured at submission, never change shared server settings.
        judge = self.judge or OllamaJudge(
            self.cfg.model_copy(
                update={"judge_enabled": True, "judge_model": run.config["judge"]["model"]}
            ),
            focus=run.config["domain"]["focus"],
        )
        for i in range(1, run.total + 1):
            if event.is_set():
                break
            with self.store.session() as db:
                record = db.get(Record, (run.id, i))
            row = record.payload
            for candidate in row["candidates"]:
                if event.is_set():
                    candidate["semantic"] = "Cancelled"
                elif not candidate["text"].strip():
                    candidate["semantic"] = "Skipped blank"
                else:
                    try:
                        state, flags = judge.evaluate(
                            row["source"], candidate["text"], row["reference"]
                        )
                    except Exception:
                        state, flags = "Provider error", []
                    candidate["semantic"] = state
                    candidate["suggestions"] = flags
            with self.store.session() as db:
                obj = db.get(Run, run.id)
                obj.config["judge"]["processed"] = i
                flag_modified(obj, "config")
                db.add(record)
                flag_modified(record, "payload")
                db.commit()

    def process(self, run: Run, rows: list[Row]) -> None:
        rid = run.id
        event = self.jobs[rid]
        try:
            engine = Engine(Rules(**run.config["rules"]))
            for start in range(0, len(rows), self.cfg.batch):
                batch = []
                for i, row in enumerate(rows[start : start + self.cfg.batch], start + 1):
                    if event.is_set():
                        break
                    candidates = [
                        dict(
                            model=m,
                            text=t,
                            review={},
                            status="unreviewed",
                            **engine.evaluate(row.source, t, row.reference),
                        )
                        for m, t in row.translations.items()
                    ]
                    payload = dict(
                        id=row.id, source=row.source, reference=row.reference, candidates=candidates
                    )
                    batch.append(Record(run_id=rid, position=i, payload=payload))
                with self.store.session() as db:
                    db.add_all(batch)
                    db.execute(update(Run).where(Run.id == rid).values(processed=start + len(batch)))
                    db.commit()
                if event.is_set():
                    break
            if "judge" in run.config and not event.is_set():
                with self.store.session() as db:
                    obj = db.get(Run, rid)
                    obj.status = "judging"
                    obj.summary = summarize((r.payload for r in records(db, rid)), list(run.aliases))
                    db.commit()
                self.semantic_pass(run, event)
            with self.store.session() as db:
                obj = db.get(Run, rid)
                obj.status = "cancelled" if event.is_set() else "complete"
                obj.summary = summarize((r.payload for r in records(db, rid)), list(run.aliases))
                db.commit()
                log.info(json.dumps(dict(event="audit", id=rid, rows=obj.processed, status=obj.status)))
        except Exception as exc:
            log.error(json.dumps(dict(event="failed", id=rid, error=type(exc).__name__)))
            with self.store.session() as db:
                db.execute(update(Run).where(Run.id == rid).values(status="failed"))
                db.commit()
        finally:
            self.jobs.pop(rid, None)

    def review(
        self,
        rid: str,
        position: int,
        model: str,
        revision: int,
        decision: Review,
        blind: bool,
        actor: Member = LOCAL,
    ) -> dict:
        with self.lock, self.store.session() as db:
            run = db.get(Run, rid)
            record = db.get(Record, (rid, position))
            if (
                not record
                or run.workspace != actor.workspace
                or run.status not in {"complete", "cancelled"}
                or revision != record.revision
            ):
                raise ValueError("Row unavailable or changed. Refresh the results.")
            c = next(
                (
                    c
                    for c in record.payload["candidates"]
                    if (run.aliases[c["model"]] if blind else c["model"]) == model
                ),
                None,
            )
            if c is None:
                raise ValueError("Unknown candidate.")

            def review_counts():
                return summarize([{"candidates": [c]}], [c["model"]])[c["model"]]

            before = review_counts()
            apply_review(c, decision, now())
            flag_modified(record, "payload")
            after = review_counts()
            for key in ("confirmed", "confirmed_rows", "reviewed", "unsure", "unreviewed"):
                run.summary[c["model"]][key] += after[key] - before[key]
            flag_modified(run, "summary")
            log_action(
                db,
                actor,
                "review.changed",
                rid,
                position=position,
                revision=revision + 1,
                alias=run.aliases[c["model"]],
                status=c["status"],
            )
            db.commit()
            return dict(revision=record.revision, status=c["status"])


def matches(
    row: dict, q: str, model: str, severity: str, category: str, status: str, different: bool
) -> bool:
    if (
        different
        and len({(c["score"], tuple(f["code"] for f in findings(c))) for c in row["candidates"]}) <= 1
    ):
        return False
    shared = " ".join([row["id"], row["source"], row["reference"]]).casefold()
    for c in row["candidates"]:
        if model and model != c["model"]:
            continue
        if q and q.casefold() not in shared and q.casefold() not in c["text"].casefold():
            continue
        if status and status != c["status"] and not any(f["status"] == status for f in findings(c)):
            continue
        if (category or severity) and not any(
            (not category or f["category"] == category) and (not severity or f["severity"] == severity)
            for f in findings(c) + c["review"].get("missed", [])
        ):
            continue
        return True
    return False

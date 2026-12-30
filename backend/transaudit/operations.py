"""Local-only operator tools. Never overwrite an existing backup or restored database."""

import argparse
import json
import math
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.engine import make_url

from .access import Member, issue
from .config import Settings
from .metrics import paired
from .store import MIGRATIONS, Run, Store, log_action
from .validation import Labels, template, validate


def copy_database(source: Path, destination: Path) -> None:
    uri = source.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as original:
        version = original.execute("SELECT MAX(version) FROM transaudit_versions").fetchone()[0]
        if not version or version > len(MIGRATIONS):
            raise ValueError("Unknown database version.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.touch(mode=0o600, exist_ok=False)
        try:
            with closing(sqlite3.connect(destination)) as target:
                original.backup(target)
                if (
                    target.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                    or target.execute("PRAGMA foreign_key_check").fetchone()
                ):
                    raise ValueError("Database integrity check failed.")
        except Exception:
            destination.unlink(missing_ok=True)
            raise


def retention(settings: Settings, workspace: str, days: int, confirm: bool) -> dict:
    if days < 1:
        raise ValueError("Retention must be at least one day.")
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    store = Store(settings.database_url)
    actor = Member(name="operator", role="manager", workspace=workspace)
    try:
        with store.session() as db:
            runs = db.scalars(
                select(Run).where(
                    Run.workspace == workspace,
                    Run.created < cutoff,
                    Run.status.notin_(["running", "judging"]),
                )
            ).all()
            if confirm:
                for run in runs:
                    db.delete(run)
                    log_action(db, actor, "retention.deleted", run.id, days=days)
                db.commit()
            return dict(applied=confirm, workspace=workspace, ids=[r.id for r in runs])
    finally:
        store.engine.dispose()


def add_commands(sub) -> None:
    for name in ("labels", "validate", "regress", "score-local"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--report", type=Path, required=True)
        cmd.add_argument("--out", type=Path, required=True)
        if name == "labels":
            cmd.add_argument("--per-stratum", type=int)
        if name == "validate":
            cmd.add_argument("--labels", type=Path, required=True)
        if name == "regress":
            cmd.add_argument("--baseline", type=Path, required=True)
            cmd.add_argument("--left", required=True)
            cmd.add_argument("--right", required=True)
            cmd.add_argument(
                "--bootstrap",
                action="store_true",
                help="Estimate 95%% intervals for reference metric changes with 1,000 paired resamples.",
            )
            cmd.add_argument("--max-new-critical", type=int)
            cmd.add_argument("--max-mean-drop", type=float)
        if name == "score-local":
            cmd.add_argument("--kind", choices=["comet", "cometkiwi", "embedding"], required=True)
            cmd.add_argument("--checkpoint", type=Path, required=True)
            cmd.add_argument("--model-id", required=True)
            cmd.add_argument("--batch", type=int, default=4)
    user = sub.add_parser("add-user")
    user.add_argument("--workspace", required=True)
    user.add_argument("--name", required=True)
    user.add_argument("--role", choices=["manager", "reviewer", "adjudicator"], required=True)
    user.add_argument("--file", type=Path, default=Path("data/team.json"))
    for name in ("backup", "restore"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--out", type=Path, required=True)
        if name == "restore":
            cmd.add_argument("--backup", type=Path, required=True)
    cmd = sub.add_parser("retention")
    cmd.add_argument("--workspace", required=True)
    cmd.add_argument("--days", type=int, required=True)
    cmd.add_argument("--apply", action="store_true")


def load_report(path: Path) -> dict:
    data = json.loads(path.read_text("utf-8-sig"))
    if (
        not isinstance(data, dict)
        or data.get("status") != "complete"
        or not data.get("results")
        or len(data["results"]) != data.get("total")
    ):
        raise ValueError("Supply a complete report.json from a finished evaluation.")
    return data


def operate(args: argparse.Namespace, cfg: Settings) -> None:
    cmd = args.command
    if cmd == "add-user":
        secret = issue(args.file, Member(name=args.name, role=args.role, workspace=args.workspace))
        print("Save this private access key now. It will be shown only once.")
        print(secret)
        return
    if cmd in ("backup", "restore"):
        url = make_url(cfg.database_url)
        if cmd == "backup" and (url.get_backend_name() != "sqlite" or not url.database):
            raise ValueError("This operation requires a file-backed SQLite database.")
        copy_database(Path(url.database) if cmd == "backup" else args.backup, args.out)
        print(f"Integrity verified. Database saved to {args.out}")
        return
    if cmd == "retention":
        print(json.dumps(retention(cfg, args.workspace, args.days, args.apply)))
        return
    if args.out.exists():
        raise ValueError("Choose a new output file.")
    data = load_report(args.report)
    failed = False
    if cmd == "labels":
        if args.per_stratum is not None and args.per_stratum < 1:
            raise ValueError("Sample size must be positive.")
        result = template(data["results"], args.per_stratum).model_dump()
    elif cmd == "validate":
        result = validate(data["results"], Labels.model_validate_json(args.labels.read_bytes()))
        result.update(run=data["id"], rule_version=data["config"]["rules"]["version"])
    elif cmd == "regress":
        if (args.max_new_critical is not None and args.max_new_critical < 0) or (
            args.max_mean_drop is not None
            and (not math.isfinite(args.max_mean_drop) or args.max_mean_drop < 0)
        ):
            raise ValueError("Regression limits must be finite and nonnegative.")
        result = paired(
            load_report(args.baseline), data, args.left, args.right, bootstrap=args.bootstrap
        )
        if args.max_mean_drop is not None or args.max_new_critical is not None:
            failed = (
                args.max_mean_drop is not None and result["mean_delta"] < -args.max_mean_drop
            ) or (args.max_new_critical is not None and result["new_critical"] > args.max_new_critical)
            result["gate"] = dict(
                max_mean_drop=args.max_mean_drop,
                max_new_critical=args.max_new_critical,
                passed=not failed,
            )
    else:
        from .checkpoints import assess, load_local

        predict, library = load_local(args.kind, args.checkpoint)
        result = assess(data, args.kind, args.model_id, args.batch, predict, library)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf8") as out:
        json.dump(result, out, ensure_ascii=False, indent=2, allow_nan=False)
    print(f"Saved {args.out}")
    if failed:
        raise SystemExit(3)

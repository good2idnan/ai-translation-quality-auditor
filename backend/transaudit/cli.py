"""Local comparison without starting the web server."""

import argparse
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from .config import Settings
from .domains import DEFAULT_DOMAIN, PROFILES
from .engine import CHECKS
from .exports import export
from .ingestion import Mapping, parse
from .operations import add_commands, operate
from .service import Auditor, Run, Store


def main() -> None:
    parser = argparse.ArgumentParser(prog="transaudit")
    sub = parser.add_subparsers(required=True, dest="command")
    add_commands(sub)
    compare = sub.add_parser("compare")
    compare.add_argument("--dataset", type=Path, required=True)
    compare.add_argument("--out", type=Path, default=Path("results"))
    compare.add_argument(
        "--preview", action="store_true", help="Validate and display the first five mapped rows only"
    )
    compare.add_argument("--models", nargs="+", required=True)
    compare.add_argument("--source", default="source_ar")
    compare.add_argument("--id", help="ID column or '-' to generate IDs")
    compare.add_argument("--reference", help="Reference column or '-' to disable")
    compare.add_argument("--checks", nargs="+", choices=CHECKS, default=CHECKS)
    compare.add_argument("--domain", choices=PROFILES, default=DEFAULT_DOMAIN)
    compare.add_argument("--glossary", type=Path, help="JSON term pairs for --domain custom")
    compare.add_argument(
        "--judge", action="store_true", help="Request the explicitly configured local Ollama judge"
    )
    args = parser.parse_args()
    cfg = Settings()
    try:
        if args.command != "compare":
            operate(args, cfg)
            return
        with args.dataset.open("rb") as file:
            table = parse(file.read(cfg.max_bytes + 1), args.dataset.name, cfg)

        def optional(value: str | None, default: str) -> str | None:
            if value == "-":
                return None
            return value or (default if default in table.headers else None)

        mapping = Mapping(
            source=args.source,
            models=args.models,
            id=optional(args.id, "id"),
            reference=optional(args.reference, "reference_en"),
        )
        if args.preview:
            import json
            from dataclasses import asdict

            rows = table.map(mapping, cfg)
            print(json.dumps([asdict(row) for row in rows[:5]], ensure_ascii=False, indent=2))
            return
        args.out.mkdir(parents=True, exist_ok=True)
        files = ["summary.json", "findings.csv", "report.xlsx", "report.json"]
        if any((args.out / f).exists() for f in files):
            parser.error("Select a new output directory to preserve existing reports.")
        with TemporaryDirectory() as tmp:
            store = Store(f"sqlite:///{Path(tmp).as_posix()}/cli.db")
            try:
                service = Auditor(store, cfg)
                run, rows = service.prepare(
                    table,
                    mapping,
                    args.dataset.name,
                    tuple(args.checks),
                    args.judge,
                    domain=args.domain,
                    custom_glossary=args.glossary.read_text("utf-8-sig") if args.glossary else None,
                )
                service.process(run, rows)
                with store.session() as db:
                    if db.get(Run, run.id).status != "complete":
                        parser.error("Evaluation failed.")
                for file in files:
                    export(store, run.id, args.out / file, file == "summary.json")
                print(f"{len(rows)} rows, {len(mapping.models)} models. Reports: {args.out.resolve()}")
            finally:
                store.engine.dispose()
    except (ValueError, OSError, ImportError, sqlite3.Error, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

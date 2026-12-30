"""Measure the local default ingestion, CPU rules, SQLite writes and summary on synthetic rows."""

import argparse
import csv
import io
import json
import os
import platform
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from transaudit import VERSION
from transaudit.config import ROOT, Settings
from transaudit.ingestion import Mapping, parse
from transaudit.service import Auditor
from transaudit.store import Run, Store


def pin_cpus(limit: int) -> int | None:
    if hasattr(os, "sched_getaffinity"):
        allowed = sorted(os.sched_getaffinity(0))
        os.sched_setaffinity(0, allowed[:limit])
        return len(os.sched_getaffinity(0))
    if sys.platform == "win32":
        import ctypes as c

        k = c.windll.kernel32
        handle = c.c_void_p(-1)
        proc, system = c.c_size_t(), c.c_size_t()
        if not k.GetProcessAffinityMask(handle, c.byref(proc), c.byref(system)):
            raise c.WinError()
        cpus = [1 << i for i in range(proc.value.bit_length()) if proc.value & (1 << i)]
        if not k.SetProcessAffinityMask(handle, c.c_size_t(sum(cpus[:limit]))):
            raise c.WinError()
        return len(cpus[:limit])
    return None


def peak_mib() -> float:
    if sys.platform == "win32":
        import ctypes as c
        from ctypes.wintypes import DWORD

        class Counters(c.Structure):
            _fields_ = [
                ("cb", DWORD),
                ("faults", DWORD),
                ("peak", c.c_size_t),
                ("other", c.c_size_t * 7),
            ]

        stats = Counters()
        stats.cb = c.sizeof(stats)
        if not c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1), c.byref(stats), stats.cb):
            raise c.WinError()
        return stats.peak / 2**20
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
        2**20 if sys.platform == "darwin" else 1024
    )


def synthetic(count: int) -> bytes:
    with (ROOT / "examples/sample.csv").open(encoding="utf-8-sig", newline="") as raw:
        header, *rows = csv.reader(raw)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(header)
    for index in range(count):
        writer.writerow([str(index), *rows[index % len(rows)][1:]])
    return buffer.getvalue().encode()


def run(count: int, cores: int):
    cores = pin_cpus(cores)
    raw = synthetic(count)
    mapping = Mapping(
        source="source_ar", reference="reference_en", id="id", models=["model_a", "model_b", "model_c"]
    )
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "synthetic.db"
        cfg = Settings(
            _env_file=None,
            database_url=f"sqlite:///{path.as_posix()}",
            glossary=ROOT / "backend/transaudit/glossary.json",
            batch=50,
        )
        store = Store(cfg.database_url)
        try:
            service = Auditor(store, cfg)
            begin = perf_counter()
            job, rows = service.prepare(parse(raw, "synthetic.csv", cfg), mapping, "synthetic.csv")
            service.process(job, rows)
            elapsed = perf_counter() - begin
            with store.session() as db:
                result = db.get(Run, job.id)
                if (
                    result.status != "complete"
                    or result.processed != count
                    or not all(result.summary[m]["rows"] == count for m in mapping.models)
                ):
                    raise RuntimeError("Incomplete evaluation")
            print(
                json.dumps(
                    dict(
                        version=VERSION,
                        python=platform.python_version(),
                        platform=sys.platform,
                        logical_cpus=cores,
                        rows=count,
                        candidates=count * 3,
                        batch=cfg.batch,
                        seconds=round(elapsed, 3),
                        rows_per_second=round(count / elapsed, 2),
                        process_peak_mib=round(peak_mib(), 2),
                        sqlite_mib=round(path.stat().st_size / 2**20, 2),
                    ),
                    indent=2,
                )
            )
        finally:
            store.engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=5000)
    parser.add_argument("--cpus", type=int, default=2)
    args = parser.parse_args()
    if not 1 <= args.rows <= 5000 or args.cpus < 1:
        parser.error("Use 1–5000 synthetic rows and at least one CPU.")
    run(args.rows, args.cpus)

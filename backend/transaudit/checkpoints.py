"""Explicit CLI-only optional metrics. Provision trusted checkpoints separately."""

import math
import os
from collections import defaultdict
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from statistics import mean

from .metrics import cohort

Predict = Callable[[list[dict]], list[float]]


def load_local(kind: str, path: Path) -> tuple[Predict, str]:
    resolved = path.resolve(strict=True)
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        WANDB_MODE="disabled",
    )
    if kind == "embedding":
        if not resolved.is_dir():
            raise ValueError("Supply a local Sentence Transformers model directory.")
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(
            str(resolved), device="cpu", local_files_only=True, trust_remote_code=False
        )

        def encode(items: list[dict]) -> list[float]:
            vectors = model.encode(
                [s for x in items for s in (x["src"], x["mt"])],
                normalize_embeddings=True,
                show_progress_bar=False,
                convert_to_numpy=True,
            )
            return [float(a @ b) for a, b in zip(vectors[::2], vectors[1::2])]

        return encode, version("sentence-transformers")
    if not resolved.is_file() or resolved.suffix != ".ckpt":
        raise ValueError("Supply a trusted local COMET .ckpt file.")
    from comet import load_from_checkpoint

    scorer = load_from_checkpoint(str(resolved))

    def predict(items: list[dict]) -> list[float]:
        return [
            float(s)
            for s in scorer.predict(
                items, batch_size=len(items), gpus=0, num_workers=0, progress_bar=False
            ).scores
        ]

    return predict, version("unbabel-comet")


def assess(report: dict, kind: str, model_id: str, batch: int, predict: Predict, library: str) -> dict:
    if kind not in {"embedding", "comet", "cometkiwi"} or not 1 <= batch <= 64:
        raise ValueError("Choose a supported metric and a batch size of 1–64.")
    observations = []
    pending = []
    data = []
    values = defaultdict(list)

    def flush():
        if not data:
            return
        scores = predict(data)
        if len(scores) != len(data) or not all(math.isfinite(x) for x in scores):
            raise ValueError("Checkpoint returned an invalid score vector.")
        for (key, model), value in zip(pending, scores):
            observations.append(dict(id=key, model=model, score=value))
            values[model].append(value)
        pending.clear()
        data.clear()

    eligible = 0
    for row in report["results"]:
        if kind == "comet" and not row["reference"].strip():
            continue
        eligible += 1
        for c in row["candidates"]:
            if not c["text"].strip():
                continue
            item = dict(src=row["source"], mt=c["text"])
            if kind == "comet":
                item["ref"] = row["reference"]
            data.append(item)
            pending.append((row["id"], c["model"]))
            if len(data) >= batch:
                flush()
    flush()
    return dict(
        run=report["id"],
        cohort=cohort(report["results"]),
        kind=kind,
        checkpoint=model_id,
        library=library,
        eligible_rows=eligible,
        models={
            m: dict(
                n=len(values[m]),
                excluded_blanks=eligible - len(values[m]),
                mean=mean(values[m]) if values[m] else None,
            )
            for m in report["models"]
        },
        scores=observations,
    )

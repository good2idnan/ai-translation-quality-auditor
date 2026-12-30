"""Behavioral checks for human labels, streaming metrics and paired comparisons."""

import json
import math
import subprocess
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient
from transaudit.api import create_app
from transaudit.checkpoints import assess, load_local
from transaudit.config import ROOT, Settings
from transaudit.metrics import Corpus, cohort, paired
from transaudit.validation import Labels, agreement, binary, split, template, validate


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    out = tmp_path_factory.mktemp("corpus")
    subprocess.run(
        [
            "transaudit",
            "compare",
            "--dataset",
            str(ROOT / "examples/sample.csv"),
            "--models",
            "model_a",
            "model_b",
            "model_c",
            "--out",
            str(out),
        ],
        check=True,
    )
    return json.loads((out / "report.json").read_text("utf8"))


def scripted():
    return Labels.model_validate_json((ROOT / "examples/synthetic-labels.json").read_bytes())


def test_corpus():
    s = Corpus()
    assert s.results() == dict(corpus_pairs=0, bleu=None, chrf=None)
    s.add("", "unreferenced text")
    s.add("One, two three!", "One, two three!")
    assert s.results() == dict(corpus_pairs=1, bleu=100, chrf=100)
    s.add("One, two three!", "")
    assert s.results()["bleu"] == pytest.approx(100 / math.e, abs=1e-4)
    assert s.results()["chrf"] == pytest.approx(500 / 9, abs=1e-4)


def test_hand_computed_bigram():
    s = Corpus()
    s.add("a b c d e", "a b c d x")
    assert s.results()["bleu"] == pytest.approx(100 * (1 / 5) ** 0.25, abs=1e-4)
    s = Corpus()
    s.add("ab", "ac")
    assert s.results()["chrf"] == 25
    s = Corpus()
    s.add("a", "")
    assert s.results() == dict(corpus_pairs=1, bleu=0, chrf=0)


def test_metrics_keep_denominator(result):
    for model in result["summary"].values():
        assert model["rows"] == 52 and model["references"] == model["corpus_pairs"] == 39
        assert 0 <= model["bleu"] <= 100 and 0 <= model["chrf"] <= 100
    assert result["config"]["cohort"] == cohort(reversed(result["results"]))


def test_reference_free(tmp_path):
    with TestClient(
        create_app(
            Settings(_env_file=None, database_url="sqlite:///" + (tmp_path / "trial.db").as_posix())
        )
    ) as client:
        r = client.post(
            "/api/v1/runs",
            data={"mapping": json.dumps({"source": "src", "models": ["e4b"]})},
            files={"file": ("demo.csv", "src,e4b\nهلا,Hello".encode())},
        )
        run = client.get("/api/v1/runs/" + r.json()["id"]).json()
        assert run["summary"]["e4b"]["bleu"] is None


def test_regression(result):
    other = deepcopy(result)
    other["results"].reverse()
    diff = paired(result, other, "model_a", "model_b")
    assert diff["reference_pairs"] == 39
    assert diff["regressed"] == 35 and diff["tied"] == 17 and diff["new_critical"] == 17
    assert diff["mean_delta"] == -20 and diff["metric_deltas"]["bleu"] < 0
    oc = deepcopy(other)
    oc["config"]["corpus_metrics"] = "unmatched signature"
    with pytest.raises(ValueError, match="Metric settings"):
        paired(result, oc, "model_c", "model_c")
    identical = paired(result, other, "model_c", "model_c")
    assert identical["changes"] == [] and identical["approximate_ci95"] == [0, 0]
    assert "bootstrap" not in diff


def test_bootstrap_is_paired_and_reproducible(result):
    other = deepcopy(result)
    other["results"].reverse()
    direct = paired(result, result, "model_a", "model_b", bootstrap=True)["bootstrap"]
    reordered = paired(result, other, "model_a", "model_b", bootstrap=True)["bootstrap"]
    assert direct == reordered
    assert direct["resamples"] == 1000 and direct["source_groups"] == 39
    reverse = paired(result, other, "model_b", "model_a", bootstrap=True)["bootstrap"]
    same = paired(result, other, "model_b", "model_b", bootstrap=True)["bootstrap"]
    for metric in ("bleu", "chrf", "overlap"):
        lo, hi = direct["ci95"][metric]
        assert lo < hi < 0
        assert reverse["ci95"][metric] == [-hi, -lo]
        assert same["ci95"][metric] == [0, 0]


def test_bootstrap_groups_duplicates_and_counts_blanks(result):
    data = deepcopy(result)
    rows = data["results"][:3]
    data.update(total=3, results=rows)
    for i, row in enumerate(rows):
        row.update(source=["One", "  ONE ", "Two"][i], reference="X")
        row["candidates"][0].update(text="X", reference_overlap=1)
        row["candidates"][1].update(text="X" if i == 1 else "", reference_overlap=float(i == 1))
    for summary in data["summary"].values():
        summary.update(corpus_pairs=3)

    def intervals():
        return paired(data, data, "model_a", "model_b", bootstrap=True)["bootstrap"]

    # One group contains a match and a blank. The other is entirely blank.
    # A row-level bootstrap would give the erroneous upper endpoint of zero.
    stats = intervals()
    assert stats["source_groups"] == 2
    assert stats["ci95"] == dict(bleu=[-100, -63.2121], chrf=[-100, -44.4444], overlap=[-1, -0.5])
    rows[2]["source"] = "one"
    stats = intervals()
    assert stats["source_groups"] == 1 and stats["resamples"] == 0 and stats["ci95"] is None
    rows[1]["candidates"][0]["reference_overlap"] = None
    with pytest.raises(ValueError, match="coverage"):
        intervals()


def test_bootstrap_missing_or_legacy_metrics(result):
    data = deepcopy(result)
    for row in data["results"]:
        for c in row["candidates"]:
            c["reference_overlap"] = None
    for summary in data["summary"].values():
        summary.update(corpus_pairs=0, bleu=None, chrf=None, overlap=None)
    stats = paired(data, data, "model_a", "model_b", bootstrap=True)["bootstrap"]
    assert stats["source_groups"] == 0 and stats["ci95"] is None
    data["config"].pop("corpus_metrics")
    with pytest.raises(ValueError, match="current metrics"):
        paired(data, data, "model_a", "model_b", bootstrap=True)


@pytest.mark.parametrize("field", ["source", "reference", "id", "rules"])
def test_refuse_unmatched(result, field):
    other = deepcopy(result)
    if field == "rules":
        other["config"]["rules"]["version"] = "different"
    else:
        other["results"][0][field] = "changed"
    with pytest.raises(ValueError):
        paired(result, other, "model_a", "model_b")


def test_gate(result, tmp_path):
    path = tmp_path / "input.json"
    path.write_text(json.dumps(result))
    output = tmp_path / "changes.json"
    r = subprocess.run(
        [
            "transaudit",
            "regress",
            "--report",
            str(path),
            "--baseline",
            str(path),
            "--left",
            "model_a",
            "--right",
            "model_b",
            "--max-new-critical",
            "0",
            "--bootstrap",
            "--out",
            str(output),
        ]
    )
    assert r.returncode == 3
    regression = json.loads(output.read_text())
    assert regression["gate"]["passed"] is False
    assert regression["bootstrap"]["resamples"] == 1000


def test_validation(result):
    labels = scripted()
    rows = result["results"]
    data = validate(rows, labels)
    assert data["agreement"]["disagreements"] == 3 and data["resolved"] == 36
    assert data["held_out"]["groups"] == 7
    assert data["held_out"]["methods"]["judge"]["n"] == 0
    assert data["held_out"]["methods"]["rules"]["critical_miss_count"] >= 1
    assert data["calibration"]["held_out"] is not None
    for a in labels.annotations:
        if split(a.group) == "held_out":
            a.first = a.second = {}
            a.final = None
    modified = validate(rows, labels)
    assert data["calibration"]["at_or_below"] == modified["calibration"]["at_or_below"]
    assert data["development"] == modified["development"]


def test_sample(result):
    rows = result["results"]
    s = template(rows, 2)
    assert s == template(list(reversed(rows)), 2)
    assert 2 < len(s.annotations) < 156
    assert validate(rows, s)["resolved"] == 0
    assert all(a.first is a.second is a.final is None for a in s.annotations)


def test_unresolved_and_missing(result):
    s = scripted()
    disputed = next(a for a in s.annotations if a.first != a.second)
    disputed.final = None
    data = validate(result["results"], s)
    assert len(data["unresolved"]) == 1 and data["resolved"] == 35
    disputed.first = None
    disputed.final = {}
    with pytest.raises(ValueError, match="independent"):
        validate(result["results"], s)


@pytest.mark.parametrize("bad", ["candidate_sha256", "group", "cohort", "duplicate"])
def test_reject_invalid_label_binding(result, bad):
    s = scripted()
    if bad == "duplicate":
        s.annotations.append(s.annotations[0])
    elif bad == "cohort":
        s.cohort = "stale"
    else:
        setattr(s.annotations[0], bad, "incorrect")
    with pytest.raises(ValueError):
        validate(result["results"], s)


def test_paired_coverage_and_human_assistance(result):
    rows = deepcopy(result["results"])
    c = rows[0]["candidates"][2]
    c["semantic"] = "Completed"
    c["suggestions"] = [dict(category="Unsupported addition", severity="major", status="confirmed")]
    c["status"] = "confirmed"
    m = validate(rows, scripted())["development"]["methods"]
    assert m["judge"]["n"] == m["reviewed"]["n"] == m["combined_on_judged"]["n"] == 1
    assert m["rules_on_judged"]["overall"]["fn"] == 1
    assert m["reviewed"]["overall"]["tp"] == 1
    assert m["rules_on_reviewed"]["n"] == m["combined_on_reviewed"]["n"] == 1
    assert m["rules_on_reviewed"]["overall"]["fn"] == 1


def test_rates():
    assert binary([])["recall"] is None
    data = binary([(True, True), (False, True), (True, False), (False, False)])
    assert data["precision"] == data["recall"] == data["f1"] == 0.5
    assert data["recall_ci95"][0] < 0.5 < data["recall_ci95"][1]
    p = {"x": "critical"}
    assert agreement([(p, p), ({}, {})])["kappa"] == 1
    assert agreement([(p, {}), ({}, p)])["kappa"] == -1
    assert agreement([({}, {})])["kappa"] is None


@pytest.mark.parametrize("kind", ["comet", "cometkiwi", "embedding"])
def test_optional_checkpoint_contract(result, kind):
    def fixture(batch):
        assert len(batch) <= 3
        assert all(x["mt"].strip() and ("ref" in x) == (kind == "comet") for x in batch)
        return [0.6] * len(batch)

    output = assess(result, kind, "fixture", 3, fixture, "injected test")
    assert output["eligible_rows"] == (39 if kind == "comet" else 52)
    assert output["models"]["model_a"]["mean"] == 0.6
    with pytest.raises(ValueError):
        assess(result, kind, "fixture", 1, lambda _: [math.nan], "injected test")


def test_no_network_download(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_local("comet", tmp_path / "missing.ckpt")

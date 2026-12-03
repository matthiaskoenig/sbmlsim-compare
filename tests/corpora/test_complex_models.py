"""The corpus of the complex models: the committed models of pkdb_models and the simulations of their panels."""

import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from sbmlsim_compare import measurement as m
from sbmlsim_compare.corpora import complex_models as c
from sbmlsim_compare.corpora import releases as r
from sbmlsim_compare.corpora import timecourse as t

#: the projects of the committed corpus and the variants of each
COMMITTED = {
    "hctz": ["hctz_body_flat"],
    "icg": ["icg_body_flat", "icg_body"],
    "machine_perfusion": ["machine_perfusion_liver_flat"],
    "rapamycin": ["rapamycin_body_flat"],
}


def test_the_committed_models_load_without_network_or_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import socket
    import subprocess

    def refused(*arguments: Any, **options: Any) -> Any:
        raise AssertionError("the corpus reached for the network or ran git")

    monkeypatch.setattr(subprocess, "run", refused)
    monkeypatch.setattr(subprocess, "Popen", refused)
    monkeypatch.setattr(socket, "socket", refused)
    for variable in ("GITHUB_TOKEN", "SBMLSIM_COMPARE_GITHUB_TOKEN"):
        monkeypatch.delenv(variable, raising=False)
    root = c.fetch()
    assert root == c.MODELS and root.is_dir()
    models = list(c.models(root))
    keys = [model.key for model in models if model.key.startswith(c.PACKAGE)]
    assert keys == [
        f"{c.PACKAGE}/{project}/{variant}"
        for project, variants in COMMITTED.items()
        for variant in variants
    ]
    for model in models:
        assert model.source.is_file()
        assert model.runs
        for run in model.runs:
            assert run.times[0] >= run.start and list(run.times) == sorted(run.times)
            if model.key.startswith(c.PACKAGE):
                assert run.selections is not None and run.selections[0] == "time"
                assert (root / str(run.reference)).is_file()
                assert any(tag.startswith("source:") for tag in run.tags)


def test_the_manifests_name_the_sha256_and_the_license_of_every_file() -> None:
    manifests = c.manifests()
    assert [path.parent.name for path in manifests] == list(COMMITTED)
    for path in manifests:
        directory = path.parent
        manifest = c.read_json(path)
        assert manifest["schema"] == r.SCHEMA
        assert manifest["project"] == directory.name
        assert manifest["repository"].startswith("https://github.com/")
        assert re.fullmatch(r"[0-9a-f]{40}", manifest["commit"])
        assert (c.MODELS / r.LICENSE_TEXTS[manifest["license"]]).is_file()
        for name, described in manifest["files"].items():
            assert r.sha256(directory / name) == described["sha256"], name
        simulations = manifest["simulations"]
        assert r.sha256(directory / simulations["file"]) == simulations["sha256"]
        assert c.read_json(directory / simulations["file"])["schema"] == (
            r.SIMULATIONS_SCHEMA
        )
        # nothing in the directory of a project which its manifest does not name
        named = {*manifest["files"], simulations["file"], c.SOURCES_FILE}
        assert {p.name for p in directory.iterdir()} == named
        for variant in manifest["variants"].values():
            assert variant["file"] in manifest["files"]


def test_the_version_is_the_hash_of_the_manifests(tmp_path: Path) -> None:
    import shutil

    copy = tmp_path / "complex-models"
    shutil.copytree(c.MODELS, copy)
    assert c.version(copy) == c.version()
    assert re.fullmatch(r"[0-9a-f]{12}", c.version())
    manifest = copy / "icg" / c.SOURCES_FILE
    manifest.write_text(manifest.read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert c.version(copy) != c.version()


def test_a_selection_of_the_corpus_is_a_model_or_the_models_below_it() -> None:
    root = c.fetch()
    assert [m.key for m in c.models(root, ["pkdb_models/icg"])] == [
        "pkdb_models/icg/icg_body_flat",
        "pkdb_models/icg/icg_body",
    ]
    assert [m.key for m in c.models(root, ["benchmark/demo"])] == ["benchmark/demo"]
    with pytest.raises(ValueError, match="No complex models"):
        list(c.models(root, ["pkdb_models/unknown"]))


def test_the_benchmark_models_are_part_of_the_corpus() -> None:
    names = [model.key for model in c.benchmark_models()]
    assert names == [
        "benchmark/repressilator",
        "benchmark/demo",
        "benchmark/midazolam",
        "benchmark/hctz",
        "benchmark/perfusion",
    ]


def test_the_engines_agree_on_the_flat_and_the_hierarchical_model() -> None:
    flat, hierarchical = c.models(c.fetch(), ["pkdb_models/icg"])
    # the hierarchical model is simulated by the runs of its flattened variant
    assert [run.preinit for run in hierarchical.runs] == [
        run.preinit for run in flat.runs
    ]
    for model in (flat, hierarchical):
        documents = t.run_engines(model, ["core", "roadrunner"], c.CORPUS, "test")
        for document in documents:
            m.validate(document)
        outcomes = {d["engine"]["name"]: d["status"]["outcome"] for d in documents}
        assert outcomes == {"core": "pass", "roadrunner": "pass"}
        roadrunner = documents[1]
        assert roadrunner["agreement"]["core"]["passed"]
        assert roadrunner["model"]["source"] == f"icg/{model.source.name}"
    assert documents[0]["model"]["size"]["species"] >= 1


def test_a_model_an_engine_does_not_read_is_its_outcome(tmp_path: Path) -> None:
    broken = tmp_path / "broken.xml"
    broken.write_text("<sbml/>", encoding="utf-8")
    model = t.TimecourseModel(
        key="broken",
        source=broken,
        root=tmp_path,
        runs=(t.TimecourseRun(id="broken", start=0.0, times=(0.0, 1.0)),),
    )
    documents = t.run_engines(model, ["core", "roadrunner"], "complex-models", "test")
    assert [d["status"]["outcome"] for d in documents] == ["not_read", "not_read"]
    failed = t.failed_documents(
        model, ["core"], "complex-models", "test", "x", "time_limit"
    )
    assert failed[0]["status"]["outcome"] == "time_limit"


def test_an_engine_beyond_the_core_differs() -> None:
    reference = {"time": np.linspace(0, 1, 3), "A": np.array([1.0, 0.5, 0.25])}
    observed = {"time": reference["time"], "A": np.array([1.0, 0.5, 0.26])}
    agreement = m.scaled_agreement(
        reference, observed, t.TOLERANCES["absolute_tolerance"]
    )
    assert not agreement["passed"]


def test_the_variants_are_models_of_the_benchmark() -> None:
    found = c.catalogue(list(c.models(c.fetch(), ["pkdb_models/icg/icg_body_flat"])))
    assert list(found) == ["pkdb_models/icg/icg_body_flat"]
    benchmark = found["pkdb_models/icg/icg_body_flat"]
    # the first value the simulation sets, the body weight, from half to twice it
    assert (benchmark.target, benchmark.low, benchmark.high) == ("BW", 37.5, 150.0)
    assert benchmark.output_times == 361


def test_a_run_of_the_time_alone_compares_nothing() -> None:
    model = c.pkdb_models()[1]
    alone = t.TimecourseModel(
        key=model.key,
        source=model.source,
        root=model.root,
        runs=(t.TimecourseRun(id="time", start=0.0, times=(0.0, 1.0, 2.0)),),
    )
    documents = t.run_engines(alone, ["core", "roadrunner"], c.CORPUS, "test")
    assert [d["status"]["outcome"] for d in documents] == ["not_compared"] * 2
    for document in documents:
        m.validate(document)


def test_a_run_records_its_time_course_on_request() -> None:
    from sbmlsim.resources import REPRESSILATOR_SBML

    model = t.TimecourseModel(
        key="repressilator",
        source=Path(REPRESSILATOR_SBML),
        root=Path(REPRESSILATOR_SBML).parent,
        runs=(
            t.TimecourseRun(
                id="repressilator",
                start=0.0,
                times=tuple(float(x) for x in np.linspace(0, 10, 11)),
                selections=("time", "PX", "PY"),
            ),
        ),
    )
    core, roadrunner = t.run_engines(
        model, ["core", "roadrunner"], "complex-models", "test", timecourses=True
    )
    for document in (core, roadrunner):
        m.validate(document)
        output = document["outputs"][t.TIMECOURSE]
        assert output["columns"][0] == "time"
        assert sorted(output["columns"][1:]) == ["PX", "PY"]
        # the units the model states, as sbmlsim reads them
        assert output["units"] == {"time": "min", "PX": "item", "PY": "item"}
        assert [row[0] for row in output["values"]] == [float(x) for x in range(11)]
    [plain] = t.run_engines(model, ["core"], "complex-models", "test")
    assert "outputs" not in plain


def test_a_time_course_keeps_the_rows_which_are_visibly_apart() -> None:
    time = np.linspace(0.0, 10.0, 1001)
    straight = 2.0 * time
    peak = np.exp(-((time - 5.0) ** 2))
    kept = t.thinned_rows({"time": time, "A": straight})
    assert kept[0] and kept[-1] and kept.sum() == 2
    both = t.thinned_rows({"time": time, "A": straight, "B": peak})
    assert 2 < both.sum() < 300
    assert both[np.argmax(peak)]
    short = t.thinned_rows({"time": time[:50], "A": straight[:50]})
    assert short.all()
    output = t.timecourse_output({"time": time, "A": straight, "B": peak})
    assert len(output["values"]) == both.sum()
    assert output["values"][-1] == [10.0, 20.0, float(peak[-1])]

"""The corpus of the complex models: the models of the benchmark on every engine."""

import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from sbmlsim_compare import measurement as m
from sbmlsim_compare.corpora import complex_models as c
from sbmlsim_compare.corpora import timecourse as t


def test_the_models_load_without_network_or_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import socket
    import subprocess

    def refused(*arguments: Any, **options: Any) -> Any:
        raise AssertionError("the corpus reached for the network or ran git")

    monkeypatch.setattr(subprocess, "run", refused)
    monkeypatch.setattr(subprocess, "Popen", refused)
    monkeypatch.setattr(socket, "socket", refused)
    models = list(c.models(c.fetch()))
    assert models == c.benchmark_models()
    for model in models:
        assert model.source.is_file()
        (run,) = model.runs
        assert run.times[0] == run.start and list(run.times) == sorted(run.times)
        assert run.selections is None
        assert run.tags[0] == f"package:{c.PACKAGE}"


def test_the_version_is_the_hash_of_the_models_and_their_simulations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import dataclasses

    from sbmlsim_compare import benchmark
    from sbmlsim_compare.simulation import Simulation

    version = c.version()
    assert re.fullmatch(r"[0-9a-f]{12}", version)
    assert c.version() == version
    demo = benchmark.MODELS["demo"]
    changed = dataclasses.replace(demo, simulation=Simulation(end=50, steps=100))
    monkeypatch.setitem(benchmark.MODELS, "demo", changed)
    assert c.version() != version


def test_a_packaged_model_is_named_by_its_file_and_a_large_one_by_its_path() -> None:
    models = {model.key: model for model in c.benchmark_models()}
    demo, perfusion = models["benchmark/demo"], models["benchmark/perfusion"]
    assert str(demo.source.relative_to(demo.root)) == "Koenig_demo_14.xml"
    assert str(perfusion.source.relative_to(perfusion.root)) == (
        "benchmarks/models/machine_perfusion_liver_flat.xml"
    )


def test_a_selection_of_the_corpus_is_a_model_or_the_models_below_it() -> None:
    root = c.fetch()
    assert [m.key for m in c.models(root, ["benchmark"])] == [
        m.key for m in c.benchmark_models()
    ]
    assert [m.key for m in c.models(root, ["benchmark/demo"])] == ["benchmark/demo"]
    with pytest.raises(ValueError, match="No complex models"):
        list(c.models(root, ["benchmark/unknown"]))


def test_the_benchmark_models_are_part_of_the_corpus() -> None:
    names = [model.key for model in c.benchmark_models()]
    assert names == [
        "benchmark/repressilator",
        "benchmark/demo",
        "benchmark/midazolam",
        "benchmark/hctz",
        "benchmark/perfusion",
    ]


def test_the_engines_agree_on_a_model_of_the_benchmark() -> None:
    (model,) = c.models(c.fetch(), ["benchmark/demo"])
    documents = t.run_engines(model, ["core", "roadrunner"], c.CORPUS, "test")
    for document in documents:
        m.validate(document)
    outcomes = {d["engine"]["name"]: d["status"]["outcome"] for d in documents}
    assert outcomes == {"core": "pass", "roadrunner": "pass"}
    roadrunner = documents[1]
    assert roadrunner["agreement"]["core"]["passed"]
    assert roadrunner["model"]["source"] == model.source.name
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


def test_a_run_of_the_time_alone_compares_nothing() -> None:
    model = c.benchmark_models()[1]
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
    from sbmlsim_compare.resources import REPRESSILATOR_SBML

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
        # the units the model states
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

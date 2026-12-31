"""The corpus of the complex models: the models of the benchmark on every engine."""

import dataclasses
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


#: the system of Lorenz as rate rules, which amplifies an integration error by
#: about e^0.9 per unit of time
LORENZ = """<?xml version="1.0" encoding="UTF-8"?>
<sbml xmlns="http://www.sbml.org/sbml/level3/version1/core" level="3" version="1">
  <model id="lorenz">
    <listOfParameters>
      <parameter id="x" value="1" constant="false"/>
      <parameter id="y" value="1" constant="false"/>
      <parameter id="z" value="1" constant="false"/>
    </listOfParameters>
    <listOfRules>
      <rateRule variable="x"><math xmlns="http://www.w3.org/1998/Math/MathML">
        <apply><times/><cn>10</cn><apply><minus/><ci>y</ci><ci>x</ci></apply></apply>
      </math></rateRule>
      <rateRule variable="y"><math xmlns="http://www.w3.org/1998/Math/MathML">
        <apply><minus/><apply><times/><ci>x</ci>
          <apply><minus/><cn>28</cn><ci>z</ci></apply></apply><ci>y</ci></apply>
      </math></rateRule>
      <rateRule variable="z"><math xmlns="http://www.w3.org/1998/Math/MathML">
        <apply><minus/><apply><times/><ci>x</ci><ci>y</ci></apply>
          <apply><divide/><apply><times/><cn>8</cn><ci>z</ci></apply><cn>3</cn></apply>
        </apply>
      </math></rateRule>
    </listOfRules>
  </model>
</sbml>
"""


def _lorenz(tmp_path: Path, end: float) -> t.TimecourseModel:
    source = tmp_path / "lorenz.xml"
    source.write_text(LORENZ, encoding="utf-8")
    run = t.TimecourseRun(
        id="lorenz",
        start=0.0,
        times=tuple(float(v) for v in np.linspace(0.0, end, 201)),
        selections=("time", "x", "y", "z"),
    )
    return t.TimecourseModel(key="lorenz", source=source, root=tmp_path, runs=(run,))


def test_a_run_which_amplifies_the_integration_error_is_sensitive(
    tmp_path: Path,
) -> None:
    """The bound decides nothing where the core itself is beyond it: no engine differs."""
    documents = t.run_engines(
        _lorenz(tmp_path, 20.0), ["core", "roadrunner"], c.CORPUS, "test"
    )
    for document in documents:
        m.validate(document)
    assert [d["status"]["outcome"] for d in documents] == ["sensitive"] * 2
    core, roadrunner = (d["agreement"]["core"] for d in documents)
    assert core["reference_tolerances"] == {"absolute": 1e-15, "relative": 1e-13}
    # the core is its own unit, the error of roadrunner is of the same order
    assert core["reference_error"] > 1.0 and core["error_multiple"] == 1.0
    assert roadrunner["reference_error"] == core["reference_error"]
    assert roadrunner["error_multiple"] <= t.SENSITIVE_FACTOR
    assert roadrunner["sensitive"] and not roadrunner["passed"]


def test_a_run_the_core_integrates_within_the_bound_passes(tmp_path: Path) -> None:
    """Over a short time the error is not amplified beyond the bound."""
    documents = t.run_engines(
        _lorenz(tmp_path, 1.0), ["core", "roadrunner"], c.CORPUS, "test"
    )
    assert [d["status"]["outcome"] for d in documents] == ["pass"] * 2
    core = documents[0]["agreement"]["core"]
    assert core["reference_error"] < 1.0 and core["error_multiple"] is None
    assert not core["sensitive"]


def test_the_outcome_is_the_bound_then_the_integration_error() -> None:
    time = np.linspace(0.0, 1.0, 3)
    tight = {"time": time, "A": np.array([1.0, 2.0, 4.0])}
    core = {"time": time, "A": np.array([1.0, 2.0, 4.0004])}
    reference = t.Reference(tight, core, 369.0)

    def outcome(last: float) -> str:
        return t.judged(reference, {"time": time, "A": np.array([1.0, 2.0, last])})[1]

    assert outcome(4.0) == "pass"
    assert outcome(4.0004) == "sensitive"
    assert outcome(4.0 + 0.0004 * t.SENSITIVE_FACTOR * 0.99) == "sensitive"
    assert outcome(4.0 + 0.0004 * t.SENSITIVE_FACTOR * 1.01) == "differs"
    # beyond the bound where the core is far within it: the error explains nothing
    accurate = t.Reference(tight, {"time": time, "A": np.array([1.0, 2.0, 4.0 + 1e-9])})
    agreement, word = t.judged(
        accurate, {"time": time, "A": np.array([1.0, 2.0, 4.00001])}
    )
    assert word == "differs" and not agreement["sensitive"]
    # a column which is missing differs whatever the error
    assert t.judged(reference, {"time": time})[1] == "differs"
    # without a measured error the bound alone decides, and nothing is recorded
    agreement, word = t.judged(t.Reference(tight), core)
    assert word == "differs" and "reference_error" not in agreement


def test_a_run_without_a_tight_reference_is_compared_with_the_core(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The core which fails at the tolerances of the reference stays the reference itself."""

    def failing(*_args: Any) -> None:
        raise RuntimeError("mxstep steps taken before reaching tout")

    monkeypatch.setattr(t, "reference_columns", failing)
    core, roadrunner = t.run_engines(
        _lorenz(tmp_path, 1.0), ["core", "roadrunner"], c.CORPUS, "test"
    )
    m.validate(core)
    assert core["status"]["outcome"] == "pass" and core["agreement"]["core"] is None
    assert "no reference at tighter tolerances" in core["status"]["message"]
    assert roadrunner["status"]["outcome"] == "pass"
    assert "reference_tolerances" not in roadrunner["agreement"]["core"]


def test_the_reference_leaves_the_settings_of_the_simulation(tmp_path: Path) -> None:
    """A second run of a model is integrated at the tolerances of the simulation again."""
    model = _lorenz(tmp_path, 20.0)
    (run,) = model.runs
    twice = t.TimecourseModel(
        key=model.key,
        source=model.source,
        root=model.root,
        runs=(run, dataclasses.replace(run, id="again")),
    )
    first, second = t.run_engines(twice, ["core"], c.CORPUS, "test")
    assert first["agreement"]["core"]["ratio"] == second["agreement"]["core"]["ratio"]
    assert first["agreement"]["core"]["ratio"] > 1.0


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

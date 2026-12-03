"""The corpus of the complex models: the panels of the web apps of pkdb_models as time courses."""

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from sbmlsim_compare import measurement as m
from sbmlsim_compare.corpora import complex_models as c
from sbmlsim_compare.corpora import timecourse as t

#: a decay of a species, the model of a project of the fixture
SBML = """<?xml version="1.0" encoding="UTF-8"?>
<sbml xmlns="http://www.sbml.org/sbml/level3/version2/core" level="3" version="2">
  <model id="decay" timeUnits="min">
    <listOfUnitDefinitions>
      <unitDefinition id="min"><listOfUnits>
        <unit kind="second" exponent="1" scale="0" multiplier="60"/>
      </listOfUnits></unitDefinition>
    </listOfUnitDefinitions>
    <listOfCompartments>
      <compartment id="V" size="1" constant="true" spatialDimensions="3"/>
    </listOfCompartments>
    <listOfSpecies>
      <species id="A" compartment="V" initialConcentration="1" hasOnlySubstanceUnits="false"
               boundaryCondition="false" constant="false"/>
    </listOfSpecies>
    <listOfParameters>
      <parameter id="k" value="K_VALUE" constant="true"/>
    </listOfParameters>
    <listOfReactions>
      <reaction id="R" reversible="false">
        <listOfReactants>
          <speciesReference species="A" stoichiometry="1" constant="true"/>
        </listOfReactants>
        <kineticLaw><math xmlns="http://www.w3.org/1998/Math/MathML">
          <apply><times/><ci>k</ci><ci>A</ci></apply>
        </math></kineticLaw>
      </reaction>
    </listOfReactions>
  </model>
</sbml>
"""


def _panel(sha256: str) -> dict:
    """Get a panel of a bundle: a knob of the dose, a dosing protocol and a derived target."""
    return {
        "declaration": {
            "axes": [
                {"id": "dose", "default": 2.0},
                {"id": "interval", "default": 2.0},
                {"id": "clearance", "default": 4.0},
            ],
            "simulation": {"derived": {"k": "clearance / 20"}},
        },
        "run": {
            "variant": "male",
            "model": "male",
            "model_sha256": sha256,
            "start": 0.0,
            "end": 10.0,
            "points": 20,
            "x": [0.0] * 21,
            "preinit": [["V", 1.0]],
            "knobs": {
                "dose": {"target": "A", "factor": 1.0},
                "interval": {"target": None, "factor": None},
                "clearance": {"target": None, "factor": None, "parameter": "p"},
            },
            "dosing": [
                {
                    "target": "A",
                    "dose": "dose",
                    "interval": "interval",
                    "interval_factor": 1.0,
                    "duration": None,
                }
            ],
            "curves": {"A": {"selection": "[A]"}},
        },
    }


@pytest.fixture
def pkdb_models(tmp_path: Path) -> Path:
    """Get a checkout of pkdb_models of one project with two variants, one without panels."""
    directory = (
        tmp_path / "pkdb_models" / "models" / "toy" / "models" / "output" / "models"
    )
    directory.mkdir(parents=True)
    male = directory / "toy_body_flat.xml"
    male.write_text(SBML.replace("K_VALUE", "0.1"), encoding="utf-8")
    female = directory / "toy_body_female_flat.xml"
    female.write_text(SBML.replace("K_VALUE", "0.3"), encoding="utf-8")
    for stem in ("toy_body_flat", "toy_body_female_flat"):
        (directory / "wasm" / stem).mkdir(parents=True)
        (directory / "wasm" / stem / "model.json").write_text("{}", encoding="utf-8")
    sha = hashlib.sha256(male.read_bytes()).hexdigest()
    bundle = {
        "contract": "panelbundle/1",
        "answers": {
            "": {"panels": {"decay_0": _panel(sha), "decay_1": _panel(sha)}},
            "male": {"panels": {"decay_0": _panel(sha)}},
        },
    }
    (directory / "toy_app.html").write_text(
        '<html><script type="application/json" id="sbmlsim-bundle">'
        + json.dumps(bundle).replace("</", "<\\/")
        + "</script></html>",
        encoding="utf-8",
    )
    return tmp_path


def test_the_run_of_a_panel_is_its_knobs_at_their_defaults() -> None:
    preinit, changes, times, selections = c.panel_run(_panel("0" * 64))
    assert preinit == {"A": 2.0, "V": 1.0, "k": 0.2}
    assert changes == (((2.0, 4.0, 6.0, 8.0), {"A": "A + 2.0"}),)
    assert len(times) == 21
    assert times[0] == 0.0 and times[-1] == 10.0
    assert selections == ("time", "[A]")


def test_the_doses_are_given_before_the_duration_and_the_end() -> None:
    assert c.dose_times(0.0, None, 10.0) == []
    assert c.dose_times(4.0, None, 10.0) == [4.0, 8.0]
    assert c.dose_times(2.0, 5.0, 10.0) == [2.0, 4.0]


def test_the_variants_of_a_project_are_its_compiled_models(pkdb_models: Path) -> None:
    models = c.pkdb_models(pkdb_models)
    keys = [model.key for model in models]
    assert keys == [
        "pkdb_models/toy/toy_body_female_flat",
        "pkdb_models/toy/toy_body_flat",
    ]
    female, male = models
    # the panels of one run are one simulation, named by the first of them
    assert [run.id for run in male.runs] == ["pkdb_models/toy/toy_body_flat/decay_0"]
    assert "variant:male" in male.runs[0].tags
    # a variant which no panel shows gets the default panel of the web app
    assert [run.id.rsplit("/", 1)[-1] for run in female.runs] == ["species"]
    assert female.runs[0].selections == ("time", "[A]")
    assert female.runs[0].end == 100.0


def test_a_selection_of_the_corpus_is_a_model_or_the_models_below_it(
    pkdb_models: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(c.PATH_VARIABLE, str(pkdb_models))
    root = c.fetch()
    assert root == pkdb_models
    assert [m.key for m in c.models(root, ["pkdb_models/toy"])] == [
        "pkdb_models/toy/toy_body_female_flat",
        "pkdb_models/toy/toy_body_flat",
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


def test_the_engines_agree_on_the_variants(pkdb_models: Path) -> None:
    model = c.pkdb_models(pkdb_models)[1]
    documents = t.run_engines(model, ["core", "roadrunner"], c.CORPUS, "test")
    for document in documents:
        m.validate(document)
    outcomes = {d["engine"]["name"]: d["status"]["outcome"] for d in documents}
    assert outcomes == {"core": "pass", "roadrunner": "pass"}
    assert documents[0]["model"]["size"] == documents[1]["model"]["size"]
    assert documents[0]["model"]["size"]["species"] >= 1
    roadrunner = documents[1]
    assert roadrunner["agreement"]["core"]["passed"]
    assert roadrunner["simulation"]["changes"][0] == {
        "preinit": {"A": 2.0, "V": 1.0, "k": 0.2}
    }
    assert roadrunner["model"]["source"] == (
        "pkdb_models/models/toy/models/output/models/toy_body_flat.xml"
    )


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


def test_the_variants_are_models_of_the_benchmark(pkdb_models: Path) -> None:
    found = c.catalogue(c.pkdb_models(pkdb_models))
    assert list(found) == ["pkdb_models/toy/toy_body_flat"]
    benchmark = found["pkdb_models/toy/toy_body_flat"]
    assert (benchmark.target, benchmark.low, benchmark.high) == ("A", 1.0, 4.0)
    assert benchmark.output_times == 21


def test_the_token_reaches_git_through_its_environment_and_no_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64
    import subprocess

    token = "ghp_secret0123456789"
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    monkeypatch.setenv(c.TOKEN_VARIABLE, token)
    # git reads the header from its environment
    header = c._git("config", "--get", "http.https://github.com/.extraheader")
    assert header.strip() == f"AUTHORIZATION: basic {basic}"
    calls: list[list[str]] = []
    run = subprocess.run

    def recorded(arguments: list[str], **options: Any) -> Any:
        calls.append(list(arguments))
        return run(arguments, **options)

    monkeypatch.setattr(c.subprocess, "run", recorded)
    with pytest.raises(c.GitError) as raised:
        c._git("clone", str(tmp_path / "no-repository"), str(tmp_path / "clone"))
    text = f"{raised.value} {raised.value!r}"
    assert token not in text and basic not in text
    assert "failed with exit code" in text
    assert all(token not in a and basic not in a for call in calls for a in call)
    assert c.redact(f"x {basic} {token} y", [basic, token]) == "x *** *** y"


def test_a_branch_is_resolved_to_one_commit_per_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    heads = iter(["a" * 40, "b" * 40])
    calls: list[tuple[str, ...]] = []

    def ls_remote(*arguments: str, **options: Any) -> str:
        calls.append(arguments)
        return f"{next(heads)}\trefs/heads/develop\n"

    monkeypatch.setattr(c, "_git", ls_remote)
    monkeypatch.setenv(c.COMMIT_VARIABLE, "develop")
    c._resolve.cache_clear()
    try:
        # the version, the cache and the checkout of a run: one commit while develop moves
        assert c.version() == f"pkdb_models@{'a' * 12}"
        assert c.commit() == c.commit() == "a" * 40
        assert len(calls) == 1
    finally:
        c._resolve.cache_clear()


def test_a_run_of_the_time_alone_compares_nothing(pkdb_models: Path) -> None:
    model = c.pkdb_models(pkdb_models)[1]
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

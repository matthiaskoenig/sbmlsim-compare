"""The runners of the PEtab corpora on the problems of `tests/data/corpora`."""

import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from sbmlsim_compare import backends
from sbmlsim_compare import measurement as m
from sbmlsim_compare.corpora import petab as p


def test_the_cases_of_the_suite_are_listed_by_their_group(corpora: Path) -> None:
    root = p.fetch_testsuite()
    ids = [problem.pid for problem in p.testsuite_problems(root)]
    assert ids == ["sbml/0001", "v1/sbml/0016", "v1/sbml/0099"]
    problem = p.testsuite_problem(root, "sbml/0001")
    assert problem.yaml_file is not None and problem.llh is not None
    assert problem.expected is not None and np.isfinite(problem.expected).all()


@pytest.mark.parametrize("pid", ["sbml/0001", "v1/sbml/0016"])
def test_a_case_of_the_suite_passes_on_the_core_and_roadrunner(
    corpora: Path, pid: str
) -> None:
    root = p.fetch_testsuite()
    problem = p.testsuite_problem(root, pid)
    assert problem.yaml_file is not None
    core, roadrunner = p.run_engines(problem, ["core", "roadrunner"])
    assert core["engine"]["model_backend"] == "native-c"
    assert len(core["environment"]["native_model"]["source_sha256"]) == 64
    for document in (core, roadrunner):
        m.validate(document)
        assert document["status"]["outcome"] == p.PASS, document["status"]
        assert document["agreement"]["reference"]["criterion"]["kind"] == "petab"
        assert math.isclose(
            document["values"]["llh"],
            problem.llh or 0.0,
            abs_tol=problem.llh_tolerance[0],
        )
    assert core["agreement"]["core"] is None
    assert roadrunner["agreement"]["core"]["passed"]
    # the size of the SBML model the YAML of the problem names
    assert core["model"]["size"] == roadrunner["model"]["size"]
    assert core["model"]["size"]["species"] >= 1
    import yaml

    config = yaml.safe_load(problem.yaml_file.read_text())
    source = next(iter(config["model_files"].values()))["location"]
    expected = [m.file_sha256(problem.yaml_file.parent / source)]
    assert (
        core["model"]["sbml_hashes"] == roadrunner["model"]["sbml_hashes"] == expected
    )
    assert core["model"]["sha256"] == m.file_sha256(problem.yaml_file)
    # roadrunner gives the log-likelihood of the core through its own simulations
    assert math.isclose(
        core["values"]["llh"], roadrunner["values"]["llh"], rel_tol=1e-8
    )


def test_engine_simulation_time_includes_the_likelihood(
    corpora: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    problem = p.testsuite_problem(p.fetch_testsuite(), "sbml/0001")
    elapsed = 0.0
    likelihood = p._log_likelihood

    def timed_likelihood(
        distribution: str, measured: float, simulated: float, sigma: float
    ) -> tuple[float, float]:
        nonlocal elapsed
        elapsed += 1.0
        return likelihood(distribution, measured, simulated, sigma)

    monkeypatch.setattr(p, "time", SimpleNamespace(perf_counter=lambda: elapsed))
    monkeypatch.setattr(p, "_log_likelihood", timed_likelihood)
    result = p.evaluate_engine(problem, "roadrunner")
    assert elapsed > 0
    assert result.timings == {"load": 0.0, "simulate": elapsed}


def test_a_case_which_was_not_converted_is_its_outcome(corpora: Path) -> None:
    root = p.fetch_testsuite()
    problem = p.testsuite_problem(root, "v1/sbml/0099")
    [document] = p.run_engines(problem, ["core"])
    m.validate(document)
    assert document["status"]["outcome"] == p.CONVERSION
    assert "petab1to2" in document["status"]["message"]
    assert "size" not in document["model"]


def test_a_problem_of_the_collection_passes_with_the_log_likelihood_of_amici(
    corpora: Path,
) -> None:
    root = p.fetch_benchmark()
    [problem] = p.benchmark_problems(root)
    assert problem.pid == "Boehm_JProteomeRes2014"
    assert problem.llh == pytest.approx(-138.22199693517703)
    core, roadrunner = p.run_engines(problem, ["core", "roadrunner"])
    for document in (core, roadrunner):
        m.validate(document)
        assert document["status"]["outcome"] == p.PASS, document["status"]
    assert roadrunner["agreement"]["core"]["passed"]


@pytest.mark.parametrize("engine", ["copasi", "amici", "opencor"])
def test_a_case_passes_on_the_other_engines(corpora: Path, engine: str) -> None:
    if backends.missing(engine):
        pytest.skip(f"{engine} is not installed")
    problem = p.testsuite_problem(p.fetch_testsuite(), "sbml/0001")
    _, document = p.run_engines(problem, ["core", engine])
    assert document["status"]["outcome"] == p.PASS, document["status"]
    if engine == "opencor":
        m.validate(document)
        weights = document["simulation"]["absolute_tolerances"]
        assert set(weights) == {"timed"}
        assert all(entry["weights"]["equivalent"] for entry in weights["timed"])
        assert weights["timed"]
        assert all("experiment" in entry for entry in weights["timed"])


@pytest.mark.parametrize(
    ("distribution", "expected"),
    [
        ("normal", -0.5 * math.log(2 * math.pi * 4) - 0.5 * 0.25),
        ("laplace", -math.log(4) - 0.5),
        (
            "log-normal",
            -0.5 * math.log(2 * math.pi * 4)
            - 0.5 * (math.log(3 / 2) / 2) ** 2
            - math.log(3),
        ),
        ("log-laplace", -math.log(4) - abs(math.log(3 / 2)) / 2 - math.log(3)),
    ],
)
def test_the_log_likelihood_of_a_measurement(
    distribution: str, expected: float
) -> None:
    llh, _ = p._log_likelihood(distribution, 3.0, 2.0, 2.0)
    assert llh == pytest.approx(expected, rel=1e-14)


def test_the_simulations_of_a_corpus_are_matched_to_the_measurements() -> None:
    measurements = pd.DataFrame(
        {
            "observableId": ["a", "b", "a"],
            "experimentId": ["e", "e", "f"],
            "time": [0.0, 1.0, 2.0],
        }
    )
    # in order, with the experiments renamed
    renamed = measurements.assign(
        experimentId=["x", "x", "y"], simulation=[1.0, 2.0, 3.0]
    )
    np.testing.assert_array_equal(p._matched(measurements, renamed), [1.0, 2.0, 3.0])
    # in another order, with a measurement the corpus has no simulation of
    shuffled = pd.DataFrame(
        {
            "observableId": ["a", "a"],
            "experimentId": ["f", "e"],
            "time": [2.0, 0.0],
            "simulation": [3.0, 1.0],
        }
    )
    np.testing.assert_array_equal(
        p._matched(measurements, shuffled), [1.0, np.nan, 3.0]
    )


def test_the_other_engines_refuse_what_only_the_core_evaluates(
    corpora: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An extension `sbmlsim` or a measurement at a change on the state before it."""
    import dataclasses

    import yaml

    problem = p.testsuite_problem(p.fetch_testsuite(), "sbml/0001")
    assert p.refusal(problem) is None
    assert problem.yaml_file is not None
    config = yaml.safe_load(problem.yaml_file.read_text(encoding="utf-8"))
    config.setdefault("extensions", {})["sbmlsim"] = {"version": "0.5.0"}
    problem.yaml_file.write_text(yaml.safe_dump(config), encoding="utf-8")
    assert "extension 'sbmlsim'" in (p.refusal(problem) or "")
    [document] = p.run_engines(problem, ["roadrunner"])
    assert document["status"]["code"] == "unsupported"

    data_at_change = type(p.CASE_SETTINGS.data_at_change)
    before = dataclasses.replace(
        p.testsuite_problem(p.fetch_testsuite(), "v1/sbml/0016"),
        settings=dataclasses.replace(
            p.CASE_SETTINGS, data_at_change=data_at_change("before")
        ),
    )
    assert "state 'before'" in (p.refusal(before) or "")


def test_opencor_skips_a_petab_problem_with_events_in_its_second_model(
    corpora: Path,
) -> None:
    import yaml

    problem = p.testsuite_problem(p.fetch_testsuite(), "sbml/0001")
    assert problem.yaml_file is not None
    config = yaml.safe_load(problem.yaml_file.read_text())
    source = corpora / "sbml-testsuite" / "00026" / "00026-sbml-l3v2.xml"
    original = next(iter(config["model_files"].values()))["location"]
    config["model_files"]["events"] = {"language": "sbml", "location": str(source)}
    problem.yaml_file.write_text(yaml.safe_dump(config))
    assert p.refusal(problem, "roadrunner") is None
    [document] = p.run_engines(problem, ["opencor"])
    m.validate(document)
    assert document["status"]["code"] == m.UNSUPPORTED
    assert "events" in document["status"]["message"]
    assert document["timings"] == {}
    assert document["model"]["sbml_hashes"] == sorted(
        [m.file_sha256(problem.yaml_file.parent / original), m.file_sha256(source)]
    )


def test_numeric_evaluation_preserves_public_table_values_and_measurement_order(
    corpora: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sbmlsim.fit.petab_v2 import core

    problem = p.testsuite_problem(p.fetch_testsuite(), "sbml/0001")
    assert problem.yaml_file is not None
    loaded = core.read_problem(problem.yaml_file, problem.settings, backend="native-c")
    expected = core.evaluate(loaded)
    numeric = loaded.evaluate(simulation_table=False)
    assert "simulation_table" not in numeric
    monkeypatch.setattr(core, "read_problem", lambda *args, **kwargs: loaded)
    # The consumer needs numeric results and immutable labels only.
    monkeypatch.setattr(
        core, "evaluate", lambda *args, **kwargs: pytest.fail("unused table")
    )
    actual = p.evaluate_core(problem)
    assert (
        actual.simulations.tobytes()
        == expected.simulations["simulation"].to_numpy().tobytes()
    )
    assert actual.llh == expected.llh and actual.chi2 == expected.chi2
    assert actual.curves == list(
        zip(
            expected.simulations["observableId"],
            expected.simulations["experimentId"],
            strict=True,
        )
    )


def test_collection_opencor_weights_use_actual_petab_solver_coordinates(
    corpora: Path,
) -> None:
    from sbmlsim.fit.petab_v2 import core

    if backends.missing("opencor"):
        pytest.skip("OpenCOR is not installed")
    problem = p.benchmark_problem(p.fetch_benchmark(), "Boehm_JProteomeRes2014")
    assert problem.yaml_file is not None
    read = core.read_problem(problem.yaml_file, problem.settings, backend="native-c")
    requests = read.requests()
    assert requests and all(
        req["settings"]["absolute_tolerance"] == {"scalar": 1e-10} for req in requests
    )
    result = p.evaluate_engine(problem, "opencor")
    reports = result.absolute_tolerances
    assert reports
    for entry in reports:
        weights = entry["weights"]
        assert weights["scalar"] == 1e-10
        assert weights["equivalent"] is False
        assert {state["applied_in_core_coordinate"] for state in weights["states"]} == {
            1.4e-10,
            4.5e-11,
        }
        assert all(state["core_target"] == 1e-10 for state in weights["states"])
        assert any(
            state["core_coordinate"] == "amount"
            and state["coordinate"] == "concentration"
            and state["applied_in_core_coordinate"] != state["core_target"]
            for state in weights["states"]
        )

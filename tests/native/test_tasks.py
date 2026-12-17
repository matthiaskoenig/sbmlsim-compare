"""The tasks of the native benchmark: what Python writes and both native paths read."""

import json
from pathlib import Path

import numpy as np
import pytest

from sbmlsim_compare import benchmark
from sbmlsim_compare.cli import main
from sbmlsim_compare.native import tasks


def test_a_task_carries_the_simulation_the_python_path_runs(tmp_path: Path) -> None:
    index = tasks.write_tasks(tasks.benchmark.CORPUS, tmp_path, ["repressilator"])
    assert [entry["id"] for entry in index["tasks"]] == ["repressilator"]
    assert index["skipped"] == []
    path = tmp_path / "benchmark" / "repressilator" / tasks.TASK_FILE
    task = tasks.read_task(path)
    assert task["sha256"] == index["tasks"][0]["sha256"] == tasks.task_sha256(task)
    assert task["file"] == "benchmark/repressilator/task.json"
    assert task["corpus"] == {"name": "benchmark", "version": "1"}
    assert set(task["simulations"]) == {tasks.TIMED, tasks.AGREEMENT}
    # the output times and the selections of the task are the ones of its requests
    for simulation in task["simulations"].values():
        request = simulation["request"]
        assert request["contract"] == "simulation/1"
        assert request["output"]["times"] == task["times"]
        assert request["selections"] == task["selections"]
        settings = simulation["settings"]
        assert len(settings["absolute_tolerance"]) == len(task["states"])
        assert (
            settings["absolute_tolerance"]
            == (request["settings"]["absolute_tolerance"]["per_state"])
        )
    assert task["times"] == list(np.linspace(0.0, 100.0, 101))
    assert task["selections"][0] == "time"
    agreement = task["simulations"][tasks.AGREEMENT]["settings"]
    assert agreement["relative_tolerance"] == 1e-10
    assert set(agreement["absolute_tolerance"]) == {1e-12}
    assert task["compile"] == {
        "optimize": True,
        "jacobian": "auto",
        "parameter_jacobian": False,
    }


def test_explicit_parameter_derivatives_change_the_build_but_preserve_the_time_course() -> (
    None
):
    model = tasks.benchmark_models(["repressilator"])[0]
    ordinary = tasks.build_task(model, "benchmark", "1")
    explicit = tasks.build_task(model, "benchmark", "1", parameter_jacobian=True)
    assert ordinary.task["compile"]["parameter_jacobian"] is False
    assert explicit.task["compile"]["parameter_jacobian"] is True
    assert ordinary.task["sha256"] != explicit.task["sha256"]
    assert ordinary.task["simulations"] == explicit.task["simulations"]
    normal_build = ordinary.model.planning_model().native_c_provenance
    explicit_build = explicit.model.planning_model().native_c_provenance
    for field in ("source_sha256", "library_sha256"):
        assert normal_build[field] != explicit_build[field]
    for phase in ordinary.simulated:
        normal, derivatives = ordinary.simulated[phase], explicit.simulated[phase]
        assert normal.columns == derivatives.columns
        assert np.array_equal(
            normal.values.view(np.uint64), derivatives.values.view(np.uint64)
        )
        assert normal.stats == derivatives.stats


def test_biomodels_native_tasks_keep_the_explicit_output_grid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sbmlsim_compare.corpora import biomodels

    fixtures = Path(__file__).parents[1] / "data" / "corpora" / "biomodels"
    monkeypatch.setenv(biomodels.PATH_VARIABLE, str(fixtures))
    identifier = "BIOMD0000000012"
    (entry,) = biomodels.entries(fixtures, [identifier])
    (archived,) = tasks.biomodels([identifier])
    (run,) = entry.runs
    assert run.uniform_steps is not None
    assert archived.simulation.steps is None
    assert archived.simulation.times == run.times


def test_a_changed_task_or_sbml_is_refused(tmp_path: Path) -> None:
    tasks.write_tasks(tasks.benchmark.CORPUS, tmp_path, ["demo"])
    path = tmp_path / "benchmark" / "demo" / tasks.TASK_FILE
    task = json.loads(path.read_text(encoding="utf-8"))
    task["times"][1] = 1.5
    path.write_text(json.dumps(task), encoding="utf-8")
    with pytest.raises(tasks.TaskError, match="content of the task"):
        tasks.read_task(path)
    tasks.write_tasks(tasks.benchmark.CORPUS, tmp_path, ["demo"])
    sbml = path.parent / tasks.SBML_FILE
    sbml.write_text(sbml.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(tasks.TaskError, match="SBML"):
        tasks.read_task(path)


def test_the_request_of_a_task_must_give_the_output_of_the_python_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = tasks.benchmark_models(["demo"])[0]
    original = tasks._same_bits
    monkeypatch.setattr(tasks, "_same_bits", lambda a, b: False)
    with pytest.raises(tasks.RequestMismatch, match="bit for bit"):
        tasks.simulate(model, {})
    monkeypatch.setattr(tasks, "_same_bits", original)
    _, simulated = tasks.simulate(model, {})
    assert simulated.columns[0] == "time"


def test_a_model_without_a_task_is_listed_with_its_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*arguments: object) -> object:
        raise tasks.RequestMismatch("no request")

    monkeypatch.setattr(tasks, "build_task", refuse)
    index = tasks.write_tasks(tasks.benchmark.CORPUS, tmp_path, ["demo"])
    assert index["tasks"] == []
    assert index["skipped"] == [
        {"id": "demo", "message": "RequestMismatch: no request"}
    ]
    # a run of some models is no run of every model of the set
    assert index["complete"] is False
    written = json.loads(
        (tmp_path / "benchmark" / tasks.INDEX_FILE).read_text(encoding="utf-8")
    )
    assert written == index


def test_an_unknown_model_or_model_set_is_refused() -> None:
    with pytest.raises(ValueError, match="No models of the benchmark"):
        tasks.benchmark_models(["unknown"])
    with pytest.raises(ValueError, match="No model set"):
        tasks.model_set("unknown")


def test_the_command_line_writes_the_tasks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(
            ["native", "tasks", "benchmark", "--out", str(tmp_path), "--models", "demo"]
        )
        == 0
    )
    assert "benchmark/demo/task.json" in capsys.readouterr().out
    assert (tmp_path / "benchmark" / "demo" / tasks.SBML_FILE).is_file()


def test_a_task_carries_the_python_path_of_roadrunner(tmp_path: Path) -> None:
    tasks.write_tasks(tasks.benchmark.CORPUS, tmp_path, ["repressilator"])
    path = tmp_path / "benchmark" / "repressilator" / tasks.TASK_FILE
    task = tasks.read_task(path)
    roadrunner = task["roadrunner"]
    assert roadrunner["unsupported"] is None
    assert roadrunner["sbml"]["file"] == tasks.ROADRUNNER_SBML_FILE
    assert (path.parent / tasks.ROADRUNNER_SBML_FILE).read_text(encoding="utf-8")
    assert roadrunner["selections"] == task["selections"]
    for name in (tasks.TIMED, tasks.AGREEMENT):
        settings = roadrunner["simulations"][name]["settings"]
        # the settings of CVODE as the Python path of roadrunner set them
        assert settings["relative_tolerance"] == 1e-10
        assert isinstance(settings["absolute_tolerance"], list)
        assert settings["linear_solver"] == "klu"
        assert settings["variable_step_size"] is False
    plan = roadrunner["segments"]
    assert plan["times"] == task["times"]
    assert plan["initialize"] == []
    assert plan["changes"] == []


def test_a_task_of_a_dosed_simulation_has_its_changes_and_steady_state(
    tmp_path: Path,
) -> None:
    index = tasks.write_tasks(tasks.DOSING, tmp_path)
    assert [entry["id"] for entry in index["tasks"]] == [
        "hctz_repeated",
        "hctz_steady_state",
        "midazolam_repeated",
    ]
    repeated = tasks.read_task(
        tmp_path / "dosing" / "midazolam_repeated" / tasks.TASK_FILE
    )
    assert repeated["selections"] == list(tasks.DOSING_SELECTIONS["midazolam"])
    plan = repeated["roadrunner"]["segments"]
    assert plan["initialize"] == [{"set": "PODOSE_mid", "value": 10.0}]
    assert plan["changes"] == [
        {"time": t, "actions": [{"set": "PODOSE_mid", "value": 10.0}]}
        for t in (360.0, 720.0, 1080.0)
    ]
    # the request of the engine core has the same changes
    request = repeated["simulations"][tasks.TIMED]["request"]
    assert [change["time"] for change in request["changes"]] == [360.0, 720.0, 1080.0]
    steady = tasks.read_task(
        tmp_path / "dosing" / "hctz_steady_state" / tasks.TASK_FILE
    )
    plan = steady["roadrunner"]["segments"]
    assert plan["steady_state"]["max_time"] == 1e8
    assert plan["changes"] == [
        {"time": 0.0, "actions": [{"set": "PODOSE_hctz", "value": 25.0}]}
    ]
    assert steady["simulations"][tasks.TIMED]["request"]["steady_state"] is not None


def test_the_source_of_a_task_is_the_file_of_its_model() -> None:
    # the C++ path of COPASI read the units of a packaged model from its name,
    # 'sbmlsim/resources/models/repressilator.xml', which is no file
    packaged = tasks.source_file("sbmlsim/resources/models/repressilator.xml")
    assert packaged == benchmark.PACKAGED_MODELS / "repressilator.xml"
    assert packaged.is_file()
    assert tasks.source_file("benchmarks/models/machine_perfusion_liver_flat.xml") == (
        Path("benchmarks/models/machine_perfusion_liver_flat.xml")
    )

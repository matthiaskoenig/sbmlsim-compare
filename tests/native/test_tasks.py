"""The tasks of the native benchmark: what Python writes and both native paths read."""

import json
from pathlib import Path

import numpy as np
import pytest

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
        "parameter_jacobian": True,
    }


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

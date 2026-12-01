"""The Python path of the native benchmark: the engine core through sbmlsim."""

import json
import shutil
from pathlib import Path

import pytest

from sbmlsim_compare import measurement as m
from sbmlsim_compare.native import check, python_path, tasks

DATA = Path(__file__).resolve().parents[1] / "data" / "native"


def test_the_python_path_measures_the_simulation_of_a_task(tmp_path: Path) -> None:
    out = tmp_path / "results"
    result = python_path.run(DATA / "tasks", out)
    assert result.failed == []
    [written] = result.written
    document = json.loads(written.read_text(encoding="utf-8"))
    m.validate(document)
    assert (document["engine"]["name"], document["path"]) == ("core", "python")
    assert set(document["timings"]) == {"compile", "instantiate", "load", "simulate"}
    assert document["timings"]["simulate"]["calls"] == 20
    assert document["timings"]["simulate"]["warmups"] == 3
    assert len(document["timings"]["simulate"]["rounds"]) == 5
    # its outputs are the ones of the committed Rust path of the same task
    rust = next(d for d in m.read(DATA / "measurements") if d["path"] == "rust")
    result = check.check([document, rust], paths=["python", "rust"])
    assert result.passed, check.markdown(result)


def test_a_task_of_another_simulation_is_refused(tmp_path: Path) -> None:
    directory = tmp_path / "tasks"
    shutil.copytree(DATA / "tasks", directory)
    path = directory / "benchmark" / "repressilator" / tasks.TASK_FILE
    task = json.loads(path.read_text(encoding="utf-8"))
    task["measure"]["rounds"] = 1
    task["sha256"] = tasks.task_sha256(task)
    path.write_text(json.dumps(task), encoding="utf-8")
    with pytest.raises(tasks.TaskError, match="write the tasks again"):
        python_path.measure_task(path)
    result = python_path.run(directory, tmp_path / "results")
    assert result.written == []
    [(failed, message)] = result.failed
    assert failed == path
    assert message.startswith("TaskError:")


def test_rounds_are_medians_of_their_timed_calls() -> None:
    calls = []
    found = python_path.rounds(
        lambda: calls.append(1), repetitions=4, warmups=2, count=3
    )
    assert len(found) == 3
    assert len(calls) == 3 * (2 + 4)

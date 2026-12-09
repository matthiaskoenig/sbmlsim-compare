"""The two paths of AMICI of the native benchmark: the replay, the result of the harness, the check."""

import copy
import json
import math
import os
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from sbmlsim_compare import backends
from sbmlsim_compare import measurement as m
from sbmlsim_compare.native import amici_path, check, outputs, python_path, tasks

DATA = Path(__file__).resolve().parents[1] / "data" / "native"


def _calls() -> list[amici_path.Call]:
    return [
        amici_path.Call(
            kind="initial_state",
            parameters=[1.0, 0.1],
            rows=np.array([[0.0, 2.0, 3.0]]),
        ),
        amici_path.Call(
            kind="simulate",
            parameters=[1.0, 0.1],
            t0=0.0,
            initial_state=[2.0, 3.0],
            timepoints=[0.0, 0.5],
            solver=(1e-10, 1.0e-12 / 3, 100000, math.inf),
            rows=np.array([[0.0, 2.0, 3.0, 5.0], [0.5, 1.0 / 3, 2.5, 4.0]]),
        ),
    ]


def test_a_replay_writes_every_number_exactly() -> None:
    measure = {"repetitions": 20, "warmups": 3, "rounds": 5}
    text = amici_path.replay_text(
        {tasks.TIMED: _calls(), tasks.AGREEMENT: _calls()}, measure
    ) + amici_path.notes_text(Path("/cache/model"), "abc", ["A", "B"], ["v"])
    lines = text.splitlines()
    # a block of calls per simulation: the timed one and the one of the
    # agreement with the engine core, which the check compares with it
    assert f"phase {tasks.AGREEMENT} 2" in lines
    assert lines[:4] == [
        amici_path.REPLAY_SCHEMA,
        "measure 20 3 5",
        f"phase {tasks.TIMED} 2",
        "initial_state",
    ]
    solver = next(line for line in lines if line.startswith("solver"))
    _, rtol, atol, steps, step = solver.split()
    # hexadecimal floats, which the harness reads with strtod bit for bit
    assert float.fromhex(atol) == 1.0e-12 / 3
    assert (float.fromhex(rtol), int(steps), float.fromhex(step)) == (
        1e-10,
        100000,
        math.inf,
    )
    notes = amici_path.read_notes(text)
    assert notes == amici_path.Notes(Path("/cache/model"), "abc", ["A", "B"], ["v"])
    with pytest.raises(ValueError, match="no notes"):
        amici_path.read_notes(amici_path.replay_text({tasks.TIMED: _calls()}, measure))


def test_the_result_of_the_harness_is_read_bit_for_bit() -> None:
    third = 1.0 / 3
    text = "\n".join(
        [
            amici_path.RESULT_SCHEMA,
            "harness 0.1.0",
            f"load {(1e-5).hex()} {(2e-5).hex()}",
            f"simulate {(3e-3).hex()}",
            f"phase {tasks.TIMED} 2",
            "call initial_state 0 1 2 0",
            f"{(0.0).hex()} {(2.0).hex()} {(3.0).hex()}",
            "call simulate 0 2 2 1",
            f"{(0.0).hex()} {(2.0).hex()} {(3.0).hex()} {(5.0).hex()}",
            f"{(0.5).hex()} {float(third).hex()} {(2.5).hex()} nan",
        ]
    )
    result = amici_path.read_result(text)
    assert result.timings == {"load": [1e-5, 2e-5], "simulate": [3e-3]}
    calls = result.phases[tasks.TIMED]
    assert [(kind, status, rows.shape) for kind, status, rows in calls] == [
        ("initial_state", 0, (1, 3)),
        ("simulate", 0, (2, 4)),
    ]
    assert calls[1][2][1, 1] == third
    assert math.isnan(calls[1][2][1, 3])
    with pytest.raises(ValueError, match="not amicireplay-result/2"):
        amici_path.read_result("something else\n")


def test_the_output_of_the_calls_is_one_row_per_row_of_a_call() -> None:
    calls = _calls()
    columns = amici_path.output_columns(["A", "B"], ["v"])
    assert columns == ["time", "call", "x:A", "x:B", "w:v"]
    values = amici_path.output_values([c.rows for c in calls], 2, 1)
    assert values.shape == (3, 5)
    assert values[0, :4].tolist() == [0.0, 0.0, 2.0, 3.0]
    # an initial state has no expressions
    assert math.isnan(values[0, 4])
    assert values[:, 1].tolist() == [0.0, 1.0, 1.0]
    assert values[2].tolist() == [0.5, 1.0, 1.0 / 3, 2.5, 4.0]


def test_the_replay_is_written_beside_the_measurement_of_the_python_path() -> None:
    file = amici_path.replay_file("benchmark", "demo", Path("results"))
    assert file == Path("results/benchmark/amici/python/demo.replay")


def _pair(**changes: Any) -> list[dict[str, Any]]:
    """The two paths of AMICI on the task of the repressilator, the C++ path its copy."""
    task = tasks.read_task(
        DATA / "tasks" / "benchmark" / "repressilator" / tasks.TASK_FILE
    )
    output = outputs.encode(
        amici_path.output_columns(["A"], ["v"]),
        amici_path.output_values([c.rows[:, :3] for c in _calls()], 1, 1),
    )
    status = m.status(m.OK, outcome="ok")
    python = amici_path._document(
        task, None, "python", status, {}, {tasks.TIMED: output}, "1.2.0"
    )
    python["engine"]["options"] = {"model_library": "0" * 64}
    python["timings"] = {
        "load": m.timing([0.05], calls=20, warmups=0),
        "simulate": m.timing([0.006], calls=20, warmups=3),
    }
    cpp = copy.deepcopy(python)
    cpp["path"] = "cpp"
    cpp["environment"]["python"] = None
    cpp["timings"] = {
        "load": m.timing([3e-5], calls=20, warmups=0),
        "simulate": m.timing([0.003], calls=20, warmups=3),
    }
    for key, value in changes.items():
        cpp[key] = value
    return [python, cpp]


def _amici_row(result: check.CheckResult) -> check.Row:
    return next(r for r in result.rows if (r.engine, r.path) == ("amici", "cpp"))


def test_the_check_compares_the_cpp_path_of_amici_with_its_python_path() -> None:
    documents = _pair()
    for document in documents:
        m.validate(document)
    result = check.check(
        documents,
        paths=["python", "cpp"],
        tasks_directory=DATA / "tasks" / "benchmark",
        engines=["amici"],
    )
    row = _amici_row(result)
    assert (row.outcome, row.against, result.compared) == ("pass", "amici python", 1)
    assert result.passed
    assert "AMICI takes 2 times the one of the cpp path" in check.markdown(result)
    # without the engine AMICI is not read, an extra a run may not measure
    assert not any(r.engine == "amici" for r in check.check(documents).rows)


def test_one_bit_of_the_cpp_path_of_amici_is_a_finding() -> None:
    python, cpp = _pair()
    values = cpp["outputs"]["timed"]["values"]
    values[1][2] = float(np.nextafter(values[1][2], math.inf))
    result = check.check([python, cpp], paths=["python", "cpp"], engines=["amici"])
    assert _amici_row(result).outcome == "differs"
    assert not result.passed


def test_another_library_of_the_model_is_a_finding() -> None:
    python, cpp = _pair()
    cpp["engine"]["options"] = {"model_library": "1" * 64}
    row = _amici_row(check.check([python, cpp], paths=["cpp"], engines=["amici"]))
    assert row.outcome == "differs"
    assert "compiled the model with" in str(row.message)


def test_a_task_the_python_path_of_amici_did_not_simulate_is_not_compared() -> None:
    python, cpp = _pair()
    python["status"] = m.status(m.FAILED, "AMICI failed", m.FAILED)
    cpp["status"] = m.status(m.UNSUPPORTED, amici_path.NO_REPLAY, m.UNSUPPORTED)
    del python["outputs"], cpp["outputs"]
    row = _amici_row(check.check([python, cpp], paths=["cpp"], engines=["amici"]))
    assert row.outcome == "not_compared"


def test_the_cpp_path_without_a_replay_is_unsupported(tmp_path: Path) -> None:
    task = DATA / "tasks" / "benchmark" / "repressilator" / tasks.TASK_FILE
    document = amici_path.measure_cpp(task, tmp_path, tmp_path / "build")
    m.validate(document)
    assert document["status"]["code"] == m.UNSUPPORTED
    assert document["status"]["message"] == amici_path.NO_REPLAY
    assert document["environment"]["python"] is None


def test_a_replay_of_another_task_is_refused(tmp_path: Path) -> None:
    task = DATA / "tasks" / "benchmark" / "repressilator" / tasks.TASK_FILE
    replay = amici_path.replay_file("benchmark", "repressilator", tmp_path)
    replay.parent.mkdir(parents=True)
    replay.write_text(
        amici_path.replay_text(
            {tasks.TIMED: []}, {"repetitions": 1, "warmups": 0, "rounds": 1}
        )
        + amici_path.notes_text(tmp_path, "another", [], []),
        encoding="utf-8",
    )
    with pytest.raises(tasks.TaskError, match="the replay is of the task another"):
        amici_path.measure_cpp(task, tmp_path, tmp_path / "build")


@pytest.mark.skipif(
    backends.missing("amici") is not None or shutil.which("cmake") is None,
    reason="AMICI and CMake build and run the harness",
)
def test_the_cpp_path_of_amici_is_its_python_path_bit_for_bit(tmp_path: Path) -> None:
    # the task of the repressilator on both paths: the harness built against
    # the model of the Python path replays its calls, bit for bit; the task is
    # written in this environment, so the test runs on any version of sbmlsim
    directory = tmp_path / "tasks"
    tasks.write_tasks("benchmark", directory, ["repressilator"])
    out = tmp_path / "results"
    python_path.run(directory, out, ["repressilator"])
    build = Path(os.environ.get("SBMLSIM_COMPARE_AMICI_BUILD", tmp_path / "build"))
    amici_path.run_cpp(directory, out, build, ["repressilator"])
    documents = [d for d in m.read(out) if d["engine"]["name"] == "amici"]
    result = check.check(
        documents,
        paths=["python", "cpp"],
        tasks_directory=directory,
        engines=["amici"],
    )
    assert result.passed, check.markdown(result)
    cpp = json.loads(
        m.file_of(next(d for d in documents if d["path"] == "cpp"), out).read_text()
    )
    assert set(cpp["timings"]) == {"load", "simulate"}

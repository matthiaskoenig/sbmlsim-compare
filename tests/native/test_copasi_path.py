"""The C++ path of COPASI: its replay, its result and the agreement of the two paths."""

import json
import os
import shutil
from pathlib import Path

import numpy as np
import pytest

from sbmlsim_compare import backends
from sbmlsim_compare import measurement as m
from sbmlsim_compare.native import check, copasi_path, python_path, tasks

DATA = Path(__file__).resolve().parents[1] / "data" / "native"

MEASURE = {"repetitions": 20, "warmups": 3, "rounds": 5}


def _replay() -> copasi_path.Replay:
    return copasi_path.Replay(
        sbml="<sbml/>",
        method=[
            ("Relative Tolerance", "double", 1e-10),
            ("Max Internal Steps", "uint", 100000.0),
        ],
        agreement_method=[
            ("Relative Tolerance", "double", 1e-12),
            ("Max Internal Steps", "uint", 100000.0),
        ],
        loaded=[1.0, 2.5],
        initial=[
            ("CN=Root,Model=m,Vector=Values[PODOSE],Reference=Value", "value", 25.0)
        ],
        selections=[("CN=Root,Model=m,Reference=Time", 1.0), ("CN=Root,X", 0.5)],
        start=0.0,
        end=10.0,
        duration=10.0,
        times=[0.0, 5.0, 10.0],
        columns=["time", "X"],
    )


def test_the_replay_carries_every_number_as_a_hexadecimal_float() -> None:
    """A replay is read back as it was written, every number bit for bit."""
    text = copasi_path.replay_text(_replay(), MEASURE)
    assert text.splitlines()[0] == copasi_path.REPLAY_SCHEMA
    assert "measure 20 3 5" in text
    assert "parameter uint 100000 Max Internal Steps" in text
    assert float.fromhex(text.split("parameter double ")[1].split()[0]) == 1e-10
    # a common name holds blanks and ends its line, so it is read as the rest
    assert "set value " in text
    assert text.rstrip().endswith(" ".join(float(t).hex() for t in [0.0, 5.0, 10.0]))


def test_the_replay_carries_the_settings_of_both_simulations() -> None:
    """The timed simulation and the one of the agreement with the engine core.

    The agreement is the tight tolerances of `tasks.SETTINGS`, which the
    equivalence check compares with the engine core; a path which replays the
    timed simulation alone has no agreement and the dashboard draws no row
    for it.
    """
    text = copasi_path.replay_text(_replay(), MEASURE)
    assert f"method {tasks.TIMED} 2" in text
    assert f"method {tasks.AGREEMENT} 2" in text
    # the tolerance of the agreement is the tighter one
    timed = text.split(f"method {tasks.TIMED} 2")[1].split("method")[0]
    agreement = text.split(f"method {tasks.AGREEMENT} 2")[1]
    assert float.fromhex(timed.split("parameter double ")[1].split()[0]) == 1e-10
    assert float.fromhex(agreement.split("parameter double ")[1].split()[0]) == 1e-12


def test_the_result_carries_the_rows_of_both_simulations() -> None:
    """The harness runs both and the measurement keeps both outputs."""
    rows = {tasks.TIMED: [[0.0, 1.5]], tasks.AGREEMENT: [[0.0, 1.25]]}
    text = (
        f"{copasi_path.RESULT_SCHEMA}\nharness 2\nversion 4.49.313\n"
        f"load {(0.5).hex()}\nsimulate {(0.125).hex()}\n"
        + "".join(
            f"rows {phase} {len(values)} 2\n"
            + "".join(" ".join(float(v).hex() for v in row) + "\n" for row in values)
            for phase, values in rows.items()
        )
    )
    result = copasi_path.read_result(text)
    assert sorted(result.phases) == sorted(rows)
    assert np.array_equal(result.phases[tasks.AGREEMENT], np.array([[0.0, 1.25]]))


def test_the_notes_of_a_replay_name_its_task_and_its_columns() -> None:
    notes = copasi_path.read_notes(
        copasi_path.notes_text(Path("x/model.xml"), "abc", ["time", "X"])
    )
    assert notes.sbml == "model.xml"
    assert notes.task == "abc"
    assert notes.columns == ["time", "X"]


def test_a_replay_without_notes_is_refused() -> None:
    with pytest.raises(ValueError, match="no notes"):
        copasi_path.read_notes(copasi_path.replay_text(_replay(), MEASURE))


def test_the_result_of_the_harness_is_read_bit_for_bit() -> None:
    rows = [[0.0, 1.5], [1.0, 2.5]]
    text = (
        f"{copasi_path.RESULT_SCHEMA}\nharness 2\nversion 4.49.313\n"
        f"load {(0.5).hex()} {(0.25).hex()}\n"
        f"simulate {(0.125).hex()}\n"
        f"rows {tasks.TIMED} 2 2\n"
        + "\n".join(" ".join(float(v).hex() for v in row) for row in rows)
        + "\n"
    )
    result = copasi_path.read_result(text)
    assert result.version == "4.49.313"
    assert result.timings == {"load": [0.5, 0.25], "simulate": [0.125]}
    assert np.array_equal(result.phases[tasks.TIMED], np.array(rows))


def test_a_result_of_another_version_is_refused() -> None:
    with pytest.raises(ValueError, match="not copasireplay-result/2"):
        copasi_path.read_result("copasireplay-result/0\n")


def test_the_replay_lies_beside_the_measurement_of_the_python_path() -> None:
    assert copasi_path.replay_file("benchmark", "demo", Path("results")) == Path(
        "results/benchmark/copasi/python/demo.replay"
    )


def test_the_cpp_path_without_a_replay_is_unsupported(tmp_path: Path) -> None:
    """A plan the harness does not execute has no replay, and no measurement of its own."""
    task = DATA / "tasks" / "benchmark" / "repressilator" / tasks.TASK_FILE
    document = copasi_path.measure_cpp(task, tmp_path, tmp_path / "build")
    assert document["status"]["code"] == m.UNSUPPORTED
    assert document["status"]["message"] == copasi_path.NO_REPLAY
    assert "outputs" not in document
    m.validate(document)


def test_a_replay_of_another_task_is_refused(tmp_path: Path) -> None:
    """A replay which is not of the task is a mix-up, not a measurement."""
    task = DATA / "tasks" / "benchmark" / "repressilator" / tasks.TASK_FILE
    replay = copasi_path.replay_file("benchmark", "repressilator", tmp_path)
    replay.parent.mkdir(parents=True)
    replay.write_text(
        copasi_path.replay_text(_replay(), MEASURE)
        + copasi_path.notes_text(Path("model.xml"), "another", ["time"]),
        encoding="utf-8",
    )
    with pytest.raises(tasks.TaskError, match="the replay is of the task another"):
        copasi_path.measure_cpp(task, tmp_path, tmp_path / "build")


@pytest.mark.skipif(
    backends.missing("copasi") is not None or shutil.which("cmake") is None,
    reason="COPASI and CMake build and run the harness",
)
def test_the_python_path_records_the_replay_of_a_benchmark_model(
    tmp_path: Path,
) -> None:
    """Every benchmark model has a replay: no events, no changes, output times."""
    directory = tmp_path / "tasks"
    tasks.write_tasks("benchmark", directory, ["repressilator"])
    out = tmp_path / "results"
    python_path.run(directory, out, ["repressilator"])
    replay = copasi_path.replay_file("benchmark", "repressilator", out)
    assert replay.is_file()
    notes = copasi_path.read_notes(replay.read_text(encoding="utf-8"))
    assert notes.columns[0] == "time"
    # the SBML beside it is the one COPASI imported, without the annotations
    sbml = replay.with_suffix(copasi_path.SBML_SUFFIX).read_text(encoding="utf-8")
    assert sbml.startswith("<?xml")
    assert "<annotation" not in sbml


@pytest.mark.skipif(
    backends.missing("copasi") is not None
    or shutil.which("cmake") is None
    or os.environ.get(copasi_path.WORKSPACE_VARIABLE) is None,
    reason="a build of COPASI (native/copasi/build_copasi.sh) builds and runs the harness",
)
def test_the_cpp_path_of_copasi_is_its_python_path_bit_for_bit(tmp_path: Path) -> None:
    # the task of the repressilator on both paths: the harness built against
    # the source of the wheel the Python path runs replays its simulation
    directory = tmp_path / "tasks"
    tasks.write_tasks("benchmark", directory, ["repressilator"])
    out = tmp_path / "results"
    python_path.run(directory, out, ["repressilator"])
    build = Path(os.environ.get("SBMLSIM_COMPARE_COPASI_BUILD", tmp_path / "build"))
    copasi_path.run_cpp(directory, out, build, ["repressilator"])
    documents = [d for d in m.read(out) if d["engine"]["name"] == "copasi"]
    result = check.check(
        documents,
        paths=["python", "cpp"],
        tasks_directory=directory,
        engines=["copasi"],
    )
    assert result.passed, check.markdown(result)
    cpp = json.loads(
        m.file_of(next(d for d in documents if d["path"] == "cpp"), out).read_text()
    )
    assert set(cpp["timings"]) == {"load", "simulate"}
    assert cpp["engine"]["version"] == m.exact_version("python-copasi")

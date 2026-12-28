"""The two paths of OpenCOR of the native benchmark: the replay, the result of the harness, the check."""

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
from sbmlsim_compare.native import check, opencor_path, outputs, python_path, tasks

DATA = Path(__file__).resolve().parents[1] / "data" / "native"

MEASURE = {"repetitions": 20, "warmups": 3, "rounds": 5}


def _record() -> opencor_path.Recording:
    return opencor_path.Recording(
        documents=["<model 0/>", "<model 1/>"],
        names=["time", "A", "k"],
        calls=[
            opencor_path.Call(
                document=0,
                changes=[("k", "0.30000000000000004")],
                start=0.0,
                end=0.5,
                steps=1,
                steady=False,
                solver=(1e-10, 1.0e-12 / 3, 20000, 0.0),
            ),
            opencor_path.Call(
                document=1,
                changes=[("A", "1.0"), ("k", "2.0")],
                start=0.5,
                end=1.5,
                steps=2,
                steady=False,
                solver=(1e-10, 1.0e-12 / 3, 20000, 0.0),
            ),
        ],
    )


def test_failed_recording_setup_restores_the_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from sbmlsim_compare.model import model_opencor

    def original_reader(selection: str) -> str:
        return selection

    model = SimpleNamespace(
        loaded=SimpleNamespace(names=["time"], cellml="<model/>"),
        _reader=original_reader,
        selections=["time"],
        selections_given=False,
    )

    def set_selections(selections: list[str]) -> None:
        model.selections = selections
        model.selections_given = True
        if selections != ["time"]:
            raise ValueError("invalid test selection")

    monkeypatch.setattr(model, "set_selections", set_selections, raising=False)
    original_run = model_opencor.run_document
    with (
        pytest.raises(ValueError, match="invalid test selection"),
        opencor_path.recording(opencor_path.Recording([], [], []), model),
    ):
        pytest.fail("recording setup should have failed")
    assert model._reader is original_reader
    assert model.selections == ["time"]
    assert not model.selections_given
    assert model_opencor.run_document is original_run


def test_a_replay_writes_every_number_exactly() -> None:
    text = opencor_path.replay_text(
        _record(), MEASURE, "demo"
    ) + opencor_path.notes_text("abc", ["time", "A", "k"], "2.20261202.0")
    lines = text.splitlines()
    assert lines[:6] == [
        opencor_path.REPLAY_SCHEMA,
        "measure 20 3 5",
        "documents 2",
        "document 0 demo.0.cellml",
        "document 1 demo.1.cellml",
        "calls 2",
    ]
    run = next(line for line in lines if line.startswith("run 1"))
    _, _document, start, end, steps, steady = run.split()
    assert (float.fromhex(start), float.fromhex(end), int(steps), steady) == (
        0.5,
        1.5,
        2,
        "0",
    )
    solver = next(line for line in lines if line.startswith("solver"))
    # hexadecimal floats, which the harness reads with strtod bit for bit
    assert float.fromhex(solver.split()[2]) == 1.0e-12 / 3
    # a change is the text libOpenCOR read
    assert "k 0.30000000000000004" in lines
    notes = opencor_path.read_notes(text)
    assert (notes.task, notes.names, notes.version) == (
        "abc",
        ["time", "A", "k"],
        "2.20261202.0",
    )


def test_the_result_of_the_harness_is_read_bit_for_bit() -> None:
    third = float(1.0 / 3)
    text = "\n".join(
        [
            opencor_path.RESULT_SCHEMA,
            "version 2.20261202.0",
            f"instantiate {(0.01).hex()} {(0.02).hex()}",
            f"simulate {(0.003).hex()}",
            "phase timed 2 2",
            f"{(0.0).hex()} {(2.0).hex()}",
            f"{(0.5).hex()} {float.hex(third)}",
            "phase agreement 1 2",
            "0x0p+0 0x1p+1",
        ]
    )
    result = opencor_path.read_result(text)
    assert result.version == "2.20261202.0"
    assert result.timings == {"instantiate": [0.01, 0.02], "simulate": [0.003]}
    assert result.phases["timed"].tolist() == [[0.0, 2.0], [0.5, third]]
    with pytest.raises(ValueError, match="not opencorreplay-result/2"):
        opencor_path.read_result("another\n")


def test_replay_preserves_both_sides_of_a_change_and_species_units() -> None:
    record = _record()
    record.selections = [("time", 0, 0), ("*", 1, 2), ("/", 1, 2)]
    record.rows = [(0, 1, 0.5), (1, 0, 0.5)]
    lines = opencor_path.replay_text(record, MEASURE, "demo").splitlines()
    assert lines[-7:] == [
        "selections 3",
        "time 0 0",
        "* 1 2",
        "/ 1 2",
        "rows 2",
        f"0 1 {(0.5).hex()}",
        f"1 0 {(0.5).hex()}",
    ]


def _replays(text: str, documents: list[str]) -> opencor_path.Replay:
    phase = opencor_path.PhaseReplay(text, documents)
    return opencor_path.Replay(phase, phase)


def test_the_replay_and_its_documents_are_written_beside_the_python_path(
    tmp_path: Path,
) -> None:
    file = opencor_path.replay_file("benchmark", "demo", tmp_path)
    assert file == tmp_path / "benchmark" / "opencor" / "python" / "demo.replay"
    replay = _replays(text="replay\n", documents=["<a/>", "<b/>"])
    opencor_path.write_replay(replay, file)
    assert opencor_path.document_file(file, 1).read_text() == "<b/>"
    opencor_path.write_replay(_replays(text="replay\n", documents=["<a/>"]), file)
    assert not opencor_path.document_file(file, 1).exists()
    opencor_path.write_replay(None, file)
    assert not file.exists()
    assert not opencor_path.document_file(file, 0).exists()


def _pair(**changes: Any) -> list[dict[str, Any]]:
    """The two paths of OpenCOR on the task of the repressilator, the C++ path its copy."""
    task = tasks.read_task(
        DATA / "tasks" / "benchmark" / "repressilator" / tasks.TASK_FILE
    )
    output = outputs.encode(["time", "A", "k"], np.array([[0, 2, 0.3], [0.5, 1, 0.3]]))
    status = m.status(m.OK, outcome="ok")
    python = opencor_path._document(
        task,
        None,
        "python",
        status,
        {},
        {"timed": output, "agreement": copy.deepcopy(output)},
        "2.20261202.0",
    )
    python["timings"] = {
        "load": m.timing([0.06], calls=20, warmups=0),
        "convert": m.timing([0.01], calls=20, warmups=0),
        "instantiate": m.timing([0.05], calls=20, warmups=0),
        "simulate": m.timing([0.004], calls=20, warmups=3),
    }
    cpp = copy.deepcopy(python)
    cpp["path"] = "cpp"
    cpp["environment"]["python"] = None
    cpp["timings"] = {
        "instantiate": m.timing([0.05], calls=20, warmups=0),
        "simulate": m.timing([0.002], calls=20, warmups=3),
    }
    for key, value in changes.items():
        cpp[key] = value
    return [python, cpp]


def _opencor_row(result: check.CheckResult) -> check.Row:
    return next(r for r in result.rows if (r.engine, r.path) == ("opencor", "cpp"))


def test_the_check_compares_the_cpp_path_of_opencor_with_its_python_path() -> None:
    documents = _pair()
    for document in documents:
        m.validate(document)
    result = check.check(
        documents,
        paths=["python", "cpp"],
        tasks_directory=DATA / "tasks" / "benchmark",
        engines=["opencor"],
    )
    row = _opencor_row(result)
    assert (row.outcome, row.against, result.compared) == ("pass", "opencor python", 1)
    assert result.passed
    # without the engine OpenCOR is not read, an extra a run may not measure
    assert not any(r.engine == "opencor" for r in check.check(documents).rows)


def test_one_bit_of_the_cpp_path_of_opencor_is_a_finding() -> None:
    python, cpp = _pair()
    values = cpp["outputs"]["timed"]["values"]
    values[1][1] = float(np.nextafter(values[1][1], math.inf))
    result = check.check([python, cpp], paths=["python", "cpp"], engines=["opencor"])
    assert _opencor_row(result).outcome == "differs"
    assert not result.passed


def test_only_the_independent_agreement_output_is_used_against_core(
    tmp_path: Path,
) -> None:
    python, cpp = _pair()
    core = copy.deepcopy(python)
    core["engine"]["name"] = "core"
    core["outputs"]["agreement"]["values"][1][1] += 1
    result = check.check([core, python, cpp], paths=["cpp"], engines=["opencor"])
    row = next(r for r in result.rows if r.against == "core python")
    assert row.core_outcome == "differs"
    assert row.agreement is not None and not row.agreement["passed"]
    assert _opencor_row(result).outcome == "pass"
    m.write(cpp, tmp_path)
    check.record_agreements(result, tmp_path)
    saved = m.load_measurement(m.file_of(cpp, tmp_path))
    assert saved is not None and not saved["agreement"]["core"]["passed"]
    del python["outputs"]["agreement"]
    del cpp["outputs"]["agreement"]
    missing = check.check([core, python, cpp], paths=["cpp"], engines=["opencor"])
    assert not missing.passed
    assert _opencor_row(missing).agreement is not None
    check.record_agreements(missing, tmp_path)
    saved = m.load_measurement(m.file_of(cpp, tmp_path))
    assert saved is not None and saved["agreement"]["core"] is None


def test_another_version_of_libopencor_is_a_finding() -> None:
    python, cpp = _pair()
    cpp["engine"]["options"] = {"libopencor": "2.20261126.0"}
    row = _opencor_row(check.check([python, cpp], paths=["cpp"], engines=["opencor"]))
    assert row.outcome == "differs"


def test_a_task_the_python_path_of_opencor_did_not_simulate_is_not_compared() -> None:
    python, cpp = _pair()
    python["status"] = m.status(m.UNSUPPORTED, "events", m.UNSUPPORTED)
    cpp["status"] = m.status(m.UNSUPPORTED, opencor_path.NO_REPLAY, m.UNSUPPORTED)
    del python["outputs"], cpp["outputs"]
    row = _opencor_row(check.check([python, cpp], paths=["cpp"], engines=["opencor"]))
    assert row.outcome == "not_compared"


def test_the_cpp_path_without_a_replay_is_unsupported(tmp_path: Path) -> None:
    task = DATA / "tasks" / "benchmark" / "repressilator" / tasks.TASK_FILE
    document = opencor_path.measure_cpp(task, tmp_path, tmp_path / "harness")
    m.validate(document)
    assert document["status"]["code"] == m.UNSUPPORTED
    assert document["status"]["message"] == opencor_path.NO_REPLAY
    assert document["environment"]["python"] is None


def test_a_replay_of_another_task_is_refused(tmp_path: Path) -> None:
    task = DATA / "tasks" / "benchmark" / "repressilator" / tasks.TASK_FILE
    replay = opencor_path.replay_file("benchmark", "repressilator", tmp_path)
    record = opencor_path.Recording(documents=[], names=[], calls=[])
    opencor_path.write_replay(
        _replays(
            text=opencor_path.replay_text(record, MEASURE, replay.stem)
            + opencor_path.notes_text("another", [], "2.20261202.0"),
            documents=[],
        ),
        replay,
    )
    with pytest.raises(tasks.TaskError, match="the replay is of the task another"):
        opencor_path.measure_cpp(task, tmp_path, tmp_path / "harness")


@pytest.mark.network
@pytest.mark.skipif(
    backends.missing("opencor") is not None or shutil.which("cmake") is None,
    reason="libOpenCOR, the download of its C++ library and CMake build and run the harness",
)
def test_the_cpp_path_of_opencor_is_its_python_path_bit_for_bit(tmp_path: Path) -> None:
    # the task of the demo on both paths: the harness built against the C++
    # library of the installed release of libOpenCOR replays its runs, bit for
    # bit; the task is written in this environment
    directory = tmp_path / "tasks"
    tasks.write_tasks("benchmark", directory, ["demo"])
    out = tmp_path / "results"
    python_path.run(directory, out, ["demo"])
    libraries = Path(
        os.environ.get("SBMLSIM_COMPARE_OPENCOR_LIBRARIES", tmp_path / "lib")
    )
    harness = opencor_path.prepare_harness(libraries, tmp_path / "build")
    opencor_path.run_cpp(directory, out, harness, ["demo"])
    documents = list(m.read(out))
    result = check.check(
        documents,
        paths=["python", "cpp"],
        tasks_directory=directory,
        engines=["opencor"],
    )
    assert result.passed, check.markdown(result)
    cpp = json.loads(
        m.file_of(
            next(
                d
                for d in documents
                if d["path"] == "cpp" and d["engine"]["name"] == "opencor"
            ),
            out,
        ).read_text()
    )
    core_row = next(
        r for r in result.rows if (r.engine, r.against) == ("opencor", "core python")
    )
    assert core_row.core_outcome == "pass"
    check.record_agreements(result, out)
    recorded = m.load_measurement(m.file_of(cpp, out))
    assert recorded is not None
    assert recorded["agreement"]["core"]["passed"]
    assert set(cpp["outputs"]) == {"timed", "agreement"}
    replay = opencor_path.replay_file("benchmark", "demo", out)
    strict = replay.with_suffix(".agreement.replay")

    def absolute_tolerance(file: Path) -> float:
        line = next(
            line for line in file.read_text().splitlines() if line.startswith("solver ")
        )
        return float.fromhex(line.split()[2])

    assert absolute_tolerance(replay) == 1e-10
    assert absolute_tolerance(strict) == 1e-12
    for phase, scalar in ((tasks.TIMED, 1e-10), (tasks.AGREEMENT, 1e-12)):
        weights = cpp["simulation"]["absolute_tolerances"][phase][-1]["weights"]
        assert weights["uniform"]
        assert weights["scalar"] == scalar
        assert all(state["target"] == scalar for state in weights["states"])
    strict.write_text(replay.read_text())
    with pytest.raises(tasks.TaskError, match="phase replays"):
        opencor_path.measure_cpp(tasks.task_files(directory)[0], out, harness)
    strict.unlink()
    with pytest.raises(tasks.TaskError, match="agreement replay is missing"):
        opencor_path.measure_cpp(tasks.task_files(directory)[0], out, harness)
    assert set(cpp["timings"]) == {"instantiate", "simulate"}
    columns, values = outputs.decode(cpp["outputs"]["timed"])
    task = tasks.read_task(tasks.task_files(directory)[0])
    assert list(columns) == task["selections"]
    assert values.shape == (101, len(columns))
    assert any(f"[{column}]" in columns for column in columns)


def test_an_event_task_is_skipped_even_with_a_matching_replay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sbmlsim_compare.simulation import Simulation

    source = DATA.parent / "copasi_landing" / "reset.xml"
    model = tasks.NativeModel(
        "events", source, source.parent, Simulation(end=10, steps=10)
    )
    built = tasks.build_task(model, "events", "1")
    task = tasks.write_task(built.task, built.sbml, tmp_path, built.roadrunner.sbml)
    replay = opencor_path.replay_file("events", model.id, tmp_path)
    opencor_path.write_replay(
        _replays(
            text=opencor_path.replay_text(_record(), MEASURE, replay.stem)
            + opencor_path.notes_text(built.task["sha256"], [], "2.20261202.0"),
            documents=["unused", "unused"],
        ),
        replay,
    )
    monkeypatch.setattr(
        backends, "missing", lambda *args: pytest.fail("loaded OpenCOR")
    )
    python, recording = opencor_path.measure_python(
        built.task, model, lambda *args: pytest.fail("timed an event task")
    )
    assert recording is None
    from sbmlsim_compare.native import cli

    monkeypatch.setattr(
        opencor_path, "prepare_harness", lambda *args: pytest.fail("built the harness")
    )
    assert cli.main(["opencor", str(task.parent), "--out", str(tmp_path)]) == 0
    [cpp] = m.read(tmp_path / "events" / "opencor" / "cpp")
    for doc in (python, cpp):
        m.validate(doc)
        assert doc["status"]["code"] == m.UNSUPPORTED
        assert "events" in doc["status"]["message"]
        assert doc["timings"] == {}
        assert "outputs" not in doc
    result = check.check([python, cpp], paths=["cpp"], engines=["opencor"])
    assert _opencor_row(result).outcome == "not_compared"


@pytest.mark.network
@pytest.mark.skipif(
    backends.missing("opencor") is not None, reason="requires libOpenCOR"
)
def test_native_selections_across_a_change_on_an_irregular_grid(tmp_path: Path) -> None:
    from dataclasses import replace

    from sbmlsim_compare.simulation import Change, Simulation

    model = replace(
        tasks.benchmark_models(["demo"])[0],
        simulation=Simulation(
            start=0.25,
            end=9.0,
            times=[1.0, 2.5, 4.0, 9.0],
            changes=[Change([4.0], {"[c__A]": 2.0})],
        ),
        selections=("time", "[c__A]", "c__A", "c"),
        measure=tasks.Measure(1, 0, 1),
    )
    built = tasks.build_task(model, "benchmark", "test")
    path = tasks.write_task(built.task, built.sbml, tmp_path, built.roadrunner.sbml)
    python, replay = opencor_path.measure_python(built.task, model, lambda *args: {})
    assert replay is not None, python["status"]
    output = tmp_path / "results"
    opencor_path.write_replay(
        replay, opencor_path.replay_file("benchmark", model.id, output)
    )
    libraries = Path(
        os.environ.get("SBMLSIM_COMPARE_OPENCOR_LIBRARIES", tmp_path / "lib")
    )
    harness = opencor_path.prepare_harness(libraries, tmp_path / "build")
    cpp = opencor_path.measure_cpp(path, output, harness)
    strict_names, strict = outputs.decode(cpp["outputs"]["agreement"])
    _, strict_python = outputs.decode(python["outputs"]["agreement"])
    assert strict_names == model.selections
    np.testing.assert_array_equal(strict.view(np.uint64), strict_python.view(np.uint64))
    names, native = outputs.decode(cpp["outputs"]["timed"])
    _, reference = outputs.decode(python["outputs"]["timed"])
    assert names == model.selections
    np.testing.assert_array_equal(native.view(np.uint64), reference.view(np.uint64))
    np.testing.assert_array_equal(native[:, 0], [1, 2.5, 4, 4, 9])
    np.testing.assert_array_equal(native[2:4, 1], [0, 2])
    np.testing.assert_array_equal(native[:, 2], native[:, 1] * native[:, 3])

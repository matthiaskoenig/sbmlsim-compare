"""The Python path of the native benchmark: the engine core through sbmlsim."""

import json
import shutil
from pathlib import Path

import pytest

from sbmlsim_compare import backends
from sbmlsim_compare import measurement as m
from sbmlsim_compare.native import (
    amici_path,
    check,
    cli,
    opencor_path,
    python_path,
    tasks,
)

DATA = Path(__file__).resolve().parents[1] / "data" / "native"
BASELINES = Path(__file__).resolve().parents[2] / "baselines" / "native"


def test_the_python_path_measures_the_simulation_of_a_task(tmp_path: Path) -> None:
    out = tmp_path / "results"
    result = python_path.run(DATA / "tasks", out)
    assert result.failed == []
    documents = [json.loads(p.read_text(encoding="utf-8")) for p in result.written]
    assert sorted(
        (d["corpus"]["name"], d["engine"]["name"], m.row_path(d)) for d in documents
    ) == [
        ("benchmark", "amici", "python"),
        ("benchmark", "copasi", "python"),
        ("benchmark", "core", "python"),
        ("benchmark", "core", "python-jit"),
        ("benchmark", "opencor", "python"),
        ("benchmark", "roadrunner", "python"),
        ("dosing", "amici", "python"),
        ("dosing", "copasi", "python"),
        ("dosing", "core", "python"),
        ("dosing", "core", "python-jit"),
        ("dosing", "opencor", "python"),
        ("dosing", "roadrunner", "python"),
    ]
    # the JIT of the core, the row `python-jit`, filed beside the native C model
    jit = [d for d in documents if m.row_path(d) == "python-jit"]
    for document in jit:
        assert result.written[documents.index(document)].parent.name == "python-jit"
    amici = [d for d in documents if d["engine"]["name"] == "amici"]
    opencor = [d for d in documents if d["engine"]["name"] == "opencor"]
    copasi = [d for d in documents if d["engine"]["name"] == "copasi"]
    documents = [
        d
        for d in documents
        if d["engine"]["name"] not in ("amici", "copasi", "opencor")
    ]
    for document in opencor:
        # OpenCOR is an extra: unsupported without it, else the replay of its
        # timed simulation is written beside its measurement with its CellML
        m.validate(document)
        replay = opencor_path.replay_file(
            document["corpus"]["name"], document["model"]["id"], out
        )
        installed = backends.missing("opencor") is None
        assert (document["status"]["code"] == m.OK) == installed
        assert replay.is_file() == installed
        assert opencor_path.document_file(replay, 0).is_file() == installed
        if installed:
            assert set(document["timings"]) == {
                "load",
                "convert",
                "instantiate",
                "simulate",
            }
    for document in amici:
        # AMICI is an extra: unsupported without it, else the replay of its
        # timed simulation is written beside its measurement
        m.validate(document)
        replay = amici_path.replay_file(
            document["corpus"]["name"], document["model"]["id"], out
        )
        installed = backends.missing("amici") is None
        assert (document["status"]["code"] == m.OK) == installed
        assert replay.is_file() == installed
    for document in copasi:
        # COPASI is an extra: its Python path is the reference of its C++
        # path, so it measures the timed simulation and the one of the
        # agreement with the engine core, which the check compares
        m.validate(document)
        installed = backends.missing("copasi") is None
        assert (document["status"]["code"] == m.OK) == installed
        if installed:
            assert set(document["timings"]) == {"load", "simulate"}
            assert set(document["outputs"]) == {tasks.TIMED, tasks.AGREEMENT}
    for document in documents:
        m.validate(document)
        assert document["status"]["code"] == m.OK
        timing = document["timings"]["simulate"]
        assert (timing["calls"], timing["warmups"], len(timing["rounds"])) == (20, 3, 5)
    core = [d for d in documents if d["engine"]["name"] == "core" and d not in jit]
    for doc in core:
        assert doc["engine"]["model_backend"] == "native-c"
        assert doc["timings"]["compile"]["calls"] == 1
        assert len(doc["timings"]["compile"]["rounds"]) == 1
        assert len(doc["environment"]["native_model"]["library_sha256"]) == 64
        assert set(doc["simulation"]["core_stats"]) == {"timed", "agreement"}
    assert set(core[0]["timings"]) == {"compile", "instantiate", "load", "simulate"}
    for doc in jit:
        # the JIT gives the bits and the solver counters of the native C model;
        # its compilation is milliseconds, measured in rounds in a fresh runtime
        native = next(d for d in core if d["model"]["id"] == doc["model"]["id"])
        assert doc["engine"]["model_backend"] == "native-jit"
        assert "native_model" not in doc["environment"]
        assert set(doc["timings"]) == {"compile", "instantiate", "load", "simulate"}
        assert len(doc["timings"]["compile"]["rounds"]) == 5
        assert doc["simulation"]["core_stats"] == native["simulation"]["core_stats"]
        assert doc["outputs"] == native["outputs"]
    roadrunner = [d for d in documents if d["engine"]["name"] == "roadrunner"]
    assert set(roadrunner[0]["timings"]) == {"load", "simulate"}
    archive = list(m.read(DATA / "measurements"))
    result = check.check(archive, tasks_directory=DATA / "tasks", baselines=BASELINES)
    assert result.passed, check.markdown(result)
    # the Rust path and the C++ path of two tasks, and the JIT of the core on
    # the Python and the Rust path of both
    assert result.compared == 8

    # Check portability against the same task and engine from the recorded fixture run.
    # Rust and Python share the current C source hashes. The archived results
    # remain the numerical reference across generator versions.
    sources = json.loads(Path(__file__).with_name("source_sha256.json").read_text())
    for fresh in documents:
        reference = next(
            d
            for d in archive
            if m.row_path(d) == m.row_path(fresh)
            and d["model"]["id"] == fresh["model"]["id"]
            and d["engine"]["name"] == fresh["engine"]["name"]
        )
        engine = reference["engine"].copy()
        if engine["name"] == "core":
            engine["version"] = m.version_of("sbmlsim-core")
        assert fresh["engine"] == engine
        assert fresh["task"]["sha256"] == reference["task"]["sha256"]
        phases = [tasks.TIMED, tasks.AGREEMENT]
        _, error = check._compare_outputs(reference, fresh, phases, native=False)
        assert error is None, error
        if fresh["engine"]["name"] == "core" and fresh not in jit:
            local = fresh["environment"]["native_model"]
            archived = reference["environment"]["native_model"]
            assert local["source_sha256"] == sources[fresh["model"]["id"]]
            if local["library_sha256"] == archived["library_sha256"]:
                assert (
                    fresh["simulation"]["core_stats"]
                    == reference["simulation"]["core_stats"]
                )
                for phase in phases:
                    for col, values in check._columns(fresh["outputs"][phase]).items():
                        assert (
                            values.tobytes()
                            == check._columns(reference["outputs"][phase])[
                                col
                            ].tobytes()
                        )


def test_a_task_of_another_simulation_is_refused(tmp_path: Path) -> None:
    directory = tmp_path / "tasks"
    shutil.copytree(DATA / "tasks", directory)
    path = directory / "benchmark" / "repressilator" / tasks.TASK_FILE
    task = json.loads(path.read_text(encoding="utf-8"))
    task["times"][-1] += 1
    task["sha256"] = tasks.task_sha256(task)
    path.write_text(json.dumps(task), encoding="utf-8")
    with pytest.raises(tasks.TaskError, match="write the tasks again"):
        python_path.measure_task(path)
    result = python_path.run(directory, tmp_path / "results")
    # the other task is measured
    assert {p.parent.parent.parent.name for p in result.written} == {"dosing"}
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


def test_generated_eight_round_task_replays(tmp_path: Path) -> None:
    assert (
        cli.main(
            [
                "tasks",
                "benchmark",
                "--out",
                str(tmp_path),
                "--models",
                "demo",
                "--min-rounds",
                "8",
            ]
        )
        == 0
    )
    [path] = tasks.task_files(tmp_path)
    documents, _ = python_path.measure_task(path)
    core = next(doc for doc in documents if doc["engine"]["name"] == "core")
    assert len(core["timings"]["simulate"]["rounds"]) == 8

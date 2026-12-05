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
        (d["corpus"]["name"], d["engine"]["name"], d["path"]) for d in documents
    ) == [
        ("benchmark", "amici", "python"),
        ("benchmark", "core", "python"),
        ("benchmark", "opencor", "python"),
        ("benchmark", "roadrunner", "python"),
        ("dosing", "amici", "python"),
        ("dosing", "core", "python"),
        ("dosing", "opencor", "python"),
        ("dosing", "roadrunner", "python"),
    ]
    amici = [d for d in documents if d["engine"]["name"] == "amici"]
    opencor = [d for d in documents if d["engine"]["name"] == "opencor"]
    documents = [
        d for d in documents if d["engine"]["name"] not in ("amici", "opencor")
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
    for document in documents:
        m.validate(document)
        assert document["status"]["code"] == m.OK
        timing = document["timings"]["simulate"]
        assert (timing["calls"], timing["warmups"], len(timing["rounds"])) == (20, 3, 5)
    core = [d for d in documents if d["engine"]["name"] == "core"]
    for doc in core:
        assert doc["engine"]["model_backend"] == "native-c"
        assert doc["timings"]["compile"]["calls"] == 1
        assert len(doc["timings"]["compile"]["rounds"]) == 1
        assert len(doc["environment"]["native_model"]["library_sha256"]) == 64
        assert set(doc["simulation"]["core_stats"]) == {"timed", "agreement"}
    assert set(core[0]["timings"]) == {"compile", "instantiate", "load", "simulate"}
    roadrunner = [d for d in documents if d["engine"]["name"] == "roadrunner"]
    assert set(roadrunner[0]["timings"]) == {"load", "simulate"}
    # the outputs are the ones of the committed native paths of the same tasks,
    # of a repeated dose as well
    native = [d for d in m.read(DATA / "measurements") if d["path"] != "python"]
    result = check.check(
        [*documents, *native], tasks_directory=DATA / "tasks", baselines=BASELINES
    )
    assert result.passed, check.markdown(result)
    assert result.compared == 4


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

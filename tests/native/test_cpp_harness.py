"""The C++ harness itself, where it is built, against the Python path of roadrunner.

The binary is given by `SBMLSIM_COMPARE_CPP` (the weekly run of the corpora
builds it from the commit of the installed wheel of libroadrunner); without
it the test is skipped, since a build of libroadrunner from source is no part
of a test run. The tasks of a model of the benchmark and of a repeated dose
are written and measured on the Python paths in the environment of the test,
the harness measures them again, and its outputs must be the ones of the
Python path of roadrunner, bit for bit on glibc.
"""

import os
import subprocess
from pathlib import Path

import pytest

from sbmlsim_compare import measurement as m
from sbmlsim_compare.native import check, python_path, tasks


def test_the_harness_simulates_the_tasks_as_the_python_path_of_roadrunner(
    tmp_path: Path,
) -> None:
    binary = os.environ.get("SBMLSIM_COMPARE_CPP")
    if not binary:
        pytest.skip("SBMLSIM_COMPARE_CPP names no build of the C++ harness")
    directory, out = tmp_path / "tasks", tmp_path / "results"
    tasks.write_tasks(tasks.benchmark.CORPUS, directory, ["repressilator"])
    tasks.write_tasks(tasks.DOSING, directory, ["midazolam_repeated"])
    assert python_path.run(directory, out).failed == []
    subprocess.run(
        [binary, "--out", str(out), str(directory)], check=True, capture_output=True
    )
    documents = list(m.read(out))
    harness = {
        (d["corpus"]["name"], d["path"]) for d in documents if d["path"] == "cpp"
    }
    assert harness == {("benchmark", "cpp"), ("dosing", "cpp")}
    result = check.check(
        documents,
        paths=["python", "cpp"],
        tasks_directory=directory,
        baselines=tmp_path / "no-baselines",
    )
    assert result.passed, check.markdown(result)
    native = [r for r in result.rows if r.against == "roadrunner python"]
    assert [r.outcome for r in native] == ["pass", "pass"]


def test_the_harness_refuses_a_task_whose_sbml_is_another_one(tmp_path: Path) -> None:
    binary = os.environ.get("SBMLSIM_COMPARE_CPP")
    if not binary:
        pytest.skip("SBMLSIM_COMPARE_CPP names no build of the C++ harness")
    directory, out = tmp_path / "tasks", tmp_path / "results"
    tasks.write_tasks(tasks.benchmark.CORPUS, directory, ["repressilator"])
    (file,) = tasks.task_files(directory)
    task = tasks.read_task(file)
    sbml = file.parent / task["roadrunner"]["sbml"]["file"]
    sbml.write_text(sbml.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    completed = subprocess.run(
        [binary, "--out", str(out), str(directory)], capture_output=True, text=True
    )
    assert completed.returncode == 1
    assert "the sha256 of the SBML is" in completed.stderr
    assert list(m.read(out)) == []

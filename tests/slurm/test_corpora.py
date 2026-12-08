"""The task of a corpus of the job array and the job of the native fixtures."""

import os
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORPORA = ROOT / "scripts/slurm/corpora.sbatch"
FIXTURES = ROOT / "scripts/slurm/fixtures.sbatch"
sys.path.insert(0, str(ROOT / "src"))

from sbmlsim_compare import plan  # noqa: E402


def _run_root(root: Path) -> Path:
    """Make a run root whose plan is the one of the scope `full`."""
    (root / "checkout/corpora").mkdir(parents=True)
    (root / "plan.tsv").write_text(
        "\n".join(plan.slurm_lines(plan.plan("full"))) + "\n"
    )
    # a fake `uv` which records the command line of the task and nothing else
    binary = root / "bin"
    binary.mkdir()
    (binary / "uv").write_text('#!/bin/bash\nprintf "%s\\n" "$@" > "$RECORD"\n')
    (binary / "uv").chmod(0o755)
    return root


def _task(
    root: Path, index: int, **environment: str
) -> subprocess.CompletedProcess[str]:
    """Run one task of the array."""
    record = root / "recorded.txt"
    return subprocess.run(
        ["bash", str(CORPORA)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={
            "PATH": f"{root / 'bin'}:/usr/bin:/bin",
            "HOME": str(root),
            "USER": "someone",
            "RUN": str(root),
            "RUN_ROOT": str(root),
            "RECORD": str(record),
            "SLURM_ARRAY_TASK_ID": str(index),
            **environment,
        },
    )


def _recorded(root: Path) -> list[str]:
    """Get the arguments the fake uv was called with."""
    return (root / "recorded.txt").read_text().split("\n")[:-1]


def _index_of(key: str) -> int:
    """Get the array index of a unit, counted from 1 as slurm counts."""
    return [unit.key for unit in plan.plan("full")].index(key) + 1


def test_a_task_runs_the_arguments_of_its_unit(tmp_path: Path) -> None:
    root = _run_root(tmp_path)
    done = _task(root, 1)
    assert done.returncode == 0, done.stderr
    assert _recorded(root) == [
        "run",
        "--no-sync",
        "python",
        "-m",
        "sbmlsim_compare",
        "run",
        "sbml-testsuite",
        "--engines",
        "core",
        "roadrunner",
        "copasi",
        "--workers",
        "4",
        "--timeout",
        "1800",
        "--timecourses",
        "--out",
        f"{root}/measurements/sbml-testsuite-core-roadrunner-copasi",
    ]


def test_an_index_past_the_plan_fails_and_measures_nothing(tmp_path: Path) -> None:
    root = _run_root(tmp_path)
    done = _task(root, 99)
    assert done.returncode != 0
    assert "99" in done.stderr
    assert not (root / "measurements").exists()
    assert not (root / "recorded.txt").exists()


def test_a_task_without_an_index_is_refused(tmp_path: Path) -> None:
    root = _run_root(tmp_path)
    done = subprocess.run(
        ["bash", str(CORPORA)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={"PATH": "/usr/bin:/bin", "HOME": str(root), "RUN": str(root)},
    )
    assert done.returncode != 0
    assert "SLURM_ARRAY_TASK_ID" in done.stderr


def test_the_shard_of_a_split_unit_reaches_the_run(tmp_path: Path) -> None:
    root = _run_root(tmp_path)
    _task(root, _index_of("biomodels-amici-3"))
    recorded = _recorded(root)
    assert recorded[recorded.index("--shard") + 1] == "3/8"
    assert recorded[-1].endswith("/measurements/biomodels-amici-3")


def test_a_task_measures_into_the_shared_cache_of_the_corpora(tmp_path: Path) -> None:
    root = _run_root(tmp_path)
    done = _task(root, 1)
    assert f"SBMLSIM_COMPARE_CACHE={root}/cache/corpora" in done.stdout


def test_a_task_which_is_done_is_not_measured_again(tmp_path: Path) -> None:
    root = _run_root(tmp_path)
    out = root / "measurements/sbml-testsuite-core-roadrunner-copasi"
    out.mkdir(parents=True)
    (out / "measurements.json").write_text("{}")
    done = _task(root, 1, RESUME="1")
    assert done.returncode == 0
    assert not (root / "recorded.txt").exists()


def test_the_fixtures_job_runs_the_steps_of_the_workflow() -> None:
    text = FIXTURES.read_text()
    for step in (
        "native tasks benchmark --models repressilator",
        "native tasks dosing --models midazolam_repeated",
        "native python",
        "sbmlsim-compare-native",
        "sbmlsim-compare-cpp",
        "native check",
        "--paths python rust cpp",
        "--engines core roadrunner",
        "fixture_provenance.py",
    ):
        assert step in text, step


def _locked() -> dict[str, str]:
    """Get the versions the lock of this checkout pins."""
    with (ROOT / "uv.lock").open("rb") as file:
        return {
            package["name"]: package.get("version", "")
            for package in tomllib.load(file)["package"]
        }


def test_the_fixtures_job_checks_the_installed_versions_against_the_lock() -> None:
    # the environment of this checkout is the locked one, so the check passes
    done = subprocess.run(
        ["bash", str(FIXTURES)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={
            **os.environ,
            "RUN": str(ROOT),
            "CHECKOUT": str(ROOT),
            "FIXTURES_ONLY": "versions",
        },
    )
    assert done.returncode == 0, done.stdout + done.stderr
    for package in ("sbmlsim", "sbmlsim-core", "libroadrunner"):
        assert f"{package}={_locked()[package]}" in done.stdout


def test_the_fixtures_job_refuses_a_version_which_is_not_the_locked_one(
    tmp_path: Path,
) -> None:
    # a lock which pins another release of libroadrunner than the installed one
    lock = (ROOT / "uv.lock").read_text()
    pinned = _locked()["libroadrunner"]
    elsewhere = tmp_path / "uv.lock"
    elsewhere.write_text(
        lock.replace(
            f'name = "libroadrunner"\nversion = "{pinned}"',
            'name = "libroadrunner"\nversion = "2.11.0"',
        )
    )
    done = subprocess.run(
        ["bash", str(FIXTURES)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={
            **os.environ,
            "RUN": str(ROOT),
            "CHECKOUT": str(ROOT),
            "LOCK": str(elsewhere),
            "FIXTURES_ONLY": "versions",
        },
    )
    assert done.returncode != 0
    assert "2.11.0" in done.stdout + done.stderr


def test_the_unit_is_attempted_again_when_it_fails() -> None:
    # a transient wipe of the POSIX semaphores of the user kills the worker
    # pool of a unit at its startup, see `with_attempts` of site.sh
    text = (ROOT / "scripts/slurm/corpora.sbatch").read_text()
    assert "with_attempts" in text
    assert "exec uv run" not in text, "exec cannot be attempted again"


def test_the_fixtures_job_names_the_source_it_needs(tmp_path: Path) -> None:
    # it reads the provenance of its fixtures from the source checkout, so a
    # job started by hand must learn that before it measures, not after
    text = FIXTURES.read_text()
    assert ': "${SOURCE' in text or "SOURCE:?" in text
    assert "#   SOURCE" in text

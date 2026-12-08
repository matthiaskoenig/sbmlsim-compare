"""Every job script finds the harness when slurm has copied it away."""

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SLURM = ROOT / "scripts/slurm"
JOBS = ("bootstrap.sbatch", "corpora.sbatch", "benchmark.sbatch", "fixtures.sbatch")


def _as_slurm_would(job: str, tmp_path: Path, **environment: str) -> str:
    """Run a job script from a copy of it, as slurm runs a batch script.

    Slurm copies the script into the spool directory of the job and runs that
    copy, so `BASH_SOURCE` of a job names a file with nothing beside it.
    """
    spool = tmp_path / "spool"
    spool.mkdir(parents=True)
    shutil.copy(SLURM / job, spool / "slurm_script")
    done = subprocess.run(
        ["bash", str(spool / "slurm_script")],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": str(tmp_path),
            "USER": "someone",
            "SBMLSIM_COMPARE_SITE": "default",
            "RUN": str(tmp_path / "run"),
            "RUN_ROOT": str(tmp_path / "run"),
            "SOURCE": str(ROOT),
            # the scripts must find the harness, not do the work of a run
            "BOOTSTRAP_DRY_RUN": "1",
            **environment,
        },
    )
    return done.stdout + done.stderr


def test_a_job_finds_the_harness_through_its_environment(tmp_path: Path) -> None:
    for job in JOBS:
        printed = _as_slurm_would(job, tmp_path / job, HARNESS=str(SLURM))
        assert "the harness is not at" not in printed, job
        assert "site.sh: No such file" not in printed, job


def test_a_job_without_the_harness_says_so(tmp_path: Path) -> None:
    for job in JOBS:
        printed = _as_slurm_would(job, tmp_path / job)
        assert "the harness is not at" in printed, job
        assert "HARNESS" in printed, job


def test_every_job_which_builds_finds_the_toolchain_of_the_run_root(
    tmp_path: Path,
) -> None:
    # `scripts/benchmark/run.sh` calls `rustup` and `cargo`, and a cluster need
    # not carry either; the bootstrap installs them into the run root, so every
    # job which builds must put that toolchain on its PATH
    for job in ("bootstrap.sbatch", "benchmark.sbatch", "fixtures.sbatch"):
        printed = _as_slurm_would(
            job, tmp_path / job, HARNESS=str(SLURM), SHOW_PATH="1"
        )
        assert "the harness is not at" not in printed, job
    for job in ("bootstrap.sbatch", "benchmark.sbatch", "fixtures.sbatch"):
        text = (SLURM / job).read_text()
        assert "CARGO_HOME" in text, job
        assert "tools/rust" in text, job


def test_every_job_which_builds_sees_the_wasi_sdk() -> None:
    # a benchmark channel resolves sbmlsim-core to a git revision, whose build
    # compiles the engine to wasm32-wasip1; the bootstrap installs the sdk into
    # the run root, so the jobs which build must name it there
    for job in ("benchmark.sbatch", "fixtures.sbatch"):
        text = (SLURM / job).read_text()
        assert "WASI_SDK_PATH" in text, job
        assert "wasi-sdk" in text, job


def test_the_fixtures_job_names_itself_to_the_provenance() -> None:
    # the checkout of a run carries no `.git` and the job is no workflow, so
    # the provenance of the fixtures is told the commit, the repository that
    # commit lives in and which run recorded them
    text = (SLURM / "fixtures.sbatch").read_text()
    for named in ("FIXTURE_PRODUCER_SHA", "FIXTURE_SOURCE", "FIXTURE_RUN"):
        assert named in text, named
    # the checkouts of a run stay at the commit of `source.json`, while the job
    # scripts come from the source which submits, so the recorder does too
    assert '"$SOURCE/scripts/benchmark/fixture_provenance.py"' in text


def test_the_fixtures_job_keeps_only_the_engines_of_the_fixture_set() -> None:
    # the python path measures every engine of the environment, and the fixture
    # set is the four official comparisons (`tests/native/test_check.py`), so
    # the directory the job reports is directly the one to copy
    assert "FIXTURE_ENGINES" in (SLURM / "fixtures.sbatch").read_text()

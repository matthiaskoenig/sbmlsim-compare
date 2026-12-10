"""The one command which submits a complete run."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SUBMIT = ROOT / "scripts/slurm/submit.sh"
sys.path.insert(0, str(ROOT / "src"))

from sbmlsim_compare import plan  # noqa: E402


def _submit(*arguments: str, **environment: str) -> list[str]:
    """Submit a run without submitting anything, and get the command lines."""
    done = subprocess.run(
        ["bash", str(SUBMIT), *arguments, "--dry-run"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": str(ROOT),
            "USER": "someone",
            **environment,
        },
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return [line for line in done.stdout.splitlines() if line.startswith("sbatch ")]


def _really(
    root: Path, *arguments: str, **environment: str
) -> tuple[list[str], subprocess.CompletedProcess[str]]:
    """Submit a run for real, on a fake `sbatch`, and get the command lines.

    A dry run writes nothing, so a test about what a submission writes into its
    run root has to make one.
    """
    binary = root / "bin"
    binary.mkdir(exist_ok=True)
    (binary / "sbatch").write_text(
        '#!/bin/bash\necho "sbatch $*" >> "$RECORD"\necho "$(( ++n + 4200 ))"\nexit 0\n'
    )
    (binary / "sbatch").chmod(0o755)
    record = root / "submitted.txt"
    done = subprocess.run(
        ["bash", str(SUBMIT), *arguments],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={
            "PATH": f"{binary}:/usr/bin:/bin",
            "HOME": str(root),
            "USER": "someone",
            "RECORD": str(record),
            **environment,
        },
    )
    assert done.returncode == 0, done.stdout + done.stderr
    lines = record.read_text().splitlines() if record.exists() else []
    return lines, done


def _tried(*arguments: str, **environment: str) -> subprocess.CompletedProcess[str]:
    """Submit a run and keep the exit code, for a submission which is refused."""
    return subprocess.run(
        ["bash", str(SUBMIT), *arguments],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": str(ROOT),
            "USER": "someone",
            **environment,
        },
    )


def _run_of(line: str) -> Path:
    """Get the run root a command line exports."""
    exported = line.split("--export=", 1)[1]
    return Path(
        next(
            one.removeprefix("RUN=")
            for one in exported.split(",")
            if one.startswith("RUN=")
        )
    )


def test_the_dry_run_prints_the_jobs_in_order_with_their_dependencies(
    tmp_path: Path,
) -> None:
    lines = _submit("--site", "hu-hpc", "--scope", "full", "--run-root", str(tmp_path))
    assert len(lines) == 4
    assert "bootstrap.sbatch" in lines[0]
    assert "--dependency" not in lines[0]
    assert "corpora.sbatch" in lines[1]
    assert "--array=1-22%22" in lines[1]
    assert "--dependency=afterok:" in lines[1]
    assert "benchmark.sbatch" in lines[2]
    assert "--dependency=afterok:" in lines[2]
    assert "collect" in lines[3]
    assert "--dependency=afterany:" in lines[3]


def test_the_benchmark_holds_a_whole_node_without_exclusive(tmp_path: Path) -> None:
    lines = _submit("--site", "hu-hpc", "--run-root", str(tmp_path))
    benchmark = next(line for line in lines if "benchmark.sbatch" in line)
    assert "--cpus-per-task=256" in benchmark
    assert "--mem=1000G" in benchmark
    assert "--exclusive" not in benchmark


def test_a_site_which_permits_exclusive_asks_for_it(tmp_path: Path) -> None:
    lines = _submit(
        "--site", "hu-hpc", "--run-root", str(tmp_path), SITE_BENCHMARK_EXCLUSIVE="1"
    )
    assert "--exclusive" in next(line for line in lines if "benchmark.sbatch" in line)


def test_the_benchmark_gets_the_hours_of_the_default_profile(tmp_path: Path) -> None:
    # a complete benchmark of a node of hu-hpc is about twelve hours, most of
    # it the sweep over the output times, so the default leaves a margin
    lines = _submit("--site", "hu-hpc", "--run-root", str(tmp_path))
    benchmark = next(line for line in lines if "benchmark.sbatch" in line)
    assert "--time=20:00:00" in benchmark


def test_a_site_states_the_hours_of_its_benchmark(tmp_path: Path) -> None:
    lines = _submit(
        "--site", "hu-hpc", "--run-root", str(tmp_path), SITE_BENCHMARK_HOURS="30"
    )
    benchmark = next(line for line in lines if "benchmark.sbatch" in line)
    assert "--time=30:00:00" in benchmark


def test_benchmark_hours_which_are_no_whole_number_are_refused() -> None:
    done = _tried("--dry-run", SITE_BENCHMARK_HOURS="12.5")
    assert done.returncode != 0
    assert "SITE_BENCHMARK_HOURS" in done.stdout + done.stderr


def test_the_partition_and_the_time_come_from_the_site_and_the_plan(
    tmp_path: Path,
) -> None:
    lines = _submit("--site", "hu-hpc", "--scope", "full", "--run-root", str(tmp_path))
    array = next(line for line in lines if "corpora.sbatch" in line)
    assert "--partition=standard" in array
    assert "--cpus-per-task=16" in array
    assert "--mem=64G" in array
    # the largest hours hint of the units of the array, the 6 of amici
    assert "--time=06:00:00" in array


def test_the_hours_of_a_site_are_scaled(tmp_path: Path) -> None:
    lines = _submit(
        "--site", "hu-hpc", "--run-root", str(tmp_path), SITE_HOURS_SCALE="2"
    )
    assert "--time=12:00:00" in next(line for line in lines if "corpora.sbatch" in line)


def test_a_scope_without_units_submits_no_array(tmp_path: Path) -> None:
    lines = _submit(
        "--site", "hu-hpc", "--scope", "native-fixtures", "--run-root", str(tmp_path)
    )
    assert not any("corpora.sbatch" in line for line in lines)
    assert any("fixtures.sbatch" in line for line in lines)


def test_a_scope_without_units_submits_no_collection(tmp_path: Path) -> None:
    # the collection publishes the corpora and the benchmark from `plan.tsv`,
    # which a run without units has not; its job failed after the fixtures
    lines = _submit(
        "--site", "hu-hpc", "--scope", "native-fixtures", "--run-root", str(tmp_path)
    )
    assert not any("collect.sbatch" in line for line in lines)


def test_a_scope_with_units_submits_no_fixtures(tmp_path: Path) -> None:
    lines = _submit("--site", "hu-hpc", "--scope", "full", "--run-root", str(tmp_path))
    assert not any("fixtures.sbatch" in line for line in lines)


def test_only_submits_one_job(tmp_path: Path) -> None:
    lines = _submit(
        "--site", "hu-hpc", "--only", "benchmark", "--run-root", str(tmp_path)
    )
    assert len(lines) == 1
    assert "benchmark.sbatch" in lines[0]
    assert "--dependency" not in lines[0]


def test_the_channels_of_the_run_reach_the_benchmark(tmp_path: Path) -> None:
    lines, _ = _really(
        tmp_path,
        "--site",
        "hu-hpc",
        "--only",
        "benchmark",
        "--channels",
        "release",
        "--run-root",
        str(tmp_path),
    )
    # `sbatch --export` separates with commas, so they are written into the run
    assert (_run_of(lines[0]) / "channels.txt").read_text() == "release\n"


def test_both_channels_are_the_default_of_a_run(tmp_path: Path) -> None:
    lines, _ = _really(
        tmp_path, "--site", "hu-hpc", "--only", "benchmark", "--run-root", str(tmp_path)
    )
    assert (_run_of(lines[0]) / "channels.txt").read_text() == "release develop\n"


def test_the_plan_file_is_written_before_the_array_is_submitted(
    tmp_path: Path,
) -> None:
    lines, _ = _really(
        tmp_path, "--site", "hu-hpc", "--scope", "full", "--run-root", str(tmp_path)
    )
    run = _run_of(next(line for line in lines if "corpora.sbatch" in line))
    written = run / "plan.tsv"
    assert written.read_text() == "\n".join(plan.slurm_lines(plan.plan("full"))) + "\n"


def test_the_shards_of_the_command_line_reach_the_plan(tmp_path: Path) -> None:
    lines = _submit(
        "--site",
        "hu-hpc",
        "--scope",
        "full",
        "--shards",
        "biomodels:amici=2",
        "--run-root",
        str(tmp_path),
    )
    assert "--array=1-16%22" in next(line for line in lines if "corpora.sbatch" in line)


def test_an_unknown_scope_is_refused(tmp_path: Path) -> None:
    done = subprocess.run(
        ["bash", str(SUBMIT), "--site", "hu-hpc", "--scope", "nosuch", "--dry-run"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={"PATH": "/usr/bin:/bin", "HOME": str(ROOT), "USER": "someone"},
    )
    assert done.returncode != 0
    assert "nosuch" in done.stdout + done.stderr


def test_the_run_root_of_a_run_is_named_after_its_scope(tmp_path: Path) -> None:
    lines = _submit("--site", "hu-hpc", "--scope", "full", "--run-root", str(tmp_path))
    run = _run_of(next(line for line in lines if "corpora.sbatch" in line))
    assert run.parent == tmp_path
    assert run.name.endswith("-full")


def test_every_job_of_a_site_gets_its_extra_flags(tmp_path: Path) -> None:
    lines = _submit(
        "--site",
        "hu-hpc",
        "--run-root",
        str(tmp_path),
        SITE_SBATCH_EXTRA="--qos=low",
        SITE_ACCOUNT="an-account",
    )
    for line in lines:
        assert "--qos=low" in line
        assert "--account=an-account" in line


def test_a_job_joins_the_run_of_an_earlier_submission(tmp_path: Path) -> None:
    # the steps of a run are submitted one at a time, and every one of them
    # must reach the run root the bootstrap filled
    first, _ = _really(
        tmp_path, "--site", "hu-hpc", "--only", "bootstrap", "--run-root", str(tmp_path)
    )
    run = _run_of(first[0])
    second, _ = _really(
        tmp_path, "--site", "hu-hpc", "--only", "corpora", "--run", str(run)
    )
    # the fake records every submission, so the one of this call is the last
    assert _run_of(second[-1]) == run
    assert "corpora.sbatch" in second[-1]


def test_a_run_which_is_not_there_is_refused(tmp_path: Path) -> None:
    done = subprocess.run(
        [
            "bash",
            str(SUBMIT),
            "--site",
            "hu-hpc",
            "--run",
            str(tmp_path / "nope"),
            "--dry-run",
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={"PATH": "/usr/bin:/bin", "HOME": str(ROOT), "USER": "someone"},
    )
    assert done.returncode != 0
    assert "nope" in done.stdout + done.stderr


def test_the_run_it_joins_keeps_the_channels_of_its_submission(tmp_path: Path) -> None:
    first, _ = _really(
        tmp_path,
        "--site",
        "hu-hpc",
        "--only",
        "bootstrap",
        "--channels",
        "release",
        "--run-root",
        str(tmp_path),
    )
    run = _run_of(first[0])
    _really(tmp_path, "--site", "hu-hpc", "--only", "benchmark", "--run", str(run))
    assert (run / "channels.txt").read_text() == "release\n"


def test_only_fixtures_submits_them_whatever_the_scope_has(tmp_path: Path) -> None:
    # the fixtures job replaces the array for a scope without units, but
    # `--only fixtures` asks for it and must get it
    lines = _submit(
        "--site",
        "hu-hpc",
        "--scope",
        "full",
        "--only",
        "fixtures",
        "--run-root",
        str(tmp_path),
    )
    assert len(lines) == 1
    assert "fixtures.sbatch" in lines[0]


def test_only_a_job_the_scope_has_no_work_for_submits_nothing_and_says_so(
    tmp_path: Path,
) -> None:
    done = subprocess.run(
        [
            "bash",
            str(SUBMIT),
            "--site",
            "hu-hpc",
            "--scope",
            "native-fixtures",
            "--only",
            "corpora",
            "--run-root",
            str(tmp_path),
            "--dry-run",
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={"PATH": "/usr/bin:/bin", "HOME": str(ROOT), "USER": "someone"},
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert not [line for line in done.stdout.splitlines() if line.startswith("sbatch ")]
    assert "nothing" in done.stdout + done.stderr


def test_a_resumed_run_tells_the_array_to_keep_what_is_measured(tmp_path: Path) -> None:
    # the array skips a unit which has measurements only with RESUME, so a run
    # whose units partly failed is continued with one command
    lines = _submit(
        "--site",
        "hu-hpc",
        "--scope",
        "full",
        "--only",
        "corpora",
        "--run-root",
        str(tmp_path),
        "--resume",
    )
    exported = lines[0].split("--export=", 1)[1].split()[0].split(",")
    assert "RESUME=1" in exported


def test_a_run_which_is_not_resumed_measures_every_unit(tmp_path: Path) -> None:
    lines = _submit(
        "--site",
        "hu-hpc",
        "--scope",
        "full",
        "--only",
        "corpora",
        "--run-root",
        str(tmp_path),
    )
    assert "RESUME" not in lines[0]


def test_a_scope_without_a_benchmark_submits_no_benchmark(tmp_path: Path) -> None:
    # the release fixtures are two models on one node; a whole node for twelve
    # hours is not what an operator who asks for them wants
    lines = _submit("--scope", "native-fixtures")
    assert not [line for line in lines if "benchmark.sbatch" in line]
    assert [line for line in lines if "fixtures.sbatch" in line]


def test_the_channels_of_a_run_may_be_none(tmp_path: Path) -> None:
    lines = _submit("--channels")
    assert not [line for line in lines if "benchmark.sbatch" in line]


def test_the_cpus_of_a_unit_are_the_ones_of_its_plan(tmp_path: Path) -> None:
    # the plan states the CPUs and the memory of a unit; a site replaces them
    lines = _submit(SITE_CPUS_PER_UNIT="", SITE_MEMORY_PER_UNIT="")
    array = next(line for line in lines if "corpora.sbatch" in line)
    assert f"--cpus-per-task={plan.CPUS}" in array
    assert f"--mem={plan.MEMORY_GB}G" in array


def test_a_scale_of_the_hours_which_is_no_number_is_refused(tmp_path: Path) -> None:
    done = _tried("--dry-run", SITE_HOURS_SCALE="1.5")
    assert done.returncode != 0
    assert "SITE_HOURS_SCALE" in done.stdout + done.stderr


def test_a_flag_without_its_value_names_itself(tmp_path: Path) -> None:
    done = _tried("--scope")
    assert done.returncode != 0
    assert "--scope" in done.stdout + done.stderr


def test_a_dry_run_writes_nothing(tmp_path: Path) -> None:
    # it printed the submissions and made the run root with its plan and its
    # channels, so a dry run left a run behind which no job ever ran
    home = tmp_path / "home"
    home.mkdir()
    lines = _submit(HOME=str(home))
    assert lines
    assert not list(home.rglob("plan.tsv"))
    assert not list(home.rglob("channels.txt"))
    assert not (home / "sbmlsim-compare").exists()

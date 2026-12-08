"""The benchmark job which holds a whole node and measures its channels at once."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = ROOT / "scripts/slurm/benchmark.sbatch"
TOPOLOGY = Path(__file__).parent / "data/topology-epyc-7713.json"
sys.path.insert(0, str(ROOT / "src"))

from sbmlsim_compare import machine  # noqa: E402


def _run_root(root: Path, channels: tuple[str, ...], failing: str = "") -> Path:
    """Make a run root whose checkouts hold a fake benchmark runner."""
    for channel in channels:
        checkout = root / f"checkout/benchmark-{channel}"
        (checkout / "scripts/benchmark").mkdir(parents=True)
        runner = checkout / "scripts/benchmark/run.sh"
        # it records what it was given and when, and sleeps so the runs overlap
        runner.write_text(
            "#!/bin/bash\n"
            'printf \'{"channel": "%s", "cpus": "%s", "cache": "%s", '
            '"workers": "%s", "max_load": "%s", "cwd": "%s", "out": "%s", '
            '"start": %s}\\n\' '
            '"$BENCHMARK_ENGINES" "$BENCHMARK_CPUS" "$BENCHMARK_CACHE" '
            '"$BENCHMARK_WORKERS" "$BENCHMARK_MAX_LOAD" "$PWD" "$1" '
            '"$(date +%s.%N)" > "$RECORD/$BENCHMARK_ENGINES.json"\n'
            "sleep 1\n"
            'python3 -c "import json,sys,time;'
            "p=sys.argv[1];d=json.load(open(p));d['end']=time.time();"
            'json.dump(d,open(p,\'w\'))" "$RECORD/$BENCHMARK_ENGINES.json"\n'
            f'[ "$BENCHMARK_ENGINES" != "{failing or "none"}" ] || exit 3\n'
        )
        runner.chmod(0o755)
    (root / "records").mkdir(parents=True)
    return root


def _job(
    root: Path,
    *,
    channels: tuple[str, ...] = ("release", "develop"),
    **environment: str,
) -> subprocess.CompletedProcess[str]:
    """Run the benchmark job on the recorded topology of a node of hu-hpc."""
    return subprocess.run(
        ["bash", str(BENCHMARK)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": str(root),
            "USER": "someone",
            "SBMLSIM_COMPARE_SITE": "hu-hpc",
            "RUN": str(root),
            "RUN_ROOT": str(root),
            "RECORD": str(root / "records"),
            "CHANNELS": " ".join(channels),
            "BENCHMARK_TOPOLOGY": str(TOPOLOGY),
            "BENCHMARK_ALLOWED": "0-255",
            **environment,
        },
    )


def _records(root: Path) -> list[dict[str, object]]:
    """Get what every channel was run with."""
    return [
        json.loads(one.read_text()) for one in sorted((root / "records").glob("*.json"))
    ]


def test_both_channels_run_at_once_in_their_own_checkout(tmp_path: Path) -> None:
    root = _run_root(tmp_path, ("release", "develop"))
    done = _job(root)
    assert done.returncode == 0, done.stdout + done.stderr
    runs = _records(root)
    assert {one["channel"] for one in runs} == {"release", "develop"}
    assert {Path(str(one["cwd"])).name for one in runs} == {
        "benchmark-release",
        "benchmark-develop",
    }
    assert {one["cache"] for one in runs} == {
        f"{root}/cache/benchmark-release",
        f"{root}/cache/benchmark-develop",
    }
    assert {Path(str(one["out"])).name for one in runs} == {
        "benchmark-release",
        "benchmark-develop",
    }
    first, second = sorted(runs, key=lambda one: float(str(one["start"])))
    assert float(str(second["start"])) < float(str(first["end"])), (
        "they overlap in time"
    )


def test_the_cpu_sets_of_the_channels_are_disjoint(tmp_path: Path) -> None:
    root = _run_root(tmp_path, ("release", "develop"))
    _job(root)
    sets = [machine.parse_cpus(str(one["cpus"])) for one in _records(root)]
    assert [len(one) for one in sets] == [8, 8]
    assert not set(sets[0]) & set(sets[1])


def test_every_channel_measures_with_the_workers_of_its_slot(tmp_path: Path) -> None:
    root = _run_root(tmp_path, ("release", "develop"))
    done = _job(root)
    assert done.returncode == 0, done.stdout + done.stderr
    runs = _records(root)
    assert len(runs) == 2
    for one in runs:
        assert one["workers"] == "8"
        assert one["max_load"] == "48"


def test_the_job_fails_when_a_channel_fails(tmp_path: Path) -> None:
    root = _run_root(tmp_path, ("release", "develop"), failing="develop")
    done = _job(root)
    assert done.returncode == 3
    assert "develop" in done.stdout + done.stderr
    # the other channel was measured all the same
    assert {one["channel"] for one in _records(root)} == {"release", "develop"}


def test_more_channels_than_slots_are_refused(tmp_path: Path) -> None:
    root = _run_root(tmp_path, ("release", "develop"))
    done = _job(root, SITE_BENCHMARK_SLOTS="1")
    assert done.returncode == 2
    assert "slots" in done.stderr
    assert not _records(root)


def test_the_cpu_sets_of_the_site_are_used_as_they_are(tmp_path: Path) -> None:
    root = _run_root(tmp_path, ("release", "develop"))
    _job(root, SITE_BENCHMARK_CPU_SETS="8-15;72-79")
    assert sorted(str(one["cpus"]) for one in _records(root)) == ["72-79", "8-15"]


def test_a_channel_without_a_checkout_is_refused(tmp_path: Path) -> None:
    root = _run_root(tmp_path, ("release",))
    done = _job(root, CHANNELS="release develop")
    assert done.returncode == 2
    assert "benchmark-develop" in done.stderr


def test_cpu_sets_of_a_site_which_overlap_are_refused(tmp_path: Path) -> None:
    # two slots on one set of CPUs contend on one cache, and every timing of
    # the run would be wrong with no warning
    done = _job(
        _run_root(tmp_path, ("release", "develop")), SITE_BENCHMARK_CPU_SETS="0-7;0-7"
    )
    assert done.returncode != 0
    assert "SITE_BENCHMARK_CPU_SETS" in done.stdout + done.stderr


def test_cpu_sets_of_the_wrong_count_are_refused(tmp_path: Path) -> None:
    done = _job(
        _run_root(tmp_path, ("release", "develop")), SITE_BENCHMARK_CPU_SETS="0-7"
    )
    assert done.returncode != 0
    assert "SITE_BENCHMARK_CPU_SETS" in done.stdout + done.stderr


def test_cpu_sets_of_the_wrong_size_are_refused(tmp_path: Path) -> None:
    done = _job(
        _run_root(tmp_path, ("release", "develop")), SITE_BENCHMARK_CPU_SETS="0-3;64-71"
    )
    assert done.returncode != 0
    assert "SITE_BENCHMARK_CPU_SETS" in done.stdout + done.stderr


def test_a_channel_is_measured_once_and_not_attempted_again(tmp_path: Path) -> None:
    # a second attempt resolves the engines again and runs beside no sibling,
    # so it would measure something else than the note of the run says
    text = (ROOT / "scripts/slurm/benchmark.sbatch").read_text()
    assert "with_attempts" not in text

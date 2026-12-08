"""The collection of a run: the coverage, the checks and the publishing."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COLLECT = ROOT / "scripts/slurm/collect.sh"
sys.path.insert(0, str(ROOT / "src"))

from sbmlsim_compare import plan  # noqa: E402


def _run_root(root: Path, measured: list[str], *, channels: list[str]) -> Path:
    """Make a run root with the measurements of some units and some channels."""
    (root / "checkout/corpora").mkdir(parents=True)
    for key in measured:
        out = root / "measurements" / key
        out.mkdir(parents=True)
        (out / "measurements.json").write_text("{}")
    for channel in channels:
        out = root / f"benchmark-{channel}/benchmark"
        out.mkdir(parents=True)
        (out / "measurements.json").write_text("{}")
    (root / "source.json").write_text(
        json.dumps({"commit": "a" * 40, "dirty": False, "site": "hu-hpc"})
    )
    binary = root / "bin"
    binary.mkdir()
    # a fake git which records every command line, one per line
    (binary / "git").write_text(
        '#!/bin/bash\necho "git $*" >> "$RECORD"\n'
        'if [ "$1" = clone ]; then mkdir -p "${@: -1}"; fi\n'
    )
    (binary / "git").chmod(0o755)
    # a fake uv which records every command line and answers `plan` for real,
    # so the keys the collection expects are the ones of the real plan
    (binary / "uv").write_text(
        "#!/bin/bash\n"
        'echo "uv $*" >> "$RECORD"\n'
        "while [ $# -gt 0 ]; do\n"
        '  if [ "$1" = sbmlsim_compare ]; then\n'
        "    shift\n"
        '    [ "$1" = plan ] || exit 0\n'
        f'    exec {sys.executable} -m sbmlsim_compare "$@"\n'
        "  fi\n"
        "  shift\n"
        "done\n"
    )
    (binary / "uv").chmod(0o755)
    return root


def _collect(
    root: Path, *arguments: str, **environment: str
) -> subprocess.CompletedProcess[str]:
    """Collect a run."""
    return subprocess.run(
        ["bash", str(COLLECT), *arguments],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={
            "PATH": f"{root / 'bin'}:/usr/bin:/bin",
            "HOME": str(root),
            "USER": "someone",
            "SBMLSIM_COMPARE_SITE": "hu-hpc",
            "RUN": str(root),
            "RUN_ROOT": str(root),
            "RECORD": str(root / "recorded.txt"),
            "SLURM_JOB_ID": "4242",
            **environment,
        },
    )


def _commands(root: Path) -> list[str]:
    """Get the command lines the collection ran."""
    recorded = root / "recorded.txt"
    return recorded.read_text().splitlines() if recorded.exists() else []


def _published(root: Path) -> list[str]:
    """Get the publishing commands, matched by the subcommand and not the word."""
    return [line for line in _commands(root) if "sbmlsim_compare publish " in line]


def _every_key() -> list[str]:
    """Get the keys of every unit of the scope `full`."""
    return [unit.key for unit in plan.plan("full")]


def test_a_run_whose_units_have_no_measurements_is_not_published(
    tmp_path: Path,
) -> None:
    root = _run_root(tmp_path, _every_key()[:1], channels=[])
    done = _collect(root)
    assert done.returncode != 0
    printed = done.stdout + done.stderr
    assert "biomodels-amici-1" in printed
    assert "21" in printed, "it names how many units are missing"
    assert not _published(root)


def test_allow_partial_publishes_what_there_is(tmp_path: Path) -> None:
    root = _run_root(tmp_path, _every_key()[:1], channels=[])
    done = _collect(root, "--allow-partial")
    assert done.returncode == 0, done.stdout + done.stderr
    assert _published(root)


def test_a_complete_run_is_published_without_the_flag(tmp_path: Path) -> None:
    root = _run_root(tmp_path, _every_key(), channels=[])
    done = _collect(root)
    assert done.returncode == 0, done.stdout + done.stderr
    published = _published(root)
    assert len(published) == 1
    assert "--kind corpora" in published[0]
    assert f"{root}/measurements/" in published[0]


def test_the_baseline_and_the_report_run_over_the_measurements(tmp_path: Path) -> None:
    root = _run_root(tmp_path, _every_key(), channels=[])
    _collect(root)
    commands = _commands(root)
    assert any(
        "baseline" in line and "--check" in line and "--full" in line
        for line in commands
    )
    assert any("report" in line for line in commands)


def test_every_benchmark_channel_is_published_as_its_own_run(tmp_path: Path) -> None:
    root = _run_root(tmp_path, _every_key(), channels=["release", "develop"])
    done = _collect(root)
    assert done.returncode == 0, done.stdout + done.stderr
    published = _published(root)
    assert len(published) == 3
    channels = [line for line in published if "--kind benchmark" in line]
    assert len(channels) == 2
    assert {"--channel release" in line for line in channels} == {True, False}


def test_the_note_names_the_site_the_node_and_the_slots(tmp_path: Path) -> None:
    root = _run_root(tmp_path, _every_key(), channels=["release"])
    _collect(root)
    note = next(line for line in _commands(root) if "--kind benchmark" in line)
    assert "hu-hpc" in note
    assert "slurm" in note
    assert "whole node" in note
    assert "2 slots" in note


def test_the_commit_of_the_source_reaches_the_published_run(tmp_path: Path) -> None:
    root = _run_root(tmp_path, _every_key(), channels=[])
    _collect(root)
    published = _published(root)[0]
    assert f"--commit {'a' * 40}" in published


def test_the_commit_carries_the_dirty_mark_of_the_source(tmp_path: Path) -> None:
    root = _run_root(tmp_path, _every_key(), channels=[])
    (root / "source.json").write_text(
        json.dumps({"commit": "b" * 40, "dirty": True, "site": "hu-hpc"})
    )
    _collect(root)
    published = _published(root)[0]
    assert f"--commit {'b' * 40} with changes" in published


def test_the_run_of_the_published_results_is_the_job_of_the_collection(
    tmp_path: Path,
) -> None:
    root = _run_root(tmp_path, _every_key(), channels=[])
    _collect(root)
    published = _published(root)[0]
    assert "--run 4242" in published
    assert "--trigger slurm" in published


def test_nothing_is_pushed_without_the_flag(tmp_path: Path) -> None:
    root = _run_root(tmp_path, _every_key(), channels=["release"])
    done = _collect(root)
    assert done.returncode == 0, done.stdout + done.stderr
    assert any("commit --quiet" in line for line in _commands(root)), "it commits"
    assert not any(line.startswith("git push") for line in _commands(root))


def test_the_push_is_asked_for_explicitly(tmp_path: Path) -> None:
    root = _run_root(tmp_path, _every_key(), channels=[])
    _collect(root, "--push")
    assert any("push origin HEAD:results" in line for line in _commands(root))


def test_a_clone_which_is_there_already_is_not_cloned_again(tmp_path: Path) -> None:
    root = _run_root(tmp_path, _every_key(), channels=[])
    (root / "results/.git").mkdir(parents=True)
    done = _collect(root)
    assert done.returncode == 0, done.stdout + done.stderr
    assert _published(root)
    assert not any(line.startswith("git clone") for line in _commands(root))


def test_every_unit_is_checked_against_the_baselines_with_its_own_engines(
    tmp_path: Path,
) -> None:
    # the workflow checks a unit with `--corpus` and the engines of its own
    # group (`matrix.checked`), never every engine of every corpus at once:
    # `core` is measured in three groups per corpus and checked in one
    root = _run_root(tmp_path, _every_key(), channels=[])
    _collect(root)
    checks = [line for line in _commands(root) if "sbmlsim_compare baseline" in line]
    assert len(checks) == len(_every_key())
    amici = next(line for line in checks if "biomodels-amici-1" in line)
    assert "--corpus biomodels" in amici
    assert "--engines amici" in amici
    assert "--check" in amici
    assert "--full" in amici
    plain = next(
        line for line in checks if "sbml-testsuite-core-roadrunner-copasi" in line
    )
    assert "--engines core roadrunner copasi" in plain


def test_a_unit_which_is_missing_is_not_checked(tmp_path: Path) -> None:
    root = _run_root(tmp_path, _every_key()[:1], channels=[])
    _collect(root, "--allow-partial")
    checks = [line for line in _commands(root) if "sbmlsim_compare baseline" in line]
    assert len(checks) == 1

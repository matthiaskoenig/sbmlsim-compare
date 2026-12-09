"""The collection of a run: the coverage, the checks and the publishing."""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SLURM = ROOT / "scripts" / "slurm"
COLLECT = ROOT / "scripts/slurm/collect.sh"
sys.path.insert(0, str(ROOT / "src"))

from sbmlsim_compare import plan  # noqa: E402


def _run_root(
    root: Path,
    measured: list[str],
    *,
    channels: list[str],
    shards: dict[tuple[str, str], int] | None = None,
) -> Path:
    """Make a run root with the measurements of some units and some channels."""
    (root / "checkout/corpora").mkdir(parents=True)
    (root / "plan.tsv").write_text(
        "\n".join(plan.slurm_lines(plan.plan("full", shards=shards))) + "\n"
    )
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
        '    [ "$1" = baseline ] && exit "${BASELINE_CODE:-0}"\n'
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


def _one_unit(lines: list[str]) -> list[str]:
    """Get the checks of a single unit, not the one of the shards together."""
    return [line for line in lines if line.count("/measurements/") == 1]


def test_every_unit_is_checked_against_the_baselines_with_its_own_engines(
    tmp_path: Path,
) -> None:
    # the workflow checks a unit with `--corpus` and the engines of its own
    # group (`matrix.checked`), never every engine of every corpus at once:
    # `core` is measured in three groups per corpus and checked in one
    root = _run_root(tmp_path, _every_key(), channels=[])
    _collect(root)
    checks = _one_unit(
        [line for line in _commands(root) if "sbmlsim_compare baseline" in line]
    )
    assert len(checks) == len(_every_key())
    # a unit which measures a whole corpus is checked with `--full` and its
    # corpus; a shard of one is not, see the test below
    amici = next(line for line in checks if "sbml-testsuite-amici" in line)
    assert "--corpus sbml-testsuite" in amici
    assert "--full" in amici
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


def test_the_collection_reads_the_plan_of_the_run(tmp_path: Path) -> None:
    # a run planned with other shards is collected as it was measured, never as
    # a fresh plan of the scope would be
    keys = [unit.key for unit in plan.plan("full", shards={("biomodels", "amici"): 4})]
    root = _run_root(tmp_path, keys, channels=[], shards={("biomodels", "amici"): 4})
    done = _collect(root)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "have no measurements" not in done.stdout + done.stderr
    assert len(_published(root)) == 1
    assert "biomodels-amici-4" in _published(root)[0]
    assert "biomodels-amici-5" not in _published(root)[0]


def test_a_sharded_unit_is_checked_against_its_own_part(tmp_path: Path) -> None:
    # `--full` of a shard would report every model of the corpus the shard does
    # not measure, so a shard is checked without it and the shards together are
    # checked once with it, as the workflow and its job `shards` do
    root = _run_root(tmp_path, _every_key(), channels=[])
    _collect(root)
    checks = [line for line in _commands(root) if "sbmlsim_compare baseline" in line]
    sharded = [
        line for line in _one_unit(checks) if "measurements/biomodels-amici-" in line
    ]
    assert len(sharded) == 8
    assert not [line for line in sharded if "--full" in line]
    together = [
        line
        for line in checks
        if "--full" in line
        and "--corpus biomodels" in line
        and "--engines amici" in line
    ]
    assert len(together) == 1
    # `baseline` takes one directory, as the job `shards` of the workflow gives
    # it one which holds the artifacts of the eight shards, so the collection
    # gathers them into one and checks that
    paths = [word for word in together[0].split() if word.startswith("/")]
    assert len(paths) == 1, paths
    gathered = Path(paths[0])
    measured = {
        path.relative_to(gathered).parts[0] for path in gathered.rglob("*.json")
    }
    assert measured == {f"biomodels-amici-{part}" for part in range(1, 9)}


def test_a_unit_which_differs_from_its_baseline_is_not_published(
    tmp_path: Path,
) -> None:
    # the difference was reported after the publish had been decided
    root = _run_root(tmp_path, _every_key(), channels=[])
    done = _collect(root, BASELINE_CODE="1")
    assert done.returncode == 1
    assert "differ from the baselines" in done.stdout + done.stderr
    assert not _published(root)


def test_a_difference_is_published_when_it_is_allowed(tmp_path: Path) -> None:
    root = _run_root(tmp_path, _every_key(), channels=[])
    done = _collect(root, "--allow-partial", BASELINE_CODE="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert len(_published(root)) == 1


def test_the_note_of_the_corpora_names_the_array_and_not_a_held_node(
    tmp_path: Path,
) -> None:
    # the corpora are measured by the tasks of the array, which share nodes;
    # the slots of a held node belong to the benchmark alone
    root = _run_root(tmp_path, _every_key(), channels=["release", "develop"])
    _collect(root)
    corpora = next(line for line in _published(root) if "--kind corpora" in line)
    benchmark = next(line for line in _published(root) if "--kind benchmark" in line)
    assert "held the whole node" not in corpora
    assert "slots of" not in corpora
    assert "22 tasks" in corpora
    assert "16 CPUs" in corpora
    assert "share the nodes" in corpora or "shared" in corpora
    assert "held the whole node" in benchmark
    assert "slots of 8 CPUs" in benchmark


def test_a_collection_without_a_job_is_no_run_of_the_day(tmp_path: Path) -> None:
    # `publish` removes the directory of a run it publishes again, so two
    # collections by hand on one day must not be the same run
    root = _run_root(tmp_path, _every_key()[:1], channels=[])
    _collect(root, "--allow-partial")
    first = next(line for line in _published(root) if "--run " in line)
    assert "--run 0 " not in first
    assert "--run 0-" not in first


def test_a_commit_which_wrote_nothing_is_no_success(tmp_path: Path) -> None:
    # `git commit` of an unchanged clone failed and the failure was masked, so
    # a publish which wrote nothing reported a published run
    root = _run_root(tmp_path, _every_key()[:1], channels=[])
    (root / "bin/git").write_text(
        '#!/bin/bash\necho "git $*" >> "$RECORD"\n'
        'if [ "$1" = clone ]; then mkdir -p "${@: -1}"; fi\n'
        'case " $* " in *" commit "*) exit 1 ;; esac\nexit 0\n'
    )
    (root / "bin/git").chmod(0o755)
    done = _collect(root, "--allow-partial")
    assert done.returncode != 0
    assert "nothing" in done.stdout + done.stderr


def test_the_run_and_the_site_are_arguments_of_the_collection(tmp_path: Path) -> None:
    # the page shows the collection as a command of a login node, which has
    # neither the variables of a job nor a site in its environment
    done = subprocess.run(
        [
            "bash",
            str(COLLECT),
            "--run",
            str(tmp_path),
            "--site",
            "hu-hpc",
            "--allow-partial",
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "USER": "someone"},
    )
    # it gets that far: the directory is no run of the site, which it says
    # instead of asking for a variable
    printed = done.stdout + done.stderr
    assert str(tmp_path) in printed
    assert "RUN is the root" not in printed


def test_the_job_passes_only_arguments_the_collection_takes() -> None:
    """A job which passes an argument `collect.sh` refuses collects nothing.

    The job of a run ran for eight hours and its collection ended in two
    seconds with `--scope is no argument of it`: the batch script passed the
    scope of the submission, which `collect.sh` never took, since it checks a
    run against the `plan.tsv` the array ran and not against a fresh plan of
    a scope.
    """
    sbatch = (SLURM / "collect.sbatch").read_text(encoding="utf-8")
    script = (SLURM / "collect.sh").read_text(encoding="utf-8")
    taken = set(re.findall(r"^\s+(--[a-z-]+)\)", script, re.MULTILINE))
    assert "--allow-partial" in taken, taken
    exec_line = re.findall(r'exec "\$here/collect\.sh"([^\n]*)', sbatch)[0]
    passed = {word for word in exec_line.split() if word.startswith("--")}
    assert passed <= taken, sorted(passed - taken)

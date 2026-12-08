"""The profile of a slurm site and the keys it may set."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "scripts/slurm/site.sh"
SITES = ROOT / "scripts/slurm/sites"
KEY = re.compile(r"^(SITE_[A-Z0-9_]+)=", re.MULTILINE)


def _keys(profile: Path) -> set[str]:
    """Get the keys a profile sets."""
    return set(KEY.findall(profile.read_text()))


def _resolve(name: str, **environment: str) -> subprocess.CompletedProcess[str]:
    """Resolve a site and print its keys, as a script of the harness does."""
    return subprocess.run(
        ["bash", "-c", f'. "{SITE}" {name}\nenv | grep "^SITE_" | sort'],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={"PATH": "/usr/bin:/bin", "USER": "someone", **environment},
    )


def _values(resolved: subprocess.CompletedProcess[str]) -> dict[str, str]:
    """Read the keys a resolution exported."""
    assert resolved.returncode == 0, resolved.stderr
    return dict(
        line.split("=", 1) for line in resolved.stdout.splitlines() if "=" in line
    )


def test_the_default_profile_documents_every_key_a_profile_sets() -> None:
    documented = _keys(SITES / "default.env")
    assert documented
    for profile in sorted(SITES.glob("*.env")):
        assert _keys(profile) <= documented, profile.name


def test_hu_hpc_holds_a_whole_node_and_refuses_exclusive() -> None:
    values = _values(_resolve("hu-hpc"))
    assert values["SITE_NAME"] == "hu-hpc"
    assert values["SITE_PARTITION_CORPORA"] == "standard"
    assert values["SITE_PARTITION_BENCHMARK"] == "standard"
    assert values["SITE_BENCHMARK_WHOLE_NODE"] == "1"
    assert values["SITE_BENCHMARK_EXCLUSIVE"] == "0"
    assert values["SITE_BENCHMARK_SLOTS"] == "2"
    assert values["SITE_BENCHMARK_CPUS_PER_SLOT"] == "8"
    assert values["SITE_BENCHMARK_NODE_CPUS"] == "256"
    assert values["SITE_BENCHMARK_NODE_MEMORY"] == "1000"
    assert values["SITE_CPUS_PER_UNIT"] == "16"
    assert values["SITE_MEMORY_PER_UNIT"] == "64"


def test_the_run_root_of_a_site_names_the_user_who_runs_it() -> None:
    # `/scratch` of this cluster is local to the node (a login node has its
    # own, a compute node a 14 TB `/dev/md0`), so a run root there is unread
    # by the jobs of the run; its shared filesystems are the NFS home and
    # lustre, and the run root is on lustre
    assert _values(_resolve("hu-hpc"))["SITE_RUN_ROOT"] == (
        "/lustre/biologie/someone/sbmlsim-compare/runs"
    )


def test_a_site_without_a_profile_is_the_default() -> None:
    assert _values(_resolve(""))["SITE_NAME"] == "default"


def test_the_site_of_the_environment_is_resolved_without_an_argument() -> None:
    values = _values(_resolve("", SBMLSIM_COMPARE_SITE="hu-hpc"))
    assert values["SITE_NAME"] == "hu-hpc"


def test_an_unknown_site_is_refused() -> None:
    resolved = _resolve("nosuch")
    assert resolved.returncode == 2
    assert "nosuch" in resolved.stderr


def test_a_key_the_default_does_not_document_is_refused(tmp_path: Path) -> None:
    profile = tmp_path / "typo.env"
    profile.write_text("SITE_NAME=typo\nSITE_BENCHMARK_SLOT=2\n")
    resolved = _resolve(str(profile))
    assert resolved.returncode == 2
    assert "SITE_BENCHMARK_SLOT" in resolved.stderr


def test_a_profile_cannot_change_the_workers_of_a_measurement(tmp_path: Path) -> None:
    profile = tmp_path / "workers.env"
    profile.write_text("SITE_NAME=workers\nSITE_WORKERS=16\n")
    resolved = _resolve(str(profile))
    assert resolved.returncode == 2
    assert "SITE_WORKERS" in resolved.stderr


def test_a_profile_cannot_change_the_timeout_of_a_measurement(tmp_path: Path) -> None:
    profile = tmp_path / "timeout.env"
    profile.write_text("SITE_NAME=timeout\nSITE_TIMEOUT=60\n")
    resolved = _resolve(str(profile))
    assert resolved.returncode == 2
    assert "SITE_TIMEOUT" in resolved.stderr


def test_a_profile_which_is_a_path_is_resolved_as_it_is(tmp_path: Path) -> None:
    profile = tmp_path / "elsewhere.env"
    profile.write_text("SITE_NAME=elsewhere\nSITE_PARTITION_CORPORA=batch\n")
    values = _values(_resolve(str(profile)))
    assert values["SITE_NAME"] == "elsewhere"
    assert values["SITE_PARTITION_CORPORA"] == "batch"
    # the keys it does not set keep the defaults
    assert values["SITE_BENCHMARK_CPUS_PER_SLOT"] == "8"


def test_a_key_of_the_environment_wins_over_the_profile() -> None:
    # the profile describes the site, the environment is this submission
    values = _values(_resolve("hu-hpc", SITE_BENCHMARK_SLOTS="4"))
    assert values["SITE_BENCHMARK_SLOTS"] == "4"
    assert values["SITE_NAME"] == "hu-hpc"


def test_a_key_of_the_environment_wins_over_the_default() -> None:
    values = _values(_resolve("", SITE_MAX_ARRAY_CONCURRENT="3"))
    assert values["SITE_MAX_ARRAY_CONCURRENT"] == "3"


def _loaded(site: str, tmp_path: Path) -> list[str]:
    """Get the modules which resolving a site loaded."""
    record = tmp_path / "loaded.txt"
    done = subprocess.run(
        [
            "bash",
            "-c",
            f'module() {{ echo "$*" >> "{record}"; }}; . "{SITE}" {site}',
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={"PATH": "/usr/bin:/bin", "HOME": str(ROOT), "USER": "someone"},
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return record.read_text().splitlines() if record.exists() else []


def test_the_modules_of_a_site_are_loaded_where_it_is_resolved(tmp_path: Path) -> None:
    # every script of the harness sources `site.sh`, so the modules of a site
    # are loaded there and not once per script
    profile = tmp_path / "with-modules.env"
    profile.write_text(
        "SITE_NAME=with-modules\nSITE_MODULES='gcc/14.2.0 cmake/4.4.4'\n"
    )
    assert _loaded(str(profile), tmp_path) == [
        "load gcc/14.2.0",
        "load cmake/4.4.4",
    ]


def test_a_site_without_modules_loads_none(tmp_path: Path) -> None:
    assert _loaded("default", tmp_path) == []


def _python_of(site: str, **environment: str) -> subprocess.CompletedProcess[str]:
    """Resolve a site and print the interpreter of the harness."""
    return subprocess.run(
        # every script of the harness sources it under `set -e`, where a
        # sourced file which returns non-zero ends the caller
        ["bash", "-c", f'set -e; . "{SITE}" {site}; echo "PYTHON=$SITE_PYTHON"'],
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


def test_the_interpreter_of_the_harness_runs_the_plan() -> None:
    # the login node of a cluster may carry a python far older than the plan
    # module, whose dataclasses need 3.10, so the interpreter is resolved and
    # not assumed
    done = _python_of("hu-hpc")
    assert done.returncode == 0, done.stdout + done.stderr
    resolved = done.stdout.split("PYTHON=", 1)[1].strip()
    version = subprocess.run(
        [resolved, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
        capture_output=True,
        text=True,
    )
    assert version.returncode == 0, resolved
    assert tuple(int(one) for one in version.stdout.split(".")) >= (3, 10)


def test_an_interpreter_the_caller_names_is_kept(tmp_path: Path) -> None:
    named = tmp_path / "my-python"
    named.write_text('#!/bin/bash\nexec /usr/bin/python3 "$@"\n')
    named.chmod(0o755)
    done = _python_of("hu-hpc", SITE_PYTHON=str(named))
    assert f"PYTHON={named}" in done.stdout, done.stdout + done.stderr


def test_a_site_without_a_usable_interpreter_says_what_to_do(tmp_path: Path) -> None:
    # a PATH whose every python is too old and which has no uv
    binary = tmp_path / "bin"
    binary.mkdir()
    for name in ("python3", *(f"python3.{minor}" for minor in range(10, 16))):
        old_python = binary / name
        old_python.write_text(
            '#!/bin/bash\n[ "$1" = -c ] && exit 1\necho "Python 3.6.15"\n'
        )
        old_python.chmod(0o755)
    done = _python_of("hu-hpc", PATH=f"{binary}:/usr/bin:/bin")
    assert done.returncode != 0
    printed = done.stdout + done.stderr
    assert "uv python install" in printed
    assert "SITE_PYTHON" in printed


def test_the_python_of_the_run_root_is_resolved_where_the_host_has_none(
    tmp_path: Path,
) -> None:
    # the first thing a bootstrap does is install uv and a python into the run
    # root of its site; every job after it resolves that one, so a cluster
    # whose nodes carry an old python needs no module of its own
    tools = tmp_path / "runs/tools"
    tools.mkdir(parents=True)
    wanted = tmp_path / "the-python"
    wanted.write_text('#!/bin/bash\nexec /usr/bin/python3 "$@"\n')
    wanted.chmod(0o755)
    (tools / "uv").write_text(
        f'#!/bin/bash\n[ "$1" = python ] && [ "$2" = find ] && echo "{wanted}"\n'
    )
    (tools / "uv").chmod(0o755)
    binary = tmp_path / "bin"
    binary.mkdir()
    for name in ("python3", *(f"python3.{minor}" for minor in range(10, 16))):
        (binary / name).write_text('#!/bin/bash\n[ "$1" = -c ] && exit 1\n')
        (binary / name).chmod(0o755)
    done = _python_of(
        "default",
        PATH=f"{binary}:/usr/bin:/bin",
        SITE_RUN_ROOT=str(tmp_path / "runs"),
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"PYTHON={wanted}" in done.stdout


def test_a_script_which_installs_a_python_itself_is_not_ended(tmp_path: Path) -> None:
    # the bootstrap installs uv and a python as its first step, so it must be
    # able to run before there is one
    binary = tmp_path / "bin"
    binary.mkdir()
    for name in ("python3", *(f"python3.{minor}" for minor in range(10, 16))):
        (binary / name).write_text('#!/bin/bash\n[ "$1" = -c ] && exit 1\n')
        (binary / name).chmod(0o755)
    done = _python_of(
        "default",
        PATH=f"{binary}:/usr/bin:/bin",
        SITE_RUN_ROOT=str(tmp_path / "runs"),
        SITE_PYTHON_OPTIONAL="1",
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "PYTHON=" in done.stdout


def _after(name: str, snippet: str) -> str:
    """Run a snippet of a job script after the site was resolved."""
    done = subprocess.run(
        ["bash", "-c", f'. "{SITE}" {name}\n{snippet}'],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={"PATH": "/usr/bin:/bin", "USER": "someone"},
    )
    return done.stdout + done.stderr


def test_a_unit_which_works_is_attempted_once() -> None:
    printed = _after("hu-hpc", 'with_attempts "a unit" true; echo "code $?"')
    assert printed.count(", attempt ") == 1, printed
    assert "attempted again" not in printed
    assert "code 0" in printed


def test_a_unit_which_fails_is_attempted_again() -> None:
    # the site removes the POSIX semaphores of the user while a job runs
    # (systemd RemoveIPC), which breaks the worker pool of a unit at its
    # startup; the wipe is transient, so the unit is attempted again
    printed = _after(
        "hu-hpc", 'SITE_UNIT_ATTEMPTS=3 with_attempts "a unit" false; echo "code $?"'
    )
    assert printed.count(", attempt ") == 3, printed
    assert printed.count("attempted again") == 2, printed
    assert "code 1" in printed


def test_the_attempts_of_a_unit_are_a_key_of_the_site() -> None:
    assert _values(_resolve("hu-hpc"))["SITE_UNIT_ATTEMPTS"] == "3"
    assert "SITE_UNIT_ATTEMPTS" in _keys(SITES / "default.env")


def test_a_key_which_is_exported_or_indented_is_checked_too(tmp_path: Path) -> None:
    # `export KEY=value` is a common form of an env file, and `set -a` sets an
    # indented key as well, so a typo in either must not be silent
    for line in ("export SITE_NOSUCH_KEY=1", "  SITE_BENCHMARK_SLOT=2"):
        profile = tmp_path / "typo.env"
        profile.write_text(f"SITE_NAME=typo\n{line}\n")
        done = _resolve(str(profile))
        assert done.returncode != 0, line
        assert "no key of a site" in done.stdout + done.stderr


def test_a_key_of_the_environment_is_checked_too(tmp_path: Path) -> None:
    (tmp_path / "plain.env").write_text("SITE_NAME=plain\n")
    done = _resolve(str(tmp_path / "plain.env"), SITE_MAX_ARRAY_CONCURENT="4")
    assert done.returncode != 0
    assert "SITE_MAX_ARRAY_CONCURENT" in done.stdout + done.stderr

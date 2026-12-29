"""The bootstrap of a run root on a cluster."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BOOTSTRAP = ROOT / "scripts/slurm/bootstrap.sbatch"
RUNNER = ROOT / "scripts/benchmark/run.sh"
sys.path.insert(0, str(ROOT / "src"))

from sbmlsim_compare import plan  # noqa: E402

#: the steps of the bootstrap, in the order the spec gives them
STEPS = ("uv", "rust", "wasi", "checkout", "sync", "builds", "corpora", "engines")


def _bootstrap(
    run_root: Path, *, dry_run: bool = True, **environment: str
) -> subprocess.CompletedProcess[str]:
    """Run the bootstrap, by default without doing anything."""
    return subprocess.run(
        ["bash", str(BOOTSTRAP)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": str(run_root),
            "USER": "someone",
            "SBMLSIM_COMPARE_SITE": "default",
            "RUN_ROOT": str(run_root),
            "SOURCE": str(ROOT),
            **({"BOOTSTRAP_DRY_RUN": "1"} if dry_run else {}),
            **environment,
        },
    )


def _steps(printed: str) -> list[str]:
    """Get the steps a dry run says it would run, in order."""
    return re.findall(r"^would run (\S+):", printed, re.MULTILINE)


def test_a_dry_run_names_every_step_in_order(tmp_path: Path) -> None:
    done = _bootstrap(tmp_path)
    assert done.returncode == 0, done.stderr
    assert _steps(done.stdout) == list(STEPS)


def test_a_dry_run_writes_no_marker(tmp_path: Path) -> None:
    done = _bootstrap(tmp_path)
    assert done.returncode == 0, done.stderr
    assert _steps(done.stdout), "a dry run says what it would do"
    assert not list(tmp_path.rglob("markers/*"))


def test_a_step_whose_marker_exists_is_skipped(tmp_path: Path) -> None:
    markers = tmp_path / "markers"
    markers.mkdir(parents=True)
    (markers / "uv").touch()
    (markers / "corpora").touch()
    assert _steps(_bootstrap(tmp_path).stdout) == [
        "rust",
        "wasi",
        "checkout",
        "sync",
        "builds",
        "engines",
    ]


def test_a_marker_is_written_only_after_its_step_succeeded(tmp_path: Path) -> None:
    # the body of the step fails, not the hook which announces it: a step whose
    # work failed half way must run again, and a marker would skip it
    binary = tmp_path / "bin"
    binary.mkdir(parents=True)
    (binary / "rsync").write_text('#!/bin/bash\necho "rsync: no space" >&2\nexit 11\n')
    (binary / "rsync").chmod(0o755)
    done = _bootstrap(
        tmp_path,
        dry_run=False,
        BOOTSTRAP_ONLY="checkout",
        PATH=f"{binary}:/usr/bin:/bin",
    )
    assert done.returncode != 0
    assert "rsync: no space" in done.stdout + done.stderr
    assert not (tmp_path / "markers/checkout").exists()
    # and the step is the one which failed, not one skipped before it
    assert not (tmp_path / "source.json").exists()


def test_the_run_root_holds_a_checkout_per_benchmark_channel(tmp_path: Path) -> None:
    printed = _bootstrap(tmp_path).stdout
    for expected in (
        "checkout/corpora",
        "checkout/benchmark-release",
        "checkout/benchmark-develop",
    ):
        assert expected in printed


def test_the_builds_warm_the_cache_of_every_channel(tmp_path: Path) -> None:
    printed = _bootstrap(tmp_path).stdout
    assert "BENCHMARK_BUILD_ONLY=1" in printed
    for channel in ("release", "develop"):
        assert f"BENCHMARK_ENGINES={channel}" in printed
        assert f"cache/benchmark-{channel}" in printed


def test_the_runner_can_stop_after_its_builds() -> None:
    # the bootstrap compiles so the held node of the benchmark only measures
    text = RUNNER.read_text()
    assert "BENCHMARK_BUILD_ONLY" in text
    build_only = text.index("${BENCHMARK_BUILD_ONLY")
    assert build_only < text.index('wait_quiet "$out/conditions.json"')


def test_the_fetch_names_every_corpus_of_the_plan(tmp_path: Path) -> None:
    printed = _bootstrap(tmp_path).stdout
    fetch = next(line for line in printed.splitlines() if "would run corpora:" in line)
    for corpus in plan.CORPORA_ORDER:
        assert corpus in fetch


@pytest.fixture
def source(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Make a checkout which no test writes into while it is copied.

    The repository itself is no source for a test of the copy: the tests which
    run beside it write into its folders (the caches of python, the builds of
    the native paths), and `rsync` ends with 24 when a file it listed is gone,
    which failed the step now and then.
    """
    checkout = tmp_path_factory.mktemp("source")
    # the tracked files the bootstrap reads of its source, as they are now
    tracked = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z", "pyproject.toml", "scripts", "src"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    for name in filter(None, tracked.split("\0")):
        if not (ROOT / name).is_file():
            continue
        target = checkout / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, target)
    git = [
        "git",
        "-C",
        str(checkout),
        "-c",
        "user.name=test",
        "-c",
        "user.email=test@example.org",
    ]
    for command in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "source"]):
        subprocess.run([*git, *command], check=True, capture_output=True)
    return checkout


def test_the_source_of_the_run_is_recorded_with_its_commit(
    tmp_path: Path, source: Path
) -> None:
    done = _bootstrap(
        tmp_path, dry_run=False, BOOTSTRAP_ONLY="checkout", SOURCE=str(source)
    )
    assert done.returncode == 0, done.stderr
    recorded = json.loads((tmp_path / "source.json").read_text())
    assert re.fullmatch(r"[0-9a-f]{40}", recorded["commit"])
    assert recorded["dirty"] is False
    assert recorded["source"] == str(source)
    assert recorded["site"] == "default"


def test_the_checkout_of_a_channel_is_a_copy_of_the_source(
    tmp_path: Path, source: Path
) -> None:
    done = _bootstrap(
        tmp_path, dry_run=False, BOOTSTRAP_ONLY="checkout", SOURCE=str(source)
    )
    assert done.returncode == 0, done.stderr
    for name in ("corpora", "benchmark-release", "benchmark-develop"):
        assert (tmp_path / "checkout" / name / "pyproject.toml").is_file()
        assert (tmp_path / "checkout" / name / "scripts/benchmark/run.sh").is_file()


def test_the_rust_toolchain_is_installed_where_the_host_has_none(
    tmp_path: Path,
) -> None:
    # hu-hpc has gcc, cmake and make but no cargo, and offers no rust module
    printed = _bootstrap(tmp_path).stdout
    rust = next(line for line in printed.splitlines() if "would run rust:" in line)
    assert str(tmp_path / "tools/rust") in rust
    assert "rustup" in rust


def test_a_host_which_has_cargo_installs_no_toolchain(tmp_path: Path) -> None:
    binary = tmp_path / "bin"
    binary.mkdir()
    for name in ("cargo", "rustc"):
        (binary / name).write_text('#!/bin/bash\necho "1.90.0"\n')
        (binary / name).chmod(0o755)
    printed = _bootstrap(tmp_path, PATH=f"{binary}:/usr/bin:/bin").stdout
    assert "would run rust:" not in printed
    assert "the cargo of the host" in printed


def test_the_toolchain_of_an_earlier_run_is_used_again(tmp_path: Path) -> None:
    # the toolchain lives in the run root of the site, not in the run, so the
    # runs of a site share it as they share the uv cache
    cargo = tmp_path / "tools/rust/bin/cargo"
    cargo.parent.mkdir(parents=True)
    cargo.write_text('#!/bin/bash\necho "1.90.0"\n')
    cargo.chmod(0o755)
    printed = _bootstrap(tmp_path).stdout
    assert "would run rust:" not in printed


def test_the_bootstrap_runs_where_the_host_has_no_python(tmp_path: Path) -> None:
    # it installs uv and a python as its first step, and the steps after it
    # use the one it installed
    tools = tmp_path / "tools"
    tools.mkdir(parents=True)
    (tools / "uv").write_text(
        '#!/bin/bash\n[ "$1" = python ] && [ "$2" = find ] && '
        'echo "/usr/bin/python3"\nexit 0\n'
    )
    (tools / "uv").chmod(0o755)
    markers = tmp_path / "markers"
    markers.mkdir(parents=True)
    # every step of an earlier run, so the test installs and downloads nothing:
    # what it is about is the resolution of the python before the first step
    for name in STEPS:
        (markers / name).touch()
    binary = tmp_path / "bin"
    binary.mkdir()
    for name in ("python3", *(f"python3.{minor}" for minor in range(10, 16))):
        (binary / name).write_text('#!/bin/bash\n[ "$1" = -c ] && exit 1\n')
        (binary / name).chmod(0o755)
    done = _bootstrap(tmp_path, dry_run=False, PATH=f"{binary}:/usr/bin:/bin")
    printed = done.stdout + done.stderr
    assert done.returncode == 0, printed
    assert "the harness needs python" not in printed, printed
    assert "uv is done" in printed, printed


def test_the_wasi_sdk_is_installed_where_the_host_has_none(tmp_path: Path) -> None:
    # a benchmark channel resolves sbmlsim-core to a git revision, and building
    # its engine for wasm32 needs the wasi-sdk; a cluster carries none
    printed = _bootstrap(tmp_path).stdout
    wasi = next(line for line in printed.splitlines() if "would run wasi:" in line)
    assert str(tmp_path / "tools") in wasi
    assert "wasi-sdk" in wasi


def test_a_host_which_has_the_wasi_sdk_installs_none(tmp_path: Path) -> None:
    sdk = tmp_path / "an-sdk"
    (sdk / "bin").mkdir(parents=True)
    (sdk / "bin/clang").write_text("#!/bin/bash\n")
    (sdk / "bin/clang").chmod(0o755)
    printed = _bootstrap(tmp_path, WASI_SDK_PATH=str(sdk)).stdout
    assert "would run wasi:" not in printed
    assert str(sdk) in printed


def test_an_empty_wasi_sdk_path_is_no_sdk_of_the_host(tmp_path: Path) -> None:
    # unset or empty, the value is no directory: a host which has `clang` in `/bin` would
    # otherwise answer the test of `$WASI_SDK_PATH/bin/clang`, and the bootstrap would take
    # the sdk of a host which has none (and read a variable which is not set, `set -u`)
    printed = _bootstrap(tmp_path, WASI_SDK_PATH="").stdout
    assert "the wasi-sdk of the host" not in printed, printed
    assert "would run wasi:" in printed, printed


def test_the_builds_see_the_wasi_sdk(tmp_path: Path) -> None:
    printed = _bootstrap(tmp_path).stdout
    assert "WASI_SDK_PATH" in printed


def test_the_engines_of_every_checkout_are_recorded_with_its_channel(
    tmp_path: Path,
) -> None:
    # `python -m sbmlsim_compare engines` records the engines of one
    # environment and names the channel it belongs to, and a run has three
    # environments: the corpora, which is the release lock, and one per
    # benchmark channel
    printed = _bootstrap(tmp_path).stdout
    engines = next(
        line for line in printed.splitlines() if "would run engines:" in line
    )
    for named in (
        "corpora as release",
        "benchmark-release as release",
        "benchmark-develop as develop",
    ):
        assert named in engines, (named, engines)
    assert str(tmp_path / "engines") in engines


def test_the_builds_configure_and_build_the_cpp_harness(tmp_path: Path) -> None:
    # `build_roadrunner.sh` installs libroadrunner; the harness itself is a
    # cmake project of its own, which the fixtures job needs built, and its
    # workspace belongs in the run root and not in the home of the user
    builds = next(
        line
        for line in _bootstrap(tmp_path).stdout.splitlines()
        if "would run builds:" in line
    )
    assert "native roadrunner-commit" in builds
    assert str(tmp_path / "cache/roadrunner") in builds
    assert "cmake --build native/cpp/build" in builds

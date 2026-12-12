"""The Rust path is built on the release of sbmlsim-core whose bindings the Python path runs.

The native rule compares the Rust path with the Python path of the engine
core bit for bit, which holds for one build of the engine only: the tag the
crates are pinned to (`native/rust/Cargo.toml`, locked in `Cargo.lock`) must
be the version of sbmlsim-core in `uv.lock`, so a move of the lock which
leaves the pin behind fails here and not as a silent change of the check.
"""

import os
import runpy
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

#: the crates of sbmlsim-core the Rust path depends on
CRATES = ("sbmlsim-abi", "sbmlsim-c", "sbmlsim-engine", "sbmlsim-sbml")


def _locked_core() -> str:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    return next(p["version"] for p in lock["package"] if p["name"] == "sbmlsim-core")


def test_the_crates_are_pinned_to_the_locked_release_of_sbmlsim_core() -> None:
    tag = f"v{_locked_core()}"
    manifest = tomllib.loads(
        (ROOT / "native" / "rust" / "Cargo.toml").read_text(encoding="utf-8")
    )
    for crate in CRATES:
        assert manifest["dependencies"][crate].get("tag") == tag, crate
    lock = tomllib.loads(
        (ROOT / "native" / "rust" / "Cargo.lock").read_text(encoding="utf-8")
    )
    sources = {p["name"]: p.get("source", "") for p in lock["package"]}
    for crate in CRATES:
        assert f"?tag={tag}#" in sources[crate], crate
        assert sources[crate].startswith(
            "git+https://github.com/matthiaskoenig/sbmlsim-core"
        )

    assert "wasmtime" not in sources
    assert "sbmlsim-host" not in sources


def test_pin_uses_the_core_commits_locked_dependency_graph(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A later compatible git dependency must not replace the version in the built core."""
    if not shutil.which("cargo"):
        pytest.skip("Cargo is not installed")
    if shutil.which("rustup"):
        toolchain_cargo = subprocess.check_output(
            ["rustup", "which", "cargo"], text=True
        ).strip()
        monkeypatch.setenv(
            "PATH", str(Path(toolchain_cargo).parent), prepend=os.pathsep
        )
    monkeypatch.setenv("CARGO_HOME", str(tmp_path / "cargo"))
    monkeypatch.setenv("CARGO_NET_GIT_FETCH_WITH_CLI", "true")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv(
        "GIT_CONFIG_KEY_0", f"url.{(tmp_path / 'core').as_uri()}.insteadOf"
    )
    monkeypatch.setenv(
        "GIT_CONFIG_VALUE_0", "https://github.com/matthiaskoenig/sbmlsim-core"
    )

    def run(cwd: Path, *command: str) -> str:
        return subprocess.check_output(command, cwd=cwd, text=True)

    def commit(repo: Path) -> str:
        run(repo, "git", "add", ".")
        run(
            repo,
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-qm",
            "fixture",
            "--no-gpg-sign",
        )
        return run(repo, "git", "rev-parse", "HEAD").strip()

    def crate(path: Path, name: str, version: str, dependencies: str = "") -> None:
        (path / "src").mkdir(parents=True, exist_ok=True)
        (path / "src/lib.rs").touch()
        (path / "Cargo.toml").write_text(
            f'[package]\nname = "{name}"\nversion = "{version}"\nedition = "2021"\n'
            f"[dependencies]\n{dependencies}"
        )

    dependency = tmp_path / "allocator"
    crate(dependency, "mimalloc", "0.1.1")
    run(dependency, "git", "init", "-qb", "main")
    old = commit(dependency)
    allocator = f'mimalloc = {{ git = "{dependency.as_uri()}", branch = "main" }}'
    core = tmp_path / "core"
    core.mkdir()
    run(core, "git", "init", "-qb", "main")
    (core / "Cargo.toml").write_text(
        '[workspace]\nmembers = ["abi","c","engine","sbml"]\nresolver = "2"\n'
    )
    for member in ("abi", "c", "engine", "sbml"):
        crate(
            core / member,
            "sbmlsim-" + member,
            "0.1.0",
            allocator if member == "engine" else "",
        )
    run(core, "cargo", "generate-lockfile")
    # Model the solver submodule in the released core. The bare model origin
    # supplies a gitlink; only the Cargo checkout has the populated dependency.
    run(
        core,
        "git",
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        "-q",
        dependency.as_uri(),
        "third_party/solver",
    )
    core_commit = commit(core)
    run(core, "git", "tag", "v0.1.0")
    crate(dependency, "mimalloc", "0.1.3")
    commit(dependency)

    harness = tmp_path / "harness"
    deps = "\n".join(
        f'{name} = {{ git = "https://github.com/matthiaskoenig/sbmlsim-core", tag = "v0.1.0" }}'
        for name in CRATES
    )
    crate(harness, "harness", "0.1.0", deps + "\n" + allocator)
    # Force Cargo to discover the later commit. As a normal dependency the
    # published core's own lock is ignored by Cargo's initial harness solve.
    run(harness, "cargo", "generate-lockfile")
    lock = harness / "Cargo.lock"
    assert 'version = "0.1.3"' in lock.read_text()
    for script in ("pin.sh", "pin.py"):
        shutil.copy(ROOT / "native/rust" / script, harness / script)
    for revision in ("v0.1.0", "main", core_commit):
        run(harness, "bash", "pin.sh", revision)
        allocator_package = next(
            p
            for p in tomllib.loads(lock.read_text())["package"]
            if p["name"] == "mimalloc"
        )
        assert allocator_package["version"] == "0.1.1"
        assert allocator_package["source"].endswith("#" + old)
        run(harness, "cargo", "metadata", "--locked", "--format-version", "1")
    generated = lock.read_bytes()
    run(harness, "bash", "pin.sh", core_commit)
    assert lock.read_bytes() == generated
    pin = runpy.run_path(str(ROOT / "native/rust/pin.py"))["pin"]
    checkout = pin(harness, core_commit)
    assert checkout.resolve() != core.resolve()
    assert run(checkout, "git", "rev-parse", "HEAD").strip() == core_commit
    assert (checkout / "third_party/solver/Cargo.toml").read_bytes() == (
        core / "third_party/solver/Cargo.toml"
    ).read_bytes()


def test_graph_check_refuses_an_edge_of_another_version_even_when_both_are_locked() -> (
    None
):
    verify = runpy.run_path(str(ROOT / "native/rust/pin.py"))["verify"]
    source = "git+example#commit"
    registry = 'source = "registry+example"\nchecksum = "fixture"'
    host = '[[package]]\nname = "sbmlsim-engine"\nversion = "1.0.0"\ndependencies = ["shared 1.0.0"]\n'
    shared = "\n".join(
        f'[[package]]\nname = "shared"\nversion = "{v}.0.0"\n{registry}\n'
        for v in (1, 2)
    )
    release = host + shared
    candidate = (
        host.replace("[[package]]", f'[[package]]\nsource = "{source}"') + shared
    )
    tree = [(0, "sbmlsim-engine", "1.0.0"), (1, "shared", "2.0.0")]
    with pytest.raises(ValueError, match="differs from core's lock"):
        verify(release, candidate, tree, source)


def test_a_compatible_version_of_core_replaces_the_one_of_the_harness() -> None:
    # sbmlsim-core 0.82.0 locks hashbrown 0.17.2, the harness locked 0.17.1
    # for jsonschema: Cargo locks one version of a compatible range, so the
    # lock of both failed to resolve and the develop channel of hu-hpc with it
    pin = runpy.run_path(str(ROOT / "native/rust/pin.py"))
    registry = 'source = "registry+example"\nchecksum = "fixture"'

    def lock(*packages: tuple[str, str]) -> str:
        return "\n".join(
            f'[[package]]\nname = "{n}"\nversion = "{v}"\n{registry}\n'
            for n, v in packages
        )

    core = lock(("hashbrown", "0.17.2"), ("indexmap", "2.14.2"))
    harness = lock(
        ("hashbrown", "0.17.1"),
        ("hashbrown", "0.15.5"),
        ("indexmap", "2.14.0"),
        ("referencing", "0.63.2"),
    )
    kept = {
        (p["name"], p["version"])
        for p in tomllib.loads(pin["seed"](core, harness))["package"]
    }
    assert kept == {
        ("hashbrown", "0.17.2"),
        ("indexmap", "2.14.2"),
        ("hashbrown", "0.15.5"),
        ("referencing", "0.63.2"),
    }
    compatible = pin["compatible"]
    assert [compatible(v) for v in ("2.14.2", "0.17.1", "0.0.3", "1.0.0-rc.1")] == [
        "2",
        "0.17",
        "0.0.3",
        "1",
    ]


def test_seed_names_the_version_of_a_package_kept_beside_an_incompatible_one() -> None:
    # core refers to its one getrandom by the name alone and so does the
    # harness to its own, an incompatible version: in the merged lock a
    # reference by the name alone would take either of them
    seed = runpy.run_path(str(ROOT / "native/rust/pin.py"))["seed"]

    def lock(*items: tuple[str, str, str]) -> str:
        registry = 'source = "registry+example"\nchecksum = "fixture"'
        return "\n".join(
            f'[[package]]\nname = "{name}"\nversion = "{version}"\n{registry}\n'
            + (f'dependencies = [\n "{dependency}",\n]\n' if dependency else "")
            for name, version, dependency in items
        )

    core = lock(("tempfile", "3.27.0", "getrandom"), ("getrandom", "0.4.4", ""))
    harness = lock(("jsonschema", "0.63.2", "getrandom"), ("getrandom", "0.3.4", ""))
    merged = tomllib.loads(seed(core, harness))["package"]
    dependencies = {p["name"]: p.get("dependencies") for p in merged}
    assert dependencies["tempfile"] == ["getrandom 0.4.4"]
    assert dependencies["jsonschema"] == ["getrandom 0.3.4"]
    assert sorted(p["version"] for p in merged if p["name"] == "getrandom") == [
        "0.3.4",
        "0.4.4",
    ]

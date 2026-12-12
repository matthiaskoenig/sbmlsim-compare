"""Generate the Rust harness lock from the exact core revision used for the benchmark."""

import argparse
import json
import re
import subprocess
import tempfile
import tomllib
from pathlib import Path
from typing import Any

CORE = "https://github.com/matthiaskoenig/sbmlsim-core"
ROOTS = ("sbmlsim-abi", "sbmlsim-c", "sbmlsim-engine", "sbmlsim-sbml", "mimalloc")


def output(directory: Path, *command: str) -> str:
    """Get stdout while leaving Cargo's diagnostics visible."""
    return subprocess.check_output(command, cwd=directory, text=True)


def packages(lock: str) -> dict[tuple[str, str], dict[str, Any]]:
    """Index locked packages by the name and version printed by Cargo."""
    result = {}
    for package in tomllib.loads(lock)["package"]:
        key = (package["name"], package["version"])
        if key in result:
            raise ValueError(f"ambiguous package source for {key}")
        result[key] = package
    return result


def dependency_tree(directory: Path) -> list[tuple[int, str, str]]:
    """Read Cargo's actual normal/build graph, including target-specific dependencies."""
    command = [
        "cargo",
        "tree",
        "--target",
        "all",
        "--edges",
        "normal,build",
        "--prefix",
        "depth",
        "--format",
        "{p}",
    ]
    for root in ROOTS:
        command.extend(("-p", root))
    entries = []
    for line in output(directory, *command).splitlines():
        if line:
            matched = re.fullmatch(r"(\d+)([\w-]+) v([^ ]+)(?: .*)?", line)
            if not matched:
                raise ValueError(f"unrecognized cargo tree entry: {line}")
            depth, name, version = matched.groups()
            entries.append((int(depth), name, version))
    return entries


def compatible(version: str) -> str:
    """Get the range of versions Cargo holds compatible with one: one of them per lock."""
    parts = version.split("+", 1)[0].split("-", 1)[0].split(".")
    for index, part in enumerate(parts):
        if part != "0":
            return ".".join(parts[: index + 1])
    return version


def qualify(lock: str, names: set[str]) -> str:
    """Name the version in every reference by the name alone to one of `names`.

    A lock refers to a package it has in one version by its name alone.
    """
    versions: dict[str, set[str]] = {}
    for name, version in packages(lock):
        versions.setdefault(name, set()).add(version)
    for name in sorted(names):
        if len(versions.get(name, ())) == 1:
            (version,) = versions[name]
            lock = re.sub(
                rf'^ "{re.escape(name)}",$',
                f' "{name} {version}",',
                lock,
                flags=re.MULTILINE,
            )
    return lock


def seed(core: str, current: str) -> str:
    """Take core's lock and the versions of the harness alone.

    A version of the harness's lock which core's lock has, or a compatible
    version of which core's lock has, gives way to core's: Cargo locks one
    version of a compatible range, so a harness-only dependency of core's
    crate (hashbrown 0.17.1 of jsonschema beside 0.17.2 of core) would make
    the lock unresolvable. The packages of an earlier graph of the engine
    which no crate uses any more are pruned by Cargo when it resolves.
    """
    supplied = set(packages(core))
    ranges = {(name, compatible(version)) for name, version in supplied}
    kept = {
        key
        for key, item in packages(current).items()
        if key not in supplied
        and (key[0], compatible(key[1])) not in ranges
        and item.get("source", "").startswith("registry+")
    }
    # A version the harness keeps beside an incompatible one of core's
    # (getrandom 0.3.4 of jsonschema beside 0.4.4 of core) makes a reference
    # by the name alone, which each lock writes for its one version, ambiguous:
    # Cargo resolved core's tempfile to the harness's getrandom. Both locks
    # name the version of such a package in their references.
    shared = {name for name, _ in kept} & {name for name, _ in supplied}
    current = qualify(current, shared)
    extra = []
    for block in current.split("[[package]]")[1:]:
        item = tomllib.loads(block)
        if (item["name"], item["version"]) in kept:
            extra.append("[[package]]\n" + block.strip() + "\n")
    return "\n".join([qualify(core, shared), *extra])


def verify(
    core: str, native: str, tree: list[tuple[int, str, str]], source: str
) -> int:
    """Check every active normal/build package and edge against core's release lock."""
    expected, actual = packages(core), packages(native)
    seen = set()
    ancestors: list[tuple[str, str]] = []
    for depth, name, version in tree:
        key = name, version
        if key not in expected:
            raise ValueError(f"{name} {version} is absent from core's Cargo.lock")
        reference = expected[key]
        package = actual[key]
        if package.get("source") != reference.get("source", source) or package.get(
            "checksum"
        ) != reference.get("checksum"):
            raise ValueError(f"{name} {version} differs in source or checksum")
        ancestors = ancestors[:depth]
        if len(ancestors) != depth:
            raise ValueError(f"invalid depth {depth} for {name} {version}")
        if ancestors:
            parent = expected[ancestors[-1]]
            dependencies = parent.get("dependencies", [])
            # Cargo abbreviates unambiguous edges (name or name and version).
            qualified = f"{name} {version}"
            if not any(
                dep in (name, qualified) or dep.startswith(qualified + " (")
                for dep in dependencies
            ):
                raise ValueError(f"{ancestors[-1]} -> {key} differs from core's lock")
        elif name not in ROOTS:
            raise ValueError(f"unexpected dependency root: {name}")
        ancestors.append(key)
        seen.add(key)
    if not set(ROOTS).issubset(name for name, _ in seen):
        raise ValueError("incomplete core dependency tree")
    return len(seen)


def pin(directory: Path, revision: str, *, repository: str = CORE) -> Path:
    """Resolve in a temporary crate and return the verified Cargo checkout root."""
    if re.fullmatch(r"[a-f0-9]{40}", revision):
        kind = "rev"
    elif re.match(r"v\d", revision):
        kind = "tag"
    else:
        kind = "branch"
    subprocess.run(["git", "check-ref-format", "refs/heads/" + revision], check=True)
    manifest = (directory / "Cargo.toml").read_text()
    pattern = rf'(git = "{re.escape(CORE)}", )(?:tag|branch|rev) = "[^"]*"'
    updated, count = re.subn(
        pattern,
        lambda _: f"git = {json.dumps(repository)}, {kind} = {json.dumps(revision)}",
        manifest,
    )
    if count != len(ROOTS) - 1:
        raise ValueError("unexpected number of sbmlsim-core Git dependencies")
    previous = (directory / "Cargo.lock").read_text()
    with tempfile.TemporaryDirectory(dir=directory) as temporary:
        stage = Path(temporary)
        (stage / "src").mkdir()
        (stage / "src/main.rs").touch()
        (stage / "Cargo.toml").write_text(updated)
        (stage / "Cargo.lock").write_text(previous)
        # Discover the exact Cargo checkout. Refresh a moving branch even when
        # its name in the manifest is unchanged.
        if kind == "branch":
            output(stage, "cargo", "update", "--package", "sbmlsim-engine")
        metadata = json.loads(
            output(stage, "cargo", "metadata", "--format-version", "1")
        )
        engine = next(p for p in metadata["packages"] if p["name"] == "sbmlsim-engine")
        source = engine["source"]
        commit = source.rsplit("#", 1)[1]
        core = output(
            Path(engine["manifest_path"]).parent, "git", "show", f"{commit}:Cargo.lock"
        )
        # The lock of the earlier revision is not resolved on its own: a
        # harness-only version can conflict with the new graph of the engine
        lock_file = stage / "Cargo.lock"
        lock_file.write_text(seed(core, lock_file.read_text()))
        # Cargo adds the harness and prunes the unused workspace packages.
        tree = dependency_tree(stage)
        lock = (stage / "Cargo.lock").read_text()
        checked = verify(core, lock, tree, source)
        print(
            f"{source}: verified {checked} runtime/build packages against core's Cargo.lock"
        )
        (stage / "Cargo.toml").replace(directory / "Cargo.toml")
        (stage / "Cargo.lock").replace(directory / "Cargo.lock")
        return Path(
            output(
                Path(engine["manifest_path"]).parent,
                "git",
                "rev-parse",
                "--show-toplevel",
            ).strip()
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", help="release tag, branch, or 40-character commit")
    pin(Path(__file__).resolve().parent, parser.parse_args().revision)

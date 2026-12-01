"""The Rust path is built on the release of sbmlsim-core whose bindings the Python path runs.

The native rule compares the Rust path with the Python path of the engine
core bit for bit, which holds for one build of the engine only: the tag the
crates are pinned to (`native/rust/Cargo.toml`, locked in `Cargo.lock`) must
be the version of sbmlsim-core in `uv.lock`, so a move of the lock which
leaves the pin behind fails here and not as a silent change of the check.
"""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

#: the crates of sbmlsim-core the Rust path depends on
CRATES = ("sbmlsim-abi", "sbmlsim-compiler", "sbmlsim-host")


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

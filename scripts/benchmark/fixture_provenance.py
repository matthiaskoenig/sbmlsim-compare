"""Verify the two official HU fixture comparisons and record their build inputs."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path


def record(directory: Path) -> None:
    """Write source and resolved-lock identities after all four path checks pass."""
    check = json.loads((directory / "check.json").read_text())
    rows = [
        r
        for r in check["rows"]
        if r["path"] in ("rust", "cpp") and r["against"] == r["engine"] + " python"
    ]
    expected = {
        (model, engine, path)
        for model in ("repressilator", "midazolam_repeated")
        for engine, path in (("core", "rust"), ("roadrunner", "cpp"))
    }
    if (
        not check["passed"]
        or check["compared"] != len(expected)
        or len(rows) != len(expected)
        or {(r["model"], r["engine"], r["path"]) for r in rows} != expected
        or any(
            r["outcome"] != "pass" or r["other_build"] or r["other_backend"]
            for r in rows
        )
    ):
        raise ValueError("The four matched native fixture comparisons did not pass")
    producer = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if producer != os.environ["GITHUB_SHA"]:
        raise ValueError("Fixture checkout differs from the workflow commit")
    locks = ("uv.lock", "native/rust/Cargo.lock")
    metadata = {
        k: os.environ[k]
        for k in ("GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "RUNNER_NAME")
    }
    evidence = {
        **metadata,
        "PRODUCER_SHA": producer,
        "input_locks": {
            path: hashlib.sha256(
                subprocess.check_output(["git", "show", f"{producer}:{path}"])
            ).hexdigest()
            for path in locks
        },
        "locks": {
            path: hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in locks
        },
    }
    (directory / "provenance.json").write_text(json.dumps(evidence, indent=2) + "\n")


if __name__ == "__main__":
    record(Path(sys.argv[1]))

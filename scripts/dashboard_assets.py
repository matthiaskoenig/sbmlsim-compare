"""Vendor the figure renderer of sbmlsim-core which the dashboard draws with.

    uv run python scripts/dashboard_assets.py            # the version of uv.lock
    uv run python scripts/dashboard_assets.py --check    # the vendored files are the ones of it

The dashboard (`docs/dashboard/`) draws every figure with the renderer of the
figures of sbmlsim-core, the modules `plot.mjs` (the renderer of `figure/1`,
`plot.wasm`) and `figure.mjs` (the interaction layer: legend toggles, the
selection of a curve, the read-out) of its package of npm, with the license
of sbmlsim-core and the notices of the third-party code `plot.wasm` contains
(`THIRD_PARTY.md`), which a copy of the module carries. They are downloaded
from the registry of npm at the version of sbmlsim-core in `uv.lock`, the
version whose chart builds and thins the figures of the published results,
the tarball checked against the integrity the registry gives it (the sha512
which npm and the provenance of the release record), and written into
`docs/dashboard/vendor/sbmlsim-core/` with `VERSION.json`, the version, the
integrity of the tarball and the sha256 of every vendored file, which the tests
compare (`tests/test_publish.py`). A move of sbmlsim-core in the lock is
followed by running the script; the files are never edited by hand.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import sys
import tarfile
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

#: the files of the package which are vendored, by their path in its tarball
FILES = {
    "package/plot.mjs": "plot.mjs",
    "package/figure.mjs": "figure.mjs",
    "package/runtime/plot.wasm": "plot.wasm",
    "package/LICENSE": "LICENSE",
    "package/runtime/THIRD_PARTY.md": "THIRD_PARTY.md",
}
REGISTRY = "https://registry.npmjs.org/sbmlsim-core"
TARGET = ROOT / "docs" / "dashboard" / "vendor" / "sbmlsim-core"


def locked_version(lock: Path = ROOT / "uv.lock") -> str:
    """Get the version of sbmlsim-core in the lock.

    Raises:
        ValueError: when the lock has no sbmlsim-core.
    """
    packages = tomllib.loads(lock.read_text(encoding="utf-8"))["package"]
    for package in packages:
        if package["name"] == "sbmlsim-core":
            return str(package["version"])
    raise ValueError(f"{lock} has no sbmlsim-core")


def _get(url: str) -> bytes:
    """Get the bytes of a URL of the registry."""
    request = urllib.request.Request(
        url, headers={"User-Agent": "sbmlsim-compare-dashboard-assets"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def vendored(version: str) -> tuple[dict[str, bytes], dict[str, object]]:
    """Get the vendored files of a version and the record of them.

    Raises:
        ValueError: if the tarball is not the one of the integrity of the
            registry or misses a file.
    """
    meta = json.loads(_get(f"{REGISTRY}/{version}"))
    integrity = meta["dist"]["integrity"]
    algorithm, digest = integrity.split("-", 1)
    if algorithm != "sha512":
        raise ValueError(f"the integrity of sbmlsim-core {version} is no sha512")
    tarball = _get(meta["dist"]["tarball"])
    if base64.b64encode(hashlib.sha512(tarball).digest()).decode() != digest:
        raise ValueError(f"the tarball of sbmlsim-core {version} is not the one of npm")
    files: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(tarball), mode="r:gz") as archive:
        for member, name in FILES.items():
            extracted = archive.extractfile(member)
            if extracted is None:
                raise ValueError(f"sbmlsim-core {version} has no {member}")
            files[name] = extracted.read()
    record = {
        "package": "sbmlsim-core",
        "version": version,
        "integrity": integrity,
        "files": {
            name: hashlib.sha256(data).hexdigest() for name, data in files.items()
        },
    }
    return files, record


def main() -> int:
    """Vendor or check the files, see the module."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="only compare")
    args = parser.parse_args()
    version = locked_version()
    files, record = vendored(version)
    if args.check:
        stale = [
            name
            for name, data in files.items()
            if not (TARGET / name).exists() or (TARGET / name).read_bytes() != data
        ]
        if stale:
            print(f"stale: {stale}; run scripts/dashboard_assets.py", file=sys.stderr)
            return 1
        return 0
    TARGET.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (TARGET / name).write_bytes(data)
    (TARGET / "VERSION.json").write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8"
    )
    print(f"sbmlsim-core {version} vendored into {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

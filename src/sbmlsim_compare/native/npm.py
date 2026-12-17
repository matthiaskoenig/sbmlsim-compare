"""The npm package of sbmlsim-core: its release from the registry of npm, checked and unpacked.

sbmlsim-core publishes one release to PyPI (the Python bindings) and to npm
(the JavaScript host with the engine, its math library and its compiler built
for WebAssembly) from one tag, so the WebAssembly paths of the native benchmark
(`sbmlsim_compare.native.wasm_path`) run the release of the bindings of the
Python path, and the dashboard draws its figures with the renderer of that
release (`scripts/dashboard_assets.py`).

A tarball is the one of the integrity the registry gives it (the sha512 which
npm and the provenance of the release record), and it is unpacked into a cache
directory per version, which a run reuses (`package_dir`).
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import shutil
import tarfile
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Final

#: the registry of the package
REGISTRY: Final = "https://registry.npmjs.org/sbmlsim-core"

#: the package
PACKAGE: Final = "sbmlsim-core"

#: the cache of the unpacked releases, one directory per version
CACHE: Final = Path.home() / ".cache" / "sbmlsim-compare" / "npm"

#: the file of a cached release which records its integrity
RECORD: Final = "integrity.json"


@dataclass(frozen=True)
class Release:
    """A release of the npm package.

    Attributes:
        version: its version.
        integrity: the integrity of its tarball (`sha512-<base64>`).
        tarball: the URL of the tarball.
    """

    version: str
    integrity: str
    tarball: str


def _get(url: str) -> bytes:
    """Get the bytes of a URL of the registry."""
    request = urllib.request.Request(url, headers={"User-Agent": "sbmlsim-compare"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def release(version: str) -> Release:
    """Get a release of the package from the registry.

    Raises:
        ValueError: when its integrity is no sha512.
    """
    meta = json.loads(_get(f"{REGISTRY}/{version}"))
    integrity = str(meta["dist"]["integrity"])
    if not integrity.startswith("sha512-"):
        raise ValueError(f"the integrity of {PACKAGE} {version} is no sha512")
    return Release(version, integrity, str(meta["dist"]["tarball"]))


def tarball(version: str) -> tuple[Release, bytes]:
    """Get the tarball of a release, checked against its integrity.

    Raises:
        ValueError: when the tarball is not the one of the integrity.
    """
    found = release(version)
    data = _get(found.tarball)
    digest = base64.b64encode(hashlib.sha512(data).digest()).decode()
    if f"sha512-{digest}" != found.integrity:
        raise ValueError(f"the tarball of {PACKAGE} {version} is not the one of npm")
    return found, data


def files(data: bytes, members: dict[str, str]) -> dict[str, bytes]:
    """Get files of a tarball by their path in it (`package/...`), named by `members`.

    Raises:
        ValueError: when the tarball misses one.
    """
    found: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member, name in members.items():
            extracted = archive.extractfile(member)
            if extracted is None:
                raise ValueError(f"the tarball of {PACKAGE} has no {member}")
            found[name] = extracted.read()
    return found


def package_dir(version: str, cache: Path | None = None) -> tuple[Path, str]:
    """Get the unpacked release of a version, downloaded and checked once into the cache.

    Args:
        version: the version, the one of the Python bindings of a run.
        cache: the cache of the releases, `CACHE` (or `SBMLSIM_COMPARE_NPM_CACHE`) without.

    Returns:
        The directory of the package (its `package.json`, modules and
        `runtime/`) and the integrity of its tarball.
    """
    root = cache or Path(os.environ.get("SBMLSIM_COMPARE_NPM_CACHE") or CACHE)
    target = root / PACKAGE / version
    record = target / RECORD
    if record.is_file():
        recorded = json.loads(record.read_text(encoding="utf-8"))
        if recorded.get("version") == version and (target / "package").is_dir():
            return target / "package", str(recorded["integrity"])
    found, data = tarball(version)
    root.mkdir(parents=True, exist_ok=True)
    # unpacked beside the target and moved into place, so a run which stops halfway leaves no
    # release behind which a later run takes for a complete one
    staging = Path(tempfile.mkdtemp(prefix=f"{PACKAGE}-{version}-", dir=root))
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            archive.extractall(staging, filter="data")
        (staging / RECORD).write_text(
            json.dumps({"version": version, "integrity": found.integrity}) + "\n",
            encoding="utf-8",
        )
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        staging.rename(target)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return target / "package", found.integrity

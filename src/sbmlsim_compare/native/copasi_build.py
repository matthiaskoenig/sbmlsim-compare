"""The source of a native build of COPASI: the sdist of the python-copasi it runs.

COPASI has no release of its source next to the wheel of python-copasi: a
tag of `copasi/COPASI` is not the thing the wheel was built from, and its
version is not a property of its source either (the CMake of COPASI takes
`COPASI_OVERRIDE_VERSION` and falls back to 4.12.65). The sdist of
python-copasi carries the complete `copasi_source` and `copasi-dependencies`
of the build, the generated `copasi/CopasiVersion.h` included, so a native
build which takes its source from the sdist of the installed version runs
one source with the Python path by construction rather than by inference,
and reports the version of the wheel without being told.

For the record, the `copasi/` tree of the sdist of 4.49.313 is the tree of
`copasi/COPASI` at `8f64c191cee5626e6588ff10dffb75c924615c71` (branch
`release/Version-4.49`), the generated `CopasiVersion.h` excepted, which the
repository does not carry; it is not on `develop`.
"""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

#: the release of a version of python-copasi, whose files the JSON API lists
PYPI: Final = "https://pypi.org/pypi/python-copasi/{version}/json"


@dataclass(frozen=True)
class Sdist:
    """The source distribution of a version of python-copasi.

    Attributes:
        version: the version of python-copasi.
        url: where the file is.
        sha256: its checksum, which the build checks before it unpacks it.
        filename: the name of the file.
    """

    version: str
    url: str
    sha256: str
    filename: str


def _get(url: str) -> str:
    """Get the text of a release from the JSON API of PyPI."""
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "sbmlsim-compare"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def sdist_of(version: str, get: Callable[[str], str] = _get) -> Sdist:
    """Get the source distribution of a version of python-copasi.

    Args:
        version: the version, e.g. `4.49.313`.
        get: how the text of a URL is read, the JSON API of PyPI by default.

    Returns:
        The source distribution of the version.

    Raises:
        ValueError: if the version has no source distribution or its file
            carries no sha256.
    """
    files = json.loads(get(PYPI.format(version=version))).get("urls") or []
    for file in files:
        if file.get("packagetype") != "sdist":
            continue
        sha256 = (file.get("digests") or {}).get("sha256")
        if not sha256:
            raise ValueError(
                f"The source distribution of python-copasi {version} carries no "
                f"sha256, which the build checks before it unpacks it."
            )
        return Sdist(
            version=version,
            url=str(file["url"]),
            sha256=str(sha256),
            filename=str(file["filename"]),
        )
    raise ValueError(
        f"python-copasi {version} has no source distribution on PyPI, which the "
        f"native build of COPASI takes its source from."
    )


def installed_version(
    version_of: Callable[[str], str] | None = None,
) -> str:
    """Get the version of the installed python-copasi, the one a build takes.

    Args:
        version_of: how the version of a distribution is read, the metadata
            of the environment by default.

    Returns:
        The version of python-copasi.

    Raises:
        ValueError: if python-copasi is not installed.
    """
    import importlib.metadata

    read = importlib.metadata.version if version_of is None else version_of
    try:
        return read("python-copasi")
    except importlib.metadata.PackageNotFoundError as error:
        raise ValueError(
            "python-copasi is not installed, so there is no version of COPASI to "
            "build natively: install the extra `copasi`."
        ) from error


def main(argv: list[str] | None = None) -> int:
    """Print the URL and the sha256 of the source distribution of a version.

    `native/copasi/build_copasi.sh` reads them from here, so the one place
    which knows where the source of a build comes from is this module.

    Args:
        argv: the version to look up.

    Returns:
        The exit code, 0 or 2 for a version which has no source distribution.
    """
    import sys

    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 1:
        print("usage: python -m sbmlsim_compare.native.copasi_build <version>")
        return 2
    try:
        sdist = sdist_of(arguments[0])
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 2
    print(sdist.url)
    print(sdist.sha256)
    print(sdist.filename)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

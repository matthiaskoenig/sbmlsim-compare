"""The commit of sys-bio/roadrunner the installed wheel of libroadrunner was built from.

A release of libroadrunner is a tag of sys-bio/roadrunner (`v2.12.0`), whose
commit the API of GitHub resolves. The wheels of the builds of `develop` are
releases of matthiaskoenig/roadrunner-wheels, one per version
(`v2.12.0.dev742`), whose text names the commit they were built from. The C++
path builds libroadrunner from that commit (`native/cpp/build_roadrunner.sh
-c <commit>`), so both paths of roadrunner run one build: the run asks
`python -m sbmlsim_compare native roadrunner-commit` for it.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from collections.abc import Callable
from typing import Final

from sbmlsim_compare import measurement as m

#: the releases of the wheels of the builds of libroadrunner
RELEASES: Final = "https://api.github.com/repos/matthiaskoenig/roadrunner-wheels/releases/tags/v{version}"

#: the tag of a release of libroadrunner in sys-bio/roadrunner, which the API
#: resolves to its commit whether the tag is annotated or not
TAG: Final = "https://api.github.com/repos/sys-bio/roadrunner/commits/v{version}"

#: the commit of sys-bio/roadrunner in the text of a release of the wheels
COMMIT: Final = re.compile(r"sys-bio/roadrunner/commit/([0-9a-f]{40})")

#: the commit the API of GitHub answers with
SHA: Final = re.compile(r"\A[0-9a-f]{40}\Z")


def _get(url: str) -> str:
    """Get the text of a release from the API of GitHub.

    A token in `GITHUB_TOKEN` is sent in a header, never on a command line.
    """
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "sbmlsim-compare",
        },
    )
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def is_development(version: str) -> bool:
    """Say whether a version is a build of `develop` and not a release.

    The builds of the index carry the run of the build as the development
    segment of their version (`2.12.0.dev790`), a release does not.

    Args:
        version: the version of libroadrunner.

    Returns:
        Whether the version is a development build.
    """
    return ".dev" in version


def commit_of(version: str | None = None, get: Callable[[str], str] = _get) -> str:
    """Get the commit of sys-bio/roadrunner a build of libroadrunner was built from.

    A release is resolved from its tag of sys-bio/roadrunner, a build of
    `develop` from the text of its release of the index of the wheels.

    Args:
        version: the version of the wheel, the installed libroadrunner without.
        get: gets the text of a url.

    Returns:
        The commit, 40 hexadecimal digits.

    Raises:
        ValueError: without libroadrunner, for a release whose tag names no
            commit, or for a build whose release names none.
    """
    version = version or m.version_of("libroadrunner")
    if version is None:
        raise ValueError("libroadrunner is not installed.")
    if is_development(version):
        release = json.loads(get(RELEASES.format(version=version)))
        found = COMMIT.search(str(release.get("body") or ""))
        if found is None:
            raise ValueError(f"The release of libroadrunner {version} names no commit.")
        return found.group(1)
    commit = json.loads(get(TAG.format(version=version)))
    sha = str(commit.get("sha") or "")
    if SHA.match(sha) is None:
        raise ValueError(f"The tag v{version} of sys-bio/roadrunner names no commit.")
    return sha

"""The commit of sys-bio/roadrunner the installed wheel of libroadrunner was built from.

The wheels of the builds of `develop` of libroadrunner are releases of
matthiaskoenig/roadrunner-wheels, one per version (`v2.12.0.dev742`), whose
text names the commit of sys-bio/roadrunner they were built from. The C++
path builds libroadrunner from that commit (`native/cpp/build_roadrunner.sh
-c <commit>`), so both paths of roadrunner run one build: the weekly run asks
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

#: the commit of sys-bio/roadrunner in the text of a release
COMMIT: Final = re.compile(r"sys-bio/roadrunner/commit/([0-9a-f]{40})")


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


def commit_of(version: str | None = None, get: Callable[[str], str] = _get) -> str:
    """Get the commit of sys-bio/roadrunner a build of libroadrunner was built from.

    Args:
        version: the version of the wheel, the installed libroadrunner without.
        get: gets the text of a url.

    Returns:
        The commit, 40 hexadecimal digits.

    Raises:
        ValueError: without libroadrunner, or for a release which names no
            commit.
    """
    version = version or m.version_of("libroadrunner")
    if version is None:
        raise ValueError("libroadrunner is not installed.")
    release = json.loads(get(RELEASES.format(version=version)))
    found = COMMIT.search(str(release.get("body") or ""))
    if found is None:
        raise ValueError(f"The release of libroadrunner {version} names no commit.")
    return found.group(1)

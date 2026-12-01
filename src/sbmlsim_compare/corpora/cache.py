"""The download and the cache of the files of a corpus.

A corpus is pinned to a version (a commit of its repository) and unpacked
once into `~/.cache/sbmlsim-compare/<corpus>/<version>` (`XDG_CACHE_HOME`
instead of `~/.cache` when it is set, `SBMLSIM_COMPARE_CACHE` instead of the
whole root). The environment variable of a corpus points at its files when
they live elsewhere, e.g. a checkout on a machine without a network. An
archive is unpacked into a staging directory next to its target and moved
into place, so an interrupted download never leaves a directory which looks
like a cached corpus.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path

logger = logging.getLogger(__name__)

#: the environment variable of the root of the cache
CACHE_VARIABLE = "SBMLSIM_COMPARE_CACHE"

#: the timeout of a download in seconds
TIMEOUT = 600.0


def cache_root() -> Path:
    """Get the directory the corpora are cached in."""
    override = os.environ.get(CACHE_VARIABLE)
    if override:
        return Path(override)
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return cache / "sbmlsim-compare"


def corpus_path(corpus: str, version: str, variable: str | None = None) -> Path:
    """Get the directory of a version of a corpus.

    Args:
        corpus: the name of the corpus.
        version: its pinned version.
        variable: the environment variable which points at its files instead.

    Returns:
        The directory of the variable when it is set, else the one in the cache.
    """
    if variable and os.environ.get(variable):
        return Path(os.environ[variable])
    return cache_root() / corpus / version


def download(url: str, target: Path) -> Path:
    """Download a file into a target, atomically.

    Raises:
        OSError: if the download fails.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Downloading %s", url)
    request = urllib.request.Request(url, headers={"User-Agent": "sbmlsim-compare"})
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                shutil.copyfileobj(response, handle)
        except BaseException:
            handle.close()
            temporary.unlink(missing_ok=True)
            raise
    os.replace(temporary, target)
    return target


def fetch_archive(
    url: str,
    target: Path,
    members: str = "",
    prepare: Callable[[Path], None] | None = None,
    keep: tuple[str, ...] = (),
) -> Path:
    """Download a zip archive of a repository and unpack a directory of it.

    The archive of a commit of GitHub has one top level directory, which is
    dropped; `members` selects the directory below it which is unpacked, e.g.
    `cases/semantic`, the whole archive without.

    Args:
        url: the archive.
        target: the directory the members are unpacked into.
        members: the directory of the archive which is unpacked.
        prepare: called with the staging directory after the unpacking and
            before it is moved into place, e.g. to convert files.
        keep: the files and directories of the archive which are unpacked,
            at their paths in it, every one without (after `members`).

    Returns:
        The target.
    """
    if target.is_dir():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}.", dir=target.parent))
    try:
        archive = download(url, staging / "archive.zip")
        prefix = members.strip("/")
        with zipfile.ZipFile(archive) as zf:
            for info in zf.infolist():
                parts = info.filename.split("/", 1)
                if len(parts) < 2 or not parts[1]:
                    continue
                inner = parts[1]
                if prefix and not (inner == prefix or inner.startswith(prefix + "/")):
                    continue
                relative = inner[len(prefix) :].lstrip("/") if prefix else inner
                if not relative or ".." in Path(relative).parts:
                    continue
                if keep and not any(
                    relative == k or relative.startswith(k.rstrip("/") + "/")
                    for k in keep
                ):
                    continue
                destination = staging / "content" / relative
                if info.is_dir():
                    destination.mkdir(parents=True, exist_ok=True)
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as source, destination.open("wb") as sink:
                    shutil.copyfileobj(source, sink)
        archive.unlink()
        content = staging / "content"
        content.mkdir(exist_ok=True)
        if prepare is not None:
            prepare(content)
        if not target.exists():
            os.replace(content, target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return target

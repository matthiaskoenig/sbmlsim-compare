r"""Copy the models of the complex-models corpus again from the public releases of their repositories.

    uv run --no-sync python scripts/refresh_complex_models.py [PROJECT ...] [--release PROJECT=TAG ...]

Every project of `corpora/complex-models` (all without a name) gets the files
its manifest `SOURCES.json` names from the newest release of its repository,
or from the release `--release` names, and its simulations are derived again
from the panels of the copied SBML with the installed sbmlsim
(`sbmlsim_compare.corpora.releases`). The manifest records the release, its
commit and the SHA-256 of every file. A new project is a directory with a
manifest of its `repository`, `license`, `license_file`, `files` (the name and
the `path` of every file in the release) and `variants`, which the script
completes.

A refresh changes the version of the corpus: the baselines of the complex
models are recorded again from the copied set, see `docs/corpora.md`.
"""

from __future__ import annotations

import argparse
import sys

from sbmlsim_compare.corpora import complex_models, releases


def main(argv: list[str] | None = None) -> int:
    """Refresh the projects and print the release of each."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("projects", nargs="*", help="the projects, all without")
    parser.add_argument(
        "--release",
        action="append",
        default=[],
        metavar="PROJECT=TAG",
        help="the release of a project, the newest one without",
    )
    args = parser.parse_args(argv)
    pinned = dict(item.split("=", 1) for item in args.release)
    every = [path.parent for path in complex_models.manifests()]
    names = args.projects or [directory.name for directory in every]
    unknown = sorted(set(names) - {directory.name for directory in every})
    unknown += sorted(set(pinned) - set(names))
    if unknown:
        parser.error(f"unknown projects: {', '.join(unknown)}")
    for directory in every:
        if directory.name not in names:
            continue
        manifest = releases.refresh(directory, pinned.get(directory.name))
        print(f"{directory.name}: {manifest['repository']} {manifest['release']}")
    print(f"version {complex_models.version()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

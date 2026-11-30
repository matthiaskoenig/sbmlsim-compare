"""The snapshots of the models of a run, shared with the workers of a pool as files."""

import hashlib
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def shared_payloads(sources: Sequence[str]) -> Generator[list[str]]:
    """Share immutable snapshots with local workers without repeated IPC copies.

    The caller keeps this context until submitted work has finished or its
    workers have stopped. The temporary directory is private to this process.
    Equal snapshots share one file, independently of integrator settings.

    Args:
        sources: the snapshots, e.g. the SBML of the models of a run.

    Yields:
        The path of the file of every snapshot, in the order of `sources`; the
        files are removed when the context exits, also after an error.
    """
    with TemporaryDirectory(prefix="sbmlsim_compare_models_") as directory:
        paths: list[str] = []
        written: set[str] = set()
        for source in sources:
            content = source.encode("utf-8")
            digest = hashlib.sha256(content).hexdigest()
            path = Path(directory) / f"{digest}.xml"
            if digest not in written:
                path.write_bytes(content)
                written.add(digest)
            paths.append(str(path))
        yield paths

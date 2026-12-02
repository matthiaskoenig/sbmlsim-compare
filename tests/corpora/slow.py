"""A model runner for the tests of the time limit of a pooled corpus run, which the workers import."""

import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sbmlsim_compare.corpora import spool_writer


def run(
    item: str, engines: Sequence[str], root: Path, spool: Path | None = None
) -> list[dict[str, Any]]:
    """Answer at once, sleep for a `slow` model, 2 s for a `wait*` one and end the worker for a `crash` model.

    A `hang-<engine>` model answers on the engines before that engine and hangs
    on it, a `crash-<engine>` model ends its worker on it; the measurements of
    the engines which finished go into the spool of the model.
    """
    if item == "slow":
        time.sleep(60)
    if item.startswith("wait"):
        time.sleep(2)
    if item == "crash":
        import os

        os._exit(1)
    finished = spool_writer(spool)
    documents: list[dict[str, Any]] = []
    for engine in engines:
        if item == f"hang-{engine}":
            time.sleep(60)
        if item == f"crash-{engine}":
            import os

            os._exit(1)
        documents.append({"model": item, "engine": {"name": engine}})
        finished(documents)
    return documents

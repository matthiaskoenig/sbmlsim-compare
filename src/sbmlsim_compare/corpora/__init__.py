"""The corpora: pinned collections of models which every engine simulates.

| corpus | version | what is run | reference |
| --- | --- | --- | --- |
| `sbml-testsuite` | the commit sbmlsim pins | the timecourse cases of the semantic suite | the expected results of a case |
| `petab-testsuite` | the commit sbmlsim pins | the cases of the models, PEtab v2 and v1 converted | the solution of a case |
| `petab-benchmark` | the commit sbmlsim pins | the problems of the benchmark collection | its simulations and the log-likelihood of AMICI |

A corpus (`Corpus`) is fetched into its cache once (`fetch`), lists its
models (`items`), runs one model on engines (`run_item`, the engine core
first so the others are compared with it) and names its smoke set, the few
models a pull request runs. `run` runs a corpus into a directory of
measurement JSON, in a pool of processes; `SMOKE` is the smoke set of every
corpus.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sbmlsim_compare import backends
from sbmlsim_compare import measurement as m

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Corpus:
    """A corpus of models.

    Attributes:
        name: the name of the corpus.
        version: its pinned version.
        fetch: gets the directory of the corpus, downloading it once.
        items: gets the models of the directory, a selection of ids or all.
        run_item: runs a model on engines into measurements.
        key: the id of a model.
        smoke: the ids of the smoke set.
    """

    name: str
    version: str
    fetch: Callable[[], Path]
    items: Callable[[Path, Sequence[str] | None], Iterable[Any]]
    run_item: Callable[[Any, Sequence[str], Path], list[dict[str, Any]]]
    key: Callable[[Any], str]
    smoke: tuple[str, ...]


def _sbml_testsuite() -> Corpus:
    from sbmlsim_compare.corpora import sbml_testsuite as s

    return Corpus(
        name=s.CORPUS,
        version=s.SUITE_COMMIT,
        fetch=s.fetch,
        items=lambda root, ids: s.cases(root, ids),
        run_item=lambda case, engines, root: s.run_engines(case, engines, root),
        key=lambda case: case.cid,
        smoke=("00001", "00026", "00102", "00952", "01160"),
    )


def _petab_testsuite() -> Corpus:
    from sbmlsim_compare.corpora import petab as p

    return Corpus(
        name=p.TESTSUITE,
        version=p.PETAB_SUITE_COMMIT,
        fetch=p.fetch_testsuite,
        items=lambda root, ids: p.testsuite_problems(root, ids),
        run_item=lambda problem, engines, root: p.run_engines(problem, engines),
        key=lambda problem: problem.pid,
        smoke=("sbml/0001", "sbml/0016"),
    )


def _petab_benchmark() -> Corpus:
    from sbmlsim_compare.corpora import petab as p

    return Corpus(
        name=p.BENCHMARK,
        version=p.BENCHMARK_COMMIT,
        fetch=p.fetch_benchmark,
        items=lambda root, ids: p.benchmark_problems(root, ids),
        run_item=lambda problem, engines, root: p.run_engines(problem, engines),
        key=lambda problem: problem.pid,
        smoke=("Boehm_JProteomeRes2014",),
    )


#: the corpora by their names
CORPORA: dict[str, Callable[[], Corpus]] = {
    "sbml-testsuite": _sbml_testsuite,
    "petab-testsuite": _petab_testsuite,
    "petab-benchmark": _petab_benchmark,
}


def corpus(name: str) -> Corpus:
    """Get a corpus by its name.

    Raises:
        ValueError: for an unknown corpus.
    """
    if name not in CORPORA:
        raise ValueError(
            f"Unknown corpus '{name}', the corpora are: {', '.join(CORPORA)}"
        )
    return CORPORA[name]()


def _run_one(
    name: str, item: Any, engines: Sequence[str], root: Path
) -> list[dict[str, Any]]:
    """Run one model of a corpus on engines, in a worker of the pool."""
    return corpus(name).run_item(item, engines, root)


def run(
    name: str,
    out: Path,
    engines: Sequence[str] | None = None,
    ids: Sequence[str] | None = None,
    smoke: bool = False,
    workers: int = 1,
    progress: Callable[[str, list[dict[str, Any]]], None] | None = None,
) -> list[Path]:
    """Run a corpus on engines into a directory of measurements.

    Args:
        name: the corpus.
        out: the directory of the measurements, see `measurement.file_of`.
        engines: the engines, every one which is installed without; an
            engine which is not installed is skipped with a warning.
        ids: the models, all of them without.
        smoke: run the smoke set of the corpus (with `ids` both).
        workers: the processes the models are run in, `1` in this process.
        progress: called with the id and the measurements of every model.

    Returns:
        The files written.
    """
    selected = corpus(name)
    chosen = []
    for engine in backends.resolve(engines):
        reason = backends.missing(engine)
        if reason is None:
            chosen.append(engine)
        else:
            logger.warning("The engine '%s' is not run: %s", engine, reason)
    root = selected.fetch()
    wanted = list(ids or [])
    if smoke:
        wanted.extend(selected.smoke)
    items = list(selected.items(root, wanted or None))
    written: list[Path] = []

    def keep(item: Any, documents: list[dict[str, Any]]) -> None:
        for document in documents:
            written.append(m.write(document, out))
        if progress is not None:
            progress(selected.key(item), documents)

    if workers <= 1 or len(items) <= 1:
        for item in items:
            keep(item, _run_one(name, item, chosen, root))
        return written

    from sbmlsim import parallel

    executor = parallel.pool(workers)
    futures = [executor.submit(_run_one, name, item, chosen, root) for item in items]
    try:
        for item, future in zip(items, futures, strict=True):
            keep(item, future.result())
    except BaseException:
        parallel.stop(executor)
        raise
    return written

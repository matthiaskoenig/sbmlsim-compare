"""The corpora: pinned collections of models which every engine simulates.

| corpus | version | what is run | reference |
| --- | --- | --- | --- |
| `sbml-testsuite` | the commit sbmlsim pins | the timecourse cases of the semantic suite | the expected results of a case |
| `petab-testsuite` | the commit sbmlsim pins | the cases of the models, PEtab v2 and v1 converted | the solution of a case |
| `petab-benchmark` | the commit sbmlsim pins | the problems of the benchmark collection | its simulations and the log-likelihood of AMICI |
| `biomodels` | the hash of the committed list of entries | the SED-ML time course of every usable curated entry | the engine core |
| `complex-models` | the hash of the manifests of the committed models | the models of the benchmark and the panels of every variant of the committed models of pkdb_models | the engine core |

A corpus (`Corpus`) is fetched into its cache once (`fetch`), lists its
models (`items`), runs one model on engines (`run_item`, the engine core
first so the others are compared with it, with the time courses of its
simulations recorded in the measurements on request) and names its smoke set, the few
models a pull request runs. `run` runs a corpus into a directory of
measurement JSON, in a pool of processes; `SMOKE` is the smoke set of every
corpus.
"""

from __future__ import annotations

import functools
import logging
import os
import pickle
import tempfile
import time
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sbmlsim_compare import backends
from sbmlsim_compare import measurement as m

logger = logging.getLogger(__name__)

#: the outcome of a model which did not answer within its time limit, or
#: whose worker ended
TIME_LIMIT = "time_limit"


@dataclass(frozen=True)
class Corpus:
    """A corpus of models.

    Attributes:
        name: the name of the corpus.
        version: its pinned version.
        fetch: gets the directory of the corpus, downloading it once.
        items: gets the models of the directory, a selection of ids or all.
        run_item: runs a model on engines into measurements, the fourth
            argument whether the measurements carry their time courses (a
            corpus without time courses, the PEtab suites, records none), the
            fifth called with the measurements of the engines which finished
            after every engine (`spool_writer`), or `None`.
        key: the id of a model.
        failed: the measurements of a model which did not answer, e.g.
            within its time limit, one per engine.
        smoke: the ids of the smoke set.
        ids: gets the ids of the models of a selection in the order of
            `items`, without downloading them, so a shard downloads only its
            own models; `None` for a corpus which is downloaded as a whole.
    """

    name: str
    version: str
    fetch: Callable[[], Path]
    items: Callable[[Path, Sequence[str] | None], Iterable[Any]]
    run_item: Callable[..., list[dict[str, Any]]]
    key: Callable[[Any], str]
    failed: Callable[[Any, Sequence[str], Path, str], list[dict[str, Any]]]
    smoke: tuple[str, ...]
    ids: Callable[[Sequence[str] | None], list[str]] | None = None


def _sbml_testsuite() -> Corpus:
    from sbmlsim_compare.corpora import sbml_testsuite as s

    return Corpus(
        name=s.CORPUS,
        version=s.SUITE_COMMIT,
        fetch=s.fetch,
        items=lambda root, ids: s.cases(root, ids),
        run_item=lambda case, engines, root, timecourses, finished=None: s.run_engines(
            case, engines, root, timecourses=timecourses, finished=finished
        ),
        key=lambda case: case.cid,
        failed=lambda case, engines, root, message: s.failed_documents(
            case, engines, root, message, TIME_LIMIT
        ),
        smoke=("00001", "00026", "00102", "00952", "01160"),
    )


def _petab_testsuite() -> Corpus:
    from sbmlsim_compare.corpora import petab as p

    return Corpus(
        name=p.TESTSUITE,
        version=p.PETAB_SUITE_COMMIT,
        fetch=p.fetch_testsuite,
        items=lambda root, ids: p.testsuite_problems(root, ids),
        run_item=lambda problem, engines, root, timecourses, finished=None: (
            p.run_engines(problem, engines, finished=finished)
        ),
        key=lambda problem: problem.pid,
        failed=lambda problem, engines, root, message: p.failed_documents(
            problem, engines, message, TIME_LIMIT
        ),
        smoke=("sbml/0001", "sbml/0016"),
    )


def _petab_benchmark() -> Corpus:
    from sbmlsim_compare.corpora import petab as p

    return Corpus(
        name=p.BENCHMARK,
        version=p.BENCHMARK_COMMIT,
        fetch=p.fetch_benchmark,
        items=lambda root, ids: p.benchmark_problems(root, ids),
        run_item=lambda problem, engines, root, timecourses, finished=None: (
            p.run_engines(problem, engines, finished=finished)
        ),
        key=lambda problem: problem.pid,
        failed=lambda problem, engines, root, message: p.failed_documents(
            problem, engines, message, TIME_LIMIT
        ),
        smoke=("Boehm_JProteomeRes2014",),
    )


def _biomodels() -> Corpus:
    from sbmlsim_compare.corpora import biomodels as b
    from sbmlsim_compare.corpora import timecourse as t

    version = b.version()
    return Corpus(
        name=b.CORPUS,
        version=version,
        fetch=b.fetch,
        items=lambda root, ids: b.entries(root, ids),
        run_item=lambda model, engines, root, timecourses, finished=None: t.run_engines(
            model,
            engines,
            b.CORPUS,
            version,
            timecourses=timecourses,
            finished=finished,
        ),
        key=lambda model: model.key,
        failed=lambda model, engines, root, message: t.failed_documents(
            model, engines, b.CORPUS, version, message, TIME_LIMIT
        ),
        smoke=b.SMOKE,
        ids=b.entry_ids,
    )


def _complex_models() -> Corpus:
    from sbmlsim_compare.corpora import complex_models as c
    from sbmlsim_compare.corpora import timecourse as t

    version = c.version()
    return Corpus(
        name=c.CORPUS,
        version=version,
        fetch=c.fetch,
        items=lambda root, ids: c.models(root, ids),
        run_item=lambda model, engines, root, timecourses, finished=None: t.run_engines(
            model,
            engines,
            c.CORPUS,
            version,
            timecourses=timecourses,
            finished=finished,
        ),
        key=lambda model: model.key,
        failed=lambda model, engines, root, message: t.failed_documents(
            model, engines, c.CORPUS, version, message, TIME_LIMIT
        ),
        smoke=c.SMOKE,
    )


#: the corpora by their names
CORPORA: dict[str, Callable[[], Corpus]] = {
    "sbml-testsuite": _sbml_testsuite,
    "petab-testsuite": _petab_testsuite,
    "petab-benchmark": _petab_benchmark,
    "biomodels": _biomodels,
    "complex-models": _complex_models,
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


def fetch(name: str) -> Path:
    """Download every model of a corpus into its cache, once, and get its directory.

    The jobs of a run restore the cache of one download instead of each
    downloading the corpus (BioModels limits the rate of its API).
    """
    selected = corpus(name)
    root = selected.fetch()
    for _ in selected.items(root, None):
        pass
    return root


def spool_writer(
    spool: Path | None,
) -> Callable[[Sequence[dict[str, Any]]], None]:
    """Get the function which keeps the measurements of the engines which finished in a spool.

    A worker of a pooled run writes the measurements of a model after every
    engine into its spool file, which replaces the one before, so a model
    which then hangs or ends its worker keeps the measurements of the engines
    which answered (`_run_pooled`). Without a spool the function does nothing.
    """

    def finished(documents: Sequence[dict[str, Any]]) -> None:
        if spool is None:
            return
        staging = spool.with_name(f".{spool.name}.{os.getpid()}")
        staging.write_bytes(pickle.dumps(list(documents)))
        staging.replace(spool)

    return finished


def _spooled(spool: Path | None) -> list[dict[str, Any]]:
    """Read the measurements of the engines which finished from a spool, none without one."""
    if spool is None or not spool.is_file():
        return []
    try:
        return list(pickle.loads(spool.read_bytes()))
    except Exception:  # a spool which cannot be read keeps nothing
        logger.warning("The spool %s cannot be read.", spool)
        return []


def _run_one(
    name: str,
    item: Any,
    engines: Sequence[str],
    root: Path,
    spool: Path | None = None,
    timecourses: bool = False,
) -> list[dict[str, Any]]:
    """Run one model of a corpus on engines, in a worker of the pool."""
    return corpus(name).run_item(item, engines, root, timecourses, spool_writer(spool))


def run(
    name: str,
    out: Path,
    engines: Sequence[str] | None = None,
    ids: Sequence[str] | None = None,
    smoke: bool = False,
    workers: int = 1,
    shard: tuple[int, int] | None = None,
    progress: Callable[[str, list[dict[str, Any]]], None] | None = None,
    timeout: float | None = None,
    timecourses: bool = False,
) -> list[Path]:
    """Run a corpus on engines into a directory of measurements.

    Args:
        name: the corpus.
        out: the directory of the measurements, see `measurement.file_of`.
        engines: the engines, every one which is installed without; an
            engine which is not installed is skipped with a warning.
        ids: the models, all of them without.
        smoke: run the smoke set of the corpus (with `ids` both).
        shard: `(k, n)`, the `k`-th of `n` shards of the models (1-based):
            every `n`-th model from the `k`-th on, in the order of the
            corpus, so a long run is split over jobs.
        workers: the processes the models are run in, `1` in this process.
        progress: called with the id and the measurements of every model.
        timeout: the seconds a model may take on its engines, `None` without
            a limit; with one the models run in a pool even for one worker,
            see `_run_pooled`.
        timecourses: record the time course of every simulation in its
            measurement, the output `timecourse`, which the published results
            of a run show (the SBML Test Suite, BioModels and the complex
            models; the PEtab suites have no time course).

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
    if shard is not None:
        k, n = shard
        if not 1 <= k <= n:
            raise ValueError(f"The shard {k}/{n} is none of the {n} shards.")
        if selected.ids is not None:
            # the ids of the shard first, so it downloads only its models
            items = list(selected.items(root, selected.ids(wanted or None)[k - 1 :: n]))
        else:
            items = list(selected.items(root, wanted or None))[k - 1 :: n]
    else:
        items = list(selected.items(root, wanted or None))
    written: list[Path] = []

    def keep(item: Any, documents: list[dict[str, Any]]) -> None:
        for document in documents:
            written.append(m.write(document, out))
        if progress is not None:
            progress(selected.key(item), documents)

    if timeout is None and (workers <= 1 or len(items) <= 1):
        for item in items:
            keep(item, _run_one(name, item, chosen, root, timecourses=timecourses))
        return written
    _run_pooled(
        selected,
        functools.partial(_run_one, name, timecourses=timecourses),
        items,
        chosen,
        root,
        max(1, workers),
        timeout,
        keep,
    )
    return written


def _run_pooled(
    selected: Corpus,
    function: Callable[[Any, Sequence[str], Path, Path | None], list[dict[str, Any]]],
    items: list[Any],
    engines: list[str],
    root: Path,
    workers: int,
    timeout: float | None,
    keep: Callable[[Any, list[dict[str, Any]]], None],
) -> None:
    """Run the models in a pool, each within its time limit.

    A model is submitted when a worker is free, so its time runs from its
    submission. A model which does not answer within its time limit is a
    failed measurement (`TIME_LIMIT`) of the engine it hung on and of the
    engines after it; the engines which answered before keep their
    measurements, which the worker writes into the spool of the model after
    every engine (`spool_writer`), so a hang of COPASI does not erase the
    measurements of the core and roadrunner. The pool is stopped and the
    models it was running besides are run again in a new one, once. When a
    worker ends (a crash of an engine, the memory of the process), every
    model of the pool fails at once and which one ended it is unknown, so
    every model the pool was running is run again alone, one after the other
    in a pool of its own: the model which ends its worker alone is the failed
    measurement of the engine it ended on, the others are measured. One hung
    or crashing model costs its own measurement and not the run.

    Args:
        selected: the corpus.
        function: runs a model on engines in a worker, the last argument the
            spool file of the model, picklable.
        items: the models.
        engines: the engines.
        root: the directory of the corpus.
        workers: the processes.
        timeout: the seconds a model may take, `None` without a limit.
        keep: called with every model and its measurements.
    """
    with tempfile.TemporaryDirectory(prefix="sbmlsim-compare-spool-") as directory:
        _run_spooled(
            selected,
            function,
            items,
            engines,
            root,
            workers,
            timeout,
            keep,
            Path(directory),
        )


def _run_spooled(
    selected: Corpus,
    function: Callable[[Any, Sequence[str], Path, Path | None], list[dict[str, Any]]],
    items: list[Any],
    engines: list[str],
    root: Path,
    workers: int,
    timeout: float | None,
    keep: Callable[[Any, list[dict[str, Any]]], None],
    spools: Path,
) -> None:
    """Run the models in a pool with the spool files of their engines in a directory, see `_run_pooled`."""
    from concurrent.futures import FIRST_COMPLETED, wait
    from concurrent.futures.process import BrokenProcessPool

    from sbmlsim import parallel

    #: a model by its position, whose spool file is named by it
    queue: deque[tuple[int, int]] = deque((index, 0) for index in range(len(items)))
    #: the models of a pool whose worker ended, each run again alone
    alone: deque[int] = deque()
    #: by its future: the model, its tries, the time of its submission and
    #: whether it runs alone
    running: dict[Any, tuple[int, int, float, bool]] = {}
    executor = parallel.pool(workers)

    def spool(index: int) -> Path:
        return spools / f"{index}.pickle"

    def submit(index: int) -> Any:
        spool(index).unlink(missing_ok=True)
        return executor.submit(function, items[index], engines, root, spool(index))

    def failed(index: int, message: str) -> None:
        item = items[index]
        answered = _spooled(spool(index))
        done = {d["engine"]["name"] for d in answered}
        remaining = [e for e in engines if e not in done]
        if answered and remaining:
            message = f"{message} on {remaining[0]}"
        keep(item, [*answered, *selected.failed(item, remaining, root, message[:300])])

    try:
        while queue or running or alone:
            try:
                if alone:
                    if not running:
                        index = alone[0]
                        running[submit(index)] = (index, 1, time.monotonic(), True)
                        alone.popleft()
                elif not any(solo for _, _, _, solo in running.values()):
                    while queue and len(running) < workers:
                        index, tries = queue[0]
                        running[submit(index)] = (index, tries, time.monotonic(), False)
                        queue.popleft()
            except BrokenProcessPool:
                # The rejected model is still queued. A broken executor settles
                # every accepted future, including successes ready before the crash.
                done, _ = wait(running)
                rejected = True
            else:
                done, _ = wait(running, timeout=1.0, return_when=FIRST_COMPLETED)
                rejected = False
            broken: list[tuple[int, bool, BaseException]] = []
            for future in done:
                index, _tries, _started, solo = running.pop(future)
                try:
                    keep(items[index], future.result())
                except Exception as err:  # the worker of the model ended
                    broken.append((index, solo, err))
            now = time.monotonic()
            expired = [
                future
                for future, (_index, _tries, started, _solo) in running.items()
                if timeout is not None and now - started > timeout
            ]
            for future in expired:
                index, _tries, _started, _solo = running.pop(future)
                message = (
                    f"the model did not answer within its time limit of {timeout:g} s"
                )
                logger.warning("'%s': %s", selected.key(items[index]), message)
                failed(index, message)
            if not (expired or broken or rejected):
                continue
            parallel.stop(executor)
            for index, solo, err in broken:
                if solo or (len(broken) == 1 and not running):
                    # alone in its pool, the model ended its worker
                    failed(
                        index,
                        f"the worker of the model ended: {type(err).__name__}: {err}",
                    )
                else:
                    alone.append(index)
            for index, tries, _started, _solo in running.values():
                if broken:
                    alone.append(index)
                elif tries == 0:
                    # the others of a pool stopped for a time limit run again
                    queue.appendleft((index, tries + 1))
                else:
                    failed(index, "the pool of the model was stopped twice")
            running.clear()
            executor = parallel.pool(workers)
    except BaseException:
        parallel.stop(executor)
        raise

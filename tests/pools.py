"""The pools of `sbmlsim.parallel` the simulator of the package takes.

The pools are sbmlsim's, kept per process and number of workers
(`sbmlsim.parallel.pool`); a test reads which of them a run took, and whether
they still run, through `Pools`, which records every pool the simulator takes,
so no test reads the private state of `sbmlsim.parallel`.
"""

from collections import OrderedDict
from collections.abc import Callable, Hashable
from concurrent.futures import ProcessPoolExecutor
from typing import cast

import pytest
from sbmlsim import parallel


def running(executor: ProcessPoolExecutor) -> bool:
    """Whether a pool takes tasks: it is neither broken nor shut down."""
    return not (executor._broken or executor._shutdown_thread)


class Pools:
    """The pools taken from `sbmlsim.parallel.pool` while it is recorded."""

    def __init__(self) -> None:
        """Record no pool yet."""
        self.taken: list[tuple[int, ProcessPoolExecutor]] = []

    def sizes(self) -> list[int]:
        """Get the numbers of workers of the taken pools which still run."""
        return sorted({n for n, executor in self.taken if running(executor)})

    def kept(self, n_workers: int) -> ProcessPoolExecutor | None:
        """Get the last taken pool of a number of workers which still runs."""
        for n, executor in reversed(self.taken):
            if n == n_workers:
                return executor if running(executor) else None
        return None


#: the pools of the running test, see `record`
POOLS = Pools()


def record(monkeypatch: pytest.MonkeyPatch) -> Pools:
    """Record the pools the runs of a test take into `POOLS`, emptied first."""
    POOLS.taken.clear()
    take = parallel.pool

    def recording(n_workers: int) -> ProcessPoolExecutor:
        executor = take(n_workers)
        POOLS.taken.append((n_workers, executor))
        return executor

    monkeypatch.setattr(parallel, "pool", recording)
    return POOLS


def fresh_worker_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give the workers which run in this process a cache of their own.

    `sbmlsim.parallel.worker_cache` keeps the models of the workers per
    process; a worker of a test which runs in the process of the test loads
    its models again into an empty cache, which is replaced when the test
    ends.
    """
    cache: OrderedDict[Hashable, object] = OrderedDict()

    def worker_cache[T](key: Hashable, factory: Callable[[], T]) -> T:
        if key not in cache:
            cache[key] = factory()
        return cast(T, cache[key])

    monkeypatch.setattr(parallel, "worker_cache", worker_cache)

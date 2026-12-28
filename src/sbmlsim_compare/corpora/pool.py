"""The process pool of a corpus run: worker processes which run one model each.

`start(n)` starts a pool the caller stops with `stop`, which terminates its
workers, so a model which hangs in an engine ends with its pool
(`sbmlsim_compare.corpora._run_pooled`).

The workers are never forked from the process of the run, which runs the
threads of the engines: the start method is the one set with
`multiprocessing.set_start_method`, else the default of the platform
(`forkserver` on linux, `spawn` on macOS and windows). A worker imports the
main module again, so a script which runs a corpus in a pool does it behind
the guard `if __name__ == "__main__":`.

A worker ends when the process which started its pool ends, also when that
one was killed, and ignores Ctrl-C, which belongs to the process of the user.
"""

from __future__ import annotations

import logging
import multiprocessing
import os
import signal
import sys
import threading
from concurrent.futures import ProcessPoolExecutor
from multiprocessing.connection import wait
from multiprocessing.context import BaseContext
from typing import cast

logger = logging.getLogger(__name__)

#: seconds `stop` waits for the pool to end its workers
STOP_TIMEOUT: float = 30.0


def context() -> BaseContext:
    """Get the multiprocessing context of a pool, which never forks by default.

    Returns:
        The context of the start method which was set, else of the default
        of the platform.
    """
    method = multiprocessing.get_start_method(allow_none=True)
    if method is None:
        # the first of the supported methods is the default of the platform
        method = multiprocessing.get_all_start_methods()[0]
    return multiprocessing.get_context(method)


def _end_with_the_parent() -> None:
    """End the worker when the process which started its pool ends.

    A worker waits for its next task on a queue which other workers keep
    open, so it does not notice a parent which was killed: a thread of the
    worker waits for the sentinel of its parent and ends the worker.
    """
    parent = multiprocessing.parent_process()
    if parent is None:
        return
    sentinel = parent.sentinel

    def watch() -> None:
        wait([sentinel])
        os._exit(1)

    threading.Thread(target=watch, name="corpus-parent", daemon=True).start()


def _initialize_worker() -> None:
    """Initialize a worker: it ends with its parent, SIGINT is ignored.

    SIGTERM is unblocked: a worker of `forkserver` has the signal mask of the
    thread which started the forkserver, and a worker with SIGTERM blocked
    would never end when `stop` terminates it.
    """
    _end_with_the_parent()
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    if sys.platform != "win32":
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGINT, signal.SIGTERM})


def start(workers: int) -> ProcessPoolExecutor:
    """Start a pool of worker processes.

    Args:
        workers: the number of worker processes.

    Returns:
        The pool, which the caller stops with `stop`.
    """
    logger.debug("Starting a pool of %s workers", workers)
    return ProcessPoolExecutor(
        max_workers=workers, mp_context=context(), initializer=_initialize_worker
    )


def stop(executor: ProcessPoolExecutor) -> None:
    """Stop a pool: the pending tasks are cancelled and the workers terminated.

    A pool whose workers still run, e.g. a model past its time limit, stops
    at once. The thread of the pool which manages its workers is the only one
    which waits for them, and `stop` waits for that thread, so the workers
    have ended when it returns.
    """
    processes = list((executor._processes or {}).values())
    # typeshed declares the thread as the object which wakes it up
    manager = cast(threading.Thread | None, executor._executor_manager_thread)
    executor.shutdown(wait=False, cancel_futures=True)
    for process in processes:
        process.terminate()
    if manager is not None:
        manager.join(timeout=STOP_TIMEOUT)
        if manager.is_alive():
            logger.warning(
                "The workers of a pool did not end within %s s.", STOP_TIMEOUT
            )

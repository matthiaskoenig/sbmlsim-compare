"""A decorator which logs the time a function takes."""

import functools
import logging
import os
import time
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)


def timeit[**P, R](function: Callable[P, R]) -> Callable[P, R]:
    """Log the time a call of a function takes, at `INFO`.

    A call with the keyword `log_time`, a dictionary, records the milliseconds
    in it under `log_name` (the name of the function in capitals by default)
    instead of logging them.

    Args:
        function: the function.

    Returns:
        The timed function.
    """
    label = getattr(function, "__name__", "function")

    @functools.wraps(function)
    def timed(*args: P.args, **kw: P.kwargs) -> R:
        ts = time.time()
        result = function(*args, **kw)
        te = time.time()
        log_time: Any = kw.get("log_time")
        if log_time is not None:
            name = kw.get("log_name", label.upper())
            log_time[name] = int((te - ts) * 1000)
        else:
            logger.info("%-20s  %8.4f [s]", f"{label} <{os.getpid()}>", te - ts)
        return result

    return timed

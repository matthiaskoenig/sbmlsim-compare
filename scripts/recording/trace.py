"""A trace of what libroadrunner answers a script, for the scripts which call it directly.

`traced(module)` runs a module as `python -m` runs it (`runpy`, as
`__main__`) with the methods of `roadrunner.RoadRunner` wrapped, and returns
every call in its order: `simulate` (its arguments, the selections and the
result, every `stride`-th row and the last one of at most `MAX_ROWS` rows, or
the first, the middle and the last row once a script made `FULL_CALLS` calls),
`oneStep` (its arguments, the time it returns and the state vector after it),
`steadyState`, `getReducedJacobian`, `getValue` and `__getitem__` (the
selection and the value), and the inputs `setValue`, `__setitem__`, the resets
and `Integrator.setValue`. A `simulate` and a `oneStep` carry the name and
every setting of the integrator they ran with (`integrator`) when these
differ from the ones of the call before which carries them. A call of a wrapped method inside another one (e.g.
the reads of roadrunner inside `simulate`) is not recorded.
"""

from __future__ import annotations

import contextlib
import functools
import runpy
import sys
import threading
from collections.abc import Callable, Generator
from typing import Any

import numpy as np

from recording.common import encode

#: the most rows kept of the result of a `simulate`
MAX_ROWS = 61

#: the calls of `simulate` of a script which keep `MAX_ROWS` rows, the later ones
#: keep their first, middle and last row
FULL_CALLS = 25


#: the seed of the random generator of roadrunner of a trace
RANDOM_SEED = 42


class _Depth(threading.local):
    """Whether a wrapped method runs right now."""

    def __init__(self) -> None:
        self.value = 0


def _rows(result: np.ndarray, limit: int) -> dict[str, Any]:
    """Get every `stride`-th row of a result and its last row."""
    n = len(result)
    if n == 0:
        return {"rows": [], "values": []}
    if limit == 1:
        rows = [n - 1]
    else:
        stride = max(1, -(-(n - 1) // (limit - 1)))
        rows = list(range(0, n, stride))
        if rows[-1] != n - 1:
            rows.append(n - 1)
    return {"n": n, "rows": rows, "values": encode(np.asarray(result)[rows])}


@contextlib.contextmanager
def tracing() -> Generator[list[dict[str, Any]]]:
    """Wrap the methods of roadrunner and collect their calls, see the module."""
    import roadrunner

    calls: list[dict[str, Any]] = []
    depth = _Depth()
    cls = roadrunner.RoadRunner
    originals = {
        name: cls.__dict__[name] for name in _RECORDERS if name in cls.__dict__
    }

    def wrap(name: str, method: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(method)
        def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
            if depth.value:
                return method(self, *args, **kwargs)
            depth.value += 1
            try:
                result = method(self, *args, **kwargs)
                entry = _RECORDERS[name](self, args, kwargs, result, calls)
            finally:
                depth.value -= 1
            calls.append({"call": name, **entry})
            return result

        return wrapper

    integrator_set: Callable[..., Any] = roadrunner.Integrator.setValue

    def set_value(self: Any, *args: Any, **kwargs: Any) -> Any:
        result = integrator_set(self, *args, **kwargs)
        if not depth.value:
            calls.append(
                {"call": "Integrator.setValue", "arguments": encode(list(args))}
            )
        return result

    for name, method in originals.items():
        setattr(cls, name, wrap(name, method))
    roadrunner.Integrator.setValue = set_value
    try:
        yield calls
    finally:
        for name, method in originals.items():
            setattr(cls, name, method)
        roadrunner.Integrator.setValue = integrator_set


def _integrator(r: Any, calls: list[dict[str, Any]]) -> dict[str, Any]:
    """Get the integrator of a model and its settings, when they changed.

    Returns:
        `{"integrator": ...}` with the name and every setting of the
        integrator, empty when they are the ones of the last call which
        recorded them.
    """
    integrator = r.integrator
    settings = {
        "name": integrator.getName(),
        **{key: encode(integrator.getValue(key)) for key in integrator.getSettings()},
    }
    last = next((c["integrator"] for c in reversed(calls) if "integrator" in c), None)
    return {} if settings == last else {"integrator": settings}


def _simulate(
    r: Any, args: tuple, kwargs: dict, result: Any, calls: list[dict[str, Any]]
) -> dict[str, Any]:
    """Record a `simulate`."""
    before = [c for c in calls if c["call"] == "simulate"]
    array = np.asarray(result)
    names = list(getattr(result, "colnames", []) or r.timeCourseSelections)
    last = next((c["columns"] for c in reversed(before) if c["columns"]), None)
    return {
        "arguments": encode(list(args)),
        "options": encode(kwargs),
        **_integrator(r, calls),
        "columns": None if names == last else names,
        **_rows(array, MAX_ROWS if len(before) < FULL_CALLS else 1),
    }


def _one_step(
    r: Any, args: tuple, kwargs: dict, result: Any, calls: list[dict[str, Any]]
) -> dict[str, Any]:
    """Record a `oneStep` with the state after it."""
    return {
        "arguments": encode(list(args)),
        "options": encode(kwargs),
        **_integrator(r, calls),
        "time": float(result),
        "state": encode(np.asarray(r.model.getStateVector())),
    }


def _value(
    r: Any, args: tuple, kwargs: dict, result: Any, calls: list[dict[str, Any]]
) -> dict[str, Any]:
    """Record a `getValue` or a `__getitem__`."""
    return {"selection": str(args[0]) if args else None, "value": encode(result)}


def _set_value(
    r: Any, args: tuple, kwargs: dict, result: Any, calls: list[dict[str, Any]]
) -> dict[str, Any]:
    """Record a `setValue` or a `__setitem__`, an input of the script."""
    return {"arguments": encode(list(args))}


def _reset(
    r: Any, args: tuple, kwargs: dict, result: Any, calls: list[dict[str, Any]]
) -> dict[str, Any]:
    """Record a reset of the model, an input of the script."""
    return {"arguments": encode(list(args))}


def _steady_state(
    r: Any, args: tuple, kwargs: dict, result: Any, calls: list[dict[str, Any]]
) -> dict[str, Any]:
    """Record a `steadyState` with the state it reached."""
    return {
        "value": encode(result),
        "state": encode(np.asarray(r.model.getStateVector())),
    }


def _jacobian(
    r: Any, args: tuple, kwargs: dict, result: Any, calls: list[dict[str, Any]]
) -> dict[str, Any]:
    """Record a `getReducedJacobian`."""
    array = np.asarray(result)
    return {
        "rows": list(getattr(result, "rownames", []) or []),
        "columns": list(getattr(result, "colnames", []) or []),
        "value": encode(array),
    }


_RECORDERS: dict[str, Callable[..., dict[str, Any]]] = {
    "simulate": _simulate,
    "oneStep": _one_step,
    "getValue": _value,
    "__getitem__": _value,
    "setValue": _set_value,
    "__setitem__": _set_value,
    "resetToOrigin": _reset,
    "resetAll": _reset,
    "reset": _reset,
    "steadyState": _steady_state,
    "getReducedJacobian": _jacobian,
}


def traced(module: str) -> list[dict[str, Any]]:
    """Run a module as its `__main__` and get the calls of roadrunner, see the module.

    The random generator of roadrunner, which the distributions of a model
    draw from (e.g. a random zonation pattern), is seeded with `RANDOM_SEED`
    before the module runs, so a trace is the same in every run; without it
    roadrunner seeds it from the clock.
    """
    import roadrunner

    roadrunner.Config.setValue(roadrunner.Config.RANDOM_SEED, RANDOM_SEED)
    argv = sys.argv
    sys.argv = [module]
    try:
        with tracing() as calls:
            runpy.run_module(module, run_name="__main__", alter_sys=True)
    finally:
        sys.argv = argv
    return calls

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
differ from the ones of the call before which carries them.

Every call is repeated on a stepper of sbmlsim-core per roadrunner instance
(`CoreMirror`, the reference of the core): a `simulate` has the same rows of
the stepper next to it (`core`), `oneStep` the state of the stepper, a read
its value, the call which makes a stepper its settings (`core_settings`), and
a call the stepper cannot repeat `core_error`. A call of a wrapped method inside another one (e.g.
the reads of roadrunner inside `simulate`) is not recorded.
"""

from __future__ import annotations

import contextlib
import functools
import runpy
import sys
import threading
from collections.abc import Callable, Generator
from typing import Any, ClassVar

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
def tracing(*, core: bool = True) -> Generator[list[dict[str, Any]]]:
    """Wrap the methods of roadrunner and collect their calls, see the module.

    Args:
        core: mirror every call on a stepper of sbmlsim-core, see `CoreMirror`.
    """
    import roadrunner

    calls: list[dict[str, Any]] = []
    depth = _Depth()
    mirrors: dict[int, tuple[Any, CoreMirror | None]] = {}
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
                if core:
                    _mirror(mirrors, self, name, args, kwargs, entry)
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


#: the settings of the integrator of roadrunner which the stepper takes by name
CORE_SETTINGS = (
    "relative_tolerance",
    "maximum_num_steps",
    "maximum_time_step",
    "minimum_time_step",
    "initial_time_step",
    "stiff",
    "maximum_bdf_order",
)


def core_settings(r: Any) -> dict[str, Any]:
    """Get the settings of a stepper from the integrator of a roadrunner instance.

    The settings `CORE_SETTINGS` by their names and the scalar absolute
    tolerance of roadrunner as `{"scalar": ...}`.
    """
    integrator = r.integrator
    names = set(integrator.getSettings())
    settings: dict[str, Any] = {
        key: integrator.getValue(key) for key in CORE_SETTINGS if key in names
    }
    settings["absolute_tolerance"] = {
        "scalar": float(integrator.getValue("absolute_tolerance"))
    }
    return settings


class CoreMirror:
    """A stepper of sbmlsim-core which repeats the calls of one roadrunner instance.

    The model is the SBML of the instance as loaded (`getSBML`), compiled by
    sbmlsim-core. A reset of roadrunner (`resetToOrigin`, `resetAll`, `reset`)
    is a new stepper of the model as loaded; `setValue` is `set_values` (one
    selection after the other, a compartment keeps the amounts, as
    roadrunner); a `simulate` from `start` to `end` over `points` is the
    state at `start` (`set_state`) and one `advance` per interval of its grid,
    the integrator started again for every interval, where roadrunner
    integrates the whole `simulate` in one run of CVODE; a `oneStep(t, dt)` is
    one `advance` from `t` to `t + dt`; `getValue` is `values`. A change of
    the settings of the integrator is a new stepper with the changes since
    the last reset and the state and time of the old one.
    """

    #: the models compiled, by the SHA-256 of their SBML
    _models: ClassVar[dict[str, Any]] = {}

    def __init__(self, r: Any) -> None:
        """Make the stepper of the model of a roadrunner instance as loaded."""
        import hashlib
        import importlib

        sbml = r.getSBML()
        key = hashlib.sha256(sbml.encode("utf-8")).hexdigest()
        model = self._models.get(key)
        if model is None:
            core = importlib.import_module("sbmlsim_core")
            compiled = core.compile_sbml(sbml)
            model = core.Runtime().load(compiled.wasm, compiled.description)
            self._models[key] = model
        self.model = model
        self.settings = core_settings(r)
        self.applied: list[tuple[str, float]] = []
        self.stepper = model.stepper(self.settings)

    def sync(self, r: Any) -> dict[str, Any]:
        """Take a change of the settings of the integrator of roadrunner."""
        settings = core_settings(r)
        if settings == self.settings:
            return {}
        old = self.stepper
        self.settings = settings
        self.stepper = self.model.stepper(settings)
        for key, value in self.applied:
            self.stepper.set_values({key: value})
        self.stepper.set_state(old.state, old.time)
        return {"core_settings": encode(settings)}

    def reset(self) -> None:
        """Start again from the model as loaded."""
        self.applied = []
        self.stepper = self.model.stepper(self.settings)

    def set_value(self, key: str, value: float) -> None:
        """Set a value by its selection."""
        self.stepper.set_values({key: float(value)})
        self.applied.append((key, float(value)))

    def simulate(self, start: float, end: float, points: int, columns: list[str]):
        """Get the rows of a `simulate` of roadrunner on the stepper."""
        stepper = self.stepper
        stepper.set_state(stepper.state, float(start))
        times = np.linspace(float(start), float(end), int(points))
        rows = [stepper.values(columns)]
        for t in times[1:]:
            stepper.advance(float(t))
            rows.append(stepper.values(columns))
        return np.asarray(rows)

    def one_step(self, t: float, dt: float) -> dict[str, Any]:
        """Advance as a `oneStep` of roadrunner and get the state."""
        stepper = self.stepper
        if stepper.time != t:
            stepper.set_state(stepper.state, float(t))
        stepper.advance(float(t) + float(dt))
        return {"state_ids": list(stepper.state_ids), "state": encode(stepper.state)}


def _simulate_grid(r: Any, args: tuple, kwargs: dict) -> tuple[float, float, int]:
    """Get the start, end and number of points of a `simulate` of roadrunner."""
    names = ("start", "end", "points", "selections", "steps")
    given = {**dict(zip(names, args, strict=False)), **kwargs}
    start = given.get("start")
    end = given.get("end")
    if start is None or end is None:
        raise ValueError("a simulate without start and end is not repeated")
    if given.get("steps") is not None:
        points = int(given["steps"]) + 1
    elif given.get("points") is not None:
        points = int(given["points"])
    else:
        raise ValueError("a simulate without points or steps is not repeated")
    return float(start), float(end), points


def _mirror(
    mirrors: dict[int, tuple[Any, CoreMirror | None]],
    r: Any,
    name: str,
    args: tuple,
    kwargs: dict,
    entry: dict[str, Any],
) -> None:
    """Repeat a call of roadrunner on the stepper of its instance, see `CoreMirror`."""
    held = mirrors.get(id(r))
    if held is None or held[0] is not r:
        try:
            made: CoreMirror | None = CoreMirror(r)
        except Exception as err:
            made = None
            entry["core_error"] = f"{type(err).__name__}: {err}"[:300]
        mirrors[id(r)] = (r, made)
        if made is None:
            return
        entry["core_settings"] = encode(made.settings)
        mirror = made
    elif held[1] is None:
        entry["core_error"] = "no stepper of the model, see the first call of it"
        return
    else:
        mirror = held[1]
    try:
        entry.update(mirror.sync(r))
        if name in ("resetToOrigin", "resetAll", "reset"):
            mirror.reset()
        elif name in ("setValue", "__setitem__"):
            mirror.set_value(str(args[0]), args[1])
        elif name == "simulate":
            start, end, points = _simulate_grid(r, args, kwargs)
            columns = list(r.timeCourseSelections)
            core = mirror.simulate(start, end, points, columns)
            rows = entry["rows"]
            entry["core"] = encode(core[rows]) if len(core) else []
        elif name == "oneStep":
            entry["core"] = mirror.one_step(float(args[0]), float(args[1]))
        elif name in ("getValue", "__getitem__"):
            entry["core"] = float(mirror.stepper.values([str(args[0])])[0])
        else:
            entry["core"] = None
    except Exception as err:
        entry["core_error"] = f"{type(err).__name__}: {err}"[:300]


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

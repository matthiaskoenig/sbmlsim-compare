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

Every call is repeated like for like on the engine core, per roadrunner
instance and twice (`CoreMirror`, `MIRRORS`): with the settings of roadrunner
(`core`, the reference of the core) and at the relative tolerance
`TIGHT_RELATIVE_TOLERANCE` with the absolute tolerances scaled alike
(`tight`, the tight reference). A `simulate` has the same rows of the core
next to it, integrated continuously as roadrunner does (`core_mode`), a
`oneStep` the state of an advance, a read its value; the call which makes a
mirror or changes its settings carries them (`core_settings`,
`tight_settings`, with the ids of the states of `per_state` and, when the
mirror is made, the compartment of every species), a `simulate` with
concentrations `[S]` among its columns the sizes of their compartments at
its rows (`core_volumes`, `tight_volumes`), and a call a mirror cannot repeat
its error (`core_error`, `tight_error`). After a failed `simulate` or
`oneStep` a mirror repeats nothing until the next reset (its state is not
the one of roadrunner), and every output call carries `<field>_error`.
"""

from __future__ import annotations

import contextlib
import functools
import json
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
    mirrors: dict[tuple[int, str], tuple[Any, CoreMirror | None]] = {}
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

#: the relative tolerance of the tight reference of a trace, at most
TIGHT_RELATIVE_TOLERANCE = 1e-12

#: the most steps of an advance of a mirror: roadrunner's `maximum_num_steps`
#: bounds the steps towards one output time, while one advance of a mirror
#: integrates continuously over every output time of a `simulate` up to its row
MIRROR_MAXIMUM_NUM_STEPS = 10_000_000


def state_tolerances(r: Any, state_ids: list[str]) -> list[float] | None:
    """Get the absolute tolerance of every state of a stepper as roadrunner has it.

    Roadrunner's vector of CVODE (`getAbsoluteToleranceVector`, in the order
    of `getStateVectorId`), by the ids of the states of the stepper; `None`
    when a state of the stepper is no state of roadrunner (e.g. `[S]` of a
    species which stores its concentration).
    """
    vector = [float(v) for v in r.integrator.getAbsoluteToleranceVector()]
    ids = [r.model.getStateVectorId(k) for k in range(len(vector))]
    by_id = dict(zip(ids, vector, strict=True))
    if not all(sid in by_id for sid in state_ids):
        return None
    return [by_id[sid] for sid in state_ids]


def core_settings(
    r: Any, state_ids: list[str] | None = None, *, tight: bool = False
) -> dict[str, Any]:
    """Get the settings of a stepper from the integrator of a roadrunner instance.

    The settings `CORE_SETTINGS` by their names (`maximum_num_steps`
    `MIRROR_MAXIMUM_NUM_STEPS`) and the absolute tolerance of
    every state as roadrunner integrates with it (`{"per_state": ...}`), the
    scalar absolute tolerance of roadrunner (`{"scalar": ...}`) where a state
    of the stepper is none of roadrunner. `tight` gives the settings of the
    tight reference: the relative tolerance `TIGHT_RELATIVE_TOLERANCE` (or the
    one of roadrunner where it is smaller) and the absolute tolerances scaled
    by the same factor.
    """
    integrator = r.integrator
    names = set(integrator.getSettings())
    settings: dict[str, Any] = {
        key: integrator.getValue(key) for key in CORE_SETTINGS if key in names
    }
    settings["maximum_num_steps"] = MIRROR_MAXIMUM_NUM_STEPS
    rtol = float(settings["relative_tolerance"])
    factor = 1.0
    if tight and rtol > TIGHT_RELATIVE_TOLERANCE:
        factor = TIGHT_RELATIVE_TOLERANCE / rtol
        settings["relative_tolerance"] = TIGHT_RELATIVE_TOLERANCE
    per_state = None if state_ids is None else state_tolerances(r, state_ids)
    if per_state is not None:
        settings["absolute_tolerance"] = {"per_state": [v * factor for v in per_state]}
    else:
        scalar = float(integrator.getValue("absolute_tolerance"))
        settings["absolute_tolerance"] = {"scalar": scalar * factor}
    return settings


class CoreMirror:
    """The engine core which repeats the calls of one roadrunner instance like for like.

    The model is the SBML of the instance as loaded (`getSBML`), compiled by
    sbmlsim-core, held by a stepper with the settings of the integrator of
    roadrunner (`core_settings`, the tight reference with `tight`). A reset of
    roadrunner (`resetToOrigin`, `resetAll`, `reset`) is a new stepper of the
    model as loaded; `setValue` is `set_values` (one selection after the
    other, a compartment keeps the amounts, as roadrunner); a `simulate` from
    `start` to `end`, one continuous run of CVODE in roadrunner, is one
    continuous integration of the core from the state at `start` to every
    output time (one `advance` of a copy of the stepper per output row kept,
    `continuous`), after which the stepper holds the state at `end`; a
    `oneStep(t, dt)` is one `advance` from `t` to `t + dt` (`step`, a chain of
    roadrunner without its reset integrates on in one run, the stepper starts
    again for every step); `getValue` is `values`. A change of the settings
    of roadrunner is a new stepper with the changes since the last reset and
    the state and time of the old one.
    """

    #: the models compiled, by the SHA-256 of their SBML
    _models: ClassVar[dict[str, Any]] = {}

    def __init__(self, r: Any, *, tight: bool = False) -> None:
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
        self.tight = tight
        probe = model.stepper({})
        self.state_ids: list[str] = list(probe.state_ids)
        self.settings = core_settings(r, self.state_ids, tight=tight)
        self.applied: list[tuple[str, float]] = []
        self.stepper = model.stepper(self.settings)
        self.species_compartments = _species_compartments(sbml)
        #: whether a call failed since the last reset, the state of the stepper
        #: is then not the one of roadrunner
        self.failed = False

    def recorded_settings(self, *, made: bool = False) -> dict[str, Any]:
        """Get the settings as recorded: with the ids of the states of `per_state`.

        The call which makes the mirror also records the compartment of every
        species (`species_compartments`), which the floor of a concentration
        reads.
        """
        recorded = {**self.settings, "state_ids": list(self.state_ids)}
        if made:
            recorded["species_compartments"] = dict(self.species_compartments)
        return encode(recorded)

    def sync(self, r: Any) -> dict[str, Any]:
        """Take a change of the settings of the integrator of roadrunner."""
        settings = core_settings(r, self.state_ids, tight=self.tight)
        if settings == self.settings:
            return {}
        old = self.stepper
        self.settings = settings
        self.stepper = self.model.stepper(settings)
        for key, value in self.applied:
            self.stepper.set_values({key: value})
        self.stepper.set_state(old.state, old.time)
        return {"settings": self.recorded_settings()}

    def reset(self) -> None:
        """Start again from the model as loaded."""
        self.applied = []
        self.failed = False
        self.stepper = self.model.stepper(self.settings)

    def set_value(self, key: str, value: float) -> None:
        """Set a value by its selection."""
        self.stepper.set_values({key: float(value)})
        self.applied.append((key, float(value)))

    def simulate(
        self, start: float, end: float, points: int, columns: list[str], rows: list[int]
    ) -> np.ndarray:
        """Get the rows kept of a `simulate` of roadrunner, integrated continuously.

        The columns of the result are `columns` followed by the sizes of the
        compartments of the concentrations among them (`volume_ids`).
        """
        columns = [*columns, *self.volume_ids(columns)]
        stepper = self.stepper
        stepper.set_state(stepper.state, float(start))
        times = np.linspace(float(start), float(end), int(points))
        values = []
        last = stepper
        for k in rows:
            if k == 0:
                values.append(stepper.values(columns))
                continue
            copy = stepper.copy()
            copy.advance(float(times[k]))
            values.append(copy.values(columns))
            last = copy
        at_end = bool(rows) and rows[-1] == len(times) - 1 and rows[-1] != 0
        if not at_end and len(times) > 1:
            last = stepper.copy()
            last.advance(float(times[-1]))
        self.stepper = last
        return np.asarray(values)

    def volume_ids(self, columns: list[str]) -> list[str]:
        """Get the compartments of the concentrations `[S]` among columns, sorted."""
        found = {
            self.species_compartments[c[1:-1]]
            for c in columns
            if c.startswith("[")
            and c.endswith("]")
            and c[1:-1] in self.species_compartments
        }
        return sorted(found)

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


#: the mirrors of a trace, by their field in a call: the core with the settings
#: of roadrunner and the tight reference
MIRRORS = {"core": False, "tight": True}


def _mirror(
    mirrors: dict[tuple[int, str], tuple[Any, CoreMirror | None]],
    r: Any,
    name: str,
    args: tuple,
    kwargs: dict,
    entry: dict[str, Any],
) -> None:
    """Repeat a call of roadrunner on the mirrors of its instance, see `CoreMirror`.

    Every mirror writes its value into the field of its name (`core`,
    `tight`), its settings when it is made or they change into
    `<name>_settings` and an error into `<name>_error`; a `simulate` and a
    `oneStep` note the mirroring (`core_mode`, `continuous` or `step`).
    """
    if name == "simulate":
        entry["core_mode"] = "continuous"
    elif name == "oneStep":
        entry["core_mode"] = "step"
    for field, tight in MIRRORS.items():
        _mirror_one(mirrors, field, tight, r, name, args, kwargs, entry)


def _mirror_one(
    mirrors: dict[tuple[int, str], tuple[Any, CoreMirror | None]],
    field: str,
    tight: bool,
    r: Any,
    name: str,
    args: tuple,
    kwargs: dict,
    entry: dict[str, Any],
) -> None:
    """Repeat a call of roadrunner on one mirror of its instance."""
    held = mirrors.get((id(r), field))
    if held is None or held[0] is not r:
        try:
            made: CoreMirror | None = CoreMirror(r, tight=tight)
        except Exception as err:
            made = None
            entry[f"{field}_error"] = f"{type(err).__name__}: {err}"[:300]
        mirrors[(id(r), field)] = (r, made)
        if made is None:
            return
        entry[f"{field}_settings"] = made.recorded_settings(made=True)
        mirror = made
    elif held[1] is None:
        entry[f"{field}_error"] = "no stepper of the model, see the first call of it"
        return
    else:
        mirror = held[1]
    if mirror.failed and name not in ("resetToOrigin", "resetAll", "reset"):
        if name in OUTPUTS:
            entry[f"{field}_error"] = (
                "unavailable: a call of the mirror failed since the last reset"
            )
        return
    try:
        changed = mirror.sync(r)
        if changed:
            entry[f"{field}_settings"] = changed["settings"]
        if name in ("resetToOrigin", "resetAll", "reset"):
            mirror.reset()
        elif name in ("setValue", "__setitem__"):
            mirror.set_value(str(args[0]), args[1])
        elif name == "simulate":
            start, end, points = _simulate_grid(r, args, kwargs)
            columns = list(r.timeCourseSelections)
            volumes = mirror.volume_ids(columns)
            values = mirror.simulate(start, end, points, columns, list(entry["rows"]))
            entry[field] = encode(values[:, : len(columns)])
            if volumes:
                entry[f"{field}_volumes"] = {
                    cid: encode(values[:, len(columns) + k])
                    for k, cid in enumerate(volumes)
                }
        elif name == "oneStep":
            entry[field] = mirror.one_step(float(args[0]), float(args[1]))
        elif name in ("getValue", "__getitem__"):
            entry[field] = float(mirror.stepper.values([str(args[0])])[0])
        else:
            entry[field] = None
    except Exception as err:
        entry[f"{field}_error"] = f"{type(err).__name__}: {err}"[:300]
        if name in ("simulate", "oneStep"):
            mirror.failed = True


#: the calls of roadrunner whose values the mirrors repeat
OUTPUTS = ("simulate", "oneStep", "getValue", "__getitem__")


def _species_compartments(sbml: str) -> dict[str, str]:
    """Get the compartment of every species of an SBML."""
    import libsbml

    model = libsbml.readSBMLFromString(sbml).getModel()
    return {s.getId(): s.getCompartment() for s in model.getListOfSpecies()}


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
        "state": encode(_state(r)),
    }


def _state(r: Any) -> np.ndarray:
    """Get the state of a roadrunner instance, in the order of its state vector."""
    n = r.model.getNumFloatingSpecies() + r.model.getNumRateRules()
    return np.asarray([r.getValue(r.model.getStateVectorId(k)) for k in range(n)])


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
        "state": encode(_state(r)),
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


#: the most bytes of the JSON of a piece of a trace (a quarter to a sixth of
#: it once compressed)
PIECE_BYTES = 6_000_000


def split_trace(calls: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Cut a trace into pieces of consecutive calls, `01`, `02`, ... in their order."""
    pieces: list[list[dict[str, Any]]] = [[]]
    size = 0
    for call in calls:
        n = len(json.dumps(call))
        if pieces[-1] and size + n > PIECE_BYTES:
            pieces.append([])
            size = 0
        pieces[-1].append(call)
        size += n
    return {f"{k + 1:02d}": piece for k, piece in enumerate(pieces)}


def merge_trace(pieces: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Join the pieces of `split_trace` in their order."""
    return [call for piece in pieces for call in piece]

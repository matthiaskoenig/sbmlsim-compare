"""The rule of a trace of the tissue models of pkdb_models (`texts.TRACE_RULE`).

A trace is the list of the calls of roadrunner of a script, in their order,
cut into pieces (`tpm/<script>/01.json.gz`, ...) which are one list; every
call which gives values is repeated on the engine core with the settings of
roadrunner (`core`) and as the tight reference at the relative tolerance
1e-12 (`tight`), or carries the error of a mirror (`core_error`,
`tight_error`). The current result (`current`, see `CURRENT_FORMAT`) is the
same list of calls on the core now, each with its `core` (or `core_error`)
and the settings it runs with (`core_settings`, when they are made or change).

The rule of a value of a call:

- the native rule against the recorded `core` while the installed
  sbmlsim-core is the one of the record and the core runs with the recorded
  `core_settings`;
- otherwise within max(2 x |core - tight| of the record, 2.7e-7 x the largest
  magnitude of its quantity, the floor of the value) of `tight`;
- a call with `core_error` and without `tight_error` is a known failure: a
  core which still fails is no finding, one which computes it now lies within
  max(2.7e-7 x the magnitude, the floor) of `tight`;
- a call with `core_error` and `tight_error` (the scripts of spt): a value
  computed now lies within max(10 x the relative tolerance of the run x the
  largest magnitude of the quantity in roadrunner, the floor) of roadrunner;
- any other call (roadrunner's value only, e.g. a `getReducedJacobian` of a
  script which mirrors none) has no reference the rule names and stays
  recorded for information.

The largest magnitude of a quantity is the largest absolute value of its
column over every recorded row of every call of the trace in the tight
reference (in roadrunner for the case of spt), of the value of any call
which is no `simulate` (`getValue`, `getReducedJacobian`, `oneStep`) the
absolute value itself, since its entries are no states. The floor is the absolute tolerance the record ran with
(`core_settings`): `per_state` of a state by `state_ids`; of a concentration
`[S]` the entry of `S` over the size of the compartment of `S`
(`species_compartments`) at that row (`tight_volumes`); the smallest entry
for any other column; the scalar `absolute_tolerance` of roadrunner's
`integrator` recorded last for a call without settings of a mirror. Settings
hold until a later call records them anew, across the pieces.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Final

import numpy as np

from sbmlsim_compare.records import rules as r

#: the format of the current result of a trace
CURRENT_FORMAT: Final = """\
{"provenance": {"versions": {"sbmlsim-core": "<the installed version>", ...}, ...},
 "data": [{"call": "<the call of roadrunner, as recorded>",
           "core": <the result of the core now: the rows of a simulate at the
                    recorded rows, a value> | null,
           "core_error": "<the error of the core>" (when it fails),
           "core_settings": {...} (when the settings are made or change),
           "core_volumes": {"<compartment>": [...]} (a simulate with [S])}, ...]}
"""


def _columns(call: Mapping[str, Any]) -> list[str] | None:
    """Get the columns a call names, `None` when it keeps the ones before."""
    columns = call.get("columns")
    return list(columns) if isinstance(columns, list) else None


def _per_state(settings: Mapping[str, Any] | None) -> tuple[dict[str, float], float]:
    """Get the absolute tolerance of every state of settings and their smallest one."""
    if not settings:
        return {}, 0.0
    atol = settings.get("absolute_tolerance")
    ids = list(settings.get("state_ids") or [])
    if isinstance(atol, Mapping) and "per_state" in atol:
        values = [float(v) for v in atol["per_state"]]
        return dict(zip(ids, values, strict=False)), min(values) if values else 0.0
    if isinstance(atol, Mapping) and "scalar" in atol:
        return {}, float(atol["scalar"])
    if isinstance(atol, int | float):
        return {}, float(atol)
    return {}, 0.0


def _floors(
    columns: Sequence[str],
    rows: int,
    settings: Mapping[str, Any] | None,
    volumes: Mapping[str, Any] | None,
    integrator: Mapping[str, Any] | None,
) -> np.ndarray:
    """Get the floor of every value of a call, a row per row, see the module."""
    states, smallest = _per_state(settings)
    if not settings:
        scalar = float((integrator or {}).get("absolute_tolerance") or 0.0)
        return np.full((rows, len(columns)), scalar)
    compartments = settings.get("species_compartments") or {}
    floors = np.full((rows, len(columns)), smallest)
    for k, column in enumerate(columns):
        if column in states:
            floors[:, k] = states[column]
        elif column.startswith("[") and column.endswith("]"):
            species = column[1:-1]
            compartment = compartments.get(species)
            size = (volumes or {}).get(compartment) if compartment else None
            if species in states and size is not None:
                floors[:, k] = states[species] / np.abs(r.decode(size))
    return floors


def magnitudes(calls: Sequence[Mapping[str, Any]], field: str) -> dict[str, float]:
    """Get the largest magnitude of every column over the trace in a field (`tight`, `values`)."""
    found: dict[str, float] = {}
    columns: list[str] = []
    for call in calls:
        if call.get("call") != "simulate":
            continue
        columns = _columns(call) or columns
        if call.get(field) is None:
            continue
        values = r.numeric(call[field])
        if values is None or values.ndim != 2:
            continue
        for k, column in enumerate(columns[: values.shape[1]]):
            column_max = float(np.nanmax(np.abs(values[:, k]), initial=0.0))
            found[column] = max(found.get(column, 0.0), column_max)
    return found


def evaluate(
    package: str,
    record: str,
    calls: Sequence[Mapping[str, Any]],
    current: Sequence[Mapping[str, Any]],
    *,
    same_core: bool,
    glibc: bool,
) -> list[r.Finding]:
    """Hold the current calls of a trace to the rule of the traces, see the module.

    Args:
        package: the package of the trace.
        record: the name of the trace (`tpm/<script>`).
        calls: the calls of the record, the pieces joined.
        current: the calls on the core now, see `CURRENT_FORMAT`.
        same_core: whether the installed sbmlsim-core is the one of the record.
        glibc: whether the C library is glibc.

    Returns:
        The findings, one per call beyond the rule.
    """
    findings: list[r.Finding] = []
    tight_max = magnitudes(calls, "tight")
    roadrunner_max = magnitudes(calls, "values")
    settings: Mapping[str, Any] | None = None
    current_settings: Mapping[str, Any] | None = None
    integrator: Mapping[str, Any] | None = None
    columns: list[str] = []
    if len(current) != len(calls):
        findings.append(
            r.Finding(
                package,
                record,
                "calls",
                len(current),
                len(calls),
                None,
                r.MISSING,
                message=f"{len(current)} calls on the core, {len(calls)} recorded",
            )
        )
    for index, call in enumerate(calls):
        settings = call.get("core_settings") or settings
        integrator = call.get("integrator") or integrator
        if call.get("call") == "simulate":
            columns = _columns(call) or columns
        now = current[index] if index < len(current) else None
        if now is not None:
            current_settings = now.get("core_settings") or current_settings
        name = str(call.get("call"))
        if name not in ("simulate", "getValue", "getReducedJacobian", "oneStep"):
            continue
        path = f"{index} {name}"
        if now is None:
            continue
        if now.get("call") not in (None, name):
            findings.append(
                r.Finding(
                    package,
                    record,
                    path,
                    now.get("call"),
                    name,
                    None,
                    r.MISSING,
                    message=f"the call is {now.get('call')}, recorded {name}",
                )
            )
            break
        found = _check_call(
            call,
            now,
            columns=columns if name == "simulate" else _call_columns(call),
            settings=settings,
            integrator=integrator,
            tight_max=tight_max,
            roadrunner_max=roadrunner_max,
            native=same_core and current_settings == settings,
            glibc=glibc,
        )
        if found is not None:
            term, value, reference, bound, count, message = found
            findings.append(
                r.Finding(
                    package, record, path, value, reference, bound, term, count, message
                )
            )
    return findings


def _call_columns(call: Mapping[str, Any]) -> list[str]:
    """Get the names of the values of a call which is no simulate."""
    if call.get("call") == "getValue":
        return [str(call.get("selection"))]
    return [str(c) for c in call.get("columns") or []]


def _check_call(
    call: Mapping[str, Any],
    now: Mapping[str, Any],
    *,
    columns: Sequence[str],
    settings: Mapping[str, Any] | None,
    integrator: Mapping[str, Any] | None,
    tight_max: Mapping[str, float],
    roadrunner_max: Mapping[str, float],
    native: bool,
    glibc: bool,
) -> tuple[str, Any, Any, float | None, int, str] | None:
    """Check the value of a call of the core now, see the module."""
    recorded_core = r.numeric(call.get("core"))
    tight = r.numeric(call.get("tight"))
    roadrunner = r.numeric(call.get("values", call.get("value")))
    value = r.numeric(now.get("core"))
    columns_of_states = call.get("call") == "simulate"
    spt = "core_error" in call and "tight_error" in call
    reference = tight if tight is not None else roadrunner
    if reference is None:
        return None
    rows = reference.shape[0] if reference.ndim == 2 else 1
    names = list(columns)[: reference.shape[-1]] if reference.ndim else list(columns)
    floors = _floors(names, rows, settings, call.get("tight_volumes"), integrator)
    floor: Any = (
        floors.reshape(reference.shape) if reference.ndim == 2 else floors.min()
    )

    def magnitude(maxima: Mapping[str, float], of: np.ndarray) -> Any:
        if not columns_of_states or of.ndim < 2:
            return np.abs(of)
        return np.asarray([maxima.get(c, 0.0) for c in names])

    if value is None:
        if recorded_core is not None:
            return (
                r.MISSING,
                None,
                None,
                None,
                1,
                f"the core fails now: {now.get('core_error') or 'no value'}",
            )
        return None  # a known failure, which still fails
    if recorded_core is not None and native:
        beyond = r.native(value, recorded_core, glibc)
        if beyond.any():
            return (r.NATIVE, None, None, 0.0, int(beyond.sum()), "the native rule")
        return None
    if recorded_core is not None and tight is not None:
        terms = {
            r.RECORDED: 2.0 * np.abs(recorded_core - tight),
            r.MAGNITUDE: r.AGREEMENT_RTOL * magnitude(tight_max, tight),
            r.FLOOR: floor,
        }
        found = r.bounded(value, tight, terms)
    elif tight is not None:
        terms = {
            r.MAGNITUDE: r.AGREEMENT_RTOL * magnitude(tight_max, tight),
            r.FLOOR: floor,
        }
        found = r.bounded(value, tight, terms)
    elif roadrunner is not None and spt:
        rtol = float((integrator or {}).get("relative_tolerance") or 0.0)
        terms = {
            r.SPT: 10.0 * rtol * magnitude(roadrunner_max, roadrunner),
            r.FLOOR: floor,
        }
        found = r.bounded(value, roadrunner, terms)
    else:
        return None  # no reference the rule names: recorded for information
    if found is None:
        return None
    count, v, ref, bound, term = found
    if term == "shape":
        return (r.MISSING, v, ref, None, count, f"the shape {v} is not {ref}")
    return (term, v, ref, bound, count, "")

"""The output of a simulation in a measurement: its columns and its rows, every double exactly.

A value is the shortest decimal which reads back as its double (the `repr`
of Python, `ryu` of serde_json and the formatting of nlohmann/json alike), and
a value which is not finite is its name (`NaN`, `Infinity`, `-Infinity`), so
the outputs of two paths are compared bit for bit after a round trip through
JSON. An output of the Python paths may carry the units its model states for
its columns (`units`, `units_of`), which the published results show; the
comparison of two outputs reads their columns and values only.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare.result import TIME

logger = logging.getLogger(__name__)

#: the unit sbmlsim-core writes for a kind which SBML does not have
INVALID_UNIT: Final[str] = "Invalid UnitKind"

#: the names of the values which are not finite
NOT_FINITE: Final[dict[str, float]] = {
    "NaN": math.nan,
    "Infinity": math.inf,
    "-Infinity": -math.inf,
}


def _value(value: float) -> float | str:
    """Get a value as the measurement writes it."""
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "Infinity" if value > 0 else "-Infinity"
    return value


def encode(
    columns: Sequence[str],
    values: np.ndarray,
    units: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Get the output of a simulation as a measurement writes it.

    Args:
        columns: the columns, `time` first.
        values: the rows, a value per column.
        units: the units of columns by name, see `units_of`; none without.

    Returns:
        The output, `columns` and `values`, and `units` of the columns which
        have one.
    """
    array = np.asarray(values, dtype=np.float64)
    output: dict[str, Any] = {
        "columns": [str(c) for c in columns],
        "values": [[_value(float(v)) for v in row] for row in array],
    }
    known = {str(c): str(units[c]) for c in columns if units and units.get(c)}
    if known:
        output["units"] = known
    return output


def units_of(sbml: str | Path, columns: Sequence[str]) -> dict[str, str]:
    """Get the units an SBML model states for columns, as sbmlsim-core reads them.

    The units of the description of the model sbmlsim-core compiles
    (`model/2`): `time` the time unit of the model, `S` the amount and `[S]`
    the concentration of a species, a parameter or a compartment its unit; a
    column whose unit the model does not state or states with a kind SBML
    does not have, and every column of a model sbmlsim-core does not compile,
    has none, which costs only the units of the
    axes of a figure, so the refusal is logged as a warning with its type and
    message and not raised.

    Args:
        sbml: the SBML file or its text.
        columns: the columns, e.g. the selections of a simulation.

    Returns:
        The units by column, of the columns which have one.
    """
    from sbmlsim_compare import sbml as sbml_text
    from sbmlsim_compare.simulator.plans import planning_model

    path = sbml if isinstance(sbml, Path) else None
    name = str(path) if path is not None else "an SBML text"
    try:
        text = sbml_text.read_sbml_file(path) if path is not None else str(sbml)
        flat, _ = sbml_text.flat(text, name, path)
        description = planning_model(flat, name).description
    except Exception as err:  # a model without readable units shows none
        logger.warning(
            "No units of %s, sbmlsim-core cannot read them: %s: %s",
            name,
            type(err).__name__,
            err,
        )
        return {}
    stated = {TIME: description.get("time_unit"), **(description.get("units") or {})}
    return {
        c: str(stated[c])
        for c in columns
        if stated.get(c) and INVALID_UNIT not in str(stated[c])
    }


def decode(output: Mapping[str, Any]) -> tuple[tuple[str, ...], np.ndarray]:
    """Get the columns and the values of an output of a measurement.

    Returns:
        The columns and the values, an array of float64 of a row per output
        time and a column per selection.
    """
    columns = tuple(str(c) for c in output["columns"])
    rows = output["values"]
    for row in rows:
        if len(row) != len(columns):
            raise ValueError(
                f"A row of an output has {len(row)} values for {len(columns)} columns."
            )
    try:
        values = np.array(
            [[_read(v) for v in row] for row in rows], dtype=np.float64
        ).reshape(len(rows), len(columns))
    except (KeyError, TypeError) as err:
        raise ValueError(f"An output has a value which is no number: {err}") from None
    return columns, values


def _read(value: Any) -> float:
    """Get a value of an output: a number, or a value which is not finite by its name.

    Raises:
        KeyError: for a text which names no value.
        TypeError: for anything else which is no number, e.g. `null` or `true`.
    """
    if isinstance(value, str):
        return NOT_FINITE[value]
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(repr(value))
    return float(value)

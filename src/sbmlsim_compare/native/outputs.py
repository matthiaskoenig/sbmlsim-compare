"""The output of a simulation in a measurement: its columns and its rows, every double exactly.

A value is the shortest decimal which reads back as its double (the `repr`
of Python, `ryu` of serde_json and the formatting of nlohmann/json alike), and
a value which is not finite is its name (`NaN`, `Infinity`, `-Infinity`), so
the outputs of two paths are compared bit for bit after a round trip through
JSON.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any, Final

import numpy as np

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


def encode(columns: Sequence[str], values: np.ndarray) -> dict[str, Any]:
    """Get the output of a simulation as a measurement writes it.

    Args:
        columns: the columns, `time` first.
        values: the rows, a value per column.

    Returns:
        The output, `columns` and `values`.
    """
    array = np.asarray(values, dtype=np.float64)
    return {
        "columns": [str(c) for c in columns],
        "values": [[_value(float(v)) for v in row] for row in array],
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

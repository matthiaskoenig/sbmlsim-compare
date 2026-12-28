"""The output of a plan, the same for the executor of every engine.

The columns of an output (`output_columns`), the time of its rows
(`output_time`) and the error of a presimulation which reaches no steady
state (`SteadyStateError`), which every executor raises.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from sbmlsim_compare.model.symbols import ModelSymbols
from sbmlsim_compare.simulator.plan import Plan

__all__ = ["SteadyStateError", "output_columns", "output_time"]


class SteadyStateError(RuntimeError):
    """A presimulation did not reach a steady state."""


def output_columns(selections: Sequence[str]) -> list[str]:
    """Get the columns of the output of a plan, the time of the simulation first.

    A model may have an entity named `time` as well, which a later column
    `time` is (case 01820); else a later column `time` is the time of the
    simulation again, see `output_time`. Every executor shares it.

    Args:
        selections: the selections of the output.

    Returns:
        The columns, `time` added as the first one if it is not.
    """
    columns = list(selections)
    if not columns or columns[0] != "time":
        columns = ["time", *columns]
    return columns


def output_time(
    values: np.ndarray, columns: Sequence[str], plan: Plan, symbols: ModelSymbols
) -> np.ndarray:
    """Give the columns of the time of an output the time of the simulation.

    The first column is shifted by `plan.time_shift`. A later column `time`
    is a copy of it, the time of the row: an engine reads it in its own time,
    which is the local time of a segment or misses the shift, and the state
    after a change is no row of the engine. A later column `time` of a model
    with an entity named `time` is the value of that entity. Every executor
    shares it.

    Args:
        values: the output, a column per entry of `columns`; changed in place.
        columns: the columns, see `output_columns`.
        plan: the plan.
        symbols: the symbols of the model.

    Returns:
        The output.
    """
    if plan.time_shift != 0.0:
        values[:, 0] += plan.time_shift
    entity = (
        "time" in symbols.parameters
        or "time" in symbols.compartments
        or "time" in symbols.species
    )
    if not entity:
        for k, column in enumerate(columns[1:], start=1):
            if column == "time":
                values[:, k] = values[:, 0]
    return values

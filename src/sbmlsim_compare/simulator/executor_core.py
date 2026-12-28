"""The executor of sbmlsim-core runs a plan on a model of the package-core.

A plan is one request of the contract `simulation/1` (`request_of`) which one
call of the engine simulates: the engine initializes the model with the values
of the request, reaches the steady state of a presimulation, integrates from
the start in the segments between the changes, fires the events of the model
and answers with the table of the selections. The executor therefore holds no
loop over the segments and no semantics of its own: it is the Python bindings
of sbmlsim-core and nothing around them, which is what the comparison
measures. The table becomes a `TimecourseResult` with `output_columns` and
`output_time` of the executors.

The semantics are the ones of the plan, which every other executor
reproduces on its engine: the values before the initialization, which the
initial assignments see, the pre-equilibration of a steady state, the changes
(the values of a change set at once, a compartment which keeps the
concentrations of its species, the events a change triggers fired with it)
and the output of the steps of the integrator or of the given times, with two
rows at the time of a change after the start, the state before the change and
the state after it. A steady state after the end of a simulation is the field
`steady_state_after` of the same request, its row the last of the output at
the time `inf`.

A simulation which fails raises the error of its cause and not one of the
bindings (`failed`): a simulation the engine does not support is an
`UnsupportedModelError`, a presimulation which reaches no steady state a
`SteadyStateError`, and every other failure of the engine a `RuntimeError`
with its message.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Final

import sbmlsim_core

from sbmlsim_compare.engine import UnsupportedModelError
from sbmlsim_compare.model.model_core import CoreSBMLModel
from sbmlsim_compare.result import TimecourseResult
from sbmlsim_compare.simulator.output import (
    SteadyStateError,
    output_columns,
    output_time,
)
from sbmlsim_compare.simulator.plan import Assignment, OutputMode, Plan

#: the flag of an integration which reached no steady state
STEADY_STATE_FLAG: Final[int] = -1004


def request_of(
    plan: Plan,
    model: CoreSBMLModel,
    selections: Sequence[str],
    settings: dict[str, object] | None = None,
) -> dict[str, Any]:
    """Get the request of the contract `simulation/1` of a plan.

    The request carries the whole simulation, since the engine holds no state
    of its own: the interval, the values before the initialization, the steady
    state before the start, the changes at their times, the output and the
    settings of the integrator.

    Args:
        plan: the plan, compiled against the model.
        model: the model, which gives the settings of the integrator.
        selections: the columns of the result, `time` is added as the first
            column if it is missing.
        settings: the settings of the request, `model.request_settings()` by
            default.

    Returns:
        The request, a dictionary of the fields of the contract.
    """
    steady = plan.steady_state
    after = plan.steady_state_output
    return {
        "contract": sbmlsim_core.SIMULATION_CONTRACT,
        "start": plan.start,
        "end": plan.end,
        "output": (
            {"times": list(plan.times)}
            if plan.output is OutputMode.TIMES
            else "integrator_steps"
        ),
        "preinit": _values(plan.preinit),
        "changes": [
            {"time": event.time, "values": _values(event.assignments)}
            for event in plan.events
        ],
        "steady_state": None
        if steady is None
        else {
            "preinit": _values(steady.preinit),
            "absolute_tolerance": steady.absolute_tolerance,
            "relative_tolerance": steady.relative_tolerance,
            "max_time": steady.max_time,
        },
        "steady_state_after": None
        if after is None
        else {
            # a model whose math reads the time continues at the clock of the
            # model, every other one is integrated in local time
            "from": plan.end if plan.symbols.time_dependent else 0.0,
            "absolute_tolerance": after.absolute_tolerance,
            "relative_tolerance": after.relative_tolerance,
            "max_time": after.max_time,
        },
        "selections": output_columns(selections),
        "settings": model.request_settings() if settings is None else settings,
    }


def _values(assignments: Sequence[Assignment]) -> list[list[Any]]:
    """Get assignments as the `(id, value)` pairs of the contract, in their order."""
    return [[a.target, a.value] for a in assignments]


def execute(
    plan: Plan, model: CoreSBMLModel, selections: Sequence[str]
) -> TimecourseResult:
    """Run a plan on a model of the package-core.

    Args:
        plan: the plan, compiled against the model.
        model: the model.
        selections: the columns of the result, `time` is added as the first
            column if it is missing.

    Returns:
        The result, with the time shifted by `plan.time_shift`.

    Raises:
        UnsupportedModelError: for a simulation the engine does not support.
        SteadyStateError: if a presimulation does not reach a steady state.
        RuntimeError: if the engine fails to simulate the request, with its
            message, e.g. an integration which fails, see `failed`.
    """
    columns = output_columns(selections)
    request = request_of(plan, model, columns)
    try:
        output = model.instance().simulate(request)
    except sbmlsim_core.SimulationError as err:
        raise failed(err, model.label) from err
    # the time is shifted in the array the bindings own, which `output.values`
    # gives out again by every access: the output is read once here
    values = output_time(output.values, columns, plan, model.symbols)
    return TimecourseResult(columns=tuple(columns), values=values)


def failed(err: Exception, label: str) -> Exception:
    """Get the error of a simulation of the engine as the error of an executor.

    Args:
        err: the `SimulationError` of the engine, whose `flag` is the one of
            the integration which failed.
        label: the name of the model which was simulated.

    Returns:
        The error to raise: an `UnsupportedModelError` for a simulation the
        engine does not support, a `SteadyStateError` for a presimulation
        which found no steady state and a `RuntimeError` for every other
        failure, also for a request the engine refuses and for an internal
        error of the engine, which says so.
    """
    model = f"the model '{label}'"
    if isinstance(err, sbmlsim_core.UnsupportedError):
        return UnsupportedModelError(
            f"The engine 'core' does not simulate {model}: {err}"
        )
    if isinstance(err, sbmlsim_core.InternalError):
        return RuntimeError(
            f"The engine 'core' failed internally on {model}, see the bindings of "
            f"sbmlsim-core: {err}"
        )
    text = f"The engine 'core' failed to simulate {model}: {err}"
    if (
        isinstance(err, sbmlsim_core.IntegrationError)
        and getattr(err, "flag", None) == STEADY_STATE_FLAG
    ):
        return SteadyStateError(text)
    return RuntimeError(text)

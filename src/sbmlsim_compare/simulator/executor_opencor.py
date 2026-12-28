"""The executor of OpenCOR runs a plan on a model of OpenCOR.

libOpenCOR integrates a uniform time course: from an initial time, with the
values of every variable of the model at equidistant output times, the
initial values of the states and the values of the constants set by changes
of its SED-ML, see `sbmlsim_compare.model.model_opencor`. The executor runs a
plan with the semantics of the executors of COPASI and AMICI, the segments of
`sbmlsim_compare.simulator.segments.simulate_segments`, on runs of libOpenCOR
(`_Course`):

1. The model is initialized with the pre-initialization values, see
   `OpencorSBMLModel.initialize`.
2. A presimulation integrates from the time 0 over horizons which grow by a
   factor of ten until the rates of change vanish, see
   `sbmlsim_compare.simulator.segments.steady_state`.
3. The segments between the changes are integrated in absolute time, every
   one from the state the one before it ended in: a run of libOpenCOR starts
   from the states and the constants the model holds. A change after the
   start has two rows at its time, the state before and the state after it.
4. The output times of a segment are cut into runs of equidistant times
   (`uniform_runs`), each one run of libOpenCOR from the last time of the run
   before it, since libOpenCOR outputs equidistant times only: the grid of a
   time course is one run per segment, and a time which is off the grid, e.g.
   the time of a change, starts a run of its own. Every run restarts CVODE.
5. The steps of the integrator (`OutputMode.INTEGRATOR`), which libOpenCOR
   does not expose, are a grid of `STEPS` equidistant intervals per segment.

A model with events is refused when it is loaded, so the executor fires no
event; a steady state after the end continues from the state at the end.

Known differences to roadrunner:

- libOpenCOR has one absolute tolerance for every state, a species in
  concentration in its concentration, and CVODE restarts at every change and
  at every time off the grid of a segment.
- libOpenCOR compiles the code of a model for the host CPU, contracting a
  multiplication and an addition into a fused multiply-add where the CPU has
  one, which the package cannot change, see docs/engines.md.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from sbmlsim_compare.model.model_opencor import OpencorSBMLModel
from sbmlsim_compare.result import TimecourseResult
from sbmlsim_compare.simulator.output import output_columns, output_time
from sbmlsim_compare.simulator.plan import Plan, SteadyStatePlan, preinit_targets
from sbmlsim_compare.simulator.segments import simulate_segments
from sbmlsim_compare.simulator.segments import steady_state as integrate_to_steady_state

#: the intervals of the grid which stands for the steps of the integrator in
#: a segment, see the module
STEPS = 100

#: the largest distance of a time from the equidistant grid of a run of
#: libOpenCOR in units of the interval of the grid, see `uniform_runs`
GRID_RTOL = 1e-9

#: the largest distance in units in the last place of the times, see `uniform_runs`
GRID_ULPS = 8.0


def uniform_runs(start: float, times: np.ndarray) -> list[tuple[float, int]]:
    """Cut output times into runs of equidistant times, one run of libOpenCOR each.

    A run continues from the last time of the run before it, the first one
    from the start, and takes as many of the following times as lie on its
    grid, the interval of its first time, within `GRID_RTOL` of the interval
    or `GRID_ULPS` units in the last place of the times.

    Args:
        start: the time the first run starts at.
        times: the output times, sorted, distinct, after the start.

    Returns:
        The end of every run and its intervals.
    """
    runs: list[tuple[float, int]] = []
    point = float(start)
    i, n = 0, int(times.size)
    # The common case is a single uniform run. Check exactly the same
    # per-point limits as the scalar splitter, including its initial step.
    if n >= 32:
        step = float(times[0]) - point
        rest = times[1:].astype(float, copy=False)
        wanted = point + np.arange(2, n + 1, dtype=float) * step
        tolerance = np.maximum(
            GRID_RTOL * step,
            GRID_ULPS * np.spacing(np.maximum(abs(point), np.abs(rest))),
        )
        if np.all(np.abs(rest - wanted) <= tolerance):
            return [(float(times[-1]), n)]
    while i < n:
        step = float(times[i]) - point
        j = i
        while j + 1 < n:
            wanted = point + (j + 2 - i) * step
            tolerance = max(
                GRID_RTOL * step,
                GRID_ULPS
                * float(np.spacing(max(abs(point), abs(float(times[j + 1]))))),
            )
            if abs(float(times[j + 1]) - wanted) > tolerance:
                break
            j += 1
        runs.append((float(times[j]), j - i + 1))
        point = float(times[j])
        i = j + 1
    return runs


class _Course:
    """The integrations of a model of OpenCOR, runs of libOpenCOR, see the module."""

    def __init__(self, model: OpencorSBMLModel, columns: Sequence[str]) -> None:
        """Get the integrations of a model with the output of columns."""
        self.model = model
        self.columns = list(columns)
        # the first column is the time of the simulation, a later column
        # `time` the entity of the name or the time again, see `output_time`
        self.readers = [None, *model.readers(self.columns[1:])]

    def _rows(self, values: np.ndarray, times: np.ndarray) -> np.ndarray:
        """Get the columns of the output of the values of every variable, a row per time."""
        rows = np.empty((values.shape[0], len(self.columns)))
        for k, reader in enumerate(self.readers):
            rows[:, k] = times if reader is None else reader(values)
        return rows

    def times(self, start: float, times: np.ndarray, end: float) -> np.ndarray:
        """Integrate from `start` with output at times, the last one the stop."""
        blocks: list[np.ndarray] = []
        point = float(start)
        for stop, steps in uniform_runs(start, times):
            values = self.model.integrate(point, stop, steps)
            blocks.append(values if not blocks else values[1:])
            point = stop
        if not blocks:
            return self._rows(
                self.model.current()[np.newaxis, :], np.array([float(start)])
            )
        values = blocks[0] if len(blocks) == 1 else np.concatenate(blocks, axis=0)
        return self._rows(values, np.concatenate([[float(start)], times]))

    def steps(self, start: float, end: float) -> np.ndarray:
        """Integrate from `start` to `end` on a grid of `STEPS` intervals for the steps."""
        return self.times(start, np.linspace(start, end, STEPS + 1)[1:], end)

    def event_at_the_end(
        self, start: float, end: float, tolerance: float
    ) -> np.ndarray | None:
        """Get the state after an event at the end, none: a model of OpenCOR has no events."""
        return None

    def horizon(self, start: float, end: float) -> None:
        """Integrate from `start` to `end` without output."""
        self.model.integrate(start, end, 1)

    def rates(self, states: Sequence[str]) -> np.ndarray:
        """Get the current rates of change of states, the species in amounts."""
        return self.model.rates(states)

    def steady_state(self, plan: SteadyStatePlan, start: float) -> float:
        """Integrate the model from a time until its rates of change vanish."""
        return integrate_to_steady_state(self.model, self, plan, start)


def execute(
    plan: Plan, model: OpencorSBMLModel, selections: Sequence[str]
) -> TimecourseResult:
    """Run a plan on a model of OpenCOR.

    The contract of `sbmlsim_compare.simulator.executor.execute`: the output
    has two rows at the time of a change after the start, the state before
    the change and the state after it, see the module.

    Args:
        plan: the plan, compiled against the model.
        model: the model.
        selections: the columns of the result, `time` is added as the first
            column if it is missing.

    Returns:
        The result, with the time shifted by `plan.time_shift`.

    Raises:
        SteadyStateError: if the presimulation does not reach a steady state.
        RuntimeError: if libOpenCOR fails to integrate, with its message.
        NotImplementedError: for a plan OpenCOR does not simulate, see
            `check_supported`.
    """
    check_supported(plan, model)
    columns = output_columns(selections)
    course = _Course(model, columns)
    model.initialize(preinit_targets(plan))
    try:
        if plan.steady_state is not None:
            course.steady_state(plan.steady_state, 0.0)
        else:
            model.start_at(plan.start)
        values = simulate_segments(plan, model, model.values, columns, course)
    finally:
        model.simulated()
    values = output_time(values, columns, plan, model.symbols)
    return TimecourseResult(columns=tuple(columns), values=values)


def check_supported(plan: Plan, model: OpencorSBMLModel) -> None:
    """Refuse a plan which OpenCOR does not simulate, none: every plan of a model it loads.

    A model OpenCOR does not simulate, one with events, is refused when it
    is loaded, and a value which is not finite when it is set (a change of
    libOpenCOR takes a finite number), see
    `sbmlsim_compare.model.model_opencor`.
    """

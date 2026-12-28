"""A simulation compiled against a model: the plan the executor of an engine runs.

sbmlsim-core compiles a simulation against a model: every time in the time
unit of the model and every quantity in the unit of its target, the kind of
every target, the changes merged into one event per time and the output
times, see `sbmlsim_compare.simulator.plans`; `Plan.from_dict` reads its
plans `plan/1`. A `Plan` holds numbers, strings and the symbols of the model,
so the executor of every engine runs the same numbers and a difference
between two engines is a difference of their integrators.

A value of a plan the planner writes as a formula is refused by the
executors: the simulations of this package set numbers.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from sbmlsim_compare.model.symbols import ModelSymbols, TargetKind

TIME_RTOL = 1e-9
"""Output times closer than `TIME_RTOL` times the time scale are one output time."""


def time_tolerance(start: float, end: float) -> float:
    """Get the resolution of the time of a simulation.

    Two times which differ by less are one time
    and a time at the time of a change is that time.

    Args:
        start: The start of the simulation in the time of the plan.
        end: The end of the simulation in the time of the plan.

    Returns:
        `TIME_RTOL * max(abs(start), abs(end), end - start)`.
    """
    return TIME_RTOL * max(abs(start), abs(end), end - start)


@dataclass(frozen=True)
class Assignment:
    """The value of one target, a number in the unit of its target in the model.

    Attributes:
        target: the target, `S`, `[S]` or the id of a parameter or compartment.
        kind: the kind of the target.
        value: the value.
    """

    target: str
    kind: TargetKind
    value: float


@dataclass(frozen=True)
class PlanEvent:
    """The assignments at one time.

    Attributes:
        time: the time in the time unit of the model.
        assignments: the assignments, evaluated together and then applied.
    """

    time: float
    assignments: tuple[Assignment, ...]


class OutputMode(StrEnum):
    """The output of a simulation."""

    #: the steps of the integrator
    INTEGRATOR = "integrator"
    #: exact output times
    TIMES = "times"


@dataclass(frozen=True)
class SteadyStatePlan:
    """A pre-equilibration of a plan, see `sbmlsim_compare.simulation.SteadyState`.

    Attributes:
        preinit: the pre-initialization assignments of the steady state.
        absolute_tolerance: absolute tolerance of the rates of change.
        relative_tolerance: relative tolerance of the rates of change.
        max_time: the longest pre-equilibration, in the time unit of the
            model.
    """

    preinit: tuple[Assignment, ...]
    absolute_tolerance: float
    relative_tolerance: float
    max_time: float


@dataclass(frozen=True)
class Plan:
    """A simulation compiled against a model, see the module.

    Attributes:
        start: start of the simulation, in the time unit of the model.
        end: end of the simulation.
        preinit: the assignments before the initialization, values only.
        events: the assignments at times in `[start, end]`, sorted by time.
        steady_state: the pre-equilibration, `None` without one.
        output: the output of the simulation.
        times: the output times of `OutputMode.TIMES`, empty otherwise.
        steady_state_output: the steady state after the end of the simulation,
            the output at the time `inf`, `None` without one.
        time_shift: added to the time of the result.
        symbols: the symbols of the model the plan was compiled against.
    """

    start: float
    end: float
    preinit: tuple[Assignment, ...]
    events: tuple[PlanEvent, ...]
    steady_state: SteadyStatePlan | None
    output: OutputMode
    times: tuple[float, ...]
    time_shift: float
    symbols: ModelSymbols = field(repr=False, compare=False)
    steady_state_output: SteadyStatePlan | None = None

    def __post_init__(self) -> None:
        """Reject a steady state after the end which carries a pre-initialization.

        The steady state after the end continues from the state the timecourse
        ended in, so no executor applies a pre-initialization of it: it is the
        criterion and the horizon alone, the field `steady_state_after` of a
        request of the engine. Nothing builds one with assignments, and one
        which carried them would be dropped without a word, so it is refused
        here (#629).

        Raises:
            ValueError: if `steady_state_output` carries assignments.
        """
        if self.steady_state_output is not None and self.steady_state_output.preinit:
            raise ValueError(
                "The steady state after the end of a simulation carries the "
                f"pre-initialization {list(self.steady_state_output.preinit)}, "
                "which no executor applies: it continues from the state the "
                "timecourse ended in."
            )

    @classmethod
    def from_dict(
        cls,
        d: Mapping[str, Any],
        symbols: ModelSymbols,
    ) -> Plan:
        """Get the plan of a plan of the contract `plan/1` of sbmlsim-core.

        The plan of one simulation on one model, as `sbmlsim_core.scan.compile_plans`
        gives it (the field `plan` of every one of its entries), see
        `sbmlsim_compare.simulator.plans`: its numbers are the numbers of JSON, `None`
        for `NaN` and `"inf"` and `"-inf"` for the infinities, which are read
        back as the doubles they are.

        Args:
            d: the plan.
            symbols: the symbols of the model, which `check_model` compares.

        Returns:
            The plan.

        Raises:
            ValueError: for a plan which is none of `plan/1`.
        """

        def assignments(items: Sequence[Mapping[str, Any]]) -> tuple[Assignment, ...]:
            return tuple(_assignment(item) for item in items)

        def steady(item: Mapping[str, Any] | None) -> SteadyStatePlan | None:
            if item is None:
                return None
            return SteadyStatePlan(
                preinit=assignments(item["preinit"]),
                absolute_tolerance=number(item["absolute_tolerance"]),
                relative_tolerance=number(item["relative_tolerance"]),
                max_time=number(item["max_time"]),
            )

        return cls(
            start=number(d["start"]),
            end=number(d["end"]),
            preinit=assignments(d["preinit"]),
            events=tuple(
                PlanEvent(number(e["time"]), assignments(e["assignments"]))
                for e in d["events"]
            ),
            steady_state=steady(d["steady_state"]),
            output=OutputMode(d["output"]),
            times=tuple(number(t) for t in d["times"]),
            time_shift=number(d["time_shift"]),
            symbols=symbols,
            steady_state_output=steady(d["steady_state_output"]),
        )

    def check_model(self, symbols: ModelSymbols) -> None:
        """Reject the execution of the plan on a model of other symbols.

        Args:
            symbols: the symbols of the model which runs the plan.

        Raises:
            ValueError: if the plan was compiled for other symbols.
        """
        if self.symbols != symbols:
            raise ValueError(
                "The plan was compiled for different model symbols; "
                "compile the simulation against the model being executed."
            )

    @property
    def assigned(self) -> frozenset[str]:
        """Get the targets the plan assigns, before the initialization, in the steady state or at a time."""
        assignments = [*self.preinit]
        if self.steady_state is not None:
            assignments += self.steady_state.preinit
        for event in self.events:
            assignments += event.assignments
        return frozenset(a.target for a in assignments)

    @property
    def change_times(self) -> tuple[float, ...]:
        """Get the times of the changes after the start, sorted.

        A change at the start is the initial condition of the simulation and
        no change of its output; a change at the end is one.
        """
        return tuple(event.time for event in self.change_events)

    @property
    def change_events(self) -> tuple[PlanEvent, ...]:
        """Get the events of the changes after the start, sorted.

        The events of `change_times`.
        """
        return tuple(event for event in self.events if event.time > self.start)


def number(value: Any) -> float:
    """Get a number of `plan/1`.

    A number, `None` for `NaN` (as `plan/1` writes it), `"NaN"` (as a request
    writes it, which `plan/1` reads as well), `"inf"` or `"-inf"`.

    Raises:
        ValueError: for a text which is no such number.
    """
    if value is None:
        return float("nan")
    if isinstance(value, str):
        if value not in ("inf", "-inf", "NaN"):
            raise ValueError(f"{value!r} is no number of a plan.")
        return float(value)
    return float(value)


def _assignment(item: Mapping[str, Any]) -> Assignment:
    """Get an assignment of `plan/1`, of a `value`.

    Raises:
        ValueError: for an assignment of a formula, which no simulation of
            this package states: its simulations set numbers.
    """
    if "formula" in item:
        raise ValueError(
            f"The plan sets '{item['target']}' with the formula "
            f"'{item['formula']}'; the simulations of the comparison set numbers."
        )
    return Assignment(item["target"], TargetKind(item["kind"]), number(item["value"]))


def preinit_targets(plan: Plan) -> Sequence[Assignment]:
    """Get the pre-initialization assignments of a plan and of its steady state."""
    if plan.steady_state is None:
        return plan.preinit
    return plan.preinit + plan.steady_state.preinit

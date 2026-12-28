"""The simulation every engine runs: one time course of a model.

A `Simulation` is the definition of one time course in the units of the
model: its interval, the values set before the initialization of the model
(`preinit_changes`), the changes at times of the interval (`Change`), a
pre-equilibration before the start (`SteadyState`) and its output, the steps
of the integrator, exact `times` or an equidistant grid of `steps`. Every
time is a number in the time unit of the model and every value a number in
the unit of its target, so a simulation needs no unit registry: a target is
named like a selection, `S` the amount of a species, `[S]` its concentration
and the id of a parameter or a compartment itself.

The planner of sbmlsim-core compiles a simulation against a model
(`sbmlsim_core.scan.compile_plans`), which reads it as the simulation of a
request `scan/1`, see `Simulation.to_dict` and
`sbmlsim_compare.simulator.plans`; the plan it answers with is what the
executor of every engine runs.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

__all__ = ["Change", "Simulation", "SteadyState"]


@dataclass(frozen=True)
class Change:
    """Values which are set at times of a simulation.

    Attributes:
        times: the times of the change in `[start, end]` of its simulation, in
            the time unit of the model; one time is given as a number.
        values: target -> its value in the unit of the target in the model,
            set at every one of the times.
    """

    times: tuple[float, ...]
    values: dict[str, float]

    def __init__(
        self, times: float | Sequence[float], values: Mapping[str, float]
    ) -> None:
        """Create a change, see the class.

        Args:
            times: the time or the times of the change.
            values: target -> its value.

        Raises:
            ValueError: if there are no values or no times.
        """
        at = (
            tuple(float(t) for t in times)
            if isinstance(times, Sequence)
            else (float(times),)
        )
        if not values:
            raise ValueError(f"The change at {list(at)} has no values.")
        if not at:
            raise ValueError(f"The change of {sorted(values)} has no times.")
        object.__setattr__(self, "times", at)
        object.__setattr__(self, "values", {k: float(v) for k, v in values.items()})

    def to_dict(self) -> dict[str, Any]:
        """Convert to a dictionary of JSON types."""
        return {"times": list(self.times), "values": dict(self.values)}


@dataclass(frozen=True)
class SteadyState:
    """A pre-equilibration before the start of a simulation.

    The model is initialized once, with the `preinit_changes` of the
    simulation and of the steady state together, and integrated until the
    rates of change of every state are within the tolerances,
    `|dx/dt| <= absolute_tolerance + relative_tolerance * |x|`. The state at
    steady state is the state the simulation starts from at its `start`.

    Attributes:
        preinit_changes: values set before the initialization.
        absolute_tolerance: absolute tolerance of the rates of change.
        relative_tolerance: relative tolerance of the rates of change.
        max_time: the longest pre-equilibration in the time unit of the model;
            a simulation which does not reach the steady state by then fails.
    """

    preinit_changes: dict[str, float] = field(default_factory=dict)
    absolute_tolerance: float = 1e-8
    relative_tolerance: float = 1e-6
    max_time: float = 1e8

    def to_dict(self) -> dict[str, Any]:
        """Convert to a dictionary of JSON types."""
        return {
            "preinit_changes": dict(self.preinit_changes),
            "absolute_tolerance": self.absolute_tolerance,
            "relative_tolerance": self.relative_tolerance,
            "max_time": self.max_time,
        }


class Simulation:
    """A simulation, see the module.

    Attributes:
        start: start of the simulation, negative times are allowed.
        end: end of the simulation.
        preinit_changes: values set before the initialization of the model.
        changes: changes at times in `[start, end]`.
        presimulation: a pre-equilibration before `start`.
        times: exact output times, `None` for the output of the integrator.
        steps: an equidistant output of `steps + 1` points, excludes `times`.
        time_shift: added to the time of the result.
    """

    def __init__(
        self,
        *,
        end: float,
        start: float = 0.0,
        preinit_changes: Mapping[str, float] | None = None,
        changes: Sequence[Change] | None = None,
        presimulation: SteadyState | None = None,
        times: Sequence[float] | None = None,
        steps: int | None = None,
        time_shift: float = 0.0,
    ) -> None:
        """Create a simulation, see the module and the attributes.

        Raises:
            ValueError: if `start >= end`, if both `times` and `steps` are
                given, if `steps < 1`, or if a target is a pre-initialization
                change of the simulation and of the presimulation.
        """
        self.start: float = float(start)
        self.end: float = float(end)
        self.preinit_changes: dict[str, float] = {
            k: float(v) for k, v in (preinit_changes or {}).items()
        }
        self.changes: list[Change] = list(changes or [])
        self.presimulation: SteadyState | None = presimulation
        self.times: tuple[float, ...] | None = (
            None if times is None else tuple(float(t) for t in times)
        )
        self.steps: int | None = steps
        self.time_shift: float = float(time_shift)
        self._validate()

    def _validate(self) -> None:
        """Check the definition, see `__init__`."""
        if self.start >= self.end:
            raise ValueError(
                f"The start '{self.start}' of the simulation is not before its "
                f"end '{self.end}'."
            )
        if self.times is not None and self.steps is not None:
            raise ValueError(
                "A simulation has exact output 'times' or an equidistant grid "
                "of 'steps', not both."
            )
        if self.steps is not None and self.steps < 1:
            raise ValueError(f"The 'steps' must be at least 1, not {self.steps}.")
        if self.presimulation is not None:
            shared = sorted(
                set(self.preinit_changes) & set(self.presimulation.preinit_changes)
            )
            if shared:
                raise ValueError(
                    f"The targets {', '.join(repr(t) for t in shared)} are "
                    f"pre-initialization changes of the simulation and of its "
                    f"presimulation. The model is initialized once; a value "
                    f"which differs after the steady state is a `Change` at "
                    f"the start of the simulation."
                )

    def __repr__(self) -> str:
        """Get the representation."""
        return f"Simulation({self.to_dict()})"

    def to_dict(self) -> dict[str, Any]:
        """Convert to the simulation of a request `scan/1` of sbmlsim-core.

        The numbers are in the units of the model, which the planner takes a
        number without a unit in, so the simulation names no time unit.
        """
        return {
            "type": "Simulation",
            "time_unit": None,
            "start": self.start,
            "end": self.end,
            "preinit_changes": dict(self.preinit_changes),
            "changes": [change.to_dict() for change in self.changes],
            "presimulation": (
                None if self.presimulation is None else self.presimulation.to_dict()
            ),
            "times": None if self.times is None else list(self.times),
            "steps": self.steps,
            "time_shift": self.time_shift,
        }

    def key(self) -> tuple[Any, ...]:
        """Get what identifies the simulation, which a compiled plan is kept by."""
        return (
            self.start,
            self.end,
            tuple(self.preinit_changes.items()),
            tuple((c.times, tuple(c.values.items())) for c in self.changes),
            None
            if self.presimulation is None
            else (
                tuple(self.presimulation.preinit_changes.items()),
                self.presimulation.absolute_tolerance,
                self.presimulation.relative_tolerance,
                self.presimulation.max_time,
            ),
            self.times,
            self.steps,
            self.time_shift,
        )

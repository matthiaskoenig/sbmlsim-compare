"""The segment plan of a simulation: what the C++ path executes, engine neutral.

The C++ path of the native benchmark simulates a task as the Python path of
roadrunner in sbmlsim-compare does (`sbmlsim_compare.simulator.executor`), so
that both paths of libroadrunner measure the same simulation. The plan of the
simulation (`sbmlsim.simulator.plan.Plan`) is written down as the steps the
executor takes, with every number it sets and every choice it makes from the
symbols of the model resolved, so the harness needs no SBML of its own:

- `local_time`: whether every segment is integrated from the time 0 of the
  engine (a model whose math does not read the time);
- `initialize`: the values before the initialization, in the order the model
  of roadrunner sets them (`RoadrunnerSBMLModel.initialize`): a value of a
  target, a compartment which keeps the concentrations of the species it
  names (`keep`), and the initial assignments which read a changed entity,
  evaluated again from their helper parameter (`from`) or a value;
- `steady_state`: the pre-equilibration, its tolerances, its longest time and
  the states whose rates of change must vanish;
- `changes`: the assignments at absolute times, numbers in the order the
  executor applies them (`apply_changes`: the compartments with the
  concentrations they keep, then every other target), a change at the start
  before the first segment and one at the end after the last;
- `times`, `start`, `end` and `time_shift` of the output, which has two rows
  at a change after the start which is an output time.

A plan the harness does not execute raises `Unsupported` with the reason: a
model with events (the executor fires them itself), the steps of the
integrator as the output, a steady state after the end, a value which is a
formula, or a model with an entity named `time`.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sbmlsim.model.symbols import TargetKind
from sbmlsim.simulator.plan import (
    Assignment,
    OutputMode,
    Plan,
    SteadyStatePlan,
    preinit_targets,
)


class Unsupported(ValueError):
    """A plan which the C++ path does not execute, with the reason."""


def _values(assignments: Iterable[Assignment]) -> list[Assignment]:
    """Get assignments which are numbers, refusing a formula."""
    found = []
    for a in assignments:
        if a.value is None:
            raise Unsupported(
                f"the value of '{a.target}' is the formula '{a.formula}', the C++ "
                "harness sets numbers"
            )
        found.append(a)
    return found


def _initialize(model: Any, assignments: list[Assignment]) -> list[dict[str, Any]]:
    """Get the actions of the initialization, see `RoadrunnerSBMLModel.initialize`."""
    symbols = model.symbols
    entities: set[str] = set()
    concentrations: set[str] = set()
    amounts: set[str] = set()
    for a in assignments:
        entity = symbols.entity(a.target)
        entities.add(entity)
        if a.kind is TargetKind.SPECIES_CONCENTRATION:
            concentrations.add(entity)
        elif a.kind is TargetKind.SPECIES_AMOUNT:
            amounts.add(entity)

    def compartment(target: str, source: dict[str, Any]) -> dict[str, Any]:
        # `_set_compartment`: a species of an assignment rule follows its rule
        keep = [
            s
            for s, c in symbols.species_compartment.items()
            if c == target
            and s not in amounts
            and s not in symbols.assignment_rules
            and (s in symbols.initial_concentration or s in concentrations)
        ]
        return {"compartment": target, **source, "keep": keep}

    actions: list[dict[str, Any]] = [
        compartment(a.target, {"value": float(a.value)})  # ty: ignore[invalid-argument-type]
        for a in assignments
        if a.kind is TargetKind.COMPARTMENT
    ]
    actions += [
        {"set": a.target, "value": float(a.value)}  # ty: ignore[invalid-argument-type]
        for a in assignments
        if a.kind is not TargetKind.COMPARTMENT
    ]
    set_concentrations = {
        symbols.entity(a.target): float(a.value)  # ty: ignore[invalid-argument-type]
        for a in assignments
        if a.kind is TargetKind.SPECIES_CONCENTRATION
    }
    dependencies = symbols.initial_assignment_dependencies or {}
    changed = set(entities)
    for entity in symbols.initial_assignment_order:
        if not (dependencies[entity] & changed):
            continue
        if entity in set_concentrations:
            source: dict[str, Any] = {"value": set_concentrations[entity]}
        elif entity in entities:
            continue
        elif entity in model.initial_helpers:
            source = {"from": model.initial_helpers[entity]}
        elif entity in symbols.initial_concentration_values:
            source = {"value": float(symbols.initial_concentration_values[entity])}
        else:
            # an initial amount, which roadrunner keeps
            continue
        if entity in symbols.compartments:
            actions.append(compartment(entity, source))
        elif entity in symbols.species and entity not in symbols.only_substance:
            actions.append({"set": f"[{entity}]", **source})
        else:
            actions.append({"set": entity, **source})
        changed.add(entity)
    return actions


def _change(model: Any, assignments: list[Assignment]) -> list[dict[str, Any]]:
    """Get the actions of a change, see `apply_changes`."""
    symbols = model.symbols
    targets = {symbols.entity(a.target) for a in assignments}
    actions = []
    for a in assignments:
        if a.kind is not TargetKind.COMPARTMENT:
            continue
        keep = [
            s
            for s, c in symbols.species_compartment.items()
            if c == a.target
            and s not in symbols.only_substance
            and s not in symbols.assignment_rules
            and s not in targets
        ]
        actions.append({"compartment": a.target, "value": float(a.value), "keep": keep})  # ty: ignore[invalid-argument-type]
    actions += [
        {"set": a.target, "value": float(a.value)}  # ty: ignore[invalid-argument-type]
        for a in assignments
        if a.kind is not TargetKind.COMPARTMENT
    ]
    return actions


def _steady_state(model: Any, plan: SteadyStatePlan) -> dict[str, Any]:
    """Get the pre-equilibration, see `executor.steady_state`."""
    return {
        "absolute_tolerance": float(plan.absolute_tolerance),
        "relative_tolerance": float(plan.relative_tolerance),
        "max_time": float(plan.max_time),
        "states": list(model.state_ids()),
    }


def segment_plan(model: Any, plan: Plan) -> dict[str, Any]:
    """Get the segment plan of a plan on a model of roadrunner, see the module.

    Args:
        model: the model of roadrunner (`RoadrunnerSBMLModel`) the plan was
            compiled against.
        plan: the plan.

    Returns:
        The segment plan.

    Raises:
        Unsupported: for a plan the C++ path does not execute, with the reason.
    """
    symbols = model.symbols
    if symbols.events:
        raise Unsupported(
            f"the model has {len(symbols.events)} events, which the executor of "
            "roadrunner fires itself and the C++ harness does not"
        )
    if plan.output is not OutputMode.TIMES:
        raise Unsupported("the output is the steps of the integrator, not times")
    if plan.steady_state_output is not None:
        raise Unsupported("the simulation has a steady state after its end")
    if (
        "time" in symbols.parameters
        or "time" in symbols.compartments
        or "time" in symbols.species
    ):
        raise Unsupported("the model has an entity named 'time'")
    preinit = list(preinit_targets(plan))
    return {
        "local_time": not symbols.time_dependent,
        "start": float(plan.start),
        "end": float(plan.end),
        "time_shift": float(plan.time_shift),
        "times": [float(t) for t in plan.times],
        "initialize": _initialize(model, _values(preinit)),
        "steady_state": (
            None
            if plan.steady_state is None
            else _steady_state(model, plan.steady_state)
        ),
        "changes": [
            {
                "time": float(event.time),
                "actions": _change(model, _values(event.assignments)),
            }
            for event in plan.events
        ],
    }

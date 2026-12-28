"""The plans of the simulations, compiled by sbmlsim-core.

Every engine runs plans which sbmlsim-core compiled: `simulation_plan` writes
the request `scan/1` of a simulation (a scan without dimensions, with the
changes of the model), hands it with the compiled model to
`sbmlsim_core.scan.compile_plans` and reads its answer, the plan `plan/1`:
every time in the time unit of the model, every value in the unit of its
target, the kinds of the targets, the changes merged into one event per time
and the output times, see `sbmlsim_compare.simulator.plan.Plan`.

The model a plan is compiled against is the model as sbmlsim-core describes it
(`SBMLModel.planning_model`), so the symbols of a plan are the ones of the
engine core for every engine: `planning_model` compiles the SBML an engine
loads, without the optimizer and without loading it.
"""

from __future__ import annotations

import functools
import json
import math
from collections.abc import Mapping
from typing import Any, Protocol

import sbmlsim_core
from sbmlsim_core import scan

from sbmlsim_compare.engine import UnsupportedModelError
from sbmlsim_compare.model.symbols import ModelSymbols
from sbmlsim_compare.sbml import unit_kinds
from sbmlsim_compare.simulation import Simulation
from sbmlsim_compare.simulator.plan import Plan

#: the contract of the request of a scan
CONTRACT = "scan/1"

#: the start of the message of an error of the simulation of a scan without
#: a dimension of simulations or of models, see `simulation_plan`
_OF_THE_SIMULATION = "The simulation: "


def jsonable(value: Any) -> Any:
    """Get a value as JSON types, the numbers as the planner reads them.

    A NaN is `None` and an infinity the string `"inf"` or `"-inf"`, which the
    planner reads as the numbers they are; the keys of a mapping keep their
    order, which is semantic in a request (the order of the
    pre-initialization).

    Raises:
        TypeError: for a value of another type.
    """
    if value is None or isinstance(value, (bool, str, int)):
        return value
    if isinstance(value, float):
        if math.isnan(value):
            return None
        if math.isinf(value):
            return "inf" if value > 0 else "-inf"
        return value
    if isinstance(value, Mapping):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    raise TypeError(f"No JSON type for {type(value).__name__}: {value!r}")


@functools.lru_cache(maxsize=32)
def _compiled(sbml: str) -> Any:
    """Compile an SBML with sbmlsim-core for its plans, once per SBML."""
    return sbmlsim_core.compile_sbml(
        unit_kinds(sbml), optimize=False, parameter_jacobian=False
    )


def planning_model(sbml: str, label: str, engine: str | None = None) -> Any:
    """Compile an SBML with sbmlsim-core for its plans, once per SBML.

    The description of the compiled model is what `compile_plans` reads of a
    model: the kinds of its entities, which ones a change sets, their units
    and the unit of its time. The model is compiled without the optimizer,
    which changes nothing of the description, and is not loaded. The models
    are kept by their SBML alone, the label and the engine only name the
    model in a message.

    Args:
        sbml: the SBML of the model as its engine loads it, level 3, flat and
            with the added parameters.
        label: the name of the model in a message.
        engine: the engine whose runs need the plans, for a message, `None`
            for a model of no engine.

    Returns:
        The `CompiledModel` of the bindings.

    Raises:
        UnsupportedModelError: for a model sbmlsim-core cannot compile, which
            no engine runs then.
    """
    try:
        return _compiled(sbml)
    except sbmlsim_core.CompileError as err:
        refused = (
            "sbmlsim-core, which compiles the plans of every engine, refuses the model"
        )
        message = (
            f"{refused} '{label}': {err}"
            if engine is None
            else f"{engine} cannot run the model '{label}': {refused}: {err}"
        )
        raise UnsupportedModelError(message) from err


class PlannedModel(Protocol):
    """A model plans are compiled against, a model of any engine."""

    @property
    def symbols(self) -> ModelSymbols:
        """Get the symbols of the model, which a plan carries."""
        ...

    @property
    def changes(self) -> Mapping[str, float]:
        """Get the changes of the model, the defaults of its pre-initialization."""
        ...

    def planning_model(self) -> Any:
        """Get the model sbmlsim-core compiles the plans against, see `planning_model`."""
        ...


def scan_request(
    simulation: Simulation, changes: Mapping[str, float] | None = None
) -> dict[str, Any]:
    """Get the request `scan/1` of one simulation, as JSON types.

    Args:
        simulation: the simulation.
        changes: the changes of the model (`AbstractModel.changes`), the
            defaults of the pre-initialization of the simulation, which the
            planner applies to a target the simulation does not set.

    Returns:
        The request.
    """
    request: dict[str, Any] = {
        "contract": CONTRACT,
        "scan": jsonable(
            {"type": "Scan", "simulation": simulation.to_dict(), "dimensions": []}
        ),
    }
    if changes:
        request["changes"] = jsonable(dict(changes))
    return request


def simulation_plan(
    model: PlannedModel, simulation: Simulation, *, model_changes: bool = True
) -> Plan:
    """Compile a simulation against a model.

    Args:
        model: the model.
        simulation: the simulation.
        model_changes: whether the changes of the model are the defaults of
            the pre-initialization of the simulation.

    Raises:
        ValueError: if the simulation does not fit the model, e.g. a target
            which is no target of the model.
        UnsupportedModelError: for a model sbmlsim-core cannot compile.
    """
    changes = model.changes if model_changes else None
    text = json.dumps(scan_request(simulation, changes), allow_nan=False)
    try:
        answer = scan.compile_plans(text, model.planning_model())
    except scan.ScanError as err:
        message = str(err).removeprefix(_OF_THE_SIMULATION)
        if getattr(err, "kind", None) == "unsupported":
            raise UnsupportedModelError(message) from err
        raise ValueError(message) from err
    return Plan.from_dict(answer[0]["plan"], model.symbols)

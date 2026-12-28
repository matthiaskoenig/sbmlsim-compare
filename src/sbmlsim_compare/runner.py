"""The entry point of the engines: one simulation of a model.

`simulate(engine, model, simulation)` runs a simulation on the engine core
(sbmlsim-core), roadrunner, COPASI, AMICI or OpenCOR: the simulation is
compiled into a plan by the planner of sbmlsim-core
(`sbmlsim_compare.simulator.plans`), which the executor of the engine runs, so
the changes, the events at the changes, the steady states and the rows of the
output are the same for every engine and a difference between two engines is
a difference of their integrators.
"""

from __future__ import annotations

from typing import Unpack

from sbmlsim_compare.engine import Engine
from sbmlsim_compare.model.model_engine import IntegratorSettings
from sbmlsim_compare.result import TimecourseResult
from sbmlsim_compare.simulation import Simulation
from sbmlsim_compare.simulator.simulator import ModelLike, Simulator


def simulate(
    engine: Engine | str,
    model: ModelLike,
    simulation: Simulation,
    **integrator_settings: Unpack[IntegratorSettings],
) -> TimecourseResult:
    """Run one simulation of a model on an engine.

    Args:
        engine: the engine or its name, `core`, `roadrunner`, `copasi`,
            `amici` or `opencor`.
        model: the model, a loaded model of any engine of the package, the
            description of a model
            (`sbmlsim_compare.model.model.AbstractModel`) or the path of its
            SBML.
        simulation: the simulation.
        **integrator_settings: the settings of the integrator by their names
            in roadrunner, see `Simulator`.

    Returns:
        The native solution of the simulation, the selections of the model.

    Raises:
        ValueError: if the engine is unknown or the simulation does not fit
            the model.
        ImportError: for an engine whose extra is not installed.
        RuntimeError: if the engine fails to integrate.
        NotImplementedError: for a feature the engine does not simulate.
    """
    return Simulator(engine, **integrator_settings).simulate(model, simulation)

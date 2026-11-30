"""The entry points of the engines: one simulation or a scan of a model.

`simulate(engine, model, simulation)` and `run(engine, model, scan)` run what
sbmlsim specifies on roadrunner, COPASI or AMICI: the simulation or the scan
is compiled into plans by sbmlsim (`sbmlsim.simulator.plans`, the planner of
sbmlsim-core), which the executor of the engine runs, so the changes, the
events at the changes, the steady states and the rows of the output are the
ones of sbmlsim and a difference between two engines is a difference of their
integrators. Both build a `sbmlsim_compare.simulator.Simulator` of the engine
and the integrator settings, whose results are the ones of sbmlsim 0.59.0's
`Simulator(engine=...)` of the same engine, bitwise for roadrunner.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Unpack

from numpy.typing import ArrayLike
from sbmlsim.result import ScanResult, TimecourseResult
from sbmlsim.simulation import Observable, Scan, Simulation
from sbmlsim.units import Quantity

from sbmlsim_compare.engine import Engine
from sbmlsim_compare.model.model_engine import IntegratorSettings
from sbmlsim_compare.simulator.simulator import ModelLike, Simulator
from sbmlsim_compare.simulator.worker import OnError


def simulate(
    engine: Engine | str,
    model: ModelLike,
    simulation: Simulation,
    **integrator_settings: Unpack[IntegratorSettings],
) -> TimecourseResult:
    """Run one simulation of a model on an engine.

    Args:
        engine: the engine or its name, `roadrunner`, `copasi` or `amici`.
        model: the model, a loaded model of any engine of the package, the
            description of a model (`sbmlsim.model.model.AbstractModel`) or
            the path of its SBML.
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
    simulator = Simulator(n_workers=1, engine=engine, **integrator_settings)
    return simulator.simulate(model, simulation)


def run(
    engine: Engine | str,
    model: ModelLike | None,
    scan: Scan | Simulation,
    observables: Sequence[Observable] | None = None,
    *,
    time: ArrayLike | Quantity | None = None,
    keep: Sequence[str] | None = None,
    on_error: OnError = "raise",
    n_workers: int | None = 1,
    progress: bool | None = False,
    points: range | None = None,
    **integrator_settings: Unpack[IntegratorSettings],
) -> ScanResult:
    """Run every point of a scan, or a block of its points, on an engine.

    Args:
        engine: the engine or its name, `roadrunner`, `copasi` or `amici`.
        model: the model of the run, see `simulate`; `None` for a scan with
            a dimension of models.
        scan: the scan, a simulation is a scan without dimensions.
        observables: what the run computes from every simulation.
        time: a grid of times every timecourse is interpolated onto.
        keep: the observables of the result.
        on_error: `"raise"` or `"flag"`, see `Simulator.run`.
        n_workers: the processes of the run, `1` serially, `None` every CPU
            for a large scan, see `sbmlsim.parallel.resolve_workers`.
        progress: show a progress bar, `None` for a run in a pool.
        points: the flat indices of a block of points, `None` for every point.
        **integrator_settings: the settings of the integrator by their names
            in roadrunner, see `Simulator`.

    Returns:
        The result, a `ScanResult` whose attribute `engine` names the engine.

    Raises:
        ValueError: if the engine is unknown or the scan does not fit its
            models.
        ImportError: for an engine whose extra is not installed.
        ScanError: for a point which fails with `on_error="raise"`.
        NotImplementedError: for a feature the engine does not simulate.
    """
    simulator = Simulator(n_workers=n_workers, engine=engine, **integrator_settings)
    return simulator.run(
        model,
        scan,
        observables,
        time=time,
        keep=keep,
        on_error=on_error,
        progress=progress,
        points=points,
    )

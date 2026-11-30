"""The record of the credibility battery of a project, with the simulations of roadrunner.

`battery_record` runs the battery of sbmlsim on a project
(`sbmlsim.credibility.battery.run_battery`, the checks with their numbers, the
sections of the battery hook and the settings) and simulates every variant
again as the battery does (`BatteryRun`: roadrunner at `O0` on the grid of the
battery, without a change and with every case of the hook), so a record holds
the results of every check and the timecourses they were computed from.

Next to every simulation of roadrunner it holds the reference of the engine
core (`core`): the same case on the same grid with the same tolerances,
simulated by `sbmlsim.simulator.Simulator(engine="core")` in the same
environment, the row of a change the state before it as in the battery, so a
record states the agreement of the two integrators at the settings of the
battery (`settings`).
"""

from __future__ import annotations

import dataclasses
from typing import Any

import numpy as np

from recording.common import encode

#: the most rows of a simulation kept, every `stride`-th row of the grid and the last
MAX_ROWS = 241


def thinned_rows(n: int, max_rows: int = MAX_ROWS) -> list[int]:
    """Get every `stride`-th of `n` rows and the last one, at most `max_rows`."""
    stride = max(1, -(-(n - 1) // (max_rows - 1)))
    rows = list(range(0, n, stride))
    if rows[-1] != n - 1:
        rows.append(n - 1)
    return rows


def battery_record(project: Any, **options: Any) -> dict[str, Any]:
    """Get the record of the battery of a project.

    Args:
        project: the project, a `sbmlsim.project.Project` or a subclass.
        options: the arguments of `run_battery` (`rebuild`, `cross_simulator`).

    Returns:
        The battery as plain data (`Battery.to_dict`), the options and the
        simulations of every variant, see `battery_runs`.
    """
    from sbmlsim.credibility.battery import run_battery

    battery = run_battery(project, **options)
    return {
        "options": options,
        "battery": encode(battery.to_dict()),
        **battery_runs(project),
    }


def battery_runs(project: Any, max_rows: int = MAX_ROWS) -> dict[str, Any]:
    """Get the simulations of roadrunner and of the core of the battery of a project.

    Args:
        project: the project, a `sbmlsim.project.Project` or a subclass.
        max_rows: the most rows of the grid kept of a simulation.

    Returns:
        The settings of the battery (`settings`) and per variant (`runs`) the
        columns, the global parameters in the initial state and the
        simulations on the grid, the one without a change first, thinned to
        at most `max_rows` rows (`rows`, their indices): `values` of
        roadrunner and `core` of the engine core (`None` with `core_error`
        for a case the core does not simulate).
    """
    from sbmlsim.credibility import BatteryCase
    from sbmlsim.credibility.battery import BatteryRun, battery_settings_of, read_build

    hook = project.battery_hook()
    settings = battery_settings_of(project, hook)
    runs: dict[str, Any] = {}
    for name, path in project.variants.items():
        build = read_build(name, path, hook)
        run = BatteryRun(build, settings)
        cases = {
            "without a change": BatteryCase(name="without a change", changes={}),
            **{case.name: case for case in build.cases},
        }
        simulations: dict[str, Any] = {}
        for label, result in run.results():
            rows = thinned_rows(len(result), max_rows)
            entry: dict[str, Any] = {
                "rows": rows,
                "values": encode(np.asarray(result)[rows]),
            }
            try:
                core = core_grid(build, cases[label], settings, list(run.columns))
                entry["core"] = encode(core[rows])
            except Exception as err:
                entry["core"] = None
                entry["core_error"] = f"{type(err).__name__}: {err}"[:300]
            simulations[label] = entry
        runs[str(name)] = {
            "columns": list(run.columns),
            "parameters": encode(run.values),
            "simulations": simulations,
        }
    return {"settings": battery_settings(settings), "runs": runs}


def battery_settings(settings: Any) -> dict[str, Any]:
    """Get the settings of a battery as plain data."""
    fields = (
        dataclasses.asdict(settings)
        if dataclasses.is_dataclass(settings) and not isinstance(settings, type)
        else dict(vars(settings))
    )
    fields["integrator"] = (
        "roadrunner CVODE (BDF) at O0 with the tolerances of the battery set on its "
        "integrator; the core through Simulator(engine='core', relative_tolerance, "
        "absolute_tolerance) with the same tolerances"
    )
    return encode(fields)


def core_grid(build: Any, case: Any, settings: Any, columns: list[str]) -> np.ndarray:
    """Simulate a case of the battery with the engine core on the grid of the battery.

    The changes of the case as the battery applies them (an id of `added`
    increased by its change, any other set to it), the output at the times
    of the grid with the state before a change at its time, as `BatteryRun`.

    Returns:
        The values of the columns, a row per time of the grid.
    """
    from sbmlsim.model import AbstractModel
    from sbmlsim.simulation import Change, Simulation
    from sbmlsim.simulator import Simulator

    simulator = Simulator(
        n_workers=1,
        engine="core",
        relative_tolerance=settings.relative_tolerance,
        absolute_tolerance=settings.absolute_tolerance,
    )
    model = simulator.load(AbstractModel(build.sbml, selections=["time", *columns]))
    changes = [
        Change(
            at,
            {
                sid: (f"{sid} + {value!r}" if sid in case.added else value)
                for sid, value in values.items()
            },
        )
        for at, values in sorted(case.changes.items())
    ]
    times = np.linspace(0.0, settings.horizon, settings.steps + 1)
    simulation = Simulation(
        start=0.0, end=settings.horizon, changes=changes, times=times.tolist()
    )
    result = simulator.simulate(model, simulation)
    time = np.asarray(result["time"], dtype=float)
    _, first = np.unique(time, return_index=True)
    values = np.column_stack([np.asarray(result[c], dtype=float) for c in columns])
    return values[np.sort(first)]

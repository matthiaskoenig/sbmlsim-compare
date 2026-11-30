"""The record of the credibility battery of a project, with the simulations of roadrunner.

`battery_record` runs the battery of sbmlsim on a project
(`sbmlsim.credibility.battery.run_battery`, the checks with their numbers, the
sections of the battery hook and the settings) and simulates every variant
again as the battery does (`BatteryRun`: roadrunner at `O0` on the grid of the
battery, without a change and with every case of the hook), so a record holds
the results of every check and the timecourses they were computed from.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from recording.common import encode

#: the most rows of a simulation kept, every `stride`-th row of the grid and the last
MAX_ROWS = 241


def thinned(result: np.ndarray, max_rows: int = MAX_ROWS) -> dict[str, Any]:
    """Get every `stride`-th row of a simulation on the grid and its last row."""
    stride = max(1, -(-(len(result) - 1) // (max_rows - 1)))
    rows = list(range(0, len(result), stride))
    if rows[-1] != len(result) - 1:
        rows.append(len(result) - 1)
    return {"rows": rows, "values": encode(np.asarray(result)[rows])}


def battery_record(project: Any, **options: Any) -> dict[str, Any]:
    """Get the record of the battery of a project.

    Args:
        project: the project, a `sbmlsim.project.Project` or a subclass.
        options: the arguments of `run_battery` (`rebuild`, `cross_simulator`).

    Returns:
        The battery as plain data (`Battery.to_dict`), the options and per variant the columns and the simulations of
        roadrunner on the grid, the one without a change first, thinned to at
        most `MAX_ROWS` rows of the grid (`rows`, their indices).
    """
    from sbmlsim.credibility.battery import run_battery

    battery = run_battery(project, **options)
    return {
        "options": options,
        "battery": encode(battery.to_dict()),
        "runs": battery_runs(project),
    }


def battery_runs(project: Any, max_rows: int = MAX_ROWS) -> dict[str, Any]:
    """Get the simulations of roadrunner of the battery of every variant of a project.

    Args:
        project: the project, a `sbmlsim.project.Project` or a subclass.
        max_rows: the most rows of the grid kept of a simulation.

    Returns:
        Per variant the columns, the global parameters in the initial state
        and the simulations on the grid, see `battery_record`.
    """
    from sbmlsim.credibility.battery import BatteryRun, battery_settings_of, read_build

    hook = project.battery_hook()
    settings = battery_settings_of(project, hook)
    runs: dict[str, Any] = {}
    for name, path in project.variants.items():
        run = BatteryRun(read_build(name, path, hook), settings)
        runs[str(name)] = {
            "columns": list(run.columns),
            "parameters": encode(run.values),
            "simulations": {
                label: thinned(result, max_rows) for label, result in run.results()
            },
        }
    return runs

"""The engines of the package give the results of the engines of sbmlsim 0.59.0.

The executors, the models and the python scan path moved from sbmlsim 0.59.0,
which still carries them, so the moved roadrunner path is compared with
sbmlsim's own `Simulator(engine="roadrunner")` in the same process: the same
plans of sbmlsim-core on the same libroadrunner give the same numbers to the
last bit, for one simulation and for a scan, on the packaged models of
sbmlsim and on a model with events, with changes, events at the changes and
a steady state, and with the observables of the run (a `Formula`, its
reduction and a `PK` observable). COPASI, whose results are not bitwise
reproducible across loads of a model, is compared within its integration, on
a grid.
"""

from pathlib import Path

import numpy as np
import pytest
import xarray as xr
from sbmlsim.resources import DEMO_SBML, HCTZ_SBML, MIDAZOLAM_SBML, REPRESSILATOR_SBML
from sbmlsim.result import ScanResult, TimecourseResult
from sbmlsim.simulation import (
    PK,
    Change,
    Dimension,
    Formula,
    Scan,
    Simulation,
    SteadyState,
)
from sbmlsim.simulator import Simulator as SbmlsimSimulator

from sbmlsim_compare.runner import run, simulate
from tests.engines import require
from tests.simulator.models import sbml

#: a dose of the model at the time of an event and an event the dose triggers
EVENTS = """
model events
  compartment C = 1
  species A in C = 0, B in C = 0
  k = 0.5
  J: A -> B; k * A
  E1: at (time >= 2): A = A + 1
  E2: at (B > 0.5): k = 2 * k
end
"""

#: a packaged model, a simulation with changes and a scan of it
CASES: dict[str, tuple[Path | str, Simulation, Dimension]] = {
    "repressilator": (
        REPRESSILATOR_SBML,
        Simulation(end=100, changes=[Change(50, {"PX": 10})]),
        Dimension("hill", values={"n": [1.8, 2.0, 2.2]}),
    ),
    "demo": (
        DEMO_SBML,
        Simulation(end=20, times=np.linspace(0, 20, 21).tolist()),
        Dimension("km", values={"Km_A": [0.5, 1.0, 2.0]}),
    ),
    "midazolam": (
        MIDAZOLAM_SBML,
        Simulation(end=600, changes=[Change(0, {"IVDOSE_mid": 5})]),
        Dimension("bw", values={"BW": [60.0, 75.0]}),
    ),
    "hctz": (
        HCTZ_SBML,
        Simulation(
            end=24 * 60,
            changes=[Change([0, 12 * 60], {"PODOSE_hctz": 25})],
        ),
        Dimension("dose", values={"PODOSE_hctz": [10.0, 50.0]}, at=0),
    ),
    "events": (
        sbml(EVENTS),
        Simulation(
            end=6,
            changes=[Change(2, {"A": 3.0}), Change(4, {"k": 0.1})],
            presimulation=SteadyState(),
        ),
        Dimension("rate", values={"k": [0.25, 0.5, 1.0]}),
    ),
}


#: the values COPASI computes for a value which is 0 in roadrunner, about
#: 1e-19 to 2e-16, which differ between two loads of a model
NOISE = 1e-15


def _grid(simulation: Simulation, n: int) -> np.ndarray:
    """Get a grid of `n` times from the start to the end of a simulation."""
    return np.linspace(float(simulation.start), float(simulation.end), n)


def _equal(a: TimecourseResult, b: TimecourseResult) -> None:
    """Assert that two timecourses are equal to the last bit, columns included."""
    assert list(a.columns) == list(b.columns)
    np.testing.assert_array_equal(a.values, b.values, strict=True)


def _equal_scans(a: ScanResult, b: ScanResult) -> None:
    """Assert that two scans are equal to the last bit, coordinates and attributes included."""
    xr.testing.assert_identical(a.ds, b.ds)


@pytest.mark.parametrize("case", list(CASES))
def test_a_simulation_of_roadrunner_is_the_one_of_sbmlsim(case: str) -> None:
    model, simulation, _ = CASES[case]
    expected = SbmlsimSimulator(n_workers=1, engine="roadrunner").simulate(
        model, simulation
    )
    _equal(simulate("roadrunner", model, simulation), expected)


@pytest.mark.parametrize("case", list(CASES))
def test_a_scan_of_roadrunner_is_the_one_of_sbmlsim(case: str) -> None:
    model, simulation, dimension = CASES[case]
    scan = Scan(simulation, [dimension])
    expected = SbmlsimSimulator(n_workers=1, engine="roadrunner").run(model, scan)
    _equal_scans(run("roadrunner", model, scan), expected)


@pytest.mark.parametrize("case", ["demo", "events"])
def test_a_scan_on_a_grid_in_a_pool_is_the_one_of_sbmlsim(case: str) -> None:
    """A scan interpolated onto a grid, in a pool of two workers."""
    model, simulation, dimension = CASES[case]
    scan = Scan(simulation, [dimension])
    grid = _grid(simulation, 13)
    expected = SbmlsimSimulator(n_workers=2, engine="roadrunner").run(
        model, scan, time=grid, progress=False
    )
    _equal_scans(run("roadrunner", model, scan, time=grid, n_workers=2), expected)


@pytest.mark.parametrize("n_workers", [1, 2])
@pytest.mark.parametrize("steps", [True, False], ids=["steps", "times"])
def test_the_observables_of_a_scan_of_roadrunner_are_the_ones_of_sbmlsim(
    n_workers: int, steps: bool
) -> None:
    """A `Formula`, a reduction of it and a `PK` observable, kept with a timecourse.

    The observable graph and the non-compartmental analysis of the python scan
    path moved with the engines; on the steps of the integrator every point
    has its own times and the analysis pads them, on a grid of output times
    they share them.
    """
    observables = [
        Formula("cp", "[Cve_hctz] * Mr_hctz", unit="ng/ml"),
        Formula("cpmax", "max(cp)"),
        PK("pk", "cp", dose="PODOSE_hctz", route="oral"),
    ]
    simulation = (
        Simulation(end=24 * 60)
        if steps
        else Simulation(end=24 * 60, times=np.linspace(0, 24 * 60, 97).tolist())
    )
    scan = Scan(simulation, [Dimension("dose", values={"PODOSE_hctz": [10, 25, 50]})])
    keep = ["cp", "cpmax", "pk", "[Cve_hctz]"]
    expected = SbmlsimSimulator(n_workers=n_workers, engine="roadrunner").run(
        HCTZ_SBML, scan, observables, keep=keep, progress=False
    )
    result = run(
        "roadrunner", HCTZ_SBML, scan, observables, keep=keep, n_workers=n_workers
    )
    assert "pk.cmax" in result.ds and "cpmax" in result.ds
    _equal_scans(result, expected)


@pytest.mark.parametrize("case", ["demo", "hctz", "events"])
def test_a_scan_of_copasi_is_the_one_of_sbmlsim(case: str) -> None:
    """COPASI agrees with sbmlsim's COPASI within its integrator, not bitwise.

    COPASI sums the rates of a species in an order which depends on the memory
    of its process, so two loads of a model differ in the last bits and the
    steps of LSODA differ in their number: the scans are compared on a grid,
    within 1e-4 of the largest value of a variable (two loads of the HCTZ
    model differ by up to 3e-5 of a value after its second dose).
    """
    require_copasi()
    model, simulation, dimension = CASES[case]
    scan = Scan(simulation, [dimension])
    grid = _grid(simulation, 25)
    expected = SbmlsimSimulator(n_workers=1, engine="copasi").run(
        model, scan, time=grid
    )
    result = run("copasi", model, scan, time=grid)
    assert result.ds.attrs == expected.ds.attrs
    assert set(result.ds.data_vars) == set(expected.ds.data_vars)
    for name in expected.ds.data_vars:
        values = expected.ds[name].values
        # relative to the largest value of the variable, as the agreement of
        # two engines is measured (`tests/simulator/test_simulator_engines.py`)
        scale = float(np.nanmax(np.abs(values))) if np.isfinite(values).any() else 0
        np.testing.assert_allclose(
            result.ds[name].values,
            values,
            rtol=1e-4,
            atol=max(1e-4 * scale, NOISE),
            err_msg=name,
        )


def require_copasi() -> None:
    """Skip a test of COPASI without the extra."""
    from sbmlsim_compare.engine import Engine

    require(Engine.COPASI)


@pytest.mark.parametrize("case", ["demo", "events"])
def test_a_scan_of_amici_is_the_one_of_sbmlsim(case: str) -> None:
    """AMICI, which is deterministic, gives the numbers of sbmlsim's AMICI."""
    from sbmlsim_compare.engine import Engine

    require(Engine.AMICI)
    model, simulation, dimension = CASES[case]
    scan = Scan(simulation, [dimension])
    expected = SbmlsimSimulator(n_workers=1, engine="amici").run(model, scan)
    _equal_scans(run("amici", model, scan), expected)

"""The cases of the equivalence of the engines of the package with sbmlsim 0.59.0.

The executors, the models and the python scan path moved from sbmlsim 0.59.0,
the last release which carries the engines itself. Its results of these cases
were recorded in its environment (`scripts/record_equivalence.py`) into
`tests/data/sbmlsim_0_59`, and `tests/test_sbmlsim_equivalence.py` compares
the moved engines with them: one simulation and a scan on the packaged models
and on a model with events, changes, events at the changes and a steady
state, a scan onto a grid in a pool, and the observables of a run.
"""

from pathlib import Path

import numpy as np
from sbmlsim.resources import DEMO_SBML, HCTZ_SBML, MIDAZOLAM_SBML, REPRESSILATOR_SBML
from sbmlsim.simulation import (
    PK,
    Change,
    Dimension,
    Formula,
    Observable,
    Scan,
    Simulation,
    SteadyState,
)

#: the directory of the records of sbmlsim 0.59.0
RECORDS = Path(__file__).resolve().parent / "data" / "sbmlsim_0_59"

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


def events_sbml() -> str:
    """Get the SBML of the model with events, written by antimony."""
    from tests.simulator.models import sbml

    return sbml(EVENTS)


def cases() -> dict[str, tuple[Path | str, Simulation, Dimension]]:
    """Get a packaged model, a simulation with changes and a scan of it, by name."""
    return {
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
            events_sbml(),
            Simulation(
                end=6,
                changes=[Change(2, {"A": 3.0}), Change(4, {"k": 0.1})],
                presimulation=SteadyState(),
            ),
            Dimension("rate", values={"k": [0.25, 0.5, 1.0]}),
        ),
    }


#: the names of the cases
CASES: tuple[str, ...] = ("repressilator", "demo", "midazolam", "hctz", "events")

#: the cases scanned onto a grid in a pool of two workers
POOL_CASES: tuple[str, ...] = ("demo", "events")

#: the cases COPASI and AMICI are compared on
COPASI_CASES: tuple[str, ...] = ("demo", "hctz", "events")
AMICI_CASES: tuple[str, ...] = ("demo", "events")


def grid(simulation: Simulation, n: int) -> np.ndarray:
    """Get a grid of `n` times from the start to the end of a simulation."""
    return np.linspace(float(simulation.start), float(simulation.end), n)


def scan_of(case: str) -> Scan:
    """Get the scan of a case."""
    _, simulation, dimension = cases()[case]
    return Scan(simulation, [dimension])


#: the observables of the observable case: a `Formula`, its reduction and a
#: `PK` observable, kept with a timecourse
OBSERVABLES: list[Observable] = [
    Formula("cp", "[Cve_hctz] * Mr_hctz", unit="ng/ml"),
    Formula("cpmax", "max(cp)"),
    PK("pk", "cp", dose="PODOSE_hctz", route="oral"),
]

#: what the observable case keeps
KEEP: list[str] = ["cp", "cpmax", "pk", "[Cve_hctz]"]


def observable_scan(steps: bool) -> Scan:
    """Get the scan of the observable case, on the steps of the integrator or a grid."""
    simulation = (
        Simulation(end=24 * 60)
        if steps
        else Simulation(end=24 * 60, times=np.linspace(0, 24 * 60, 97).tolist())
    )
    return Scan(simulation, [Dimension("dose", values={"PODOSE_hctz": [10, 25, 50]})])


def record_name(kind: str, case: str, engine: str, suffix: str) -> Path:
    """Get the file of a record, e.g. `scan-demo-roadrunner.nc`."""
    return RECORDS / f"{kind}-{case}-{engine}{suffix}"

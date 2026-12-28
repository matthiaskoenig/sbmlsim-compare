"""The cases of the equivalence of roadrunner in the package with sbmlsim 0.59.0.

The executors and the models moved from sbmlsim 0.59.0, the last release
which carries the engines itself. Its results of these cases were recorded in
its environment into `tests/data/sbmlsim_0_59`, and
`tests/test_sbmlsim_equivalence.py` compares roadrunner in the package with
them: one simulation on each packaged model and on a model with events,
changes, events at the changes and a steady state.

The records are frozen. The script which recorded them needed sbmlsim 0.59.0
and is gone with the dependency on sbmlsim, so a case is not added or changed
here: its record cannot be written again.
"""

from pathlib import Path

import numpy as np

from sbmlsim_compare.resources import (
    DEMO_SBML,
    HCTZ_SBML,
    MIDAZOLAM_SBML,
    REPRESSILATOR_SBML,
)
from sbmlsim_compare.simulation import Change, Simulation, SteadyState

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


def cases() -> dict[str, tuple[Path | str, Simulation]]:
    """Get a model and a simulation of it with changes, by name."""
    return {
        "repressilator": (
            REPRESSILATOR_SBML,
            Simulation(end=100, changes=[Change(50, {"PX": 10})]),
        ),
        "demo": (
            DEMO_SBML,
            Simulation(end=20, times=np.linspace(0, 20, 21).tolist()),
        ),
        "midazolam": (
            MIDAZOLAM_SBML,
            Simulation(end=600, changes=[Change(0, {"IVDOSE_mid": 5})]),
        ),
        "hctz": (
            HCTZ_SBML,
            Simulation(
                end=24 * 60,
                changes=[Change([0, 12 * 60], {"PODOSE_hctz": 25})],
            ),
        ),
        "events": (
            events_sbml(),
            Simulation(
                end=6,
                changes=[Change(2, {"A": 3.0}), Change(4, {"k": 0.1})],
                presimulation=SteadyState(),
            ),
        ),
    }


#: the names of the cases
CASES: tuple[str, ...] = ("repressilator", "demo", "midazolam", "hctz", "events")


def record_name(case: str) -> Path:
    """Get the file of the record of a case, e.g. `simulate-demo-roadrunner.npz`."""
    return RECORDS / f"simulate-{case}-roadrunner.npz"

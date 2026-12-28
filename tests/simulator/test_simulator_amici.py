"""`Simulator(engine="amici")` runs simulations with AMICI.

The tests AMICI shares with COPASI are in `test_simulator_engines.py`.
AMICI compiles a model once into the cache of the test session, see
`tests.conftest._amici_cache`.
"""

import libsbml
import numpy as np
import pytest

pytest.importorskip("amici")

from sbmlsim_compare.model.model_amici import AmiciSBMLModel
from sbmlsim_compare.resources import HCTZ_SBML
from sbmlsim_compare.simulation import Change, Simulation
from sbmlsim_compare.simulator import Simulator
from sbmlsim_compare.simulator.engines import check_plan
from sbmlsim_compare.simulator.plans import simulation_plan
from tests.simulator.models import sbml


def test_two_loads_of_a_model_give_the_same_bits() -> None:
    """AMICI is deterministic: a model loaded twice from the cache gives one result."""
    simulation = Simulation(
        end=100,
        times=np.linspace(0, 100, 51).tolist(),
        preinit_changes={"PODOSE_hctz": 25.0},
    )
    first = Simulator("amici").simulate(HCTZ_SBML, simulation)
    second = Simulator("amici").simulate(HCTZ_SBML, simulation)
    assert first.columns == second.columns
    np.testing.assert_array_equal(first.values, second.values)
    assert np.isfinite(first.values).all()


def _nan_compartment() -> str:
    """Get the probe model with a compartment whose size is not a number.

    AMICI does not simulate a change of such a compartment, see
    `executor_amici.check_supported`.
    """
    doc = libsbml.readSBMLFromString(sbml())
    doc.getModel().getCompartment("C").setSize(float("nan"))
    doc.getModel().getSpecies("A").setInitialAmount(1.0)
    doc.getModel().getSpecies("B").setInitialAmount(1.0)
    return libsbml.writeSBMLToString(doc)


@pytest.mark.parametrize("changed", [True, False])
def test_an_unsupported_feature_raises_before_the_simulation_runs(
    changed: bool,
) -> None:
    """A change of a compartment AMICI keeps out of its states is refused.

    The check of the plan raises it, before the executor integrates.
    """
    model = AmiciSBMLModel(source=_nan_compartment())
    simulation = Simulation(
        end=4, steps=8, changes=[Change(2, {"C": 2.0})] if changed else None
    )
    plan = simulation_plan(model, simulation)
    if not changed:
        check_plan(plan, model)
        return
    with pytest.raises(NotImplementedError, match="not a number"):
        check_plan(plan, model)
    with pytest.raises(NotImplementedError, match="not a number"):
        Simulator("amici").simulate(model, simulation)

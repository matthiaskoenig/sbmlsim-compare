"""`Simulator(engine="copasi")` runs simulations with COPASI."""

import contextlib

import numpy as np
import pytest

from sbmlsim_compare.engine import Engine, import_copasi

with contextlib.suppress(ImportError):
    # COPASI imported with the locale of the process kept, see `import_copasi`
    import_copasi()
COPASI = pytest.importorskip("COPASI")

from sbmlsim_compare.model.model_copasi import CopasiSBMLModel  # noqa: E402
from sbmlsim_compare.model.model_roadrunner import RoadrunnerSBMLModel  # noqa: E402
from sbmlsim_compare.resources import HCTZ_SBML  # noqa: E402
from sbmlsim_compare.simulation import Change, Simulation  # noqa: E402
from sbmlsim_compare.simulator import Simulator  # noqa: E402
from sbmlsim_compare.simulator.engines import check_plan, execute_plan  # noqa: E402
from sbmlsim_compare.simulator.plans import simulation_plan  # noqa: E402
from tests.simulator.models import sbml  # noqa: E402

#: the delayed event of the model fires across a change after the start,
#: which COPASI does not simulate, see `executor_copasi.check_supported`
DELAYED = """
model delayed
  X = 0
  k = 1
  X' = k
  n = 0
  E: at 0.5 after (X >= 1): n = n + 1
end
"""


def test_two_loads_of_a_model_agree_within_the_integration() -> None:
    """Two loads of a model in COPASI agree, not bitwise.

    COPASI sums the rates of the reactions of a species in an order which
    depends on the memory the process allocated before, so the rates of two
    loads of a model differ in the last bit and the integration amplifies it.
    Measured on the doses of this model at the defaults of `Simulator`, 20
    loads in one process with allocations between them, three times: at most
    4.5e-7 relative beyond an absolute 1e-12, so the tolerance is about four
    times the largest measured scatter.
    """
    simulation = Simulation(
        end=100,
        times=np.linspace(0, 100, 51).tolist(),
        preinit_changes={"PODOSE_hctz": 25.0},
    )
    first = Simulator("copasi").simulate(HCTZ_SBML, simulation)
    second = Simulator("copasi").simulate(HCTZ_SBML, simulation)
    assert first.columns == second.columns
    np.testing.assert_allclose(first.values, second.values, rtol=2e-6, atol=1e-12)


def test_an_unsupported_feature_raises_before_the_simulation_runs() -> None:
    """A delayed event across a change is refused when the plan is checked."""
    model = CopasiSBMLModel(source=sbml(DELAYED))
    simulation = Simulation(end=4, steps=8, changes=[Change(2, {"X": 0})])
    plan = simulation_plan(model, simulation)
    with pytest.raises(NotImplementedError, match="delayed events"):
        check_plan(plan, model)
    with pytest.raises(NotImplementedError, match="delayed events"):
        Simulator("copasi").simulate(model, simulation)
    check_plan(simulation_plan(model, Simulation(end=4, steps=8)), model)


def test_the_executor_of_the_engine_of_a_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = RoadrunnerSBMLModel(source=sbml())
    plan = simulation_plan(model, Simulation(end=1, steps=2))
    check_plan(plan, model)
    monkeypatch.setattr(model, "engine", Engine.COPASI)
    with pytest.raises(TypeError, match="is no `CopasiSBMLModel`"):
        execute_plan(plan, model, ["time"])
    monkeypatch.setattr(model, "engine", "other")
    with pytest.raises(ValueError, match="The engine 'other' has no executor"):
        execute_plan(plan, model, ["time"])
    with pytest.raises(ValueError, match="The engine 'other' has no executor"):
        check_plan(plan, model)

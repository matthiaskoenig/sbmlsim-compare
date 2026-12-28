"""The simulator with the engine core, the bindings of sbmlsim-core.

The engine core compiles a model with one of its model backends, `native-c`
or `native-jit`, and integrates it in the process. The tests run the packaged
models of `sbmlsim_compare.resources` and small probe models: the results are
repeatable bitwise, the same for both backends and the ones of roadrunner at
tight tolerances.
"""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from sbmlsim_compare.engine import Engine, UnsupportedModelError
from sbmlsim_compare.model.model_core import BACKEND, CoreSBMLModel
from sbmlsim_compare.model.tolerances import AbsoluteTolerance
from sbmlsim_compare.resources import (
    DEMO_SBML,
    HCTZ_SBML,
    MIDAZOLAM_SBML,
    REPRESSILATOR_SBML,
)
from sbmlsim_compare.result import TimecourseResult
from sbmlsim_compare.simulation import Change, Simulation, SteadyState
from sbmlsim_compare.simulator import Simulator
from sbmlsim_compare.simulator.executor import SteadyStateError
from tests.simulator.models import (
    ALGEBRAIC,
    BLOWUP,
    INDIRECT_VOLUME,
    roadrunner_simulator,
    sbml,
)

#: the root of the repository
ROOT = Path(__file__).resolve().parents[2]

#: the model backends of the engine core which the tests run
BACKENDS = ("native-c", "native-jit")

#: the packaged models with a simulation of each which moves its states: the
#: species of the demo are 0 and the models of HCTZ and midazolam, with times
#: in minutes, have no dose as loaded
MODELS: dict[str, tuple[Path, Simulation]] = {
    "demo": (
        DEMO_SBML,
        Simulation(end=100, steps=50, preinit_changes={"[e__A]": 10.0}),
    ),
    "hctz": (
        HCTZ_SBML,
        Simulation(end=1440, steps=48, changes=[Change(60, {"PODOSE_hctz": 25.0})]),
    ),
    "midazolam": (
        MIDAZOLAM_SBML,
        Simulation(end=1440, steps=48, changes=[Change(0, {"IVDOSE_mid": 5.0})]),
    ),
    "repressilator": (REPRESSILATOR_SBML, Simulation(end=200, steps=100)),
}

SEL = ["time", "[A]", "[B]", "X", "k1"]


def core_model(simulator: Simulator, source: str | Path) -> CoreSBMLModel:
    """Load a model with a simulator of the engine core as a model of the core."""
    model = simulator.load(source)
    assert isinstance(model, CoreSBMLModel)
    return model


@pytest.fixture
def simulator() -> Simulator:
    return Simulator("core")


@pytest.fixture
def model(simulator: Simulator) -> CoreSBMLModel:
    model = core_model(simulator, sbml())
    model.set_selections(SEL)
    return model


def test_the_simulator_of_the_engine_core() -> None:
    simulator = Simulator("core")
    assert simulator.engine is Engine.CORE
    assert simulator.backend is None
    model = core_model(simulator, sbml())
    assert model.backend == BACKEND
    assert "engine=core" in repr(simulator)


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("name", MODELS)
def test_a_packaged_model_is_simulated(name: str, backend: str) -> None:
    """A packaged model has a row per output time and a finite value per selection."""
    source, simulation = MODELS[name]
    simulator = Simulator("core", backend=backend)
    model = core_model(simulator, source)
    assert model.backend == backend
    result = simulator.simulate(model, simulation)
    assert isinstance(result, TimecourseResult)
    assert model.selections is not None
    assert result.columns == tuple(model.selections)
    assert result.columns[0] == "time"
    assert simulation.steps is not None
    # a change after the start is two rows of its time
    changes = sum(t > simulation.start for c in simulation.changes for t in c.times)
    assert len(result) == simulation.steps + 1 + changes
    assert result.time[0] == simulation.start
    assert result.time[-1] == simulation.end
    assert np.all(np.isfinite(result.values))


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("name", MODELS)
def test_a_simulation_is_repeatable_bitwise(name: str, backend: str) -> None:
    """A simulation again, on the model and on a model loaded again, is the same."""
    source, simulation = MODELS[name]
    simulator = Simulator("core", backend=backend)
    model = simulator.load(source)
    first = simulator.simulate(model, simulation)
    again = simulator.simulate(model, simulation)
    np.testing.assert_array_equal(again.values, first.values)
    other = Simulator("core", backend=backend)
    loaded = other.simulate(other.load(source), simulation)
    assert loaded.columns == first.columns
    np.testing.assert_array_equal(loaded.values, first.values)


@pytest.mark.parametrize("name", MODELS)
def test_the_backends_agree_bitwise(name: str) -> None:
    """The code of `native-c` and of `native-jit` computes the same numbers."""
    source, simulation = MODELS[name]
    results = []
    for backend in BACKENDS:
        simulator = Simulator("core", backend=backend)
        results.append(simulator.simulate(simulator.load(source), simulation))
    assert results[0].columns == results[1].columns
    np.testing.assert_array_equal(results[0].values, results[1].values)


@pytest.mark.parametrize("name", MODELS)
def test_the_engine_core_agrees_with_roadrunner(name: str) -> None:
    """Both engines at tight tolerances agree, by a mixed criterion.

    A value agrees within `1e-6` of itself or within `1e-9` of the largest
    value of its column, whichever is larger: a relative criterion alone
    fails on the values near 0 of a column and an absolute one alone knows
    no scale. The absolute tolerances are tight as well, the default ones
    bound the error of the small amounts of the body models at `1e-5` of a
    value.
    """
    source, simulation = MODELS[name]
    results = []
    for engine in (Engine.CORE, Engine.ROADRUNNER):
        simulator = Simulator(
            engine, relative_tolerance=1e-10, absolute_tolerance=1e-14
        )
        results.append(simulator.simulate(simulator.load(source), simulation))
    result, reference = results
    assert result.columns == reference.columns
    np.testing.assert_array_equal(result.time, reference.time)
    scale = np.max(np.abs(reference.values), axis=0)
    error = np.abs(result.values - reference.values)
    allowed = np.maximum(1e-6 * np.abs(reference.values), 1e-9 * scale)
    worst = np.unravel_index(np.argmax(error - allowed), error.shape)
    assert np.all(error <= allowed), (
        f"{reference.columns[worst[1]]} at {reference.time[worst[0]]}: "
        f"{result.values[worst]} and {reference.values[worst]}"
    )
    # the states move, the agreement is none of two constant results
    assert np.any(reference.values[-1, 1:] != reference.values[0, 1:])


def test_the_selections_of_a_model(simulator: Simulator, model: CoreSBMLModel) -> None:
    result = simulator.simulate(model, Simulation(end=1, steps=2))
    assert result.columns == tuple(SEL)
    np.testing.assert_array_equal(result.time, [0.0, 0.5, 1.0])
    np.testing.assert_array_equal(result["k1"], [0.8, 0.8, 0.8])
    model.set_selections(["time", "X"])
    narrow = simulator.simulate(model, Simulation(end=1, steps=2))
    assert narrow.columns == ("time", "X")
    np.testing.assert_array_equal(narrow["X"], result["X"])
    model.set_selections(None)
    every = simulator.simulate(model, Simulation(end=1, steps=2))
    assert set(SEL) <= set(every.columns)
    np.testing.assert_array_equal(every["[A]"], result["[A]"])
    assert model.has_selection("[A]")
    assert not model.has_selection("nope")
    with pytest.raises(ValueError, match=r"has no selections \['nope'\]"):
        model.set_selections(["time", "nope"])


def test_the_steps_of_the_integrator_are_the_output_without_a_grid(
    simulator: Simulator, model: CoreSBMLModel
) -> None:
    result = simulator.simulate(model, Simulation(end=1))
    assert len(result) > 3
    assert np.all(np.diff(result.time) > 0)
    assert result.time[0] == 0.0
    assert result.time[-1] == 1.0


def test_a_change_and_a_value_before_the_initialization(
    simulator: Simulator, model: CoreSBMLModel
) -> None:
    simulation = Simulation(
        end=1,
        steps=2,
        preinit_changes={"pinit": 7.0},
        changes=[Change(0.5, {"k1": 0.1})],
    )
    result = simulator.simulate(model, simulation)
    # the time of the change twice, the states before and after it
    assert result.time.tolist() == [0.0, 0.5, 0.5, 1.0]
    assert result["k1"].tolist() == [0.8, 0.8, 0.1, 0.1]
    # the initial assignment X = 3 * pinit follows the value
    np.testing.assert_allclose(result["X"], 21.0)
    # the values are the ones of the simulation, not of the model
    plain = simulator.simulate(model, Simulation(end=1, steps=2))
    np.testing.assert_allclose(plain["X"], 12.0)
    assert plain["k1"].tolist() == [0.8, 0.8, 0.8]
    reference = roadrunner_simulator()
    loaded = reference.load(sbml())
    loaded.set_selections(SEL)
    np.testing.assert_allclose(
        result.values,
        reference.simulate(loaded, simulation).values,
        rtol=1e-7,
        atol=1e-10,
    )


@pytest.mark.parametrize("target", ["f", "g"])
def test_a_value_before_the_initialization_changes_an_indirect_volume(
    simulator: Simulator, target: str
) -> None:
    """A concentration is converted with the volume which follows the value.

    The size of `c` follows `f` by an initial assignment and `g` two initial
    assignments deep: the concentration species `A` keeps its concentration 5
    and the substance species `N` its amount 6, as in roadrunner.
    """
    selections = ["time", "c", "A", "[A]", "N", "[N]"]
    simulation = Simulation(end=1, steps=4, preinit_changes={target: 3.0})
    model = simulator.load(sbml(INDIRECT_VOLUME))
    model.set_selections(selections)
    result = simulator.simulate(model, simulation)
    assert result["c"].tolist() == [6.0] * 5
    assert result["[A]"][0] == 5.0
    assert result["A"][0] == 30.0
    assert result["N"].tolist() == [6.0] * 5
    assert result["[N]"].tolist() == [1.0] * 5
    reference = roadrunner_simulator()
    loaded = reference.load(sbml(INDIRECT_VOLUME))
    loaded.set_selections(selections)
    np.testing.assert_allclose(
        result.values,
        reference.simulate(loaded, simulation).values,
        rtol=1e-8,
        atol=1e-12,
    )


def test_a_presimulation_starts_in_the_steady_state(
    simulator: Simulator, model: CoreSBMLModel
) -> None:
    result = simulator.simulate(
        model, Simulation(end=1, steps=2, presimulation=SteadyState())
    )
    # A + B = 2 in the steady state A = k2 / (k1 + k2) of the total
    np.testing.assert_allclose(result["[A]"], 2 * 0.6 / 1.4, rtol=1e-6)
    growth = simulator.load(sbml("model g\n  x' = 1\n  x = 0\nend"))
    with pytest.raises(SteadyStateError):
        simulator.simulate(
            growth, Simulation(end=1, presimulation=SteadyState(max_time=10))
        )


def test_a_model_with_an_algebraic_rule(simulator: Simulator) -> None:
    """`y - x = 0` determines `y` of `x' = 1` from 1, which roadrunner does not load."""
    model = simulator.load(ALGEBRAIC)
    model.set_selections(["time", "x", "y"])
    result = simulator.simulate(model, Simulation(end=2, steps=4))
    np.testing.assert_allclose(result["x"], 1.0 + result.time, rtol=1e-8)
    np.testing.assert_allclose(result["y"], result["x"], rtol=1e-8)


def test_a_target_which_is_no_symbol_is_an_error(
    simulator: Simulator, model: CoreSBMLModel
) -> None:
    with pytest.raises(ValueError, match="'nope'"):
        simulator.simulate(model, Simulation(end=1, preinit_changes={"nope": 1.0}))
    with pytest.raises(ValueError, match="'nope'"):
        simulator.compile(model, Simulation(end=1, changes=[Change(0.5, {"nope": 1})]))


def test_a_model_the_engine_does_not_support_is_an_error(
    simulator: Simulator,
) -> None:
    """A fast reaction is refused by name, a text which is no SBML as well."""
    fast = (
        sbml("model fast\n  species A = 1, B = 0\n  J: A -> B; A\nend")
        .replace("level3/version2", "level3/version1")
        .replace('level="3" version="2"', 'level="3" version="1"')
        .replace('reversible="true"', 'reversible="true" fast="true"')
    )
    assert 'fast="true"' in fast
    with pytest.raises(UnsupportedModelError, match=r"fast reaction.*\(J\)"):
        simulator.load(fast)
    with pytest.raises(UnsupportedModelError, match="cannot read the model"):
        simulator.load("<sbml/>")


def test_an_unknown_backend_is_an_error() -> None:
    with pytest.raises(ValueError, match="Unknown core model backend 'nope'"):
        Simulator("core", backend="nope").load(sbml())
    with pytest.raises(ValueError, match="only the engine core has model backends"):
        Simulator("roadrunner", backend="native-c")


def test_the_integrator_settings_reach_the_request() -> None:
    """The settings of the simulator are the settings of a request of the engine."""
    tolerance = AbsoluteTolerance(amount=1e-9, concentration=1e-8, other=1e-7)
    simulator = Simulator(
        "core",
        absolute_tolerance=tolerance,
        relative_tolerance=1e-6,
        maximum_num_steps=777,
    )
    model = core_model(simulator, sbml())
    settings = model.request_settings()
    assert settings["relative_tolerance"] == 1e-6
    assert settings["maximum_num_steps"] == 777
    # A and B are concentration species in the compartment C = 2, X is an
    # amount species
    assert model.state_ids() == ["A", "B", "X"]
    assert settings["absolute_tolerance"] == {
        "per_state": pytest.approx([1e-8 * 2, 1e-8 * 2, 1e-9], rel=1e-12)
    }
    # a setting which is set later reaches the model at its next load
    simulator.set_integrator_settings(absolute_tolerance=1e-6, initial_time_step=1e-3)
    assert simulator.load(model) is model
    settings = model.request_settings()
    assert settings["initial_time_step"] == 1e-3
    assert settings["maximum_num_steps"] == 777
    assert settings["absolute_tolerance"] == {
        "per_state": pytest.approx([2e-6, 2e-6, 1e-6], rel=1e-12)
    }
    with pytest.raises(ValueError, match=r"has no settings \['nope'\]"):
        Simulator("core", nope=1.0).load(sbml())


def test_the_tolerances_control_the_error(model: CoreSBMLModel) -> None:
    """A loose simulation differs from a tight one, within its tolerance."""
    simulation = Simulation(end=10, steps=20)
    tight = Simulator("core", relative_tolerance=1e-12, absolute_tolerance=1e-14)
    reference = tight.simulate(model, simulation)["[A]"]
    loose = Simulator("core", relative_tolerance=1e-4, absolute_tolerance=1e-6)
    result = loose.simulate(model, simulation)["[A]"]
    error = np.max(np.abs(result - reference))
    assert 0.0 < error < 1e-3
    np.testing.assert_array_equal(tight.simulate(model, simulation)["[A]"], reference)


def test_a_failed_simulation_raises_and_leaves_nothing_behind(
    simulator: Simulator,
) -> None:
    """`S' = k S^2` with `S0 = 1` goes to infinity at `1 / k`, before 1 for `k = 2`."""
    simulation = Simulation(end=1, steps=4)
    alone = simulator.simulate(simulator.load(sbml(BLOWUP)), simulation).values
    blowup = simulator.load(sbml(BLOWUP))
    with pytest.raises(RuntimeError, match="failed to simulate the model 'blowup'"):
        simulator.simulate(
            blowup, Simulation(end=1, steps=4, preinit_changes={"k": 2.0})
        )
    np.testing.assert_array_equal(simulator.simulate(blowup, simulation).values, alone)


def test_a_simulation_does_not_depend_on_the_one_before_it(
    simulator: Simulator, model: CoreSBMLModel
) -> None:
    simulation = Simulation(end=1, steps=4, preinit_changes={"a0": 2.0})
    alone = simulator.simulate(model, simulation).values
    simulator.simulate(
        model,
        Simulation(
            end=5,
            preinit_changes={"a0": 7.0, "pinit": 3.0},
            changes=[Change(1, {"k1": 5.0, "[B]": 9.0})],
            presimulation=SteadyState(),
        ),
    )
    np.testing.assert_array_equal(simulator.simulate(model, simulation).values, alone)


def test_a_plan_is_reused_and_simulated(
    simulator: Simulator, model: CoreSBMLModel
) -> None:
    simulation = Simulation(end=1, steps=4, changes=[Change(0.5, {"k1": 0.1})])
    plan = simulator.compile(model, simulation)
    assert plan.change_times == (0.5,)
    first = simulator._plan_of(model, simulation)
    equal = Simulation(end=1, steps=4, changes=[Change(0.5, {"k1": 0.1})])
    assert simulator._plan_of(model, equal) is first
    np.testing.assert_array_equal(
        simulator.simulate(model, plan).values,
        simulator.simulate(model, simulation).values,
    )


#: the modules which a simulation of the engine core never imports
NOT_IMPORTED = (
    "sbmlsim",
    "roadrunner",
    "libsbml",
    "sympy",
    "pandas",
    "xarray",
    "pint",
    "sbmlutils",
    "pkpdutils",
)

SCRIPT = """
import json
import sys

from sbmlsim_compare.resources import DEMO_SBML
from sbmlsim_compare.simulation import Simulation
from sbmlsim_compare.simulator import Simulator

simulator = Simulator("core")
result = simulator.simulate(simulator.load(DEMO_SBML), Simulation(end=10, steps=10))
assert len(result) == 11
print(json.dumps(sorted({name.partition(".")[0] for name in sys.modules})))
"""


@pytest.fixture(scope="module")
def imported() -> set[str]:
    """Get the modules which a fresh process imported to simulate with the core."""
    process = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=300,
        check=False,
    )
    assert process.returncode == 0, process.stderr
    return set(json.loads(process.stdout.strip().splitlines()[-1]))


@pytest.mark.parametrize("module", NOT_IMPORTED)
def test_a_simulation_of_the_core_does_not_import(
    imported: set[str], module: str
) -> None:
    """The engine core runs without sbmlsim, its stack and every other engine."""
    assert "sbmlsim_core" in imported
    assert module not in imported

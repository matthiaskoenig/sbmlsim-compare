"""The simulator loads a model, compiles a simulation and runs it, here with roadrunner.

The tests of what roadrunner itself does on one loaded model: its selections,
its tolerance vector, the regeneration of its model and the independence of a
simulation of the ones before it, bitwise. The engine core is tested in
`test_simulator_core.py`, the other engines in `test_simulator_engines.py`.
"""

import ctypes
import gc
import sys
import weakref
from pathlib import Path
from typing import Any

import libsbml
import numpy as np
import pytest
import roadrunner

import sbmlsim_compare.simulator.simulator as simulator_module
from sbmlsim_compare.engine import DEFAULT_ENGINE, Engine
from sbmlsim_compare.model import AbstractModel
from sbmlsim_compare.model.model_roadrunner import (
    RoadrunnerSBMLModel,
    executable_model,
)
from sbmlsim_compare.model.tolerances import AbsoluteTolerance
from sbmlsim_compare.result import TimecourseResult
from sbmlsim_compare.simulation import Change, Simulation, SteadyState
from sbmlsim_compare.simulator import Simulator
from sbmlsim_compare.simulator.executor import SteadyStateError
from sbmlsim_compare.simulator.plan import Plan
from tests.simulator.models import (
    BLOWUP,
    DELAYED_EVENT_RULE,
    EVENTS_AT_T0,
    FRACTIONS_BEFORE,
    OTHER_BODY_WEIGHT,
    PIECEWISE_SWITCH,
    PROBE,
    SPECIES_KINDS,
    TOLERANCE_PROBE,
    VOLUME,
    VOLUME_OF_A_RULE,
    VOLUME_OF_THE_REST,
    roadrunner_model,
    roadrunner_simulator,
    sbml,
    sbml_minutes,
)

SEL = ["time", "[A]", "[B]", "X", "k1"]


@pytest.fixture
def model() -> RoadrunnerSBMLModel:
    model = RoadrunnerSBMLModel(source=sbml())
    model.set_selections(SEL)
    return model


@pytest.fixture
def simulator() -> Simulator:
    return roadrunner_simulator()


def _c_output(capfd: pytest.CaptureFixture[str]) -> str:
    """Take the output of C of a simulation which failed.

    The streams of C are flushed with POSIX ctypes; on Windows the output of
    C which is still buffered is not taken.
    """
    if sys.platform != "win32":
        ctypes.CDLL(None).fflush(None)
    captured = capfd.readouterr()
    return captured.out + captured.err


def test_the_default_engine_is_roadrunner() -> None:
    simulator = Simulator()
    assert simulator.engine is DEFAULT_ENGINE is Engine.ROADRUNNER
    assert simulator.backend is None
    assert simulator.integrator_settings == {
        "absolute_tolerance": AbsoluteTolerance(),
        "relative_tolerance": 1e-10,
    }
    assert "engine=roadrunner" in repr(simulator)


def test_the_selections_of_a_model() -> None:
    model = RoadrunnerSBMLModel(source=sbml())
    assert model.selections is not None
    every = list(model.selections)
    model.set_selections(["time", "X"])
    assert model.selections == ["time", "X"]
    assert list(model.r_loaded.timeCourseSelections) == ["time", "X"]
    model.set_selections(None)
    assert model.selections == every


@pytest.mark.parametrize(
    "selections", [["[A]", "time", "X"], ["[A]", "X", "time"], ["time", "[A]", "X"]]
)
def test_the_columns_are_the_selections_with_the_time_first(
    simulator: Simulator, model: RoadrunnerSBMLModel, selections: list[str]
) -> None:
    """The time is the first column of a result, a later selection of it is kept."""
    model.set_selections(selections)
    result = simulator.simulate(model, Simulation(end=1, steps=2))
    expected = selections if selections[0] == "time" else ["time", *selections]
    assert result.columns == tuple(expected)
    assert result.values.shape == (3, len(expected))
    np.testing.assert_array_equal(result.time, [0.0, 0.5, 1.0])
    for k, column in enumerate(expected):
        if column == "time":
            np.testing.assert_array_equal(result.values[:, k], result.time)


@pytest.mark.parametrize("steps", [2, None])
def test_a_model_which_selects_only_the_time(
    simulator: Simulator, model: RoadrunnerSBMLModel, steps: int | None
) -> None:
    model.set_selections(["time"])
    result = simulator.simulate(model, Simulation(end=1, steps=steps))
    assert result.columns == ("time",)
    if steps is None:
        assert result.time[0] == 0.0 and result.time[-1] == pytest.approx(1.0)
    else:
        np.testing.assert_array_equal(result.time, [0.0, 0.5, 1.0])


def test_simulate_is_one_timecourse(
    simulator: Simulator, model: RoadrunnerSBMLModel
) -> None:
    result = simulator.simulate(model, Simulation(end=1, steps=2))
    assert isinstance(result, TimecourseResult)
    assert result.columns == tuple(SEL)
    assert len(result) == 3
    np.testing.assert_array_equal(result["k1"], [0.8, 0.8, 0.8])
    with pytest.raises(KeyError):
        result["nope"]


def test_the_steps_of_the_integrator_are_the_output_without_a_grid(
    simulator: Simulator, model: RoadrunnerSBMLModel
) -> None:
    result = simulator.simulate(model, Simulation(end=1))
    assert len(result) > 3
    assert np.all(np.diff(result.time) > 0)
    assert result.time[0] == 0.0 and result.time[-1] == pytest.approx(1.0)


def test_a_change_at_a_time(simulator: Simulator, model: RoadrunnerSBMLModel) -> None:
    result = simulator.simulate(
        model, Simulation(end=1, steps=2, changes=[Change(0.5, {"k1": 0.1})])
    )
    # the time of the change twice, the states before and after it
    assert result.time.tolist() == [0.0, 0.5, 0.5, 1.0]
    assert result["k1"].tolist() == [0.8, 0.8, 0.1, 0.1]


def test_a_change_at_a_time_wins_over_a_value_before_the_initialization(
    simulator: Simulator, model: RoadrunnerSBMLModel
) -> None:
    result = simulator.simulate(
        model,
        Simulation(
            end=1,
            steps=2,
            preinit_changes={"k1": 0.3},
            changes=[Change(0.5, {"k1": 0.1})],
        ),
    )
    assert result["k1"].tolist() == [0.3, 0.3, 0.1, 0.1]


def test_a_presimulation_starts_in_the_steady_state(
    simulator: Simulator, model: RoadrunnerSBMLModel
) -> None:
    result = simulator.simulate(
        model, Simulation(end=1, steps=2, presimulation=SteadyState())
    )
    # A + B = 2 in the steady state A = k2 / (k1 + k2) of the total
    np.testing.assert_allclose(result["[A]"], 2 * 0.6 / 1.4, rtol=1e-5)
    growth = RoadrunnerSBMLModel(source=sbml("model g\n  x' = 1\n  x = 0\nend"))
    with pytest.raises(SteadyStateError):
        simulator.simulate(
            growth, Simulation(end=1, presimulation=SteadyState(max_time=10))
        )


def test_a_target_which_is_no_symbol_is_an_error(
    simulator: Simulator, model: RoadrunnerSBMLModel
) -> None:
    for simulation in (
        Simulation(end=1, steps=2, preinit_changes={"nope": 1.0}),
        Simulation(end=1, steps=2, changes=[Change(0.5, {"nope": 1.0})]),
    ):
        with pytest.raises(ValueError, match="'nope'"):
            simulator.simulate(model, simulation)
        with pytest.raises(ValueError, match="'nope'"):
            simulator.compile(model, simulation)


def test_a_definition_which_does_not_fit_is_an_error() -> None:
    with pytest.raises(ValueError, match="not before its end"):
        Simulation(start=1, end=1)
    with pytest.raises(ValueError, match="not both"):
        Simulation(end=1, steps=2, times=[0, 1])
    with pytest.raises(ValueError, match="at least 1"):
        Simulation(end=1, steps=0)
    with pytest.raises(ValueError, match="no values"):
        Change(0.5, {})
    with pytest.raises(ValueError, match="no times"):
        Change([], {"k1": 1.0})
    with pytest.raises(ValueError, match="initialized once"):
        Simulation(
            end=1,
            preinit_changes={"k1": 1.0},
            presimulation=SteadyState(preinit_changes={"k1": 2.0}),
        )
    # a value is a number in the unit of the model, a formula is none
    with pytest.raises(ValueError, match="could not convert"):
        Change(0.5, {"k1": "2 * k1"})  # ty: ignore[invalid-argument-type]


def test_a_failed_simulation_raises_and_leaves_nothing_behind(
    capfd: pytest.CaptureFixture[str],
) -> None:
    """A simulation which fails does not change the simulations after it.

    `S' = k S^2` with `S0 = 1` goes to infinity at the time `1 / k`: the
    integration to 1 fails for `k = 2`.
    """
    simulator = roadrunner_simulator()
    simulation = Simulation(end=1, steps=4)
    alone = simulator.simulate(
        RoadrunnerSBMLModel(source=sbml(BLOWUP)), simulation
    ).values
    blowup = RoadrunnerSBMLModel(source=sbml(BLOWUP))
    try:
        with pytest.raises(RuntimeError):
            simulator.simulate(
                blowup, Simulation(end=1, steps=4, preinit_changes={"k": 2.0})
            )
    finally:
        output = _c_output(capfd)
    # the messages of SUNDIALS follow the log level of roadrunner (2.11); on
    # windows the output of C is not flushed, see `_c_output`
    if sys.platform != "win32":
        assert "cvodes" not in output
    np.testing.assert_array_equal(simulator.simulate(blowup, simulation).values, alone)


def test_a_simulation_keeps_the_log_level_of_roadrunner(
    simulator: Simulator, model: RoadrunnerSBMLModel
) -> None:
    level = roadrunner.Logger.getLevel()
    try:
        roadrunner.Logger.setLevel(roadrunner.Logger.LOG_ERROR)
        simulator.simulate(model, Simulation(end=1, steps=2))
        assert roadrunner.Logger.getLevel() == roadrunner.Logger.LOG_ERROR
    finally:
        roadrunner.Logger.setLevel(level)


def test_the_objects_of_the_user_are_not_changed(
    simulator: Simulator, model: RoadrunnerSBMLModel
) -> None:
    simulation = Simulation(
        end=1, steps=2, preinit_changes={"a0": 2.0}, changes=[Change(0.5, {"k1": 0.1})]
    )
    assert model.selections is not None
    before = (simulation.to_dict(), simulation.key(), list(model.selections))
    simulator.simulate(model, simulation)
    assert (simulation.to_dict(), simulation.key(), list(model.selections)) == before


def test_the_changes_of_a_model_are_defaults(
    simulator: Simulator, tmp_path: Path
) -> None:
    path = tmp_path / "probe.xml"
    path.write_text(sbml(), encoding="utf-8")
    abstract = AbstractModel(source=path, changes={"b0": 3.0})
    result = simulator.simulate(abstract, Simulation(end=1, steps=2))
    assert result["[B]"][0] == pytest.approx(3.0)
    # the simulation sets the target, its value wins
    result = simulator.simulate(
        abstract, Simulation(end=1, steps=2, preinit_changes={"b0": 4.0})
    )
    assert result["[B]"][0] == pytest.approx(4.0)


def test_the_integrator_settings_reach_the_model(model: RoadrunnerSBMLModel) -> None:
    tolerance = AbsoluteTolerance(ids={"A": 1e-14})
    simulator = roadrunner_simulator(
        absolute_tolerance=tolerance, relative_tolerance=1e-8
    )
    assert simulator.load(model) is model
    assert model.absolute_tolerance == tolerance
    assert model.r_loaded.getIntegrator().getValue("relative_tolerance") == 1e-8


def test_an_unknown_setting_is_an_error(model: RoadrunnerSBMLModel) -> None:
    with pytest.raises(ValueError, match="no settings"):
        roadrunner_simulator(nope=1.0).simulate(model, Simulation(end=1))


def test_the_arguments_are_checked(simulator: Simulator) -> None:
    with pytest.raises(ValueError, match="Unknown engine 'nope'"):
        Simulator("nope")
    with pytest.raises(ValueError, match="only the engine core has model backends"):
        Simulator("roadrunner", backend="native-c")
    with pytest.raises(ValueError, match="Unsupported model type"):
        simulator.load(1.0)  # ty: ignore[invalid-argument-type]


def test_a_compiled_plan_is_simulated_as_its_simulation(
    simulator: Simulator, model: RoadrunnerSBMLModel
) -> None:
    simulation = Simulation(
        end=1, steps=4, preinit_changes={"a0": 2.0}, changes=[Change(0.5, {"k1": 0.1})]
    )
    plan = simulator.compile(model, simulation)
    assert isinstance(plan, Plan)
    assert plan.assigned == {"a0", "k1"}
    assert plan.change_times == (0.5,)
    np.testing.assert_array_equal(
        simulator.simulate(model, plan).values,
        simulator.simulate(model, simulation).values,
    )


def test_repeated_simulations_reuse_plans_only_for_matching_inputs(
    simulator: Simulator,
    model: RoadrunnerSBMLModel,
) -> None:
    """Reuse a plan across equivalent calls, never outputs or other models."""
    first = simulator._plan_of(model, Simulation(end=1, steps=4))
    assert simulator._plan_of(model, Simulation(end=1, steps=4)) is first
    assert simulator._plan_of(model, Simulation(end=1, steps=5)) is not first
    changed = Simulation(end=1, steps=4, preinit_changes={"k1": 0.25})
    assert simulator._plan_of(model, changed) is not first
    other = RoadrunnerSBMLModel(source=sbml())
    assert simulator._plan_of(other, Simulation(end=1, steps=4)) is not first
    before = simulator.simulate(model, Simulation(end=1, steps=4))
    model.set_selections(["time", "[A]"])
    after = simulator.simulate(model, Simulation(end=1, steps=4))
    assert after.columns == ("time", "[A]")
    np.testing.assert_array_equal(after.values, before.values[:, :2])


def test_the_plans_of_a_model_are_bounded_and_compiled_once(
    simulator: Simulator, model: RoadrunnerSBMLModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[Simulation] = []
    simulation_plan = simulator_module.simulation_plan

    def counting(loaded: Any, simulation: Simulation) -> Plan:
        calls.append(simulation)
        return simulation_plan(loaded, simulation)

    monkeypatch.setattr(simulator_module, "simulation_plan", counting)
    simulation = Simulation(end=1, steps=2)
    for _ in range(3):
        simulator.simulate(model, simulation)
    assert len(calls) == 1
    # the plans compiled last are kept, the first one is dropped
    for steps in range(3, 3 + simulator_module.PLAN_CACHE):
        simulator._plan_of(model, Simulation(end=1, steps=steps))
    assert len(simulator._plans[model]) == simulator_module.PLAN_CACHE
    calls.clear()
    simulator.simulate(model, simulation)
    assert len(calls) == 1
    # a model with changes is compiled afresh, they are no part of the key
    changed = roadrunner_model(
        simulator.load(AbstractModel(source=sbml(), changes={"b0": 3.0}))
    )
    calls.clear()
    simulator.simulate(changed, simulation)
    simulator.simulate(changed, simulation)
    assert len(calls) == 2


# the tolerances of the integrator, on Simulator.load and simulate


def test_the_roadrunner_instance_follows_a_derived_model(
    simulator: Simulator, model: RoadrunnerSBMLModel
) -> None:
    """A model which is derived for a pre-initialization change is the one run."""
    tolerances = _vector(model)
    result = simulator.simulate(
        model, Simulation(end=1, preinit_changes={"pinit": 7.0}, times=[0])
    )
    assert result["X"][0] == pytest.approx(21.0)
    # the change is no change of the model: X = 3 * pinit = 3 * 2 * f
    result = simulator.simulate(model, Simulation(end=1, times=[0]))
    assert result["X"][0] == pytest.approx(12.0)
    assert _vector(model) == tolerances


def _vector(model: RoadrunnerSBMLModel) -> dict[str, float]:
    """Get the absolute tolerances which CVODE uses by the id of its state."""
    integrator = model.r_loaded.getIntegrator()
    return dict(
        zip(
            model.state_ids(),
            (float(v) for v in integrator.getAbsoluteToleranceVector()),
            strict=True,
        )
    )


def test_integrator_settings_are_passed_on_and_kept(tmp_path: Path) -> None:
    """Every setting of the integrator reaches roadrunner, also for a later model."""
    path = tmp_path / "probe.xml"
    path.write_text(sbml(), encoding="utf-8")
    simulator = roadrunner_simulator(initial_time_step=1e-9)
    simulator.set_integrator_settings(maximum_num_steps=1234)
    # a new model for every load of a path; the model keeps the instance of
    # roadrunner which owns the integrator
    model = roadrunner_model(simulator.load(path))
    integrator = model.r_loaded.getIntegrator()
    assert integrator.getValue("initial_time_step") == pytest.approx(1e-9)
    assert integrator.getValue("maximum_num_steps") == 1234
    assert integrator.getValue("relative_tolerance") == 1e-10


def test_the_tolerance_of_every_state_reaches_cvode(tmp_path: Path) -> None:
    """The tolerances per state are the vector of CVODE, after a new model too."""
    path = tmp_path / "tolerances.xml"
    path.write_text(sbml(TOLERANCE_PROBE), encoding="utf-8")
    tolerance = AbsoluteTolerance(amount=1e-9, concentration=1e-8, other=1e-7)
    simulator = roadrunner_simulator(absolute_tolerance=tolerance)
    # A and S are concentration species in C = 2 and U = 1e-12 (raised to
    # 2e-6), X an amount species, D a parameter with a rate rule, which
    # roadrunner integrates before the species
    expected = {"A": 1e-8 * 2, "S": 1e-8 * 2e-6, "X": 1e-9, "D": 1e-7}
    model = roadrunner_model(simulator.load(path))
    assert _vector(model) == pytest.approx(expected, rel=1e-12, abs=0)
    model = roadrunner_model(simulator.load(path))
    assert _vector(model) == pytest.approx(expected, rel=1e-12, abs=0)


def test_a_float_tolerance_is_the_same_for_every_kind(tmp_path: Path) -> None:
    """The scaling of roadrunner by the initial values is not used."""
    path = tmp_path / "tolerances.xml"
    path.write_text(sbml(TOLERANCE_PROBE), encoding="utf-8")
    model = roadrunner_model(roadrunner_simulator(absolute_tolerance=1e-10).load(path))
    expected = {"A": 1e-10 * 2, "S": 1e-10 * 2e-6, "X": 1e-10, "D": 1e-10}
    assert _vector(model) == pytest.approx(expected, rel=1e-12, abs=0)


#: a species which decays and a constant with a rate rule, which roadrunner
#: integrates before the species
DECAY = """
model decay
  compartment C = 1;
  species A in C;
  A = 1; P = 1
  P' = 0
  J: A -> ; A
end
"""


def test_the_tolerance_of_a_state_controls_that_state(tmp_path: Path) -> None:
    """A loose tolerance of one state does not loosen the error of another."""
    path = tmp_path / "decay.xml"
    path.write_text(sbml(DECAY), encoding="utf-8")
    tolerance = AbsoluteTolerance(
        amount=1e-12, concentration=1e-12, other=1e-12, ids={"P": 1e-2}
    )
    simulator = roadrunner_simulator(
        absolute_tolerance=tolerance, relative_tolerance=1e-6
    )
    result = simulator.simulate(path, Simulation(end=30, steps=30))
    error = np.abs(result["[A]"] - np.exp(-result.time))
    assert np.max(error) < 1e-5


def test_a_degenerate_compartment_is_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A compartment whose volume is raised to the floor is logged once per model."""
    path = tmp_path / "tolerances.xml"
    path.write_text(sbml(TOLERANCE_PROBE), encoding="utf-8")
    with caplog.at_level("WARNING"):
        simulator = roadrunner_simulator()
        model = simulator.load(path)
        simulator.set_integrator_settings(absolute_tolerance=1e-9)
        simulator.load(model)
    messages = [r.getMessage() for r in caplog.records if "'U'" in r.getMessage()]
    assert len(messages) == 1


@pytest.mark.parametrize("volume", ["C = 2*f", "C := 2*f"])
def test_the_tolerances_are_the_ones_of_the_model_as_loaded(volume: str) -> None:
    """The volumes of the simulation before do not set the tolerances (sbmlsim#292).

    roadrunner answers the initial volume of a compartment with an initial
    assignment or an assignment rule from the current parameters, i.e. from
    the pre-initialization of the simulation before.
    """
    model = RoadrunnerSBMLModel(source=sbml(VOLUME.replace("C = 2*f", volume)))
    simulator = roadrunner_simulator(absolute_tolerance=1e-6)
    simulator.load(model)
    loaded = _vector(model)
    assert loaded == pytest.approx({"A": 1e-6 * 2}, rel=1e-12, abs=0)
    simulator.simulate(model, Simulation(end=1, steps=2, preinit_changes={"f": 100.0}))
    assert list(executable_model(model.r_loaded).getCompartmentInitVolumes()) == [200.0]
    simulator.load(model)
    assert _vector(model) == loaded
    # another tolerance is computed from the volumes as loaded as well
    simulator.set_integrator_settings(absolute_tolerance=1e-7)
    simulator.load(model)
    assert _vector(model) == pytest.approx({"A": 1e-7 * 2}, rel=1e-12, abs=0)


def test_a_simulation_does_not_depend_on_the_one_before_it() -> None:
    """The same simulation after one of another volume is the same, bitwise (sbmlsim#292)."""
    simulation = Simulation(end=10, steps=20, preinit_changes={"f": 3.0})
    other = Simulation(end=10, steps=20, preinit_changes={"f": 100.0})

    def last(*simulations: Simulation) -> np.ndarray:
        model = RoadrunnerSBMLModel(source=sbml(VOLUME))
        model.set_selections(["time", "[A]"])
        simulator = roadrunner_simulator(
            absolute_tolerance=1e-6, relative_tolerance=1e-6
        )
        results = [simulator.simulate(model, s) for s in simulations]
        return results[-1]["[A]"]

    alone = last(simulation)
    np.testing.assert_array_equal(last(other, simulation), alone)
    np.testing.assert_array_equal(last(simulation, simulation), alone)


def test_a_simulation_does_not_depend_on_the_body_weight_before_it() -> None:
    """A simulation after one of another body weight is the same, bitwise (sbmlsim#303).

    roadrunner's resetAll evaluates the initial assignment of the volume of
    `S` with the body weight of the simulation before, and the amount of `S`
    differs from the amount as loaded in the last bits; a reset restores the
    values of the model as loaded.
    """
    simulation = Simulation(end=10, steps=20)
    other = Simulation(end=10, steps=20, preinit_changes={"BW": OTHER_BODY_WEIGHT})

    def last(*simulations: Simulation) -> np.ndarray:
        model = RoadrunnerSBMLModel(source=sbml(VOLUME_OF_A_RULE))
        model.set_selections(["time", "S", "[S]"])
        simulator = roadrunner_simulator()
        results = [simulator.simulate(model, s) for s in simulations]
        return np.column_stack([results[-1][k] for k in ("S", "[S]")])

    alone = last(simulation)
    np.testing.assert_array_equal(last(other, simulation), alone)
    np.testing.assert_array_equal(last(simulation, other, simulation), alone)


@pytest.mark.parametrize("before", FRACTIONS_BEFORE)
def test_a_simulation_does_not_depend_on_the_volume_of_a_rule_before_it(
    before: float,
) -> None:
    """A simulation after one of other volume fractions is the simulation alone (sbmlsim#318).

    roadrunner's resetAll computes the amount of the concentration species
    `S` from the fractions of the simulation before, and roadrunner reads and
    writes the amount through the current volume of its compartment, so the
    amount as loaded which the restore of sbmlsim#303 sees under the volume
    as loaded differs in the last bits under the volume of the next
    simulation. The parameters and the compartments as loaded are set back
    before the reset.
    """

    def last(*fractions: float) -> np.ndarray:
        model = RoadrunnerSBMLModel(source=sbml(VOLUME_OF_THE_REST))
        model.set_selections(["time", "S", "[S]"])
        simulator = roadrunner_simulator()
        results = [
            simulator.simulate(
                model, Simulation(end=10, steps=20, preinit_changes={"FVpa": value})
            )
            for value in fractions
        ]
        return np.column_stack([results[-1][k] for k in ("S", "[S]")])

    np.testing.assert_array_equal(last(before, 0.005), last(0.005))


def _piecewise_switch(alive: bool, source: str | Path) -> np.ndarray:
    """Get the simulation of `PIECEWISE_SWITCH`, with another instance alive or alone."""
    gc.collect()
    other = RoadrunnerSBMLModel(source=source) if alive else None
    model = RoadrunnerSBMLModel(source=source)
    model.set_selections(["time", "A"])
    result = roadrunner_simulator().simulate(model, Simulation(end=10, steps=20))
    del other
    return result["A"]


@pytest.mark.parametrize("from_file", [False, True])
def test_a_simulation_does_not_depend_on_another_instance_of_its_model(
    from_file: bool, tmp_path: Path
) -> None:
    """A model loaded while another instance of it is alive simulates the same (sbmlsim#313).

    roadrunner 2.10 takes the compiled model of a new instance from its cache
    in the process when another instance of the same SBML is alive, and gives
    such an instance no piecewise triggers, so CVODE does not stop at the
    switch of `k`. Every model is compiled, the SBML itself and a file
    without initial assignments, which roadrunner loads from its path.
    """
    source: str | Path = sbml(PIECEWISE_SWITCH)
    if from_file:
        source = tmp_path / "piecewise_switch.xml"
        source.write_text(sbml(PIECEWISE_SWITCH), encoding="utf-8")
    np.testing.assert_array_equal(
        _piecewise_switch(True, source), _piecewise_switch(False, source)
    )


def test_a_simulation_does_not_depend_on_the_compartment_before_it() -> None:
    """A simulation after one which resized a compartment is the simulation alone (sbmlsim#300).

    The first simulation sets the compartment `V`, with the concentrations it
    keeps, and the body weight; `R = 3 [F]` is the species of an assignment
    rule in it, which roadrunner refuses to set. The simulations after it on
    the same loaded model are the simulations alone, bitwise.
    """
    selections = ["V", "BW", "F", "[F]", "[R]", "N", "k"]

    def simulation(volume: float, body_weight: float) -> Simulation:
        return Simulation(
            end=10, steps=20, preinit_changes={"V": volume, "BW": body_weight}
        )

    def last(*points: tuple[float, float]) -> np.ndarray:
        model = RoadrunnerSBMLModel(source=sbml(SPECIES_KINDS))
        model.set_selections(["time", *selections])
        simulator = roadrunner_simulator()
        results = [simulator.simulate(model, simulation(*point)) for point in points]
        return results[-1].values

    points = [(20.0, 100.0), (30.0, 150.0), (10.0, 60.0)]
    np.testing.assert_array_equal(last(*points[:2]), last(points[1]))
    np.testing.assert_array_equal(last(*points), last(points[2]))


def test_the_size_of_a_compartment_with_a_species_of_an_assignment_rule() -> None:
    """A body weight resizes a compartment with a species of an assignment rule.

    The compartment `V = 0.2 BW` follows the body weight, `R = 3 [F]` is the
    species of an assignment rule in it, which roadrunner refuses to set
    (sbmlsim#300). The simulations run on one loaded model, `[F]` decays as
    `2 exp(-k t / V)`.
    """
    model = RoadrunnerSBMLModel(source=sbml(SPECIES_KINDS))
    model.set_selections(["time", "V", "[F]", "[R]"])
    simulator = roadrunner_simulator(absolute_tolerance=1e-10, relative_tolerance=1e-10)
    for body_weight in (50.0, 150.0, 75.0):
        result = simulator.simulate(
            model, Simulation(end=10, steps=10, preinit_changes={"BW": body_weight})
        )
        volume = 0.2 * body_weight
        concentration = 2.0 * np.exp(-0.1 * 10 / volume)
        assert result["V"][-1] == pytest.approx(volume)
        assert result["[F]"][-1] == pytest.approx(concentration, rel=1e-6)
        assert result["[R]"][-1] == pytest.approx(3 * concentration, rel=1e-6)


def _events_at_t0() -> RoadrunnerSBMLModel:
    model = RoadrunnerSBMLModel(source=sbml(EVENTS_AT_T0))
    model.set_selections(["time", "P1"])
    return model


@pytest.mark.parametrize(
    "end", [10.0, 1.0], ids=["after the events", "before the delayed events"]
)
def test_a_simulation_after_another_fires_the_events_at_t0(end: float) -> None:
    """Every simulation of a loaded model fires the events at t0 at 0, once (sbmlsim#305).

    roadrunner's reset queues the events at t0 at the start of the last
    integration of the simulation before, the end of a simulation with events,
    and keeps the events of the simulation before which are still pending
    when it ends before them.
    """
    simulator = roadrunner_simulator()
    simulation = Simulation(end=10, steps=10)
    alone = simulator.simulate(_events_at_t0(), simulation)["P1"]
    assert alone[-1] == 25.0
    model = _events_at_t0()
    simulator.simulate(model, Simulation(end=end, steps=10))
    for _ in range(2):
        repeated = simulator.simulate(model, simulation)["P1"]
        np.testing.assert_array_equal(repeated, alone)


@pytest.mark.parametrize("value", [1.5, 2.0, 3.0])
def test_every_value_of_a_parameter_fires_the_events_at_t0(value: float) -> None:
    """A simulation of a model with events at t0 after others is the one alone (sbmlsim#305)."""
    simulator = roadrunner_simulator()

    def simulation(p1: float) -> Simulation:
        return Simulation(end=10, steps=10, preinit_changes={"P1": p1})

    alone = simulator.simulate(_events_at_t0(), simulation(value))["P1"]
    assert alone[-1] == 25.0
    model = _events_at_t0()
    for other in (1.5, 2.0, 3.0):
        simulator.simulate(model, simulation(other))
    np.testing.assert_array_equal(
        simulator.simulate(model, simulation(value))["P1"], alone
    )


def test_an_initialization_between_two_simulations_leaves_no_pending_event() -> None:
    """The pending events are discarded also after an initialization without simulation.

    After a simulation which ends before the delayed events at t0 fired, a
    direct initialization initializes the model without simulating it
    (sbmlsim#305).
    """
    simulator = roadrunner_simulator()
    simulation = Simulation(end=10, steps=10)
    alone = simulator.simulate(_events_at_t0(), simulation)["P1"]
    model = _events_at_t0()
    simulator.simulate(model, Simulation(end=1.0, steps=10))
    model.initialize([])
    repeated = simulator.simulate(model, simulation)["P1"]
    np.testing.assert_array_equal(repeated, alone)


def _delayed_event_rule() -> RoadrunnerSBMLModel:
    model = RoadrunnerSBMLModel(source=sbml(DELAYED_EVENT_RULE))
    model.set_selections(["time", "A", "[R]"])
    return model


def test_a_longer_simulation_of_a_model_with_a_delayed_event_and_a_rule_species() -> (
    None
):
    """A simulation beyond the one before runs on a model with a species of a rule.

    A model with an event with a delay is generated again before such a
    simulation, and roadrunner restores a vector of absolute tolerances with
    `setIndividualTolerance`, which raised for a species of an assignment
    rule up to libroadrunner 2.10 (sbmlsim#305).
    """
    simulator = roadrunner_simulator()
    simulation = Simulation(end=10, steps=10)
    alone = simulator.simulate(_delayed_event_rule(), simulation)["A"]
    model = _delayed_event_rule()
    simulator.simulate(model, Simulation(end=1.0, steps=10))
    longer = simulator.simulate(model, simulation)["A"]
    np.testing.assert_array_equal(longer, alone)
    steady = Simulation(end=10, steps=10, presimulation=SteadyState())
    first = simulator.simulate(model, steady)["A"]
    np.testing.assert_array_equal(simulator.simulate(model, steady)["A"], first)


def test_a_failed_regeneration_keeps_the_tolerances(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A regeneration which raises leaves the absolute tolerances of the package (sbmlsim#305).

    When it raises, the vector is set again, and the next simulation
    regenerates the model.
    """
    simulator = roadrunner_simulator()
    simulation = Simulation(end=10, steps=10)
    alone = simulator.simulate(_delayed_event_rule(), simulation)["A"]
    model = _delayed_event_rule()
    simulator.simulate(model, Simulation(end=1.0, steps=10))
    integrator = model.r_loaded.getIntegrator()
    vector = list(integrator.getAbsoluteToleranceVector())

    def fail(self: roadrunner.RoadRunner, *args: Any) -> None:
        raise RuntimeError("regeneration failed")

    with monkeypatch.context() as patch:
        patch.setattr(roadrunner.RoadRunner, "regenerateModel", fail)
        with pytest.raises(Exception, match="regeneration failed"):
            simulator.simulate(model, simulation)
    assert list(integrator.getAbsoluteToleranceVector()) == vector
    longer = simulator.simulate(model, simulation)["A"]
    np.testing.assert_array_equal(longer, alone)


def test_a_compartment_without_a_volume_does_not_set_the_tolerances_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An undefined initial volume, `NaN`, is the same volume at every run."""
    calls: list[AbsoluteTolerance] = []
    set_absolute_tolerance = RoadrunnerSBMLModel._set_absolute_tolerance

    def spy(self: RoadrunnerSBMLModel, tolerance: AbsoluteTolerance) -> None:
        calls.append(tolerance)
        set_absolute_tolerance(self, tolerance)

    monkeypatch.setattr(RoadrunnerSBMLModel, "_set_absolute_tolerance", spy)
    doc: libsbml.SBMLDocument = libsbml.readSBMLFromString(
        sbml(VOLUME.replace("compartment C", "compartment C, U"))
    )
    # a membrane has the size NaN
    doc.getModel().getCompartment("U").setSize(float("nan"))
    model = RoadrunnerSBMLModel(source=libsbml.writeSBMLToString(doc))
    volumes = executable_model(model.r_loaded).getCompartmentInitVolumes()
    assert np.isnan(
        volumes[list(executable_model(model.r_loaded).getCompartmentIds()).index("U")]
    )
    simulator = roadrunner_simulator()
    simulation = Simulation(end=1, steps=2)
    simulator.simulate(model, simulation)
    calls.clear()
    simulator.simulate(model, simulation)
    simulator.simulate(model, simulation)
    assert calls == []


def test_the_tolerances_are_set_once_per_roadrunner_instance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A simulation does not set the tolerances again, a change of them does."""
    calls: list[AbsoluteTolerance] = []
    set_absolute_tolerance = RoadrunnerSBMLModel._set_absolute_tolerance

    def spy(self: RoadrunnerSBMLModel, tolerance: AbsoluteTolerance) -> None:
        calls.append(tolerance)
        set_absolute_tolerance(self, tolerance)

    monkeypatch.setattr(RoadrunnerSBMLModel, "_set_absolute_tolerance", spy)
    model = RoadrunnerSBMLModel(source=sbml())
    tolerance = AbsoluteTolerance(amount=1e-9, concentration=1e-8, other=1e-7)
    simulator = roadrunner_simulator(absolute_tolerance=tolerance)
    simulation = Simulation(end=1, steps=2)
    calls.clear()
    simulator.simulate(model, simulation)
    expected = _vector(model)
    simulator.simulate(model, simulation)
    simulator.load(model)
    assert calls == [tolerance]
    # a change of the setting
    simulator.set_integrator_settings(absolute_tolerance=1e-6)
    simulator.simulate(model, simulation)
    assert calls == [tolerance, AbsoluteTolerance.of(1e-6)]
    assert set(_vector(model).values()) == {1e-6 * 2, 1e-6}
    # the tolerances of the integrator changed elsewhere
    simulator.set_integrator_settings(absolute_tolerance=tolerance)
    simulator.simulate(model, simulation)
    integrator = model.r_loaded.getIntegrator()
    integrator.setValue("absolute_tolerance", 1e-3)
    integrator.setValue("relative_tolerance", 1e-3)
    calls.clear()
    simulator.simulate(model, simulation)
    assert calls == [tolerance]
    assert _vector(model) == expected
    assert integrator.getValue("relative_tolerance") == 1e-10
    # a new instance of roadrunner, the model does not keep the old one alive
    old = weakref.ref(model.r_loaded)
    model.r = roadrunner.RoadRunner(model.r_loaded.getSBML())
    gc.collect()
    assert old() is None
    calls.clear()
    simulator.simulate(model, simulation)
    assert calls == [tolerance]
    assert _vector(model) == expected
    # another simulator with the same settings
    calls.clear()
    roadrunner_simulator(absolute_tolerance=tolerance).simulate(model, simulation)
    assert calls == []


def test_near_identical_output_times_simulate_once() -> None:
    """Times which collapse in the local time of a segment are merged (sbmlsim#261)."""
    minutes = RoadrunnerSBMLModel(source=sbml_minutes())
    minutes.set_selections(["time", "X"])
    sim = Simulation(
        start=-1000.0,
        end=10,
        changes=[Change(-995.0, {"k1": 2.0})],
        times=[-1000.0, 3.99999999999999, 4.0, 10],
    )
    res = roadrunner_simulator().simulate(minutes, sim)
    assert res["time"].tolist() == [-1000.0, 3.99999999999999, 10.0]


#: `X` grows with the rate 1
LINEAR = "model linear\n  var X = 0\n  X' = 1\nend"


def test_the_output_at_a_change_has_the_states_before_and_after_it() -> None:
    """The time of a reset of `X` at 2 is twice in the output, the reset second."""
    simulator = roadrunner_simulator()
    model = simulator.load(sbml(LINEAR))
    result = simulator.simulate(
        model, Simulation(end=4, steps=4, changes=[Change(2, {"X": 0.0})])
    )
    assert result.time.tolist() == [0.0, 1.0, 2.0, 2.0, 3.0, 4.0]
    np.testing.assert_allclose(result["X"], [0, 1, 2, 0, 1, 2], atol=1e-9)
    assert result["X"][3] == 0.0


def test_a_change_just_before_an_event_is_one_jump() -> None:
    """A change at `2 - 1e-14` and a dose event at 2 are one jump at 2."""
    model = sbml(
        "model dose\n  var A = 0\n  var B = 1\n  k = 0.1\n  A' = -k * A\n"
        "  B' = -B\n  E: at (time >= 2.0): A = A + 10\nend"
    )
    simulation = Simulation(
        end=4, times=[1.0, 3.0], changes=[Change(2.0 - 1e-14, {"k": 0.2})]
    )
    simulator = roadrunner_simulator()
    loaded = simulator.load(model)
    loaded.set_selections(["time", "A"])
    result = simulator.simulate(loaded, simulation)
    assert result["A"][0] == 0.0
    assert result["A"][-1] == pytest.approx(10.0 * np.exp(-0.2), rel=1e-5)


def test_a_model_of_other_parameter_values_reuses_no_plan(
    simulator: Simulator,
) -> None:
    other = RoadrunnerSBMLModel(source=sbml(PROBE.replace("k1 = 0.8", "k1 = 0.1")))
    other.set_selections(SEL)
    result = simulator.simulate(other, Simulation(end=1, steps=2))
    assert result["k1"].tolist() == [0.1, 0.1, 0.1]

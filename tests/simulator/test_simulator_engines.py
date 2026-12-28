"""`Simulator(engine=...)` runs simulations with COPASI, AMICI and OpenCOR.

Every test runs with every engine besides roadrunner, see `tests.engines`,
and compares it with roadrunner; the tests of one engine are in
`test_simulator_copasi.py`, `test_simulator_amici.py` and
`test_simulator_core.py`.
"""

import numpy as np
import pytest

from sbmlsim_compare.engine import DEFAULT_ENGINE, Engine
from sbmlsim_compare.model import AbstractModel
from sbmlsim_compare.model.model_roadrunner import RoadrunnerSBMLModel
from sbmlsim_compare.resources import HCTZ_SBML
from sbmlsim_compare.result import TimecourseResult
from sbmlsim_compare.simulation import Change, Simulation, SteadyState
from sbmlsim_compare.simulator import Simulator
from tests.engines import (
    OTHER_ENGINES,
    model_class,
    require,
    require_events,
)
from tests.simulator.models import roadrunner_simulator, sbml

#: the oral doses of HCTZ the engines are compared on, in mg
DOSES = (10.0, 25.0, 50.0)


def _dose(dose: float, end: float, points: int) -> Simulation:
    """An oral dose of HCTZ at the times of a grid, the model in minutes."""
    return Simulation(
        end=end,
        times=np.linspace(0, end, points).tolist(),
        preinit_changes={"PODOSE_hctz": dose},
    )


def _scaled_error(result: TimecourseResult, reference: TimecourseResult) -> float:
    """Get the largest error of a column relative to its largest value."""
    errors = [0.0]
    for name in reference.columns:
        expected = reference[name]
        scale = np.nanmax(np.abs(expected))
        if scale > 1e-12:
            difference = np.abs(result[name] - expected)
            errors.append(float(np.nanmax(difference) / scale))
    return max(errors)


#: how much larger than roadrunner's the error of an engine may be at the
#: defaults of `Simulator`: COPASI and AMICI integrate with one absolute
#: tolerance, whose factor was measured so that they are at least as accurate
#: (`COPASI_ATOL_FACTOR`, `AMICI_ATOL_FACTOR`)
ACCURACY_MARGIN: dict[Engine, float] = {
    Engine.COPASI: 1.0,
    Engine.AMICI: 1.0,
    # OpenCOR has the error of roadrunner within its rounding (7.583e-8 against
    # 7.577e-8 on HCTZ), at one absolute tolerance without a factor
    Engine.OPENCOR: 1.01,
}


def test_the_engine_at_the_defaults_is_as_accurate_as_roadrunner(
    other_engine: Engine,
) -> None:
    """The engine integrates at least as accurately as roadrunner at equal settings.

    See `COPASI_ATOL_FACTOR`, `AMICI_ATOL_FACTOR` and `ACCURACY_MARGIN`: the
    reference is roadrunner at tight tolerances, the error of a variable is
    relative to its largest value over the doses.
    """
    tight = roadrunner_simulator(absolute_tolerance=1e-16, relative_tolerance=1e-12)
    simulations = [_dose(dose, 24 * 60, 241) for dose in DOSES]

    def doses(simulator: Simulator) -> TimecourseResult:
        """Get the results of the doses, one after another."""
        return TimecourseResult.concatenate(
            [simulator.simulate(HCTZ_SBML, simulation) for simulation in simulations]
        )

    reference = doses(tight)
    r = doses(roadrunner_simulator())
    e = doses(Simulator(engine=other_engine))
    margin = ACCURACY_MARGIN[other_engine]
    assert _scaled_error(e, reference) <= margin * _scaled_error(r, reference)


@pytest.mark.parametrize("dose", DOSES)
def test_simulator_engine_switch_gives_the_same_result(
    other_engine: Engine, dose: float
) -> None:
    """The engine agrees with roadrunner within the agreement of their integrators.

    Measured on the doses at the defaults of `Simulator`, the largest
    relative difference beyond an absolute 1e-10 of AMICI is 7.9e-8, a
    factor 12 below the relative tolerance.
    """
    simulation = _dose(dose, 100, 51)
    r = roadrunner_simulator().simulate(HCTZ_SBML, simulation)
    e = Simulator(engine=other_engine).simulate(HCTZ_SBML, simulation)
    # the default selections of the engines may be in another order
    assert sorted(e.columns) == sorted(r.columns)
    np.testing.assert_array_equal(e.time, r.time)
    for name in r.columns:
        np.testing.assert_allclose(
            e[name], r[name], rtol=1e-6, atol=1e-10, err_msg=name
        )


def test_simulator_engine(other_engine: Engine) -> None:
    assert Simulator().engine is DEFAULT_ENGINE is Engine.ROADRUNNER
    simulator = Simulator(engine=other_engine.value)
    assert simulator.engine is other_engine
    assert f"engine={other_engine.value}" in repr(simulator)
    with pytest.raises(ValueError, match="Unknown engine 'nope'"):
        Simulator(engine="nope")
    with pytest.raises(ValueError, match="only the engine core has model backends"):
        Simulator(engine=other_engine, backend="native-c")


def test_simulate_with_the_engine(other_engine: Engine) -> None:
    simulation = Simulation(
        end=100,
        times=np.linspace(0, 100, 11).tolist(),
        changes=[Change(0, {"PODOSE_hctz": 25})],
    )
    model = Simulator(engine=other_engine).load(HCTZ_SBML)
    assert isinstance(model, model_class(other_engine))
    e = Simulator(engine=other_engine).simulate(model, simulation)
    r = roadrunner_simulator().simulate(HCTZ_SBML, simulation)
    # the default selections of the engines may be in another order
    assert sorted(e.columns) == sorted(r.columns)
    for name in r.columns:
        np.testing.assert_allclose(e[name], r[name], rtol=1e-6, atol=1e-10)


def test_a_roadrunner_model_given_to_the_simulator_is_reloaded(
    other_engine: Engine,
) -> None:
    model = RoadrunnerSBMLModel(source=HCTZ_SBML, selections=["time", "[Cve_hctz]"])
    loaded = Simulator(engine=other_engine).load(model)
    assert isinstance(loaded, model_class(other_engine))
    assert loaded.selections == ["time", "[Cve_hctz]"]
    # the model of the engine is used as it is
    assert Simulator(engine=other_engine).load(loaded) is loaded
    assert roadrunner_simulator().load(model) is model


def test_the_state_of_the_integrator_of_a_model_is_set_on_another(
    other_engine: Engine,
) -> None:
    model = model_class(other_engine)(source=sbml())
    model.set_integrator_settings(relative_tolerance=1e-8, maximum_num_steps=50)
    other = model_class(other_engine)(source=sbml())
    assert other.integrator_state() != model.integrator_state()
    other.set_integrator_state(model.integrator_state())
    assert other.integrator_state() == model.integrator_state()


#: a dose by an event whose trigger is false before the time 0, which a
#: pre-initialization of `dose` makes true; `RESET` is the assignment of
#: `dose` back to 0, which sets the trigger to its threshold, `n` counts the
#: executions of the event across a presimulation
DOSE_EVENT = """
model dose_event
  dose = 0
  n = 0
  total = 0
  total' = -0.1 * total
  E: at (dose > 0), t0=false: total = total + 10, n = n + 1 RESET
end
"""

#: an event of the start, `time >= tn` true at the start and false before it;
#: `RESET` moves `tn`, which the trigger reads
TIME_EVENT = """
model time_event
  tn = 0
  n = 0
  total = 0
  total' = -0.1 * total
  E: at (time >= tn), t0=false: total = total + 10, n = n + 1 RESET
end
"""

#: the simulations of the start: from 0, after a presimulation, from a
#: negative start and with the steady state after the end (output times only)
STARTS: dict[str, dict] = {
    "start": {"end": 2},
    "presimulation": {"end": 2, "presimulation": SteadyState()},
    "negative start": {"start": -1, "end": 2},
    "steady state after the end": {"end": 2},
}

#: the cases of `STARTS` with output times and with the steps of the
#: integrator, the steady state after the end with output times only, it is
#: an output time
START_CASES = [
    (case, times)
    for case in STARTS
    for times in (True, False)
    if times or case != "steady state after the end"
]

#: the ids of `START_CASES`
START_IDS = [f"{case}-{'times' if times else 'steps'}" for case, times in START_CASES]


def _start_simulation(
    case: str, times: bool, preinit_changes: dict[str, float] | None = None
) -> Simulation:
    """Get a simulation of `STARTS` with output times or the steps of the integrator."""
    kwargs = dict(STARTS[case])
    if case == "steady state after the end":
        assert times, "the steady state after the end is an output time"
        kwargs["times"] = [0, 1, 2, float("inf")]
    elif times:
        start = kwargs.get("start", 0)
        kwargs["times"] = [start, *(t for t in (0, 1, 2) if t > start)]
    return Simulation(preinit_changes=preinit_changes or {}, **kwargs)


def _engine_run(engine: Engine, model: str, simulation: Simulation) -> TimecourseResult:
    """Run a simulation of an antimony model with an engine."""
    simulator = Simulator(engine=engine)
    return simulator.simulate(
        simulator.load(AbstractModel(source=sbml(model))), simulation
    )


def _first_row(result: TimecourseResult) -> dict[str, float]:
    """Get the state at the start, which must be one row."""
    time = result.time
    assert np.count_nonzero(time == time[0]) == 1
    return {name: float(result[name][0]) for name in ("total", "n")}


#: every engine, roadrunner first
ENGINES = [Engine.ROADRUNNER, *OTHER_ENGINES]


def _engine(engine: Engine) -> Engine:
    """Skip a test of an engine whose extra is not installed."""
    if engine is not Engine.ROADRUNNER:
        require(engine)
    return engine


@pytest.mark.parametrize(("case", "times"), START_CASES, ids=START_IDS)
@pytest.mark.parametrize("reset", ["", ", dose = 0"], ids=["kept", "reset"])
@pytest.mark.parametrize("engine", ENGINES, ids=str)
def test_an_event_a_pre_initialization_makes_true_fires_at_the_start(
    engine: Engine, reset: str, case: str, times: bool
) -> None:
    """A dose of the pre-initialization fires at the start, its row has the state after it.

    Every engine fires it as raw libroadrunner after `resetAll` and the SBML
    Test Suite do, with a presimulation at its start, the time 0 (sbmlsim#439).
    """
    require_events(engine)
    engine = _engine(engine)
    model = DOSE_EVENT.replace("RESET", reset)
    simulation = _start_simulation(case, times, {"dose": 10})
    res = _engine_run(engine, model, simulation)
    first = _first_row(res)
    assert first["n"] == 1.0
    assert res["n"][-1] == 1.0
    time = res["time"]
    total = res["total"]
    if case == "presimulation":
        # the dose decays to the steady state before the start
        np.testing.assert_allclose(total, 0.0, atol=1e-6)
    else:
        finite = np.isfinite(time)
        expected = 10.0 * np.exp(-0.1 * (time[finite] - time[0]))
        assert first["total"] == 10.0
        np.testing.assert_allclose(total[finite], expected, rtol=1e-5)
        if not np.all(finite):
            assert total[-1] == pytest.approx(0.0, abs=1e-6)


#: a dose every `tau` from `tn`, of the amount `dose`
PERIODIC_DOSE = """
model periodic_dose
  tn = 0
  tau = 5
  dose = 100
  n = 0
  total = 0
  total' = -0.1 * total
  E: at (time >= tn), t0=false: total = total + dose, tn = tn + tau, n = n + 1
end
"""


@pytest.mark.parametrize("times", [True, False], ids=["times", "steps"])
@pytest.mark.parametrize("engine", ENGINES, ids=str)
def test_a_pre_initialization_moves_an_event_of_the_start(
    engine: Engine, times: bool
) -> None:
    """An event of the start fires with the values of the pre-initialization.

    roadrunner fired the events of the time 0 with the values as loaded
    before the pre-initialization was set, i.e. the first dose at 0 instead
    of at the moved time (sbmlsim#439).
    """
    require_events(engine)
    res = _engine_run(
        _engine(engine), PERIODIC_DOSE, _start_simulation("start", times, {"tn": 1})
    )
    assert _first_row(res) == {"total": 0.0, "n": 0.0}
    time = res["time"]
    n = res["n"]
    assert n[-1] == 1.0
    # the rows of the event at 1 aside, which the engines place differently
    np.testing.assert_array_equal(n[time < 1 - 1e-6], 0.0)
    after = time > 1 + 1e-6
    np.testing.assert_allclose(
        res["total"][after],
        100.0 * np.exp(-0.1 * (time[after] - 1)),
        rtol=1e-5,
    )


@pytest.mark.parametrize("engine", ENGINES, ids=str)
def test_an_event_of_the_start_assigns_the_values_of_the_pre_initialization(
    engine: Engine,
) -> None:
    """The dose of an event of the start is the one of the pre-initialization (sbmlsim#439)."""
    require_events(engine)
    res = _engine_run(
        _engine(engine),
        PERIODIC_DOSE,
        _start_simulation("presimulation", True, {"dose": 0}),
    )
    np.testing.assert_array_equal(res["n"], 1.0)
    np.testing.assert_allclose(res["total"], 0.0, atol=1e-12)


@pytest.mark.parametrize(
    ("reset", "case", "times"),
    [
        pytest.param(reset, case, times, id=f"{name}-{label}")
        for reset, name in (("", "kept"), (", tn = tn + 5", "moved"))
        for (case, times), label in zip(START_CASES, START_IDS, strict=True)
        # a dose every 5 time units has no steady state
        if not reset or case not in ("presimulation", "steady state after the end")
    ],
)
def test_an_event_at_the_start_agrees_with_roadrunner(
    other_engine: Engine, reset: str, case: str, times: bool
) -> None:
    """An event of the start without a pre-initialization has the state after it at the start, as in roadrunner.

    roadrunner evaluates the triggers at the time 0 also from a negative
    start, COPASI and AMICI at the start, so from a negative start the event
    fires when the time reaches 0, see the known differences.
    """
    require_events(other_engine)
    model = TIME_EVENT.replace("RESET", reset)
    simulation = _start_simulation(case, times)
    res = _engine_run(other_engine, model, simulation)
    first = _first_row(res)
    time = res["time"]
    if case == "negative start":
        assert first == {"total": 0.0, "n": 0.0}
        assert res["n"][-1] == 1.0
        # after the event at 0, whose state before it the steps have at 0 too
        finite = time > 0
        np.testing.assert_allclose(
            res["total"][finite],
            10.0 * np.exp(-0.1 * time[finite]),
            rtol=1e-5,
        )
        return
    reference = roadrunner_simulator().simulate(
        RoadrunnerSBMLModel(source=sbml(model)), simulation
    )
    expected = _first_row(reference)
    assert first["n"] == expected["n"] == 1.0
    assert first["total"] == pytest.approx(expected["total"], rel=1e-6, abs=1e-9)
    for name in ("total", "n"):
        assert res[name][-1] == pytest.approx(reference[name][-1], rel=1e-6, abs=1e-9)
        if times:
            np.testing.assert_allclose(res[name], reference[name], rtol=1e-6, atol=1e-9)


@pytest.mark.parametrize(("case", "times"), START_CASES, ids=START_IDS)
def test_copasi_and_amici_agree_on_a_dose_of_the_pre_initialization(
    case: str, times: bool
) -> None:
    """COPASI and AMICI have the same states at the start and at the end of a dose of the pre-initialization.

    The two engines are named here and not read from `OTHER_ENGINES`, which
    has every engine besides roadrunner: this test compares exactly these two
    with each other, so a third engine of that list must neither skip it nor
    be unpacked into its two names.
    """
    pair = (Engine.COPASI, Engine.AMICI)
    for engine in pair:
        require(engine)
    simulation = _start_simulation(case, times, {"dose": 10})
    model = DOSE_EVENT.replace("RESET", ", dose = 0")
    copasi, amici = (_engine_run(engine, model, simulation) for engine in pair)
    first = _first_row(copasi), _first_row(amici)
    assert first[0]["n"] == first[1]["n"] == 1.0
    assert first[0]["total"] == pytest.approx(first[1]["total"], rel=1e-6, abs=1e-9)
    for name in ("total", "n", "dose"):
        values = copasi[name], amici[name]
        assert values[0][-1] == pytest.approx(values[1][-1], rel=1e-6, abs=1e-9)
        if times:
            np.testing.assert_allclose(*values, rtol=1e-6, atol=1e-9)


#: a simulation with changes after the start and at the end, from a negative
#: start, with a time shift and the steady state after the end
LATER_TIME = Simulation(
    start=-1, end=3, changes=[Change([1.5, 3], {"k1": 2.0})], time_shift=10.0
)


@pytest.mark.parametrize("times", [None, [-1, 0, 1.5, 3, float("inf")]])
def test_a_later_time_column_is_the_time_of_the_rows(
    other_engine: Engine, times: list[float] | None
) -> None:
    """A selection `time` after the first column is the time of every row in every engine (sbmlsim#445)."""
    model = AbstractModel(source=sbml(), selections=["A", "time"])
    simulation = (
        LATER_TIME
        if times is None
        else Simulation(
            start=-1,
            end=3,
            changes=list(LATER_TIME.changes),
            time_shift=10.0,
            times=times,
        )
    )
    # the last of the given times is the steady state after the end, which the
    # sbmlsim-core continues from the state the timecourse ended in
    results = {
        engine: Simulator(engine=engine).simulate(model, simulation)
        for engine in (Engine.ROADRUNNER, other_engine)
    }
    for result in results.values():
        assert result.columns == ("time", "A", "time")
        assert np.count_nonzero(result.time == 11.5) == 2
        np.testing.assert_array_equal(result.values[:, 2], result.time)
    if times is not None:
        np.testing.assert_array_equal(
            results[other_engine].time, results[Engine.ROADRUNNER].time
        )


#: an event of the time at `T` which counts its firings, `OPERATOR` the
#: comparison of its trigger
TIME_TRIGGER = """
model time_trigger
  X = 1
  X' = -0.1*X
  n = 0
  T = 1
  E: at (time OPERATOR T), t0=false: n = n + 1
end
"""

#: the start of the steady state of a simulation in roadrunner: a
#: presimulation from 0, and the steady state after the end of a simulation
#: from 0 to 1 from the resolution of the time after the end
HORIZON_STARTS = {"presimulation": 0.0, "steady state after the end": 1.0 + 1e-9}


@pytest.mark.parametrize("operator", [">", ">="])
@pytest.mark.parametrize("output", HORIZON_STARTS)
def test_a_trigger_of_the_time_at_the_horizons_of_a_steady_state_fires_once(
    other_engine: Engine, output: str, operator: str
) -> None:
    """A trigger of the time at or a little after the end of a horizon fires once in every engine (sbmlsim#444).

    The horizons of a steady state of roadrunner end at 1, 10 and 100 after
    its start.
    """
    require_events(other_engine)
    model = AbstractModel(
        source=sbml(TIME_TRIGGER.replace("OPERATOR", operator)),
        selections=["time", "n", "X"],
    )
    for after in (0.0, 1e-3, 0.1):
        time = HORIZON_STARTS[output] + 10.0 + after
        if output == "presimulation":
            simulation = Simulation(
                end=0.5, presimulation=SteadyState(), preinit_changes={"T": time}
            )
        else:
            simulation = Simulation(
                end=1, times=[0, 1, float("inf")], preinit_changes={"T": time}
            )
        for engine in (Engine.ROADRUNNER, other_engine):
            simulator = Simulator(engine=engine)
            result = simulator.simulate(model, simulation)
            assert result["n"][-1] == 1.0, (engine, after)
            assert result["X"][-1] == pytest.approx(0.0, abs=1e-6)

"""The model and the executor of OpenCOR: the conversion to CellML, the load and the runs of libOpenCOR."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from sbmlsim_compare import backends
from sbmlsim_compare.corpora import timecourse
from sbmlsim_compare.engine import UnsupportedModelError
from sbmlsim_compare.model.tolerances import AbsoluteTolerance
from sbmlsim_compare.simulation import Change, Simulation, SteadyState
from tests.simulator.models import sbml

pytest.importorskip("libopencor")
pytest.importorskip("sbml2cellml")

# imported after the skips: the module of the model imports neither
from sbmlsim_compare.model.model_opencor import (
    OpencorSBMLModel,
    convert,
)
from sbmlsim_compare.simulator.executor_opencor import uniform_runs

#: every kind of variable a selection reads: a species in concentration, one in
#: amount, one in a compartment which changes (its amount a variable of its
#: own), a reaction, the variable of an assignment rule and a parameter which
#: an initial assignment reads
KINDS = """
model kinds
  compartment C = 2; compartment V = 1
  species A in C; species B in C
  substanceOnly species X in C
  species Y in V
  a0 = 1; k1 = 0.8; k2 = 0.6; kv = 0.05
  r := 3 * A
  A = a0; B = 0.5; X = 2; Y = 3
  V' = kv
  J1: A -> B; k1 * A
  J2: B -> A + X; k2 * B
  J3: Y -> ; k2 * Y
end
"""

#: a model with a delay, which sbml2cellml does not convert
DELAY = """
model delayed
  x = 1
  x' = -delay(x, 0.5)
end
"""

#: a model with an event, which libOpenCOR would not apply
EVENT = """
model evented
  x = 1
  x' = -0.5 * x
  E: at time > 1: x = 1
end
"""

SELECTIONS = ["time", "A", "[A]", "B", "[B]", "X", "[X]", "Y", "[Y]", "V", "J1", "r"]

TOLERANCES = {"absolute_tolerance": 1e-12, "relative_tolerance": 1e-10}


def _simulate(engine: str, model: str, simulation: Simulation) -> dict[str, np.ndarray]:
    """Simulate a model on an engine, the columns of `SELECTIONS` by name."""
    simulator = backends.simulator(engine, **TOLERANCES)
    loaded = simulator.load(sbml(model))
    loaded.set_selections(SELECTIONS)
    result = simulator.simulate(loaded, simulation)
    values = np.asarray(result.values, dtype=float)
    return {c: values[:, k] for k, c in enumerate(result.columns)}


def _assert_agrees(simulation: Simulation, model: str = KINDS) -> None:
    """OpenCOR gives the selections of the engine core within the criterion of the corpora."""
    core = _simulate("core", model, simulation)
    opencor = _simulate("opencor", model, simulation)
    np.testing.assert_array_equal(opencor["time"], core["time"])
    for column in SELECTIONS[1:]:
        scale = max(float(np.max(np.abs(core[column]))), 1e-300)
        assert np.max(np.abs(opencor[column] - core[column])) / scale < 2.7e-7, column


def test_the_load_converts_the_sbml_and_times_both_steps() -> None:
    model = OpencorSBMLModel(source=sbml(KINDS))
    assert set(model.load_phases) == {"convert", "instantiate"}
    assert all(seconds > 0.0 for seconds in model.load_phases.values())
    assert backends.load_phases(model) == model.load_phases
    # the CellML of the model is the one sbml2cellml writes of its SBML
    cellml, names = convert(model.engine_sbml(), model.label)
    assert model.loaded.cellml == cellml
    assert names["J1"] == "J1"
    # a species in a compartment which changes has its amount in a variable
    assert model.loaded.kinds["Y_amount"].value == "state"


def test_a_model_sbml2cellml_does_not_convert_is_refused_with_its_message() -> None:
    with pytest.raises(UnsupportedModelError, match="sbml2cellml does not convert"):
        OpencorSBMLModel(source=sbml(DELAY))


def test_a_model_with_events_is_refused() -> None:
    with pytest.raises(UnsupportedModelError, match="resets of CellML"):
        OpencorSBMLModel(source=sbml(EVENT))


def _run_corpus(tmp_path: Path, model: str) -> list[dict]:
    """Run a model as a corpus without references runs it, on the core and OpenCOR."""
    source = tmp_path / "model.xml"
    source.write_text(sbml(model), encoding="utf-8")
    run = timecourse.TimecourseRun(
        id="model", start=0.0, times=tuple(np.linspace(0, 10, 21)), selections=None
    )
    item = timecourse.TimecourseModel(
        key="model", source=source, root=tmp_path, runs=(run,)
    )
    return timecourse.run_engines(item, ["core", "opencor"], "test", "1")


def test_a_failed_conversion_is_not_read_with_the_message_of_the_converter(
    tmp_path: Path,
) -> None:
    _core, opencor = _run_corpus(tmp_path, DELAY)
    assert opencor["status"]["outcome"] == "not_read"
    assert opencor["status"]["code"] == "unsupported"
    assert "'delay' has no counterpart in CellML" in opencor["status"]["message"]


def test_the_load_of_a_measurement_includes_the_conversion(tmp_path: Path) -> None:
    _core, opencor = _run_corpus(tmp_path, KINDS)
    assert opencor["status"]["outcome"] == "pass"
    assert opencor["simulation"]["absolute_tolerances"]["timed"][0]["weights"][
        "equivalent"
    ]
    timings = opencor["timings"]
    assert {"load", "convert", "instantiate", "simulate"} <= set(timings)
    assert (
        timings["load"]["median"]
        >= timings["convert"]["median"] + timings["instantiate"]["median"]
    )
    # the versions of the engine and of the converter are recorded
    assert opencor["engine"]["version"]
    packages = opencor["environment"]["packages"]
    assert packages["libopencor"] and packages["sbml2cellml"]
    json.dumps(opencor)


def test_the_selections_are_the_ones_of_the_core() -> None:
    _assert_agrees(Simulation(end=10, steps=20))


def test_times_off_the_grid_and_the_steps_of_the_integrator() -> None:
    _assert_agrees(Simulation(end=10, times=[0, 0.1, 0.3, 1, 2, 3, 3.5, 7, 10]))
    simulation = Simulation(end=10)
    opencor = _simulate("opencor", KINDS, simulation)
    # the grid for the steps, `STEPS` intervals per segment
    assert opencor["time"].size == 101


def test_changes_at_times() -> None:
    _assert_agrees(
        Simulation(
            end=10,
            steps=20,
            changes=[
                Change(2.25, {"A": 3.0}),
                Change([4, 6], {"[B]": 1.5}),
                Change(5, {"k1": 2.0}),
                Change(7.5, {"C": 3.0}),
            ],
        )
    )


@pytest.mark.parametrize(
    "preinit",
    [
        {"a0": 2.0},  # read by an initial assignment: converted again
        {"C": 4.0},  # a compartment: converted again
        {"k2": 0.1},  # a change of the first run
        {"[B]": 2.0, "X": 5.0},
    ],
    ids=str,
)
def test_values_before_the_initialization(preinit: dict) -> None:
    _assert_agrees(Simulation(end=10, steps=20, preinit_changes=preinit))


def test_a_pre_initialization_converted_again_is_kept_for_the_next_plan() -> None:
    simulator = backends.simulator("opencor", **TOLERANCES)
    model = simulator.load(sbml(KINDS))
    assert isinstance(model, OpencorSBMLModel)
    simulation = Simulation(end=1, steps=2, preinit_changes={"a0": 2.0})
    first = simulator.simulate(model, simulation)
    assert len(model._documents) == 1
    second = simulator.simulate(model, simulation)
    assert len(model._documents) == 1
    np.testing.assert_array_equal(first.values, second.values)
    # a plan without it simulates the model as loaded
    plain = simulator.simulate(model, Simulation(end=1, steps=2))
    assert model.document is model.loaded
    assert not np.array_equal(plain.values, first.values)


def test_a_presimulation_to_a_steady_state() -> None:
    model = """
    model steady
      compartment C = 1
      species A in C; species B in C
      A = 1; B = 0; k1 = 0.8; k2 = 0.6; s = 0.1
      J0: -> A; s
      J1: A -> B; k1 * A
      J2: B -> ; k2 * B
    end
    """
    simulation = Simulation(end=5, steps=10, presimulation=SteadyState())
    core = backends.simulator("core", **TOLERANCES)
    opencor = backends.simulator("opencor", **TOLERANCES)
    expected = core.simulate(core.load(sbml(model)), simulation)
    result = opencor.simulate(opencor.load(sbml(model)), simulation)
    np.testing.assert_allclose(result.values, expected.values, rtol=1e-6, atol=1e-9)


def test_a_run_of_the_same_plan_twice_is_bitwise_the_same() -> None:
    simulator = backends.simulator("opencor", **TOLERANCES)
    model = simulator.load(sbml(KINDS))
    assert isinstance(model, OpencorSBMLModel)
    simulation = Simulation(end=10, steps=20, changes=[Change(5, {"k1": 2.0})])
    first = simulator.simulate(model, simulation)
    simulator.simulate(model, Simulation(end=3, steps=3))
    second = simulator.simulate(model, simulation)
    np.testing.assert_array_equal(first.values, second.values)


def test_a_value_which_is_not_finite_is_refused() -> None:
    simulator = backends.simulator("opencor", **TOLERANCES)
    model = simulator.load(sbml(KINDS))
    assert isinstance(model, OpencorSBMLModel)
    with pytest.raises(NotImplementedError, match="not finite"):
        simulator.simulate(
            model, Simulation(end=1, steps=2, changes=[Change(0.5, {"k1": np.inf})])
        )


def test_the_integrator_settings_are_the_ones_of_a_run() -> None:
    model = OpencorSBMLModel(source=sbml(KINDS))
    model.set_integrator_settings(
        relative_tolerance=1e-8, maximum_num_steps=500, maximum_time_step=0.5
    )
    integrator, settings = model.integrator_state()
    assert integrator == "cvode"
    assert dict(settings)["maximum_num_steps"] == 500
    with pytest.raises(ValueError, match="has no settings"):
        model.set_integrator_settings(unknown=1.0)


def test_the_load_of_a_model_of_another_engine() -> None:
    core = backends.load("core", sbml(KINDS))
    model = backends.load("opencor", core.sbml)
    assert isinstance(model, OpencorSBMLModel)
    # the initial value of antimony is a concentration, in a compartment of 2
    assert model.loaded_value("[A]") == pytest.approx(1.0)
    assert model.loaded_value("A") == pytest.approx(2.0)
    with pytest.raises(KeyError):
        model.loaded_value("J1")


@pytest.mark.parametrize(
    ("start", "times", "runs"),
    [
        (0.0, [1.0, 2.0, 3.0], [(3.0, 3)]),
        (
            0.0,
            [0.1, 0.2, 0.30000000000000004, 1.0],
            [(0.30000000000000004, 3), (1.0, 1)],
        ),
        (0.0, [0.5, 2.0, 3.5, 4.0], [(0.5, 1), (3.5, 2), (4.0, 1)]),
        (2.0, [2.5], [(2.5, 1)]),
        (0.0, [], []),
    ],
)
def test_the_output_times_are_cut_into_equidistant_runs(
    start: float, times: list[float], runs: list[tuple[float, int]]
) -> None:
    assert uniform_runs(start, np.array(times)) == runs


def test_event_models_keep_the_corpus_measurement_without_loading_opencor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = backends.simulator

    def simulator(engine: str, **kwargs):
        if engine == "opencor":
            pytest.fail("constructed an OpenCOR simulator for an event model")
        return real(engine, **kwargs)

    monkeypatch.setattr(backends, "simulator", simulator)
    core, opencor = _run_corpus(tmp_path, EVENT)
    assert core["status"]["code"] == "ok"
    assert opencor["status"]["code"] == "unsupported"
    assert "events" in opencor["status"]["message"]
    assert opencor["timings"] == {}


VOLUMES = """
model volumes
  compartment small = 0.01; compartment large = 10
  species A in small; species B in large
  A = 2; B = 3
  lossA: A ->; 0.2 * A * small
  lossB: B ->; 0.2 * B * large
end
"""


@pytest.mark.parametrize("changing", [False, True])
def test_cellml_error_weights_and_readouts_follow_state_coordinates(
    changing: bool,
) -> None:
    text = VOLUMES.replace("end", "small' = 0.01; end") if changing else VOLUMES
    simulator = backends.simulator("opencor", **TOLERANCES)
    model = simulator.load(sbml(text))
    assert isinstance(model, OpencorSBMLModel)
    model.set_selections(["time", "small", "A", "[A]", "B", "[B]"])
    result = simulator.simulate(model, Simulation(end=2, steps=4))
    t, volume, amount, concentration, b, bc = result.values.T
    np.testing.assert_allclose(
        volume, 0.01 + (0.01 * t if changing else np.zeros_like(t)), rtol=2e-10
    )
    np.testing.assert_allclose(amount, 0.02 * np.exp(-0.2 * t), rtol=2.7e-7)
    np.testing.assert_allclose(
        concentration, 0.02 * np.exp(-0.2 * t) / volume, rtol=2.7e-7
    )
    np.testing.assert_allclose(b, 30 * np.exp(-0.2 * t), rtol=2.7e-7)
    np.testing.assert_allclose(bc, 3 * np.exp(-0.2 * t), rtol=2.7e-7)
    report = model.tolerance_report()
    weights = {s["sbml"]: s for s in report["states"]}
    assert weights["A"]["coordinate"] == ("amount" if changing else "concentration")
    assert weights["A"]["target"] == pytest.approx(
        1e-14 if changing else 1e-12, rel=1e-14, abs=0
    )
    assert weights["B"]["target"] == 1e-12
    assert report["uniform"] is (not changing)
    assert report["scalar"] == weights["A"]["target"]


def test_overrides_and_relative_scales_are_in_amount_units() -> None:
    model = OpencorSBMLModel(
        source=sbml(VOLUMES.replace("A = 2; B = 3", "A = 0; B = -3"))
    )
    model.set_integrator_settings(
        absolute_tolerance=AbsoluteTolerance(ids={"A": 2e-12, "B": 1e-8})
    )
    report = model.tolerance_report()
    assert [s["target"] for s in report["states"]] == pytest.approx(
        [2e-10, 1e-9], rel=1e-14, abs=0
    )
    assert report["scalar"] == pytest.approx(2e-10, rel=1e-14, abs=0)
    model.set_integrator_settings(absolute_tolerance=AbsoluteTolerance(relative=1e-12))
    report = model.tolerance_report()
    assert [s["target"] for s in report["states"]] == pytest.approx(
        [1e-10, 3e-12], rel=1e-14, abs=0
    )
    assert report["scalar"] == pytest.approx(3e-12, rel=1e-14, abs=0)


def test_species_rate_rule_can_remain_a_concentration_in_a_varying_volume() -> None:
    model = OpencorSBMLModel(
        source=sbml(
            VOLUMES.replace(
                "lossA: A ->; 0.2 * A * small", "small' = 0.01; A' = -0.2 * A"
            )
        )
    )
    model.set_integrator_settings(
        absolute_tolerance=AbsoluteTolerance(ids={"A": 2e-12})
    )
    weights = {s["sbml"]: s for s in model.tolerance_report()["states"]}
    assert (
        weights["A"]["coordinate"] == weights["A"]["core_coordinate"] == "concentration"
    )
    assert weights["A"]["target"] == pytest.approx(2e-10, rel=1e-14, abs=0)


def test_changed_fixed_volume_uses_its_current_size_for_conversion() -> None:
    simulator = backends.simulator("opencor", **TOLERANCES)
    model = simulator.load(sbml(VOLUMES))
    assert isinstance(model, OpencorSBMLModel)
    for changes, expected in (({"small": 0.02}, 5e-13), ({}, 1e-12)):
        simulator.simulate(model, Simulation(end=1, steps=2, preinit_changes=changes))
        report = model.tolerance_report()
        a = next(s for s in report["states"] if s["sbml"] == "A")
        assert a["core_target"] == pytest.approx(1e-14, rel=1e-14, abs=0)
        assert a["target"] == pytest.approx(expected, rel=1e-14, abs=0)
        assert report["uniform"] is (not changes)


def test_a_time_dependent_algebraic_model_has_an_auxiliary_cellml_clock() -> None:
    simulator = backends.simulator("opencor", **TOLERANCES)
    model = simulator.load(sbml("model clock; x := 2*time; end"))
    assert isinstance(model, OpencorSBMLModel)
    model.set_selections(["time", "x"])
    result = simulator.simulate(model, Simulation(end=2, steps=4))
    np.testing.assert_array_equal(result.values[:, 1], 2 * result.values[:, 0])
    report = model.tolerance_report()
    assert report["uniform"] and not report["equivalent"]
    assert report["states"] == [
        {
            "cellml": "time_state",
            "sbml": None,
            "coordinate": "auxiliary_time",
            "target": 1e-12,
            "core_coordinate": None,
            "core_target": None,
        }
    ]


def test_corpus_records_the_weights_before_and_after_a_compartment_change(
    tmp_path: Path,
) -> None:
    source = tmp_path / "volumes.xml"
    source.write_text(sbml(VOLUMES))
    run = timecourse.TimecourseRun(
        id="change",
        start=0,
        times=(0, 1, 2),
        changes=(((1,), {"small": 0.02}),),
        selections=("time", "A", "[A]"),
    )
    case = timecourse.TimecourseModel("change", source, tmp_path, (run,))
    [measured] = timecourse.run_engines(case, ["opencor"], "test", "1")
    reports = measured["simulation"]["absolute_tolerances"]["timed"]
    assert [r["weights"]["equivalent"] for r in reports] == [True, False]
    assert reports[0]["first_call"] == 0 < reports[1]["first_call"]
    assert reports[1]["weights"]["scalar"] == reports[0]["weights"]["scalar"] / 2


def test_long_uniform_grid_and_interior_break() -> None:
    """A single off-grid output must keep the original segment boundaries."""
    start = -10.0
    times = np.arange(1, 1001, dtype=float) * 0.125 + start
    assert uniform_runs(start, times) == [(115.0, 1000)]
    times[500] += 0.01
    assert uniform_runs(start, times) == [
        (times[499], 500),
        (times[500], 1),
        (times[501], 1),
        (times[-1], 498),
    ]

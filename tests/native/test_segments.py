"""The segment plan of a simulation, which the C++ path executes as the Python path of roadrunner."""

from pathlib import Path
from typing import Any

import pytest
from sbmlsim.simulation import Change, Simulation, SteadyState

from sbmlsim_compare import benchmark
from sbmlsim_compare.native import segments
from tests.simulator.models import sbml

#: a concentration species in a compartment, a parameter and an initial
#: assignment which reads it
INITIAL = """
model initial
  compartment C = 1;
  species S in C;
  S = 2;
  k = 1;
  q = 2 * k;
  J0: S -> ; k * S;
end
"""

#: the same with an event
EVENTS = """
model events
  compartment C = 1;
  species S in C;
  S = 2;
  k = 1;
  J0: S -> ; k * S;
  E0: at time > 1: S = 2;
end
"""


def _plan(tmp_path: Path, model: str, simulation: Simulation) -> tuple[Any, Any]:
    path = tmp_path / "model.xml"
    path.write_text(sbml(model), encoding="utf-8")
    loaded = benchmark.load_model(path, benchmark.Engine.ROADRUNNER)
    plan = benchmark.simulator(benchmark.Engine.ROADRUNNER).compile(loaded, simulation)
    return loaded, plan


def test_the_initialization_is_written_as_roadrunner_sets_it(tmp_path: Path) -> None:
    assert "initialAssignment" in sbml(INITIAL)
    loaded, plan = _plan(
        tmp_path,
        INITIAL,
        Simulation(end=10, steps=10, preinit_changes={"k": 3.0, "C": 2.0}),
    )
    found = segments.segment_plan(loaded, plan)
    assert found["initialize"] == [
        # the compartment keeps the concentration of its species
        {"compartment": "C", "value": 2.0, "keep": ["S"]},
        {"set": "k", "value": 3.0},
        # the initial assignment which reads k, from its helper parameter
        {"set": "q", "from": loaded.initial_helpers["q"]},
    ]
    assert found["local_time"] is True
    assert found["times"] == [float(t) for t in range(11)]
    assert found["steady_state"] is None
    assert found["changes"] == []


def test_changes_and_a_steady_state_are_written_in_their_order(tmp_path: Path) -> None:
    loaded, plan = _plan(
        tmp_path,
        INITIAL,
        Simulation(
            end=10,
            steps=10,
            presimulation=SteadyState(max_time=100.0),
            changes=[Change([2.0, 4.0], {"S": 5.0}), Change([4.0], {"C": 3.0})],
        ),
    )
    found = segments.segment_plan(loaded, plan)
    assert found["steady_state"] == {
        "absolute_tolerance": 1e-8,
        "relative_tolerance": 1e-6,
        "max_time": 100.0,
        "states": list(loaded.state_ids()),
    }
    assert [change["time"] for change in found["changes"]] == [2.0, 4.0]
    assert found["changes"][0]["actions"] == [{"set": "S", "value": 5.0}]
    # a compartment first, keeping the concentrations of the species not set
    assert found["changes"][1]["actions"] == [
        {"compartment": "C", "value": 3.0, "keep": []},
        {"set": "S", "value": 5.0},
    ]


@pytest.mark.parametrize(
    ("model", "simulation", "reason"),
    [
        (EVENTS, Simulation(end=10, steps=10), "events"),
        (
            INITIAL,
            Simulation(end=10, steps=10, changes=[Change([2.0], {"k": "k + 1"})]),
            "formula",
        ),
        (INITIAL, Simulation(end=10), "steps of the integrator"),
    ],
)
def test_a_plan_the_harness_does_not_execute_is_refused_with_its_reason(
    tmp_path: Path, model: str, simulation: Simulation, reason: str
) -> None:
    loaded, plan = _plan(tmp_path, model, simulation)
    with pytest.raises(segments.Unsupported, match=reason):
        segments.segment_plan(loaded, plan)

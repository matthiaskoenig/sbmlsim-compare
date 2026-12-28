"""Resolved model descriptions and compiled plans preserve their meaning."""

from pathlib import Path

import numpy as np
import pytest

from sbmlsim_compare.model import AbstractModel
from sbmlsim_compare.model.model_roadrunner import RoadrunnerSBMLModel
from sbmlsim_compare.simulation import Simulation
from sbmlsim_compare.simulator import Simulator
from tests.simulator.models import PROBE, sbml


def test_loading_a_description_keeps_its_resolved_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for directory, rate in [("first", 0.8), ("second", 0.1)]:
        path = tmp_path / directory
        path.mkdir()
        (path / "model.xml").write_text(
            sbml(PROBE.replace("k1 = 0.8", f"k1 = {rate}")), encoding="utf-8"
        )
    monkeypatch.chdir(tmp_path / "first")
    description = AbstractModel("model.xml", selections=["time", "k1"])
    monkeypatch.chdir(tmp_path / "second")
    model = Simulator().load(description)
    assert model.source.path == description.source.path
    assert model.selections == description.selections
    result = Simulator().simulate(description, Simulation(end=1, steps=1))
    np.testing.assert_array_equal(result["k1"], [0.8, 0.8])


def test_explicit_selections_override_model_description() -> None:
    description = AbstractModel(sbml(), selections=["time", "A"])
    model = RoadrunnerSBMLModel.from_abstract_model(
        description, selections=["time", "B"]
    )
    assert model.selections == ["time", "B"]


def test_a_plan_cannot_change_target_kinds_when_reused() -> None:
    simulator = Simulator()
    amount = simulator.load(sbml())
    concentration = simulator.load(
        sbml(PROBE.replace("substanceOnly species X", "species X"))
    )
    plan = simulator.compile(amount, Simulation(end=1, steps=1))
    with pytest.raises(ValueError, match="different model symbols"):
        simulator.simulate(concentration, plan)


def test_a_plan_runs_on_a_model_of_other_parameter_values() -> None:
    simulator = Simulator()
    first = simulator.load(sbml())
    other = simulator.load(sbml(PROBE.replace("k1 = 0.8", "k1 = 0.1")))
    definition = Simulation(end=1, steps=1, preinit_changes={"a0": 2})
    plan = simulator.compile(first, definition)
    result = simulator.simulate(other, plan)
    assert result["k1"][0] == 0.1
    assert result["A"][0] == 4
    np.testing.assert_array_equal(
        simulator.simulate(other, definition).values, result.values
    )

"""A loaded model is a snapshot of its SBML: its file is not read again."""

from pathlib import Path

import pytest

from sbmlsim_compare.model.model_roadrunner import RoadrunnerSBMLModel
from sbmlsim_compare.simulation import Simulation
from sbmlsim_compare.simulator import Simulator
from tests.model.test_model_roadrunner_init import EXTERNAL_SBML, HIERARCHICAL_SBML
from tests.simulator.models import PROBE, sbml

#: a rate rule without math (case 01236 of the SBML Test Suite), which the SBML
#: roadrunner writes back drops
NO_MATH_SBML = """<?xml version="1.0" encoding="UTF-8"?>
<sbml xmlns="http://www.sbml.org/sbml/level3/version2/core" level="3" version="2">
  <model id="no_math">
    <listOfParameters>
      <parameter id="p" value="3" constant="false"/>
    </listOfParameters>
    <listOfRules>
      <rateRule variable="p"/>
    </listOfRules>
  </model>
</sbml>
"""


@pytest.mark.parametrize("action", ["rewrite", "delete"])
def test_a_loaded_file_is_not_read_again(action: str, tmp_path: Path) -> None:
    path = tmp_path / "model.xml"
    path.write_text(sbml(), encoding="utf-8")
    model = RoadrunnerSBMLModel(
        source=path, parameters={"extra": 3}, selections=["k1", "pinit", "extra", "[A]"]
    )
    if action == "rewrite":
        path.write_text(sbml(PROBE.replace("k1 = 0.8", "k1 = 0.1")), encoding="utf-8")
    else:
        path.unlink()
    simulator = Simulator("roadrunner")
    for preinit, pinit in (({"f": 4}, 8.0), ({}, 4.0)):
        result = simulator.simulate(
            model, Simulation(end=1, steps=2, preinit_changes=preinit)
        )
        assert result["k1"].tolist() == [0.8, 0.8, 0.8]
        assert result["pinit"].tolist() == [pinit, pinit, pinit]
        assert result["extra"].tolist() == [3, 3, 3]


def test_a_loaded_model_includes_its_external_models(tmp_path: Path) -> None:
    inner = HIERARCHICAL_SBML.split("<comp:listOfModelDefinitions>")[1]
    inner = inner.split("</comp:listOfModelDefinitions>")[0]
    inner = inner.replace("comp:modelDefinition", "model")
    dependency = tmp_path / "inner.xml"
    dependency.write_text(
        '<sbml xmlns="http://www.sbml.org/sbml/level3/version1/core" '
        f'level="3" version="1">{inner}</sbml>',
        encoding="utf-8",
    )
    path = tmp_path / "top.xml"
    path.write_text(EXTERNAL_SBML, encoding="utf-8")
    model = RoadrunnerSBMLModel(source=path, selections=["sub__A1"])
    dependency.unlink()
    path.unlink()
    simulation = Simulation(end=1, steps=2, preinit_changes={"sub__k": 10})
    result = Simulator("roadrunner").simulate(model, simulation)
    assert result["sub__A1"].tolist() == [20, 20, 20]


def test_a_model_with_an_element_without_math_is_simulated() -> None:
    model = RoadrunnerSBMLModel(source=NO_MATH_SBML, selections=["time", "p"])
    simulation = Simulation(end=1, steps=2, preinit_changes={"p": 2.0})
    result = Simulator("roadrunner").simulate(model, simulation)
    assert result["p"].tolist() == [2.0, 2.0, 2.0]

"""Test the parameters and the source of a roadrunner model."""

from pathlib import Path

import pytest

from sbmlsim_compare.model import RoadrunnerSBMLModel, Source
from sbmlsim_compare.resources import REPRESSILATOR_SBML


def test_the_parameters_of_a_model() -> None:
    """The global parameters of a packaged model are listed."""
    model = RoadrunnerSBMLModel(REPRESSILATOR_SBML)
    assert "n" in RoadrunnerSBMLModel.parameter_ids(model.r_loaded)


def test_a_url_is_no_source(tmp_path: Path) -> None:
    """A model is read from a file or the SBML itself, not downloaded."""
    with pytest.raises(OSError, match="does not exist"):
        Source.from_source(
            "https://www.ebi.ac.uk/biomodels/BIOMD0000000012", base_dir=tmp_path
        )

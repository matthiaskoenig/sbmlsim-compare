"""The files shipped with the package: the packaged models, the schema of a measurement, the pinned BioModels.

The four packaged models are the small models of the benchmark, which the
tests and the examples share: the files of the models as sbmlsim ships them,
so a measurement of them is a measurement of the same SBML.
"""

from pathlib import Path
from typing import Final

#: the directory of the files of the package
RESOURCES_DIR: Final[Path] = Path(__file__).resolve().parent

#: the directory of the packaged models
MODELS_DIR: Final[Path] = RESOURCES_DIR / "models"

DEMO_SBML: Final[Path] = MODELS_DIR / "Koenig_demo_14.xml"
HCTZ_SBML: Final[Path] = MODELS_DIR / "hctz_body_flat.xml"
MIDAZOLAM_SBML: Final[Path] = MODELS_DIR / "midazolam_body_flat.xml"
REPRESSILATOR_SBML: Final[Path] = MODELS_DIR / "repressilator.xml"

"""The models of the engines of the comparison.

The model of an engine is imported with its module, so the engine core
imports no other engine: `sbmlsim_compare.model.model_core`,
`sbmlsim_compare.model.model_roadrunner`, `sbmlsim_compare.model.model_copasi`,
`sbmlsim_compare.model.model_amici` and `sbmlsim_compare.model.model_opencor`.
"""

from typing import Any

from .model import AbstractModel, Source
from .model_engine import EngineModel, SBMLModel, load_model

__all__ = [
    "AbstractModel",
    "EngineModel",
    "RoadrunnerSBMLModel",
    "SBMLModel",
    "Source",
    "load_model",
]


def __getattr__(name: str) -> Any:
    """Get the model of roadrunner on first use, which imports roadrunner."""
    if name == "RoadrunnerSBMLModel":
        from .model_roadrunner import RoadrunnerSBMLModel

        return RoadrunnerSBMLModel
    raise AttributeError(f"module 'sbmlsim_compare.model' has no attribute '{name}'")

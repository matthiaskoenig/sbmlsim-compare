"""The engines besides roadrunner which keep the state of a simulation in their model.

The tests of the engines compare COPASI, AMICI and OpenCOR with roadrunner.
The engine core keeps no state in its model, a request carries its whole
simulation, and has its own tests in `tests/simulator/test_simulator_core.py`.

A module `test_*_engines.py` runs its tests with every engine of
`OTHER_ENGINES` through the fixture `other_engine` of `tests.conftest`; a
test of an engine whose extra is not installed is skipped. The tests of one
engine only are in the modules of its name, e.g. `test_simulator_amici.py`.
"""

import contextlib

import pytest

from sbmlsim_compare.engine import Engine, import_copasi
from sbmlsim_compare.model.model_engine import EngineModel

#: the engines besides roadrunner and the engine core
OTHER_ENGINES: list[Engine] = [Engine.COPASI, Engine.AMICI, Engine.OPENCOR]

#: the module of the extra of an engine
_MODULES: dict[Engine, str] = {
    Engine.COPASI: "COPASI",
    Engine.AMICI: "amici",
    Engine.OPENCOR: "libopencor",
}


def require(engine: Engine) -> None:
    """Skip a test of an engine whose extra is not installed."""
    if engine is Engine.COPASI:
        with contextlib.suppress(ImportError):
            # COPASI imported with the locale of the process kept, see
            # `import_copasi`
            import_copasi()
    pytest.importorskip(_MODULES[engine])


#: the engines which do not simulate the events of a model and refuse a model
#: with events when it is loaded: OpenCOR, whose libOpenCOR applies no reset
#: of CellML, see `sbmlsim_compare.model.model_opencor`
WITHOUT_EVENTS: frozenset[Engine] = frozenset({Engine.OPENCOR})


def require_events(engine: Engine) -> None:
    """Skip a test of the events of a model on an engine which refuses them."""
    if engine in WITHOUT_EVENTS:
        pytest.skip(f"the engine {engine.value} refuses a model with events")


def model_class(engine: Engine) -> type[EngineModel]:
    """Get the class of the models of an engine besides roadrunner."""
    if engine is Engine.COPASI:
        from sbmlsim_compare.model.model_copasi import CopasiSBMLModel

        return CopasiSBMLModel
    if engine is Engine.OPENCOR:
        from sbmlsim_compare.model.model_opencor import OpencorSBMLModel

        return OpencorSBMLModel
    from sbmlsim_compare.model.model_amici import AmiciSBMLModel

    return AmiciSBMLModel


def relative_tolerance(model: EngineModel) -> float:
    """Get the relative tolerance a model of an engine integrates with."""
    _, settings = model.integrator_state()
    return float(dict(settings)["relative_tolerance"])

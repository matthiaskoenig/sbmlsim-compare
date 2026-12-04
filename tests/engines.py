"""The engines besides roadrunner, which the tests of the engines compare with it.

A module `test_*_engines.py` runs its tests with every engine of
`OTHER_ENGINES` through the fixture `other_engine` of `tests.conftest`; a
test of an engine whose extra is not installed is skipped. The tests of one
engine only are in the modules of its name, e.g. `test_simulator_amici.py`.
"""

import contextlib
from pathlib import Path
from typing import Any

import pytest

from sbmlsim_compare.engine import Engine, import_copasi
from sbmlsim_compare.model.model_engine import EngineModel

#: the engines besides roadrunner, by their names
OTHER_ENGINES: list[Engine] = [Engine.COPASI, Engine.AMICI, Engine.OPENCOR]

#: why a test of COPASI fails with python-copasi 4.49.312, which passed with
#: 4.48.311: an event of the model which sets an operand of another trigger
#: exactly to its threshold inside an integration of COPASI, e.g. `E: X = 0`
#: and `G: X > 0`, makes COPASI 4.49 fire `G` again and again at that time
#: until LSODA exceeds its internal step limit. COPASI does it alone, without
#: the executor: `tests/data/copasi_landing/reset.xml` integrated directly
#: (`test_copasi_449_loops_on_an_event_which_lands_on_a_threshold`), where
#: 4.48.311 missed the crossing, which the executor fired. The tests are strict
#: expected failures, so a release of COPASI which fixes it shows up.
COPASI_449_LANDING = (
    "COPASI 4.49 fires an event again when another event lands its trigger operand "
    "exactly on its threshold (upstream bug), reproducer "
    "tests/data/copasi_landing/reset.xml"
)

#: why a trigger of the time at a horizon of a steady state fires twice with
#: python-copasi 4.49.312: COPASI queues its event at the horizon and executes
#: it at the start of the first integration, and LSODA 4.49 finds the root of
#: its comparison, exactly 0 there, when it leaves 0; the executor keeps a
#: turned comparison turned after later starts
#: (`CopasiSBMLModel.reset_events_found`) but not at this one, where toggling
#: its root makes COPASI give an output row of its own (BIOMD0000000339).
COPASI_449_FIRST_START = (
    "COPASI 4.49 finds the root of a comparison queued at the first start when "
    "it leaves 0 and fires its event again (upstream behaviour)"
)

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


def another_cache(monkeypatch: pytest.MonkeyPatch, path: Path) -> Path:
    """Point `SBMLSIM_AMICI_CACHE` to an empty directory and fail a compilation of AMICI.

    What a worker sees whose environment differs from the one its parent
    loaded the models with: a model loaded from the directory of the parent,
    see `sbmlsim_compare.model.model_amici.using_cache`, compiles nothing.

    Returns:
        The empty directory, which must stay empty.
    """
    from sbmlsim_compare.model import model_amici

    def refuse(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("AMICI compiled a model")

    path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv(model_amici.CACHE_ENV, str(path))
    monkeypatch.setattr(model_amici, "_compile", refuse)
    return path

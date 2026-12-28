"""Tests for the simulation engines."""

import importlib.util
import subprocess
import sys

import pytest

from sbmlsim_compare.simulator import (
    Engine,
    import_amici,
    import_copasi,
    resolve_engine,
)

#: the seconds a process of python which imports sbmlsim_compare may take: about 1.5 s
#: on an idle machine, more than 60 s next to other work (a load of 450 on 20
#: logical CPUs); the tests check what a process imports, not how fast
TIMEOUT = 300


def test_resolve_engine() -> None:
    """An engine is resolved from its name or itself."""
    assert resolve_engine("copasi") is Engine.COPASI
    assert resolve_engine(Engine.ROADRUNNER) is Engine.ROADRUNNER
    assert resolve_engine("amici") is Engine.AMICI
    with pytest.raises(ValueError, match="roadrunner, copasi, amici"):
        resolve_engine("cvode")


def test_import_copasi_names_the_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    """A missing COPASI names the extra which installs it."""
    monkeypatch.setitem(sys.modules, "COPASI", None)
    with pytest.raises(ImportError, match=r"sbmlsim-compare\[copasi\]"):
        import_copasi()


def test_sbmlsim_compare_does_not_import_copasi() -> None:
    """Importing the package and its simulator does not import COPASI."""
    code = (
        "import sys, sbmlsim_compare, sbmlsim_compare.simulator; "
        "assert 'COPASI' not in sys.modules"
    )
    subprocess.run([sys.executable, "-I", "-c", code], check=True, timeout=TIMEOUT)


def test_import_copasi_keeps_the_locale() -> None:
    """Importing COPASI sets the locale `C`, `import_copasi` sets its encoding back.

    The locale `C` makes the preferred encoding of python ASCII, which every
    text file and subprocess of the process would read with afterwards; the
    numbers of COPASI keep the locale `C`.
    """
    # not imported here, which would set the locale of the test process
    if importlib.util.find_spec("COPASI") is None:
        pytest.skip("COPASI is not installed")
    code = (
        "import locale\n"
        "before = locale.setlocale(locale.LC_CTYPE)\n"
        "encoding = locale.getpreferredencoding(False)\n"
        "from sbmlsim_compare.engine import import_copasi\n"
        "import_copasi()\n"
        "assert locale.setlocale(locale.LC_CTYPE) == before\n"
        "assert locale.setlocale(locale.LC_NUMERIC) == 'C'\n"
        "assert locale.getpreferredencoding(False) == encoding\n"
    )
    subprocess.run([sys.executable, "-I", "-c", code], check=True, timeout=TIMEOUT)


def test_import_amici_names_the_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    """A missing AMICI names the extra which installs it and its build requirements."""
    monkeypatch.setitem(sys.modules, "amici", None)
    with pytest.raises(ImportError, match=r"sbmlsim-compare\[amici\]") as info:
        import_amici()
    # the build requirements from the system, CMake and SWIG come from PyPI
    assert "libopenblas-dev libhdf5-dev" in str(info.value)
    assert "swig" not in str(info.value)


def test_sbmlsim_compare_does_not_import_amici() -> None:
    """Importing the package and its simulator does not import AMICI."""
    code = (
        "import sys, sbmlsim_compare, sbmlsim_compare.simulator; "
        "assert 'amici' not in sys.modules"
    )
    subprocess.run([sys.executable, "-I", "-c", code], check=True, timeout=TIMEOUT)


def test_import_amici_keeps_the_locale() -> None:
    """`import_amici` leaves the locale of the process as it was."""
    if importlib.util.find_spec("amici") is None:
        pytest.skip("AMICI is not installed")
    code = (
        "import locale\n"
        "before = {c: locale.setlocale(c) for c in (locale.LC_CTYPE, locale.LC_NUMERIC)}\n"
        "encoding = locale.getpreferredencoding(False)\n"
        "from sbmlsim_compare.engine import import_amici\n"
        "import_amici()\n"
        "assert locale.setlocale(locale.LC_CTYPE) == before[locale.LC_CTYPE]\n"
        "assert locale.setlocale(locale.LC_NUMERIC) == before[locale.LC_NUMERIC]\n"
        "assert locale.getpreferredencoding(False) == encoding\n"
    )
    subprocess.run([sys.executable, "-I", "-c", code], check=True, timeout=TIMEOUT)


def test_an_amici_simulator_without_amici_names_the_extra(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The simulator imports the engine when it is created, not at the first run."""
    from sbmlsim_compare.simulator import Simulator

    monkeypatch.setitem(sys.modules, "amici", None)
    with pytest.raises(ImportError, match=r"sbmlsim-compare\[amici\]"):
        Simulator(engine="amici")


def _simulations(engines: list[str]) -> str:
    """Get the code which simulates the demo model with every engine of a list."""
    return (
        "import sys\n"
        "from sbmlsim_compare.resources import DEMO_SBML\n"
        "from sbmlsim_compare.simulation import Simulation\n"
        "from sbmlsim_compare.simulator import Simulator\n"
        f"for engine in {engines!r}:\n"
        "    simulator = Simulator(engine)\n"
        "    result = simulator.simulate(simulator.load(DEMO_SBML), Simulation(end=10))\n"
        "    assert len(result) > 1\n"
    )


def _engines_without_amici() -> list[str]:
    """Get the engines which run in every environment of the tests but AMICI."""
    engines = ["core", "roadrunner"]
    if importlib.util.find_spec("COPASI") is not None:
        engines.append("copasi")
    return engines


def test_the_simulations_of_the_other_engines_do_not_import_amici() -> None:
    """The core and roadrunner, and COPASI where it is installed, need no AMICI."""
    code = _simulations(_engines_without_amici()) + (
        "assert 'amici' not in sys.modules\n"
    )
    subprocess.run([sys.executable, "-I", "-c", code], check=True, timeout=TIMEOUT)


def test_the_simulations_of_the_other_engines_do_not_run_the_engine_core() -> None:
    """Roadrunner, and COPASI where it is installed, import no executor of the core.

    sbmlsim-core compiles the plans of every engine
    (`sbmlsim_compare.simulator.plans`), so its bindings are imported, but
    the executor of the engine core is not.
    """
    code = _simulations(_engines_without_amici()[1:]) + (
        "assert 'sbmlsim_core' in sys.modules\n"
        "assert 'sbmlsim_compare.simulator.executor_core' not in sys.modules\n"
    )
    subprocess.run([sys.executable, "-I", "-c", code], check=True, timeout=TIMEOUT)


def test_every_engine_is_a_key_of_the_mappings_keyed_by_engine() -> None:
    """Every engine is a key of every mapping of the tests which is keyed by an engine."""
    from tests.engines import _MODULES, OTHER_ENGINES, model_class

    engines = set(Engine)
    # the engines besides roadrunner and the engine core, which the tests of
    # the engines do not run, see `tests.engines`
    others = engines - {Engine.ROADRUNNER, Engine.CORE}
    assert set(OTHER_ENGINES) == others
    assert set(_MODULES) == others
    for engine in others:
        # `model_class` answers with the class of the engine and not with the
        # one of the branch it falls through to
        assert model_class(engine).engine is engine

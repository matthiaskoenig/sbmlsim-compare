"""The five engines of a comparison: the engine core of sbmlsim and the engines of the package.

The engine core (`core`, sbmlsim-core) is simulated through sbmlsim, which
has no other engine: `sbmlsim.model.load_model` and `sbmlsim.simulator.Simulator`.
roadrunner, COPASI, AMICI and OpenCOR are the engines of this package
(`sbmlsim_compare.model.load_model`, `sbmlsim_compare.simulator.Simulator`),
which run the plans sbmlsim compiles. `simulator(engine)` and `load(engine,
source)` hide the difference, so a runner of a corpus and the benchmark treat
the four alike; `missing(engine)` says why an engine is not installed.

The engine core runs a model on one of two model backends of sbmlsim-core
(`CORE_BACKENDS`): the native C model (`native-c`), the C of the model
compiled by the C compiler of the machine into a library which is cached
across processes, and the JIT (`native-jit`, the default of sbmlsim), which
compiles the same functions in the process with Cranelift, in milliseconds
and again in every process. Every function here names the backend it runs and
checks that it got it (`native_build`), so a measurement is labelled with the
code which ran: a model the JIT does not compile, which sbmlsim-core runs on
the C model instead, is refused for the JIT and not measured as one.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Any, Final, overload

from sbmlsim.engine import UnsupportedModelError
from sbmlsim.model import AbstractModel

from sbmlsim_compare.engine import OPENCOR_EVENTS
from sbmlsim_compare.measurement import (
    ENGINE_DISTRIBUTIONS,
    NATIVE_C,
    NATIVE_JIT,
    version_of,
)

#: the engines in the order of every table: the engine core first
ENGINES: Final[tuple[str, ...]] = ("core", "roadrunner", "copasi", "amici", "opencor")

#: the engine every other engine is compared with
CORE: Final[str] = "core"

#: the model backends of the engine core the benchmarks measure, the native C
#: model first: the reference of every comparison
CORE_BACKENDS: Final[tuple[str, ...]] = (NATIVE_C, NATIVE_JIT)

#: the settings of the integrator which roadrunner alone has, given to it only
ROADRUNNER_ONLY: Final[frozenset[str]] = frozenset({"variable_step_size"})


def model_refusal(engine: str, size: Mapping[str, int] | None) -> str | None:
    """Get the reason to skip a model from its SBML counts before loading an engine."""
    if engine == "opencor" and size and size["events"]:
        return OPENCOR_EVENTS
    return None


def check(engine: str) -> str:
    """Check the name of an engine.

    Raises:
        ValueError: for a name which is no engine.
    """
    if engine not in ENGINES:
        raise ValueError(
            f"Unknown engine '{engine}', the engines are: {', '.join(ENGINES)}"
        )
    return engine


def resolve(engines: Sequence[str] | None) -> list[str]:
    """Get the engines of a run, in the order of `ENGINES`, every one without a selection."""
    if not engines:
        return list(ENGINES)
    chosen = {check(engine) for engine in engines}
    return [engine for engine in ENGINES if engine in chosen]


def missing(engine: str) -> str | None:
    """Get why an engine cannot run here, `None` when it can.

    The engine core and roadrunner are dependencies of the package, COPASI,
    AMICI and OpenCOR its extras.
    """
    check(engine)
    if engine == "copasi":
        from sbmlsim_compare.engine import import_copasi

        try:
            import_copasi()
        except ImportError as err:
            return str(err).splitlines()[0]
    elif engine == "amici":
        from sbmlsim_compare.engine import import_amici

        try:
            import_amici()
        except ImportError as err:
            return str(err).splitlines()[0]
    elif engine == "opencor":
        from sbmlsim_compare.engine import import_opencor

        try:
            import_opencor()
        except ImportError as err:
            return str(err).splitlines()[0]
    return None


def version(engine: str) -> str | None:
    """Get the version of the distribution of an engine."""
    return version_of(ENGINE_DISTRIBUTIONS[check(engine)])


def settings_of(engine: str, settings: dict[str, Any]) -> dict[str, Any]:
    """Get the settings of the integrator an engine takes, without roadrunner's own for another one."""
    if engine == "roadrunner":
        return dict(settings)
    return {k: v for k, v in settings.items() if k not in ROADRUNNER_ONLY}


def core_backend(backend: str) -> str:
    """Check the name of a model backend of the engine core.

    Raises:
        ValueError: for a name which is no backend of `CORE_BACKENDS`.
    """
    if backend not in CORE_BACKENDS:
        raise ValueError(
            f"Unknown model backend '{backend}', the backends are: "
            f"{', '.join(CORE_BACKENDS)}"
        )
    return backend


def simulator(engine: str, n_workers: int = 1, **settings: Any) -> Any:
    """Get the simulator of an engine: sbmlsim's for the core, the package's otherwise.

    The engine core runs on its native C model, `core_simulator` on another
    of its model backends.

    Args:
        engine: the engine.
        n_workers: the workers of a scan, threads of the core, processes of
            the other engines.
        **settings: the settings of the integrator by their names in
            roadrunner; a setting of roadrunner alone is given to roadrunner
            only.

    Returns:
        The simulator, with `load`, `simulate` and `run`.

    Raises:
        ImportError: for an engine whose extra is not installed.
    """
    if check(engine) == CORE:
        return core_simulator(NATIVE_C, n_workers, **settings)
    from sbmlsim_compare.simulator import Simulator as EngineSimulator

    return EngineSimulator(
        n_workers=n_workers, engine=engine, **settings_of(engine, settings)
    )


def core_simulator(backend: str, n_workers: int = 1, /, **settings: Any) -> Any:
    """Get the simulator of sbmlsim on a model backend of the engine core.

    Args:
        backend: the model backend (`CORE_BACKENDS`).
        n_workers: the threads of a scan.
        **settings: the settings of the integrator by their names in
            roadrunner; a setting of roadrunner alone is left out.

    Returns:
        The simulator, with `load`, `simulate` and `run`.
    """
    from sbmlsim.simulator import Simulator

    return Simulator(
        n_workers=n_workers,
        backend=core_backend(backend),
        **settings_of(CORE, settings),
    )


def load(
    engine: str,
    source: Path | str | AbstractModel,
    *,
    parameter_jacobian: bool = False,
    backend: str = NATIVE_C,
) -> Any:
    """Load a model in an engine.

    Args:
        engine: the engine.
        source: the SBML file, the SBML or the description of the model.
        parameter_jacobian: generate native parameter derivatives for an explicit Core task.
        backend: the model backend of the engine core (`CORE_BACKENDS`).

    Returns:
        The loaded model.

    Raises:
        UnsupportedModelError: for a model the engine refuses.
    """
    if check(engine) == CORE:
        from sbmlsim.model import load_model

        return load_model(
            source,
            backend=core_backend(backend),
            parameter_jacobian=parameter_jacobian,
        )
    from sbmlsim_compare.model import load_model as load_engine_model

    return load_engine_model(source, engine)


@overload
def native_build(loaded: Any) -> dict[str, Any]: ...


@overload
def native_build(loaded: Any, backend: str) -> dict[str, Any] | None: ...


def native_build(loaded: Any, backend: str = NATIVE_C) -> dict[str, Any] | None:
    """Read the actual native model and fail before measuring an unintended backend.

    Args:
        loaded: the loaded model of sbmlsim-core, `planning_model()` of a
            model of sbmlsim.
        backend: the model backend it was loaded on (`CORE_BACKENDS`).

    Returns:
        The build of the library of the native C model (the generated source,
        the library, the compiler and its flags), `None` for the JIT, which
        writes no file.

    Raises:
        ValueError: for a model which runs other code than the one of the
            backend, e.g. a model the JIT does not compile, which sbmlsim-core
            runs on the C model (`native_fallback` says why).
    """
    if core_backend(backend) == NATIVE_JIT:
        if loaded.backend != NATIVE_JIT or loaded.native_code != "jit":
            reason = getattr(loaded, "native_fallback", None) or (
                f"it runs the code '{loaded.native_code}' of the backend {loaded.backend}"
            )
            raise ValueError(
                f"The JIT of sbmlsim-core does not run the model: {reason}"
            )
        return None
    if loaded.backend != NATIVE_C or not (build := loaded.native_c_provenance):
        raise ValueError("Core benchmark requires a compiled native-c model")
    return dict(build)


def cold_native_compile(
    sbml: str,
    expected: Mapping[str, Any] | None,
    *,
    parameter_jacobian: bool,
    backend: str = NATIVE_C,
) -> float:
    """Time one compilation and load of a model in a fresh runtime, checking the result outside timing.

    The native C model is generated, compiled by the C compiler and loaded in
    an empty private cache, whose build must be `expected`, the one of the
    model which is simulated; the JIT compiles the model in the process, which
    it does again in every runtime, and must run the code of the JIT.

    Args:
        sbml: the SBML of the model.
        expected: the build of the native C model (`native_build`), `None`
            for the JIT.
        parameter_jacobian: generate the analytic parameter derivatives.
        backend: the model backend (`CORE_BACKENDS`).

    Returns:
        The seconds of the compilation and the load.

    Raises:
        ValueError: for a build other than `expected`, or a model the JIT
            does not run.
    """
    from sbmlsim.engine import import_core

    with TemporaryDirectory() as cache:
        runtime = import_core().Runtime(
            backend=core_backend(backend), cache_dir=cache, timeout_ms=0
        )
        started = perf_counter()
        loaded = runtime.load_sbml(sbml, parameter_jacobian=parameter_jacobian)
        elapsed = perf_counter() - started
        actual = native_build(loaded, backend)
        if actual is not None and (
            expected is None
            or any(
                actual[k] != expected[k]
                for k in (
                    "source_sha256",
                    "library_sha256",
                    "compiler",
                    "compiler_flags",
                )
            )
        ):
            raise ValueError(
                "Cold build differs from the native model used for simulation"
            )
        return elapsed


def load_phases(model: Any) -> dict[str, float]:
    """Get the sub-steps of the load of a model which its engine times, in seconds.

    OpenCOR loads a model in two steps, the conversion of its SBML to CellML
    by sbml2cellml (`convert`) and the load of the CellML in libOpenCOR
    (`instantiate`), see `sbmlsim_compare.model.model_opencor`; the load of
    every other engine is one step and has none.

    Args:
        model: the loaded model.

    Returns:
        The seconds of every sub-step by its name, empty without any.
    """
    return dict(getattr(model, "load_phases", None) or {})


def applied_tolerances(
    model: Any, simulator: Any, simulation: Any, *, replay: bool = False
) -> list[dict[str, Any]]:
    """Describe an OpenCOR simulation after timing, replaying changes to observe each solver call."""
    if not replay and not (
        simulation.changes or simulation.preinit_changes or simulation.presimulation
    ):
        return [{"first_call": 0, "weights": model.tolerance_report()}]
    reports: list[dict[str, Any]] = []
    calls = 0
    original = model.scalar_absolute_tolerance
    instance_override = "scalar_absolute_tolerance" in vars(model)

    def observe() -> float:
        nonlocal calls
        scalar = original()
        weights = model.tolerance_report()
        if not reports or reports[-1]["weights"] != weights:
            reports.append({"first_call": calls, "weights": weights})
        calls += 1
        return scalar

    try:
        model.scalar_absolute_tolerance = observe
        simulator.simulate(model, simulation)
    finally:
        if instance_override:
            model.scalar_absolute_tolerance = original
        else:
            vars(model).pop("scalar_absolute_tolerance", None)
    return reports


def is_unsupported(error: BaseException) -> bool:
    """Whether an error is an engine refusing a model or a simulation."""
    return isinstance(error, (UnsupportedModelError, NotImplementedError))

"""The model of an SBML model in sbmlsim-core, the engine every other one is compared with.

`CoreSBMLModel` loads a model through the Python bindings of sbmlsim-core and
nothing else: the SBML is flattened and read by the engine
(`sbmlsim_compare.sbml`), compiled on a model backend of a `Runtime`
(`compiled_model`) and simulated by an instance of the loaded model, one
request `simulation/1` per simulation
(`sbmlsim_compare.simulator.executor_core`). The engine holds no state
between two requests, so the model holds no values of a simulation either:
what is set on it are its selections and the settings of its integrator.

The model backends of sbmlsim-core give a model the same bits: `native-c`
compiles the C of the model with the C compiler of the machine into a library
which is cached across processes, `native-jit` compiles the same functions in
the process with Cranelift. A compiled model is kept per SBML, backend and
compile options in this process (`COMPILED`), so a model loaded again finds
it compiled, which is what the load of a benchmark measures.

The absolute tolerance of a request is the tolerance of every state, computed
from the kinds, the initial volumes and the initial values of the model as
loaded (`sbmlsim_compare.model.tolerances`), as the other engines set them:
the engines of a comparison integrate at the same tolerances.
"""

from __future__ import annotations

import logging
import math
import threading
from collections.abc import Sequence
from functools import cache, cached_property
from pathlib import Path
from typing import Any, Final, Literal, cast

import sbmlsim_core

from sbmlsim_compare import sbml as sbml_text
from sbmlsim_compare.engine import Engine, UnsupportedModelError
from sbmlsim_compare.model.model import AbstractModel, Source
from sbmlsim_compare.model.model_engine import IntegratorSetting, SBMLIds, SBMLModel
from sbmlsim_compare.model.symbols import ModelSymbols
from sbmlsim_compare.model.tolerances import (
    AbsoluteTolerance,
    StateTolerance,
    state_tolerances,
)

logger = logging.getLogger(__name__)

#: the name of the integrator of the engine, CVODE of SUNDIALS
INTEGRATOR: Final[str] = "cvode"

#: the time of a simulation, the first column of every request and no entry of
#: the selections of the description
TIME: Final[str] = "time"

#: whether the compiler optimizes the model it writes
OPTIMIZE: Final[bool] = True

#: the Jacobian the compiler writes, `auto` the analytic one of a model it can
#: differentiate
JACOBIAN: Final[str] = "auto"

#: the model backends of a runtime of sbmlsim-core
BACKENDS: Final[frozenset[str]] = frozenset({"native-jit", "native-c", "native-tiered"})

#: the backend of a model without a choice, the default of sbmlsim-core: the
#: JIT, which compiles a model in milliseconds where the C compiler takes
#: seconds to a minute
BACKEND: Final[str] = "native-jit"

#: the kind of a compartment in the description of a model, `model/2`
COMPARTMENT: Final[str] = "compartment"

#: the settings of a request which a model sets when a simulator does not
DEFAULT_SETTINGS: Final[dict[str, float | int | bool]] = {
    "relative_tolerance": 1e-6,
    "maximum_num_steps": 20000,
    "maximum_time_step": 0.0,
    "initial_time_step": 0.0,
    "stiff": True,
}

#: the settings of a request which a model does not set, left at the choice of
#: the engine: the linear solver and the Jacobian of the integration
ENGINE_SETTINGS: Final[dict[str, str]] = {
    "linear_solver": "auto",
    "jacobian": "auto",
}

#: the settings of the integrator which a request of the engine has a field
#: for, see `CoreSBMLModel.set_integrator_settings`
REQUEST_SETTINGS: Final[frozenset[str]] = frozenset(
    {
        "absolute_tolerance",
        "relative_tolerance",
        "maximum_num_steps",
        "maximum_time_step",
        "initial_time_step",
        "minimum_time_step",
        "stiff",
        "maximum_bdf_order",
        "maximum_adams_order",
    }
)

#: the settings which are the order of a method and so whole numbers, `0` for
#: the default of the solver
ORDER_SETTINGS: Final[frozenset[str]] = frozenset(
    {"maximum_adams_order", "maximum_bdf_order"}
)

#: the models which were compiled and loaded in this process, by the SBML, the
#: parameter Jacobian and the backend, see `compiled_model`
COMPILED: dict[tuple[str, bool, str], Any] = {}

#: the lock of the compilations, which guards `_COMPILING` and the runtimes
_LOCK: Final[threading.Lock] = threading.Lock()

#: the lock of every key of `COMPILED` which is being compiled, so two threads
#: which ask for one SBML compile it once
_COMPILING: dict[tuple[str, bool, str], threading.Lock] = {}


def check_backend(backend: str) -> str:
    """Check the name of a model backend of sbmlsim-core.

    Raises:
        ValueError: for a name which is no backend of `BACKENDS`.
    """
    if backend not in BACKENDS:
        raise ValueError(
            f"Unknown core model backend '{backend}'; choose {sorted(BACKENDS)}"
        )
    return backend


@cache
def _runtime(backend: str) -> Any:
    """Create the runtime of a model backend, see `runtime`."""
    name = cast(Literal["native-jit", "native-c", "native-tiered"], backend)
    return sbmlsim_core.Runtime(backend=name, timeout_ms=0)


def runtime(backend: str = BACKEND) -> Any:
    """Get the runtime of a model backend, one per backend in this process.

    The runtime has no wall clock deadline: the work of an integration is
    bounded by `maximum_num_steps`, and whether a simulation completes must
    not depend on the load of the machine.

    Returns:
        The `Runtime` of the bindings.

    Raises:
        ValueError: for a name which is no backend of `BACKENDS`.
    """
    with _LOCK:
        return _runtime(check_backend(backend))


def compiled_model(
    sbml: str,
    *,
    parameter_jacobian: bool = False,
    label: str = "model",
    backend: str = BACKEND,
) -> Any:
    """Compile an SBML with the engine and load it, once per SBML in this process.

    The compiled model of an SBML, its backend and its compile options is
    kept in `COMPILED` and shared by every model of them: it is the code of
    the model and its description, which a simulation does not change, while
    the values of a simulation are the ones of its request.

    Args:
        sbml: the SBML of the model, flat.
        parameter_jacobian: whether the compiler writes the derivatives of the
            right hand side in the parameters, which only forward
            sensitivities read.
        label: the name of the model in a message.
        backend: one of `BACKENDS`.

    Returns:
        The `LoadedModel` of the bindings.

    Raises:
        UnsupportedModelError: naming the feature, for a model the compiler
            refuses, and for one the engine cannot load.
        ValueError: for a name which is no backend of `BACKENDS`.
    """
    key = (sbml, parameter_jacobian, check_backend(backend))
    loaded = COMPILED.get(key)
    if loaded is not None:
        return loaded
    with _LOCK:
        compiling = _COMPILING.setdefault(key, threading.Lock())
    with compiling:
        loaded = COMPILED.get(key)
        if loaded is not None:
            return loaded
        try:
            compiled = sbmlsim_core.compile_sbml(
                sbml_text.unit_kinds(sbml),
                optimize=OPTIMIZE,
                jacobian=JACOBIAN,
                parameter_jacobian=parameter_jacobian,
            )
        except (sbmlsim_core.CompileError, sbmlsim_core.UnsupportedError) as err:
            raise UnsupportedModelError(
                f"The engine 'core' cannot compile the model '{label}': {err}"
            ) from err
        try:
            loaded = runtime(backend).load_compiled(compiled)
        except sbmlsim_core.LoadError as err:
            raise UnsupportedModelError(
                f"The engine 'core' cannot load the model '{label}': {err}"
            ) from err
        COMPILED[key] = loaded
        return loaded


class CoreSBMLModel(SBMLModel):
    """A model of sbmlsim-core, see the module.

    Attributes:
        backend: the model backend the model was loaded on.
        parameter_jacobian: whether the model has the derivatives of its
            right hand side in the parameters.
        loaded: the `LoadedModel` of the bindings.
        description: the description of the compiled model, `model/2`.
        absolute_tolerance: the absolute tolerance the tolerances of the
            states are computed from.
    """

    engine = Engine.CORE

    def __init__(
        self,
        source: str | Path | Source,
        base_path: Path | None = None,
        changes: dict | None = None,
        sid: str | None = None,
        name: str | None = None,
        selections: list[str] | None = None,
        parameters: dict[str, float] | None = None,
        *,
        backend: str = BACKEND,
        parameter_jacobian: bool = False,
    ) -> None:
        """Load a model in sbmlsim-core.

        Raises:
            UnsupportedModelError: for a model the engine cannot flatten,
                compile or load, and for one whose initial values the engine
                draws from distributions, which have no value as loaded.
            ValueError: for a name which is no backend, or a selection the
                model has not.
        """
        self.backend = check_backend(backend)
        self.parameter_jacobian = parameter_jacobian
        super().__init__(
            source=source,
            base_path=base_path,
            changes=changes,
            sid=sid,
            name=name,
            selections=selections,
            parameters=parameters,
        )
        self.loaded: Any = compiled_model(
            self._take_engine_sbml(),
            label=self.label,
            backend=self.backend,
            parameter_jacobian=parameter_jacobian,
        )
        self.description: dict[str, Any] = self.loaded.description
        #: the states which the integrator integrates, in the order of the
        #: state vector of the engine
        self._state_ids: tuple[str, ...] = tuple(
            e["id"] for e in self.description["states"]
        )
        #: the selections of the compiled model, see `has_selection`
        self._selection_ids: frozenset[str] = frozenset(
            s["id"] for s in self.description["selections"]
        )
        try:
            #: the values of the model as loaded, read once
            self._loaded_values: dict[str, float] = dict(self.loaded.initial_values())
        except (sbmlsim_core.LoadError, sbmlsim_core.SimulationError) as err:
            raise UnsupportedModelError(
                f"The engine 'core' cannot read the values of the model "
                f"'{self.label}' as loaded: {err}"
            ) from err
        self.absolute_tolerance: AbsoluteTolerance = AbsoluteTolerance()
        self._settings: dict[str, float | int | bool] = {}
        self._tolerance_of: AbsoluteTolerance | None = None
        self._state_tolerances: list[StateTolerance] | None = None
        self._instance: Any = None
        self.set_selections(selections)

    @classmethod
    def from_abstract_model(
        cls,
        abstract_model: AbstractModel,
        *,
        backend: str = BACKEND,
        parameter_jacobian: bool = False,
    ) -> CoreSBMLModel:
        """Load the model of a description, see `CoreSBMLModel`."""
        return cls(
            source=abstract_model.source,
            base_path=abstract_model.base_path,
            changes=abstract_model.changes,
            sid=abstract_model.sid,
            name=abstract_model.name,
            selections=abstract_model.selections,
            parameters=abstract_model.parameters,
            backend=backend,
            parameter_jacobian=parameter_jacobian,
        )

    def _prepared(self, sbml: str) -> tuple[str, bool]:
        """Get the SBML flat: the engine reads every level and version of SBML."""
        return sbml_text.flat(
            sbml,
            self.sid or str(self.source.path or "model"),
            path=self.source.path,
            base_path=self.base_path,
        )

    def _read_source(self) -> str:
        """Read the SBML of the model in the encoding of its XML declaration."""
        if self.source.content is not None:
            return self.source.content
        return sbml_text.read_sbml_file(Path(str(self.source.path)))

    @cached_property
    def _sbml_label(self) -> str:
        """Get the id or else the name of the SBML model, as sbmlsim-core reads it."""
        try:
            info = sbml_text.model_info(self.sbml, self.sid or "model")
        except UnsupportedModelError:
            return "model"
        return str(info.get("id") or info.get("name") or "model")

    @cached_property
    def _sbml_ids(self) -> SBMLIds:
        """Read the ids of `sbml_ids` from what sbmlsim-core reads of the model."""
        info = sbml_text.model_info(self.sbml, self.label)
        return SBMLIds(
            constant_parameters=tuple(
                str(p["id"]) for p in info["parameters"] if p["constant"]
            ),
            species=tuple(str(s["id"]) for s in info["species"]),
        )

    def _symbols(self, sbml: str) -> ModelSymbols:
        """Get the symbols of the model from what the engine reads of it."""
        return ModelSymbols.from_info(
            sbml_text.model_info(sbml, self.label), tuple(self.parameters)
        )

    def _added_parameters(self, sbml: str) -> str:
        """Get the SBML with the added parameters, written by the engine."""
        return sbml_text.with_parameters(sbml, self.parameters)

    def planning_model(self) -> Any:
        """Get the model the plans are compiled against, the loaded model itself."""
        return self.loaded

    def default_selections(self) -> list[str]:
        """Get the selections of a model loaded without selections.

        Every entity of the model which has a value, in the order of the
        default selections of libroadrunner, see
        `SBMLModel.default_selections`, read from what the engine reads of
        the model.
        """
        info = sbml_text.model_info(self.sbml, self.label)
        ruled = {r["variable"] for r in info["rules"] if r["kind"] != "algebraic"}

        def ordered(ids: list[str]) -> list[str]:
            return [
                *(i for i in ids if i not in ruled),
                *(i for i in ids if i in ruled),
            ]

        floating: list[str] = []
        boundary: list[str] = []
        for s in info["species"]:
            (boundary if s["boundary_condition"] else floating).append(s["id"])
        floating, boundary = ordered(floating), ordered(boundary)
        sized = {a["symbol"] for a in info["initial_assignments"]} | ruled
        compartments = ordered(
            [
                c["id"]
                for c in info["compartments"]
                if c["id"] in sized
                or not (c["size"] is not None and math.isnan(c["size"]))
            ]
        )
        stoichiometries = [
            reference["id"]
            for reaction in info["reactions"]
            for reference in reaction["references"]
            if reference["species"] in boundary
        ]
        return [
            TIME,
            *floating,
            *boundary,
            *ordered(
                [p["id"] for p in info["parameters"] if p["id"] not in self.parameters]
            ),
            *stoichiometries,
            *[r["id"] for r in info["reactions"]],
            *compartments,
            *[f"[{sid}]" for sid in (*floating, *boundary)],
        ]

    def loaded_value(self, selection: str) -> float:
        """Get the value of a selection of the model as loaded.

        Raises:
            KeyError: if the model has no such selection.
        """
        return self._loaded_values[selection]

    def has_selection(self, selection: str) -> bool:
        """Check whether the model has a selection of a name.

        `time` is the first column of every request and no selection of the
        description.
        """
        return selection == TIME or selection in self._selection_ids

    def set_selections(self, selections: Sequence[str] | None) -> None:
        """Set the selections of the simulations of the model.

        Args:
            selections: the selections, `default_selections` for `None`.

        Raises:
            ValueError: if the model has no selection of a name.
        """
        chosen = self.default_selections() if selections is None else list(selections)
        unknown = [s for s in chosen if not self.has_selection(s)]
        if unknown:
            raise ValueError(
                f"The engine 'core' has no selections {unknown} in the model "
                f"'{self.label}'."
            )
        self.selections = chosen
        self.selections_given = selections is not None

    def state_ids(self) -> list[str]:
        """Get the states of the state vector of the engine, in its order."""
        return list(self._state_ids)

    def set_integrator_settings(self, **settings: IntegratorSetting) -> None:
        """Set settings of the integrator, CVODE of the engine.

        A request of the engine has a field for `absolute_tolerance` (a float
        or an `AbsoluteTolerance`, sent as the tolerance of every state, see
        `request_settings`), `relative_tolerance`, `maximum_num_steps`,
        `maximum_time_step`, `initial_time_step`, `stiff`,
        `maximum_bdf_order`, `maximum_adams_order` and `minimum_time_step`
        (`REQUEST_SETTINGS`), every other name is refused: the linear solver
        and the Jacobian are chosen by the engine and the output is stated
        by a simulation.

        Raises:
            ValueError: if the integrator has no setting of a name, or a value
                is not valid.
        """
        checked = _checked_settings(settings)
        for key, value in checked.items():
            if isinstance(value, AbsoluteTolerance):
                if value != self._tolerance_of:
                    # computed when it is set, so a tolerance which names no
                    # state of the model is refused here
                    self._state_tolerances = self._computed_tolerances(value)
                    self._tolerance_of = value
                self.absolute_tolerance = value
            else:
                self._settings[key] = value

    def takes_integrator_setting(self, setting: str) -> bool:
        """Check whether the integrator of the engine has a setting of a name."""
        return setting in REQUEST_SETTINGS

    def integrator_state(self) -> tuple[str, tuple[tuple[str, Any], ...]]:
        """Get the name of the integrator of the model and every one of its settings."""
        settings: dict[str, Any] = {
            **DEFAULT_SETTINGS,
            **self._settings,
            "absolute_tolerance": self.absolute_tolerance,
        }
        return INTEGRATOR, tuple((key, settings[key]) for key in sorted(settings))

    def request_settings(self) -> dict[str, object]:
        """Get the settings of the integrator of a request of the engine.

        The complete `settings` of a request of `simulation/1`: the settings
        which were set, the defaults for the ones which were not
        (`DEFAULT_SETTINGS`) and the settings which the engine chooses
        (`ENGINE_SETTINGS`). The absolute tolerance is the tolerance of every
        state in the order of `state_ids`, `{"per_state": [...]}`.
        """
        if self._state_tolerances is None or self._tolerance_of != (
            self.absolute_tolerance
        ):
            self._state_tolerances = self._computed_tolerances(self.absolute_tolerance)
            self._tolerance_of = self.absolute_tolerance
        return {
            **DEFAULT_SETTINGS,
            **self._settings,
            **ENGINE_SETTINGS,
            "absolute_tolerance": {
                "per_state": [s.absolute_tolerance for s in self._state_tolerances]
            },
        }

    def stored_concentrations(self) -> frozenset[str]:
        """Get the species which the engine stores as their concentration."""
        species: set[str] = set()
        for entity in self.description["states"]:
            kind = entity["kind"]
            if isinstance(kind, dict) and kind.get("species", {}).get(
                "stores_concentration"
            ):
                species.add(entity["id"])
        return frozenset(species)

    def _computed_tolerances(
        self, tolerance: AbsoluteTolerance
    ) -> list[StateTolerance]:
        """Compute the absolute tolerance of every state for a tolerance.

        Raises:
            ValueError: for a tolerance whose tolerances of the states cannot be
                computed, e.g. a scale of no state.
        """
        volumes = {
            e["id"]: self._loaded_values[e["id"]]
            for e in (*self.description["states"], *self.description["parameters"])
            if e["kind"] == COMPARTMENT
        }
        return state_tolerances(
            self.state_ids(),
            self.symbols,
            volumes,
            tolerance,
            initial_values=self._loaded_values,
            stored_concentrations=self.stored_concentrations(),
        )

    def instance(self) -> Any:
        """Get the instance of the engine the simulations of this model run on.

        The engine holds no state between two requests, so one instance is
        made and kept instead of one per simulation: the result is the one of
        a new instance bitwise and making one costs more than a simulation of
        a small model.

        Raises:
            RuntimeError: if the engine fails to make the instance.
        """
        if self._instance is None:
            try:
                self._instance = self.loaded.instance()
            except sbmlsim_core.LoadError as err:
                raise RuntimeError(
                    f"The engine 'core' failed to make an instance of the model "
                    f"'{self.label}': {err}"
                ) from err
        return self._instance


def _checked_settings(
    settings: dict[str, IntegratorSetting],
) -> dict[str, float | int | bool | AbsoluteTolerance]:
    """Check settings of the integrator and get them validated.

    Returns:
        The settings of a request: the absolute tolerance an
        `AbsoluteTolerance`, the maximum number of steps and the orders
        integers, `stiff` a boolean, the others floats.

    Raises:
        ValueError: if the integrator has no setting of a name, or a value
            is not valid.
    """
    unknown = sorted(set(settings) - REQUEST_SETTINGS)
    if unknown:
        raise ValueError(
            f"The integrator '{INTEGRATOR}' of the engine 'core' has no "
            f"settings {unknown}, its settings are {sorted(REQUEST_SETTINGS)}; "
            "the linear solver and the Jacobian are chosen by the engine and "
            "the output is stated by a simulation."
        )
    checked: dict[str, float | int | bool | AbsoluteTolerance] = {}
    for key, value in settings.items():
        if key == "absolute_tolerance":
            if isinstance(value, bool):
                raise ValueError("The absolute tolerance is a number.")
            checked[key] = AbsoluteTolerance.of(value)
        elif isinstance(value, AbsoluteTolerance):
            raise ValueError(f"The setting '{key}' is a number, not {value}.")
        elif key == "stiff":
            if float(value) not in (0.0, 1.0):
                raise ValueError(f"The setting '{key}' is a boolean, not {value}.")
            checked[key] = bool(value)
        elif key == "maximum_num_steps":
            if isinstance(value, bool) or not float(value).is_integer() or value < 1:
                raise ValueError(
                    f"The maximum number of steps is a positive integer, not {value}."
                )
            checked[key] = int(value)
        elif key in ORDER_SETTINGS:
            if isinstance(value, bool) or not float(value).is_integer() or value < 0:
                raise ValueError(
                    f"The setting '{key}' is the order of a method, a whole "
                    f"number which is not negative (0 is not set), not {value}."
                )
            checked[key] = int(value)
        else:
            if isinstance(value, bool) or not value >= 0:
                raise ValueError(f"The setting '{key}' is a number, not {value}.")
            checked[key] = float(value)
    return checked

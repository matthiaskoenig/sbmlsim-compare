"""The model of an SBML model in OpenCOR: its SBML converted to CellML and loaded in libOpenCOR.

libOpenCOR, the simulation library of OpenCOR, simulates CellML and not SBML,
so a model is loaded in two steps, both timed (`OpencorSBMLModel.load_phases`):

1. `convert`: sbml2cellml converts the SBML of the model (flattened and with
   the parameters of its description, `EngineModel.engine_sbml`) into a
   CellML 2.0 model of one component, `sbml` (`COMPONENT`), with its rust
   converter (`sbml2cellml.rust.convert_sbml_to_cellml`, the default engine of
   its `convert_sbml2cellml`): every compartment, parameter and species is a
   variable of its id, a species in concentration unless it has only
   substance units (a species in concentration in a compartment which changes
   has its amount in a second variable, `<species>_amount`), every reaction a
   variable of its rate, the rules equations, the initial assignments
   evaluated to initial values and the events resets. A model the converter
   refuses is refused with its message (`UnsupportedModelError`).
2. `instantiate`: libOpenCOR reads the CellML from memory (`File`), analyses
   it into a SED-ML document of a uniform time course (`SedDocument`) and
   instantiates it, which generates and compiles the code of the model (LLVM
   at `-O3` for the host CPU, which the package cannot change, see
   docs/engines.md). An issue of libOpenCOR, e.g. a model it does not
   simulate, refuses the model.

A model with events is refused when it is loaded: sbml2cellml converts them
to resets of CellML, which libOpenCOR does not apply, so it would integrate
the model without its events.

libOpenCOR integrates with CVODE (BDF, Newton, dense) a uniform time course,
from an initial time with output at equidistant times, every value of the
model at every output time; it sets the initial value of a state or the value
of a constant of a run by a change of the SED-ML (`SedChangeAttribute`). The
model keeps the values of every variable of the model at the time it is at
(`value`, `set_value`), and a run continues from it: its states and the
constants which changed are the changes of the run (`integrate`). The
executor (`sbmlsim_compare.simulator.executor_opencor`) cuts a plan into such
runs.

The values before the initialization of a plan follow SBML: a target which is
set replaces its own initial assignment, and the initial values which depend
on it are evaluated again. sbml2cellml evaluates the initial assignments when
it converts the model, so a pre-initialization which an initial assignment
reads, or which sets a compartment, converts the SBML with the values set
once more (`initialize`; kept for the next plan with the same values); any
other value is a change of the run.
"""

from __future__ import annotations

import dataclasses
import itertools
import logging
import math
import os
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, override
from xml.etree import ElementTree

import libsbml
import numpy as np
from sbmlsim.engine import UnsupportedModelError
from sbmlsim.model import AbstractModel
from sbmlsim.model.model_resources import Source
from sbmlsim.model.symbols import TargetKind
from sbmlsim.model.tolerances import AbsoluteTolerance, state_tolerances
from sbmlsim.units import UnitRegistry

from sbmlsim_compare.engine import OPENCOR_EVENTS, Engine, import_opencor
from sbmlsim_compare.model.model_engine import (
    EngineModel,
    EngineSettings,
    EngineValues,
    IntegratorSetting,
    read_document,
)

if TYPE_CHECKING:
    from sbmlsim.simulator.plan import Assignment

logger = logging.getLogger(__name__)

#: the name of the integrator of libOpenCOR, see `OpencorSBMLModel.integrator_state`
INTEGRATOR: Final[str] = "cvode"

#: the one component of the CellML model sbml2cellml writes
#: (`sbml2cellml.sbml2cellml.COMPONENT_ID`)
COMPONENT: Final[str] = "sbml"

#: the name of the CellML model of an SBML model without an id, which a name of
#: the SBML model with characters CellML does not take in a name would be
CELLML_NAME: Final[str] = "model"

#: the suffix of the variable of the amount of a species in concentration in
#: a compartment which changes
AMOUNT_SUFFIX: Final[str] = "_amount"

#: the directory of the names libOpenCOR reads the CellML of a model from
#: memory under, `<directory>/<pid>-<count>.cellml`: a path which does not
#: exist, so libOpenCOR reads nothing from disk (a URL made it try to
#: download the file first, 5 s), and one per document, since the file
#: manager of libOpenCOR gives one file object per name
MODEL_DIRECTORY: Final[str] = "/sbmlsim-compare-opencor"

#: the documents loaded in this process, which name their files
_loaded_documents = itertools.count()

#: the steps CVODE may take towards one output time unless a simulator sets
#: it, the default of the engine core (`maximum_num_steps` of sbmlsim); the
#: 500 of libOpenCOR stop many models at tight tolerances
MAXIMUM_NUM_STEPS: Final[int] = 20000

#: the documents of the pre-initializations which are converted again, kept per
#: model for the next plan with the same values, see `OpencorSBMLModel.initialize`
KEPT_DOCUMENTS: Final[int] = 4


class Kind(StrEnum):
    """The kind of a variable of a CellML model in libOpenCOR."""

    VOI = "variable of integration"
    STATE = "state"
    ALGEBRAIC = "algebraic variable"
    CONSTANT = "constant"
    COMPUTED = "computed constant"


#: the kinds of the variables a run of libOpenCOR may change
SETTABLE: Final[frozenset[Kind]] = frozenset({Kind.STATE, Kind.CONSTANT})


def converter_version() -> str | None:
    """Get the version of sbml2cellml, the converter of a model to CellML."""
    from importlib import metadata

    try:
        return metadata.version("sbml2cellml")
    except metadata.PackageNotFoundError:
        return None


#: the kinds of the SBML elements whose CellML variable is a selection, of the
#: origins of a conversion of sbml2cellml (`sbml2cellml.rust.Origin`)
SELECTED_ORIGINS: Final[frozenset[str]] = frozenset(
    {"compartment", "species", "parameter", "reaction", "species_reference"}
)


def convert(sbml: str, label: str) -> tuple[str, dict[str, str]]:
    """Convert an SBML model to CellML with sbml2cellml.

    Args:
        sbml: the SBML, flattened.
        label: the name of the model in a message.

    Returns:
        The CellML document and the name of the CellML variable of every
        compartment, species, parameter, reaction and species reference by
        its SBML id, which is the id but where it is a name CellML reserves,
        e.g. a parameter `time` of a model which reads the time.

    Raises:
        UnsupportedModelError: for a model sbml2cellml does not convert, with
            its message.
    """
    import_opencor()
    from sbml2cellml import rust

    try:
        cellml, warnings, origins = rust.convert_sbml_to_cellml(sbml, CELLML_NAME)
    except rust.RustError as err:
        raise UnsupportedModelError(
            f"sbml2cellml does not convert the model '{label}' to CellML: {err}"
        ) from err
    for warning in warnings:
        logger.debug("sbml2cellml, model '%s': %s", label, warning)
    names = {
        str(sid_): str(name)
        for name, kind, sid_, local in origins
        if kind in SELECTED_ORIGINS and not local
    }
    return cellml, names


def _issues(what: str, issues: Any) -> list[str]:
    """Get the descriptions of the issues of an object of libOpenCOR, `what` first."""
    return [f"{what}: {issue.description}" for issue in issues]


@dataclass
class OpencorDocument:
    """A CellML model loaded in libOpenCOR, a document of a uniform time course.

    Attributes:
        cellml: the CellML document.
        document: the `SedDocument` of libOpenCOR.
        simulation: its simulation, a uniform time course, or a steady state
            for a model without a variable of integration.
        names: the variables in the order of the values of a run: the
            variable of integration, the states, the algebraic variables, the
            constants and the computed constants, without their component.
        kinds: the kind of every variable, by its name.
        index: the position of every variable, by its name.
        states: the positions of the states.
        initial: the values of every variable at the time 0, computed when
            they are first needed, see `OpencorSBMLModel.initial_values`.
    """

    cellml: str
    document: Any
    simulation: Any
    names: tuple[str, ...]
    kinds: dict[str, Kind]
    index: dict[str, int]
    states: np.ndarray
    initial: np.ndarray | None = None

    @property
    def steady(self) -> bool:
        """Whether the model has no variable of integration, which libOpenCOR solves algebraically."""
        return not self.names or self.kinds[self.names[0]] is not Kind.VOI


def load_document(
    cellml: str, label: str, names: Mapping[str, str] | None = None
) -> OpencorDocument:
    """Load a CellML model in libOpenCOR and instantiate it.

    The instantiation generates and compiles the code of the model, so a
    later instantiation of the document, e.g. after a change of a value,
    costs no compilation.

    Args:
        cellml: the CellML document.
        label: the name of the model in a message.
        names: the CellML variable of every SBML id, see `convert`, by which
            `index` and `kinds` find a variable as well.

    Returns:
        The document.

    Raises:
        UnsupportedModelError: for an issue of libOpenCOR, e.g. a model it
            does not simulate.
    """
    oc = import_opencor()
    file = oc.File(f"{MODEL_DIRECTORY}/{os.getpid()}-{next(_loaded_documents)}.cellml")
    file.contents = list(cellml.encode("utf-8"))
    problems = _issues("file", file.issues)
    document = oc.SedDocument(file)
    problems += _issues("document", document.issues)
    # the document keeps its file, the file manager does not, so a process
    # which loads many models does not keep their files
    oc.FileManager.instance().unmanage(file)
    if not problems and not document.simulations:
        problems.append("document: libOpenCOR created no simulation of the model")
    instance = None
    if not problems:
        instance = document.instantiate()
        problems += _issues("instance", instance.issues)
    if problems or instance is None:
        raise UnsupportedModelError(
            f"libOpenCOR does not simulate the model '{label}' converted to "
            f"CellML: {'; '.join(problems)}"
        )
    simulation = document.simulations[0]
    task = instance.tasks[0]
    named: list[tuple[str, Kind]] = []
    steady = isinstance(simulation, oc.SedSteadyState)
    if not steady:
        named.append((task.voi_name, Kind.VOI))
    named += [(task.state_name(k), Kind.STATE) for k in range(task.state_count)]
    named += [
        (task.algebraic_variable_name(k), Kind.ALGEBRAIC)
        for k in range(task.algebraic_variable_count)
    ]
    named += [
        (task.constant_name(k), Kind.CONSTANT) for k in range(task.constant_count)
    ]
    named += [
        (task.computed_constant_name(k), Kind.COMPUTED)
        for k in range(task.computed_constant_count)
    ]
    variables: list[str] = []
    kinds: dict[str, Kind] = {}
    for full, kind in named:
        component, _, name = full.rpartition("/")
        if component and component != COMPONENT:
            raise UnsupportedModelError(
                f"The CellML model of '{label}' has a variable '{full}' outside of "
                f"its component '{COMPONENT}'."
            )
        variables.append(name)
        kinds[name] = kind
    index = {name: k for k, name in enumerate(variables)}
    for sid_, name in (names or {}).items():
        # the SBML id of a variable of another name, e.g. a parameter `time`
        # whose name is the variable of integration, finds its variable
        if name in index and sid_ != name:
            index[sid_] = index[name]
            kinds[sid_] = kinds[name]
    return OpencorDocument(
        cellml=cellml,
        document=document,
        simulation=simulation,
        names=tuple(variables),
        kinds=kinds,
        index=index,
        states=np.array(
            [k for k, name in enumerate(variables) if kinds[name] is Kind.STATE],
            dtype=int,
        ),
    )


@dataclass(frozen=True)
class Run:
    """The times of a run of libOpenCOR: from `start`, `steps` equidistant intervals to `end`."""

    start: float
    end: float
    steps: int


class RunError(RuntimeError):
    """libOpenCOR reported issues for an instance or its run, with their descriptions."""


def run_document(
    document: OpencorDocument,
    changes: Sequence[tuple[str, str]],
    run: Run,
    settings: Mapping[str, float | int],
) -> tuple[np.ndarray, np.ndarray]:
    """Run a document of libOpenCOR once: its changes, its times and the settings of CVODE.

    The one call of libOpenCOR every run of a model makes, which the native
    path of OpenCOR records and replays in C++ (`sbmlsim_compare.native.opencor_path`).

    Args:
        document: the document.
        changes: the changes of the run, the name of a variable and its value
            as the text libOpenCOR reads, see `_number`.
        run: the times of the run; a steady state ignores them and is one row
            repeated for every output time.
        settings: the settings of CVODE by their names in libOpenCOR, see
            `run_settings`.

    Returns:
        The values of every variable in the order of `OpencorDocument.names`,
        `steps + 1` rows from the start, and the rates of the states at the
        first and at the last of them, two rows.

    Raises:
        RunError: if libOpenCOR reports issues.
    """
    oc = import_opencor()
    sed_model = document.document.models[0]
    sed_model.remove_all_changes()
    for name, value in changes:
        sed_model.add_change(oc.SedChangeAttribute(COMPONENT, name, value))
    simulation = document.simulation
    if not document.steady:
        simulation.initial_time = float(run.start)
        simulation.output_start_time = float(run.start)
        simulation.output_end_time = float(run.end)
        simulation.number_of_steps = int(run.steps)
        solver = simulation.ode_solver
        for name, setting in settings.items():
            setattr(solver, name, setting)
    instance = document.document.instantiate()
    problems = _issues("instance", instance.issues)
    if not problems:
        instance.run()
        problems = _issues("run", instance.issues)
    if problems:
        raise RunError("; ".join(problems))
    task = instance.tasks[0]
    columns: list[Any] = []
    if not document.steady:
        columns.append(task.voi)
    columns += [task.state(k) for k in range(task.state_count)]
    columns += [
        task.algebraic_variable(k) for k in range(task.algebraic_variable_count)
    ]
    columns += [task.constant(k) for k in range(task.constant_count)]
    columns += [task.computed_constant(k) for k in range(task.computed_constant_count)]
    rows = 1 if document.steady else run.steps + 1
    result = np.empty((rows, len(columns)), order="F")
    for k, column in enumerate(columns):
        array = np.asarray(column, dtype=float)
        # a constant is its value repeated per row, of a steady state once
        result[:, k] = array[:rows] if array.size >= rows else array[0]
    rates = np.zeros((2, task.state_count))
    if task.state_count and not document.steady:
        for k in range(task.state_count):
            rate = np.asarray(task.rate(k), dtype=float)
            rates[:, k] = (rate[0], rate[rows - 1])
    if document.steady:
        result = np.tile(result, (run.steps + 1, 1))
    return result, rates


def _number(value: float) -> str:
    """Get the text of a value of a change of libOpenCOR, the value exactly.

    Raises:
        NotImplementedError: for a value which is not finite, which a change
            of libOpenCOR does not take.
    """
    if not math.isfinite(value):
        raise NotImplementedError(
            f"libOpenCOR does not set a value which is not finite, {value}."
        )
    return repr(float(value))


class OpencorSBMLModel(EngineModel):
    """The model of an SBML model in OpenCOR, see the module.

    Attributes:
        load_phases: the seconds of the sub-steps of the load, `convert` (the
            conversion to CellML by sbml2cellml) and `instantiate` (the load
            and instantiation of the CellML in libOpenCOR).
        loaded: the document of the model as loaded.
        document: the document the model simulates, the one as loaded or
            the one of a pre-initialization converted again.
        absolute_tolerance: the absolute tolerance set last.
        relative_tolerance: the relative tolerance of CVODE.
        maximum_num_steps: the steps of CVODE towards one output time.
        maximum_time_step: the largest step of CVODE, 0 for none.
    """

    engine = Engine.OPENCOR

    def __init__(
        self,
        source: str | Path | Source,
        base_path: Path | None = None,
        changes: dict | None = None,
        sid: str | None = None,
        name: str | None = None,
        selections: list[str] | None = None,
        ureg: UnitRegistry | None = None,
        settings: dict | None = None,
        parameters: dict[str, float] | None = None,
    ):
        """Convert the model to CellML and load it in libOpenCOR, with changes, selections and settings.

        Raises:
            UnsupportedModelError: for a model with events, one sbml2cellml
                does not convert or libOpenCOR does not simulate.
            ValueError: for a selection the model has not or an unknown
                setting.
        """
        super().__init__(
            source=source,
            base_path=base_path,
            changes=changes,
            sid=sid,
            name=name,
            selections=selections,
            ureg=ureg,
            parameters=parameters,
        )
        sbml = self._take_engine_sbml()
        doc: libsbml.SBMLDocument = read_document(sbml)
        sbml_model: libsbml.Model = doc.getModel()
        if sbml_model.getNumEvents():
            raise UnsupportedModelError(OPENCOR_EVENTS)

        started = time.perf_counter()
        cellml, names = convert(sbml, self.label)
        converted = time.perf_counter()
        self.loaded: OpencorDocument = load_document(cellml, self.label, names)
        #: the CellML variable of every SBML id, see `convert`
        self._names: dict[str, str] = names
        instantiated = time.perf_counter()
        self.load_phases: dict[str, float] = {
            "convert": converted - started,
            "instantiate": instantiated - converted,
        }
        self.document: OpencorDocument = self.loaded
        #: the documents of pre-initializations converted again, by their values
        self._documents: OrderedDict[tuple[tuple[str, str, int], ...], OpencorDocument]
        self._documents = OrderedDict()

        #: the reactions, which are a variable of their rate
        self._reactions: frozenset[str] = frozenset(
            r.getId() for r in sbml_model.getListOfReactions()
        )
        #: the entities the initial assignments read, which a change before the
        #: initialization converts the model again for
        dependencies = self.symbols.initial_assignment_dependencies or {}
        self._read_initially: frozenset[str] = frozenset(
            sid_ for reads in dependencies.values() for sid_ in reads
        ) | frozenset(dependencies)
        self._check_variables()

        #: the time the model is at and the values of every variable of the
        #: document at it, `None` before the first run of an initialization,
        #: when the document gives them
        self._time: float = 0.0
        self._values: np.ndarray | None = None
        #: the rates of the states at the time the model is at
        self._rates: np.ndarray | None = None
        #: whether a value was set since the values were computed, which
        #: leaves the algebraic variables and the rates to compute again
        self._stale: bool = False
        #: the constants a run sets, by their position: every constant set
        #: since the initialization
        self._constants: set[int] = set()

        self.absolute_tolerance: AbsoluteTolerance = AbsoluteTolerance()
        self._tolerance_cache: (
            tuple[OpencorDocument, AbsoluteTolerance, dict[str, Any]] | None
        ) = None
        self._scalar_warning = False
        self.relative_tolerance: float = 1e-6
        self.maximum_num_steps: int = MAXIMUM_NUM_STEPS
        self.maximum_time_step: float = 0.0
        #: the settings of roadrunner, which reports the ignored ones once
        self._settings = EngineSettings("OpenCOR", INTEGRATOR, self.label, logger)

        self.set_selections(selections)
        self.set_integrator_settings(
            **{"absolute_tolerance": AbsoluteTolerance(), **(settings or {})}
        )

    @property
    def values(self) -> EngineValues:
        """Get the current values of the model in the selections of roadrunner."""
        return EngineValues(self)

    @staticmethod
    def from_abstract_model(
        abstract_model: AbstractModel,
        selections: list[str] | None = None,
        ureg: UnitRegistry | None = None,
    ) -> OpencorSBMLModel:
        """Load the model of a description."""
        return OpencorSBMLModel(
            source=abstract_model.source,
            sid=abstract_model.sid,
            name=abstract_model.name,
            base_path=abstract_model.base_path,
            changes=abstract_model.changes,
            selections=selections
            if selections is not None
            else abstract_model.selections,
            ureg=ureg,
            parameters=abstract_model.parameters,
        )

    def _check_variables(self) -> None:
        """Check that the CellML model has a variable of every entity of the SBML model.

        Raises:
            UnsupportedModelError: for an entity without its variable.
        """
        symbols = self.symbols
        missing = sorted(
            sid_
            for sid_ in (*symbols.parameters, *symbols.compartments, *symbols.species)
            if sid_ not in self.loaded.index
        )
        if missing:
            raise UnsupportedModelError(
                f"The CellML model sbml2cellml converted the model '{self.label}' to "
                f"has no variables of {missing[:10]}."
            )

    # the variables of the selections

    def _amount_variable(self, species: str) -> str | None:
        """Get the variable of the amount of a species in concentration, `None` without one."""
        name = f"{self._names.get(species, species)}{AMOUNT_SUFFIX}"
        document = self.document
        if (
            name in document.index
            and document.kinds[name] in SETTABLE
            and document.kinds.get(species) not in SETTABLE
        ):
            return name
        return None

    def selection_indices(self, selection: str) -> tuple[str, int, int]:
        """Resolve an SBML selection to CellML columns and its unit conversion."""
        index = self.document.index
        symbols = self.symbols
        if selection == "time" and "time" not in (
            *symbols.parameters,
            *symbols.compartments,
            *symbols.species,
        ):
            return ("time", 0, 0)
        concentration = selection.startswith("[") and selection.endswith("]")
        sid = selection[1:-1] if concentration else selection
        if sid in symbols.species:
            k = index[sid]
            c = index[symbols.species_compartment[sid]]
            if sid in symbols.only_substance:
                return ("/" if concentration else "=", k, c)
            amount = self._amount_variable(sid)
            if amount is not None:
                return ("/" if concentration else "=", index[amount], c)
            return ("=" if concentration else "*", k, c)
        if concentration or sid not in index:
            raise KeyError(selection)
        return ("=", index[sid], 0)

    def _reader(self, selection: str) -> Callable[[np.ndarray], np.ndarray]:
        """Read a requested selection in SBML units from CellML values."""
        op, k, c = self.selection_indices(selection)
        if op == "time" and self.document.steady:
            return lambda v: np.full(v.shape[0], np.nan)
        if op == "/":
            return lambda v: v[:, k] / v[:, c]
        if op == "*":
            return lambda v: v[:, k] * v[:, c]
        return lambda v: v[:, k]

    def readers(
        self, selections: Sequence[str]
    ) -> list[Callable[[np.ndarray], np.ndarray]]:
        """Get the values of selections from values of the variables, see `_reader`.

        Raises:
            ValueError: for a selection the model has not.
        """
        readers = []
        for selection in selections:
            try:
                readers.append(self._reader(selection))
            except KeyError:
                raise ValueError(
                    f"The model '{self.label}' in OpenCOR has no selection "
                    f"'{selection}'."
                ) from None
        return readers

    # the runs of libOpenCOR

    def _run(
        self, start: float, end: float, steps: int, values: np.ndarray | None
    ) -> tuple[np.ndarray, np.ndarray]:
        """Run the document from a time with output at equidistant times.

        Args:
            start: the initial time.
            end: the last output time, after the start.
            steps: the intervals of the output.
            values: the values of the variables the run starts from, its
                states and the constants which were set; `None` for the
                values of the document with the constants which were set.

        Returns:
            The values of every variable, a row per output time, `steps + 1`
            rows from the start, and the rates of the states at the first
            and at the last of them, two rows.

        Raises:
            RuntimeError: if libOpenCOR fails to integrate, with its message.
        """
        document = self.document
        changed = set(self._constants)
        if values is not None:
            changed.update(int(k) for k in document.states)
        changes: list[tuple[str, str]] = []
        for k in sorted(changed):
            assert values is not None
            changes.append((document.names[k], _number(float(values[k]))))
        try:
            return run_document(
                document, changes, Run(start, end, steps), run_settings(self)
            )
        except RunError as err:
            raise RuntimeError(
                f"libOpenCOR failed to simulate the model '{self.label}': {err}"
            ) from None

    def integrate(self, start: float, end: float, steps: int) -> np.ndarray:
        """Integrate from the current state with output at equidistant times.

        Args:
            start: the time the integration starts at, which the model is
                set to.
            end: the last output time, after the start.
            steps: the intervals of the output.

        Returns:
            The values of every variable, `steps + 1` rows from the start;
            the model is at the last of them.
        """
        values, rates = self._run(start, end, steps, self._values)
        self._time = float(end)
        self._values = values[-1].copy()
        self._rates = rates[1]
        self._stale = False
        return values

    def _refresh(self) -> None:
        """Compute the values at the time the model is at, from its states and constants.

        A run from the time to a time a little after it, whose first row is
        the state at the time, with the algebraic variables and the rates
        libOpenCOR computes from it; the model stays at its time.
        """
        start = self._time
        values, rates = self._run(
            start, start + max(abs(start), 1.0) * 1e-9, 1, self._values
        )
        self._values = values[0].copy()
        self._rates = rates[0]
        self._stale = False

    def current(self) -> np.ndarray:
        """Get the values of every variable at the time the model is at.

        Computed when a value was set since the last run, or when the model
        was initialized without a run since, see `_refresh`.
        """
        if self._values is None or self._stale:
            self._refresh()
        assert self._values is not None
        return self._values

    def start_at(self, time_: float) -> None:
        """Set the time the model is at before its first run, its states and constants unchanged.

        The values of the variables which depend on the time are computed
        again at it.
        """
        self._time = float(time_)
        self._stale = self._values is not None

    # the hooks of the executors

    @property
    def time(self) -> float:
        """Get the time the model is at."""
        return self._time

    @override
    def value(self, selection: str) -> float:
        """Get the current value of a selection.

        Raises:
            RuntimeError: for a selection the model has not, as in every engine.
        """
        if selection == "time":
            return self._time
        try:
            reader = self._reader(selection)
        except KeyError:
            raise RuntimeError(
                f"The model '{self.label}' in OpenCOR has no selection '{selection}'."
            ) from None
        return float(reader(self.current()[np.newaxis, :])[0])

    def set_value(self, selection: str, value: float) -> None:
        """Set the current value of a selection: a state or a constant of the CellML model.

        A species in concentration is set as its concentration, a species in
        amount as its amount, either converted with the size of its
        compartment.

        Raises:
            ValueError: for a selection which is no state or constant of
                libOpenCOR, e.g. the variable of an assignment rule.
        """
        values = self.current().copy()
        index = self.document.index
        symbols = self.symbols
        concentration = selection.startswith("[") and selection.endswith("]")
        sid_ = selection[1:-1] if concentration else selection
        target, number = sid_, float(value)
        if sid_ in symbols.species:
            size = values[index[symbols.species_compartment[sid_]]]
            amount = self._amount_variable(sid_)
            if sid_ in symbols.only_substance or amount is not None:
                target = sid_ if amount is None else amount
                number = number * size if concentration else number
            elif not concentration:
                number = number / size
        if target not in index:
            raise ValueError(
                f"The model '{self.label}' in OpenCOR has no variable of '{selection}'."
            )
        k = index[target]
        kind = self.document.kinds[target]
        if kind not in SETTABLE:
            raise ValueError(
                f"OpenCOR cannot set '{selection}' of the model '{self.label}', it is "
                f"a {kind.value} of libOpenCOR, which only sets states and constants."
            )
        if kind is Kind.CONSTANT:
            self._constants.add(k)
        self._tolerance_cache = None
        values[k] = number
        self._values = values
        self._stale = True

    @override
    def initialize(self, assignments: Sequence[Assignment]) -> None:
        """Initialize the model with values before its initialization, see the module.

        A target replaces its own initial assignment and every initial value
        which depends on it follows: a value which an initial assignment
        reads, or of a compartment, converts the SBML with the values set
        again (the variable of an assignment rule follows its rule, its value
        is not set), every other value is a change of the first run.

        A formula reads what it reads in roadrunner, the values as loaded with
        the values which are set, before the initial assignments are evaluated
        again, and an assignment rule on that state (`_formula_values`); the
        values of all formulas are evaluated before any of them is set (PEtab
        v2).

        Args:
            assignments: the pre-initialization assignments of a plan.
        """
        formulas = [a for a in assignments if a.value is None]
        if formulas:
            from sbmlsim.simulator.formula import compile_formula

            compiled = [(a, compile_formula(str(a.formula))) for a in formulas]
            given = [a for a in assignments if a.value is not None]
            read = self._formula_values(
                given, {s for _, f in compiled for s in f.symbols}
            )
            assignments = [
                *given,
                *(
                    dataclasses.replace(
                        a,
                        value=float(f.evaluate([read[s] for s in f.symbols])),
                        formula=None,
                    )
                    for a, f in compiled
                ),
            ]
        symbols = self.symbols
        values = [
            a
            for a in assignments
            if symbols.entity(a.target) not in symbols.assignment_rules
        ]
        converted = [
            a
            for a in values
            if a.kind is TargetKind.COMPARTMENT
            or symbols.entity(a.target) in self._read_initially
        ]
        if self._constants:
            self._tolerance_cache = None
        self.document = self._preinit_document(converted) if converted else self.loaded
        self._time = 0.0
        self._values = None
        self._rates = None
        self._stale = False
        self._constants = set()
        others = [a for a in values if a not in converted]
        if others:
            for a in others:
                assert a.value is not None
                self.set_value(a.target, float(a.value))

    def _formula_values(
        self, assignments: Sequence[Assignment], read: set[str]
    ) -> dict[str, float]:
        """Get the values the formulas of an initialization read.

        The values as loaded with the values which are set, as roadrunner
        sets them (`RoadrunnerSBMLModel.initialize`, the one of AMICI alike):
        the compartments first, which keep the concentration of their species
        whose initial value is a concentration or which are set as a
        concentration and the amount of every other species, then the other
        values; the variables of the assignment rules on that state.

        Args:
            assignments: the values which are set.
            read: the symbols the formulas read.

        Returns:
            The value of every symbol which is read.
        """
        symbols = self.symbols
        self.document = self.loaded
        self._time, self._rates, self._stale, self._constants = 0.0, None, False, set()
        self._values = self.initial_values().copy()
        concentrations = {
            symbols.entity(a.target)
            for a in assignments
            if a.kind is TargetKind.SPECIES_CONCENTRATION
        }
        amounts = {
            symbols.entity(a.target)
            for a in assignments
            if a.kind is TargetKind.SPECIES_AMOUNT
        }
        for a in assignments:
            if a.kind is not TargetKind.COMPARTMENT:
                continue
            assert a.value is not None
            # a species in concentration keeps it, the others keep the amount
            kept = {
                sid_: self.value(sid_)
                for sid_, cid in symbols.species_compartment.items()
                if cid == a.target
                and sid_ not in symbols.assignment_rules
                and sid_ not in symbols.only_substance
                and (
                    sid_ in amounts
                    or (
                        sid_ not in symbols.initial_concentration
                        and sid_ not in concentrations
                    )
                )
            }
            self.set_value(a.target, float(a.value))
            for sid_, amount in kept.items():
                self.set_value(sid_, amount)
        for a in assignments:
            if (
                a.kind is not TargetKind.COMPARTMENT
                and symbols.entity(a.target) not in symbols.assignment_rules
            ):
                assert a.value is not None
                self.set_value(a.target, float(a.value))
        return {s: self.value(s) for s in read}

    def _preinit_document(self, assignments: Sequence[Assignment]) -> OpencorDocument:
        """Get the document of the model with values set before its initialization.

        The SBML with the values set, each replacing the initial assignment
        of its target, converted and loaded again; kept for the next plan
        with the same values.
        """
        key = tuple(
            (a.target, a.kind.value, int(np.float64(a.value).view(np.int64)))
            for a in assignments
        )
        document = self._documents.get(key)
        if document is not None:
            self._documents.move_to_end(key)
            return document
        doc: libsbml.SBMLDocument = libsbml.readSBMLFromString(self.engine_sbml())
        model: libsbml.Model = doc.getModel()
        for a in assignments:
            assert a.value is not None
            entity = self.symbols.entity(a.target)
            model.removeInitialAssignment(entity)
            if a.kind is TargetKind.COMPARTMENT:
                model.getCompartment(entity).setSize(float(a.value))
            elif a.kind is TargetKind.PARAMETER:
                model.getParameter(entity).setValue(float(a.value))
            elif a.kind is TargetKind.SPECIES_AMOUNT:
                model.getSpecies(entity).setInitialAmount(float(a.value))
            else:
                model.getSpecies(entity).setInitialConcentration(float(a.value))
        cellml, names = convert(libsbml.writeSBMLToString(doc), self.label)
        document = load_document(cellml, self.label, names)
        self._documents[key] = document
        while len(self._documents) > KEPT_DOCUMENTS:
            self._documents.popitem(last=False)
        return document

    def rates(self, states: Sequence[str]) -> np.ndarray:
        """Get the current rates of change of states, the species in amounts.

        Args:
            states: SBML ids of states, see `state_ids`.
        """
        self.current()
        assert self._rates is not None and self._values is not None
        document = self.document
        index = document.index
        position = {int(k): n for n, k in enumerate(document.states)}
        result = []
        for sid_ in states:
            variable = sid_
            factor = 1.0
            if sid_ in self.symbols.species and sid_ not in self.symbols.only_substance:
                amount = self._amount_variable(sid_)
                if amount is not None:
                    variable = amount
                else:
                    factor = float(
                        self._values[index[self.symbols.species_compartment[sid_]]]
                    )
            result.append(factor * float(self._rates[position[index[variable]]]))
        return np.array(result, dtype=float)

    @override
    def reset(self) -> None:
        """Set the model to the state it was loaded in, without a simulation."""
        self.initialize([])

    @override
    def simulated(self) -> None:
        """Record that the model was simulated, nothing: an initialization starts from the document."""

    def initial_values(self) -> np.ndarray:
        """Get the values of every variable of the model as loaded at the time 0."""
        loaded = self.loaded
        if loaded.initial is None:
            document, self.document = self.document, loaded
            saved = (
                self._time,
                self._values,
                self._rates,
                self._stale,
                self._constants,
            )
            try:
                self._time, self._values, self._constants = 0.0, None, set()
                self._refresh()
                assert self._values is not None
                loaded.initial = self._values.copy()
            finally:
                self.document = document
                (
                    self._time,
                    self._values,
                    self._rates,
                    self._stale,
                    self._constants,
                ) = saved
        return loaded.initial

    @override
    def loaded_value(self, selection: str) -> float:
        """Get the value of a parameter, a compartment or a species of the model as loaded.

        Raises:
            KeyError: if the selection is none of these.
        """
        symbols = self.symbols
        sid_ = selection[1:-1] if selection.startswith("[") else selection
        if sid_ not in (*symbols.parameters, *symbols.compartments, *symbols.species):
            raise KeyError(selection)
        if selection.startswith("[") and sid_ not in symbols.species:
            raise KeyError(selection)
        document, self.document = self.document, self.loaded
        try:
            reader = self._reader(selection)
        finally:
            self.document = document
        return float(reader(self.initial_values()[np.newaxis, :])[0])

    @override
    def has_selection(self, selection: str) -> bool:
        """Check whether the model has a selection of a name, see `EngineModel.has_selection`."""
        try:
            self._reader(selection)
        except KeyError:
            return selection == "time"
        return True

    @override
    def set_selections(self, selections: Sequence[str] | None) -> None:
        """Set the selections of the simulations of the model.

        Raises:
            ValueError: for a selection the model has not.
        """
        chosen = self.default_selections() if selections is None else list(selections)
        missing = [s for s in chosen if not self.has_selection(s)]
        if missing:
            raise ValueError(
                f"The model '{self.label}' in OpenCOR has no selections {missing}."
            )
        self.selections = chosen
        self.selections_given = selections is not None

    @override
    def set_integrator_settings(self, **settings: IntegratorSetting) -> None:
        """Set settings of the integrator, CVODE of libOpenCOR.

        The settings have the names of roadrunner: `relative_tolerance`,
        `absolute_tolerance` (one number in libOpenCOR, the smallest
        tolerance of an `AbsoluteTolerance`, reported once when they differ),
        `maximum_num_steps` (the steps towards one output time) and
        `maximum_time_step` (0 none). A setting of roadrunner which libOpenCOR
        has no equivalent of is ignored and reported once per model.

        Raises:
            ValueError: if neither libOpenCOR nor roadrunner has a setting of
                a name, or a value is not valid.
        """
        for key, value in self._settings.checked(settings).items():
            if isinstance(value, AbsoluteTolerance):
                self.absolute_tolerance = value
            elif key == "maximum_num_steps":
                self.maximum_num_steps = int(value)
            elif key == "relative_tolerance":
                self.relative_tolerance = float(value)
            else:
                self.maximum_time_step = float(value)

    @cached_property
    def _reference_states(
        self,
    ) -> tuple[dict[str, Any], dict[str, float], dict[str, float]]:
        """SBML state coordinates, loaded volumes and initial values in amount units."""
        description = self.planning_model().description
        states = {s["id"]: s for s in description["states"]}
        volumes = {
            e["id"]: float(e["initial"])
            for e in (*states.values(), *description["parameters"])
            if e["kind"] == "compartment"
        }
        amounts = {}
        for sid, state in states.items():
            value = float(state["initial"])
            kind = state["kind"]
            if isinstance(kind, dict) and kind["species"]["stores_concentration"]:
                cid = self.symbols.species_compartment[sid]
                volume = volumes.get(cid)
                if volume is None:
                    volume = float(
                        self._volume_sample(self.loaded)[self.loaded.index[cid]]
                    )
                value *= volume
            amounts[sid] = value
        return states, volumes, amounts

    def _volume_sample(
        self, doc: OpencorDocument, changes: Sequence[tuple[str, str]] = ()
    ) -> np.ndarray:
        """Read a computed compartment's initial sample before the solver advances."""
        if not changes and doc.initial is not None:
            return doc.initial
        start = self._time if changes else 0.0
        values, _ = run_document(
            doc,
            changes,
            Run(start, start + max(abs(start), 1.0) * 1e-9, 1),
            {
                "absolute_tolerance": self.absolute_tolerance.smallest(),
                "relative_tolerance": self.relative_tolerance,
                "maximum_number_of_steps": self.maximum_num_steps,
                "maximum_step": self.maximum_time_step,
            },
        )
        first = values[0].copy()
        if not changes:
            doc.initial = first
        return first

    def _fixed_volume(self, cid: str, loaded: Mapping[str, float]) -> float:
        """Read the actual fixed volume for this integration, including pre-initialization and changes."""
        doc = self.document
        kind = doc.kinds[cid]
        if kind in (Kind.STATE, Kind.ALGEBRAIC):
            raise UnsupportedModelError(
                f"OpenCOR cannot convert amount and concentration tolerances in varying compartment '{cid}'."
            )
        k = doc.index[cid]
        if k in self._constants:
            assert self._values is not None
            size = self._values[k]
        elif kind is Kind.COMPUTED and self._constants:
            assert self._values is not None
            changes = [
                (doc.names[n], _number(float(self._values[n])))
                for n in sorted(self._constants)
            ]
            size = self._volume_sample(doc, changes)[k]
        elif doc is self.loaded and cid in loaded:
            size = loaded[cid]
        else:
            size = self._volume_sample(doc)[k]
        if not math.isfinite(size) or size <= 0:
            raise UnsupportedModelError(
                f"OpenCOR cannot convert amount and concentration tolerances using compartment '{cid}' of volume {size}."
            )
        return float(size)

    def _time_state(self, name: str) -> bool:
        """Identify the converter's auxiliary clock in a time-dependent algebraic model."""
        doc = self.document
        if doc.steady or len(doc.states) != 1:
            return False
        for equation in ElementTree.fromstring(doc.cellml).iterfind(".//{*}apply"):
            lhs = equation.find("{*}apply")
            rhs = equation.find("{*}cn")
            if (
                equation.find("{*}eq") is not None
                and lhs is not None
                and lhs.find("{*}diff") is not None
                and lhs.findtext("{*}bvar/{*}ci", "").strip() == doc.names[0]
                and lhs.findtext("{*}ci", "").strip() == name
                and rhs is not None
                and (rhs.text or "").strip() == "1"
            ):
                return True
        return False

    def tolerance_report(self) -> dict[str, Any]:
        """Resolve the requested error weights in the actual CellML state coordinates."""
        tol = self.absolute_tolerance
        doc = self.document
        cache = self._tolerance_cache
        if cache is not None and cache[0] is doc and cache[1] == tol:
            return cache[2]
        states, volumes, amounts = self._reference_states
        requested = {
            w.sid: w
            for w in state_tolerances(list(states), self.symbols, volumes, tol, amounts)
        }
        targets: list[dict[str, Any]] = []
        fixed_volumes: dict[str, float] = {}
        overrides = tol.overrides
        for sid, k in zip(self.state_ids(), doc.states, strict=True):
            weight = requested.get(sid)
            if weight is None:
                if not states and self._time_state(doc.names[k]):
                    targets.append(
                        {
                            "sbml": None,
                            "cellml": doc.names[k],
                            "coordinate": "auxiliary_time",
                            "target": tol.other,
                            "core_coordinate": None,
                            "core_target": None,
                        }
                    )
                    continue
                raise UnsupportedModelError(
                    f"OpenCOR state '{doc.names[k]}' has no SBML solver state for its tolerance."
                )
            value = weight.absolute_tolerance
            coord = core_coord = "other"
            core_target = value
            if sid in self.symbols.species:
                kind = states[sid]["kind"]["species"]
                core_conc = bool(kind["stores_concentration"])
                cell_conc = (
                    sid not in self.symbols.only_substance
                    and self._amount_variable(sid) is None
                )
                core_coord = "concentration" if core_conc else "amount"
                coord = "concentration" if cell_conc else "amount"
                base_concentration = weight.scale is None and sid not in overrides
                if core_conc:
                    assert weight.volume is not None
                    value = (
                        tol.concentration
                        if base_concentration
                        else value / weight.volume
                    )
                core_target = value
                if core_conc != cell_conc:
                    cid = self.symbols.species_compartment[sid]
                    if cid not in fixed_volumes:
                        fixed_volumes[cid] = self._fixed_volume(cid, volumes)
                    volume = fixed_volumes[cid]
                    if cell_conc and base_concentration and volume == weight.volume:
                        value = tol.concentration
                    else:
                        value = value / volume if cell_conc else value * volume
            if not math.isfinite(value) or value <= 0:
                raise UnsupportedModelError(
                    f"OpenCOR cannot represent the absolute tolerance of '{sid}' in its solver coordinates."
                )
            targets.append(
                {
                    "sbml": sid,
                    "cellml": doc.names[k],
                    "coordinate": coord,
                    "target": value,
                    "core_coordinate": core_coord,
                    "core_target": core_target,
                }
            )
        scalar = min((v["target"] for v in targets), default=tol.smallest())
        uniform = all(t["target"] == scalar for t in targets)
        report = {
            "states": targets,
            "scalar": scalar,
            "uniform": uniform,
            "equivalent": uniform and {t["sbml"] for t in targets} == set(states),
        }
        self._tolerance_cache = (doc, tol, report)
        if not uniform and not self._scalar_warning:
            logger.warning(
                "OpenCOR has one absolute tolerance; '%s' uses the smallest resolved CellML state weight %g.",
                self.label,
                scalar,
            )
            self._scalar_warning = True
        return report

    def scalar_absolute_tolerance(self) -> float:
        """Get the tightest requested absolute tolerance in CellML solver units."""
        return self.tolerance_report()["scalar"]

    @override
    def integrator_state(self) -> tuple[str, tuple[tuple[str, Any], ...]]:
        """Get the name of the integrator of the model and every one of its settings."""
        return INTEGRATOR, (
            ("absolute_tolerance", self.absolute_tolerance),
            ("maximum_num_steps", self.maximum_num_steps),
            ("maximum_time_step", self.maximum_time_step),
            ("relative_tolerance", self.relative_tolerance),
        )

    @override
    def set_integrator_state(
        self, state: tuple[str, tuple[tuple[str, Any], ...]]
    ) -> None:
        """Set the settings of the integrator, see `integrator_state`.

        Raises:
            ValueError: if the integrator is not the one of libOpenCOR.
        """
        integrator, settings = state
        if integrator != INTEGRATOR:
            raise ValueError(
                f"OpenCOR integrates with '{INTEGRATOR}', not with '{integrator}'."
            )
        self.set_integrator_settings(**dict(settings))

    @override
    def state_ids(self) -> list[str]:
        """Get the SBML ids of the states libOpenCOR integrates, in its order.

        The variable of the amount of a species is the species.
        """
        by_position = {
            self.document.index[sid]: sid
            for sid in (
                *self.symbols.parameters,
                *self.symbols.compartments,
                *self.symbols.species,
            )
        }
        for sid in self.symbols.species:
            amount = self._amount_variable(sid)
            if amount is not None:
                by_position[self.document.index[amount]] = sid
        return [
            by_position.get(int(k), self.document.names[int(k)])
            for k in self.document.states
        ]


def run_settings(model: OpencorSBMLModel) -> dict[str, float | int]:
    """Get the settings of CVODE of libOpenCOR a run of a model sets, by their names in libOpenCOR."""
    return {
        "relative_tolerance": model.relative_tolerance,
        "absolute_tolerance": model.scalar_absolute_tolerance(),
        "maximum_number_of_steps": model.maximum_num_steps,
        "maximum_step": model.maximum_time_step,
    }

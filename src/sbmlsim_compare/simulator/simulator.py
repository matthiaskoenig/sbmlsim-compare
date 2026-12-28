"""The simulator of the engines of the comparison: one simulation of a model.

A `Simulator` runs a simulation of a model on one of the five engines: the
engine core (sbmlsim-core, through its Python bindings), roadrunner, COPASI,
AMICI or OpenCOR. It loads the model in its engine (`load`), compiles the
simulation against the model with the planner of sbmlsim-core (`compile`,
`sbmlsim_compare.simulator.plans`) and runs the plan on the executor of the
engine (`sbmlsim_compare.simulator.engines.execute_plan`), so every engine
simulates the same plan and a difference between two engines is a difference
of their integrators.

The settings of the integrator are named as roadrunner names them and are the
same for every engine (`IntegratorSettings`); an engine ignores a setting it
has no equivalent of. The defaults are `AbsoluteTolerance()` and
`relative_tolerance=1e-10`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Unpack, cast
from weakref import WeakKeyDictionary

from sbmlsim_compare.engine import (
    DEFAULT_ENGINE,
    Engine,
    import_amici,
    import_copasi,
    import_opencor,
    resolve_engine,
)
from sbmlsim_compare.model.model import AbstractModel
from sbmlsim_compare.model.model_engine import (
    IntegratorSetting,
    IntegratorSettings,
    SBMLModel,
    load_model,
)
from sbmlsim_compare.model.tolerances import AbsoluteTolerance
from sbmlsim_compare.result import TIME, TimecourseResult
from sbmlsim_compare.simulation import Simulation
from sbmlsim_compare.simulator.engines import execute_plan
from sbmlsim_compare.simulator.plan import Plan
from sbmlsim_compare.simulator.plans import simulation_plan

__all__ = ["ModelLike", "Simulator"]

#: a model a simulator loads: a loaded model, its description, its path or
#: its SBML
ModelLike = AbstractModel | str | Path

#: the plans a simulator keeps per model, the ones compiled last
PLAN_CACHE = 16


class Simulator:
    """Runs simulations of models on one engine, see the module.

    Attributes:
        engine: the engine which simulates every model.
        backend: the model backend of the engine core, `None` for its default
            and for every other engine.
        integrator_settings: the settings of the integrator of every model.
    """

    def __init__(
        self,
        engine: Engine | str = DEFAULT_ENGINE,
        *,
        backend: str | None = None,
        **integrator_settings: Unpack[IntegratorSettings],
    ) -> None:
        """Create a simulator.

        Args:
            engine: the engine or its name, `core`, `roadrunner`, `copasi`,
                `amici` or `opencor`.
            backend: the model backend of the engine core, see
                `sbmlsim_compare.model.model_core.BACKENDS`.
            **integrator_settings: the settings of the integrator by their
                names in roadrunner, see `IntegratorSettings`, e.g.
                `relative_tolerance`; `absolute_tolerance` is a float or an
                `AbsoluteTolerance`. A dictionary of other names is set with
                `set_integrator_settings`.

        Raises:
            ValueError: if the engine is unknown, or a backend is given for
                another engine than the core.
            ImportError: for the engine COPASI without python-copasi, for
                the engine AMICI without AMICI and for the engine OpenCOR
                without libOpenCOR and sbml2cellml.
        """
        self._plans: WeakKeyDictionary[SBMLModel, dict[tuple[Any, ...], Plan]] = (
            WeakKeyDictionary()
        )
        self.engine: Engine = resolve_engine(engine)
        if backend is not None and self.engine is not Engine.CORE:
            raise ValueError(
                f"The engine '{self.engine}' has no model backend '{backend}', "
                f"only the engine core has model backends."
            )
        self.backend = backend
        if self.engine is Engine.COPASI:
            import_copasi()
        elif self.engine is Engine.AMICI:
            import_amici()
        elif self.engine is Engine.OPENCOR:
            import_opencor()
        self.integrator_settings: dict[str, IntegratorSetting] = {
            "absolute_tolerance": AbsoluteTolerance(),
            "relative_tolerance": 1e-10,
            **cast("dict[str, IntegratorSetting]", integrator_settings),
        }

    def __repr__(self) -> str:
        """Get the representation."""
        return f"Simulator(engine={self.engine}, {self.integrator_settings})"

    def set_integrator_settings(self, **integrator_settings: IntegratorSetting) -> None:
        """Set settings of the integrator for every model run after.

        Every name is taken, also one which is no `IntegratorSettings`, e.g. a
        setting of another integrator of roadrunner. A name the integrator
        does not have raises when a model is loaded.
        """
        self.integrator_settings.update(integrator_settings)

    def load(self, model: ModelLike) -> SBMLModel:
        """Get a model of the engine with the integrator settings of the simulator.

        A model of the engine is used as it is and gets the settings; a model
        of another engine, an `AbstractModel`, with its selections, or a path
        is loaded in the engine, see
        `sbmlsim_compare.model.model_engine.load_model`.

        Raises:
            ValueError: if the model is of no supported type, or the
                integrator has no setting of a name.
        """
        if not isinstance(model, (AbstractModel, str, Path)):
            raise ValueError(f"Unsupported model type: {type(model)}")
        loaded = load_model(model, self.engine, backend=self.backend)
        loaded.set_integrator_settings(**self.integrator_settings)
        return loaded

    def compile(self, model: SBMLModel, simulation: Simulation) -> Plan:
        """Compile a simulation against a model.

        The changes of the model are defaults of the pre-initialization
        changes: a change of the model applies unless the simulation sets the
        target. The plan is compiled by sbmlsim-core, see
        `sbmlsim_compare.simulator.plans`.

        Raises:
            ValueError: if the simulation does not fit the model, e.g. a
                target which is no target of the model.
            UnsupportedModelError: for a model sbmlsim-core cannot compile.
        """
        return simulation_plan(model, simulation)

    def _plan_of(self, model: SBMLModel, simulation: Simulation) -> Plan:
        """Get the plan of a simulation on a model, compiled once per model.

        A bounded number of plans is kept per loaded model, the ones compiled
        last, so a simulation which is repeated is compiled once; the
        simulator still runs every integration. The changes of a model are no
        part of the key of a simulation, so a model with changes is compiled
        afresh.
        """
        if model.changes:
            return self.compile(model, simulation)
        key = simulation.key()
        plans = self._plans.setdefault(model, {})
        plan = plans.pop(key, None)
        if plan is None:
            plan = self.compile(model, simulation)
            if len(plans) >= PLAN_CACHE:
                del plans[next(iter(plans))]
        plans[key] = plan
        return plan

    def simulate(
        self, model: ModelLike, simulation: Simulation | Plan
    ) -> TimecourseResult:
        """Run one simulation with the selections of the model.

        It runs on the executor of the engine, which raises the error of its
        cause (a `RuntimeError`, a `SteadyStateError`) and keeps a later
        column `time` of a model with an entity `time` (case 01820).

        Raises:
            ValueError: if the simulation does not fit the model.
            RuntimeError: if the engine fails to integrate.
            NotImplementedError: for a feature the engine does not simulate.
        """
        loaded = self.load(model)
        plan = (
            simulation
            if isinstance(simulation, Plan)
            else self._plan_of(loaded, simulation)
        )
        plan.check_model(loaded.symbols)
        return execute_plan(plan, loaded, loaded.selections or [TIME])

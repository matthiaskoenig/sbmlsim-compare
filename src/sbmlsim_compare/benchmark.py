"""Compare five simulation engines: the load, one simulation and a scan.

The engines of `Engine` - the engine core of sbmlsim (sbmlsim-core),
roadrunner, COPASI, AMICI and OpenCOR, in the order of `ENGINES`, which the
tables and the figure keep - simulate the same plans, the engine core through
the simulator of sbmlsim and the four others through the simulator of
sbmlsim-compare (`simulator`, `load_model`), so their speed and their
agreement are measured in one run on the four packaged models
(`repressilator`, `demo`, `midazolam`, `hctz`) and on the large model
`perfusion` of `benchmarks/models`, which is no part of the package, see
`MODELS`:

```bash
# the table of every model and every engine which is installed
uv run python -m sbmlsim_compare.benchmark

# a quick look at one model, with the measurement JSON next to the table
uv run python -m sbmlsim_compare.benchmark --models hctz --points 200 \
    --out table.md --measurements results

# the cold scans of one engine next to its warm ones, in a process of its own
uv run python -m sbmlsim_compare.benchmark --models hctz --engines core --cold

# the warm scans on another output grid, 26 output times instead of 101
uv run python -m sbmlsim_compare.benchmark --models hctz --steps 25

# the measurement of the documentation, then its tables and figures
uv run python -m sbmlsim_compare.benchmark --workers 8 --measurements results
uv run python -m sbmlsim_compare report results \
    --benchmark-page docs/benchmarks.md --figure docs/images/benchmarks/engines.svg
```

The tables are printed and `--out` writes them, `--measurements` writes the
measurement JSON of the run (`measurements`, one document per model and
engine, see `sbmlsim_compare.measurement`), from which the tables of
`docs/benchmarks.md` and the figure are written again without measuring
(`result_from_measurements`, `write_page`, `figure`): a warning of an engine
goes to the console as well. The agreement is the one with the engine core.

The numbers of a run belong to the machine it ran on: pin the process to a
fixed set of cores, one per worker of the scans
(`taskset -c 0,2,4,6,8,10,12,14 uv run python -m sbmlsim_compare.benchmark
--workers 8`, the cores of `docs/benchmarks.md`), and leave the machine alone
while it runs, as `bench/RESULTS.md` of sbmlsim-core does, else the cells
move by tens of percent between runs. Pinning the process to one core while
its scans run on several workers measures nothing: every worker would run on
that core.

Every timed cell is a median of medians: a round is the median of its timed
calls and the cell is the median of its rounds (`Measurement`). A mean
carries a round which was slow because the machine was doing something else
into the cell; a median of enough rounds does not, which is what makes a
measurement on a machine which is not perfectly idle worth reading.
The engines take turns within a model and a model is measured on its own, so
a change of the load of the machine which outlasts their turns reaches every
engine of a comparison alike; one which is shorter than a phase of the run
can still move a single cell, which is why a cell against a measurement of
another day is read as such. A large model carries fewer points and shorter
rounds of its own
(`ModelBenchmark`, `ModelConfiguration`), since one of its simulations is
tens of seconds in some engines.

**What is measured.** Per model and engine:

- `load s`: `load_model` with the engine, `repetitions` loads of a round
  in this process, i.e. with the model already compiled; `first compile s` is
  the first load of that model in this process, the one which compiles it
  (RoadRunner LLJIT or a native C library in Core's model cache). AMICI compiles a model into a cache on
  disk, once per machine and not once per process, which the measurement
  warms before it times anything: its compilation from cold, minutes per
  model, is not measured and not reported, and the first load of its process
  is the import of the compiled module.
- `compile s` in Core is one cold SBML-to-C generation, native compilation
  and library load in an empty private cache. `instantiate s` measures repeated
  bindings of the loaded library to new native integration engines.
- `simulate ms`: one `Simulator.simulate` of the simulation of the model at
  the defaults of `Simulator`, `repetitions` simulations after `warmups` in
  a round and `rounds` rounds, the engines of the model taking turns within
  each of them, which is the method of `bench/RESULTS.md`. The
  defaults are the tolerances of a run and not the tighter ones of the
  agreement, which is measured in simulations of its own: every speed of the
  table is the speed of a run as a user gets it.
- `scan serial s` and `scan parallel s`: a scan of `points` doses or
  parameter values of that simulation, `Simulator(n_workers=1)` and
  `Simulator(n_workers=workers)`, each one run per round after
  one run which `--cold` reports. A parallel scan is measured for `workers > 1` only. The times
  are therefore warm: they exclude the pool of worker processes, which
  `sbmlsim.parallel` keeps per process and number of workers, the model
  every worker loads and compiles and the first batch of the threads of the
  sbmlsim-core, so a measurement which includes that first run measures
  something else and is not a contradiction: it is several times larger for
  an engine whose parallel scan runs in worker processes, which carries the
  pool and one compilation of the model per worker, while sbmlsim-core,
  which starts no pool, pays only its own compilation there. `--cold`
  reports that first run as `scan serial cold s` and `scan parallel cold s`,
  which is a cold figure of the first model and engine of its process only,
  since the pool is kept and the runtime of the core is created once per
  process: a cold figure of one engine is a run of its own
  (`--engines core --cold`), which is how `docs/benchmarks.md` measures the
  cold and the warm scan side by side on the machine it names.
- `max rel. diff.`, `max abs. diff.` and `diff. / bound`: the agreement with
  sbmlsim-core, see `agreement`.

The tables are narrow and the rows of every one of them are the same in the
same order (`markdown`): what every model was measured with, the loads, the
simulation and the scans, the ratio of every engine to sbmlsim-core, the
agreement, and the cells which were not measured. `--figure` draws the speeds of them, a figure per model
with a panel per measure, the dot of an engine its median and below it the
same median relative to sbmlsim-core, and a figure of the geometric mean over
the models of the times relative to sbmlsim-core (`figure`).

**The workers of a parallel scan are not the same thing in every engine**, so
the legend of the tables says what they are: python processes
for roadrunner, COPASI and AMICI, which load the model again in every worker
and hand the arrays of a chunk back, and threads of the engine inside one
python process for sbmlsim-core, which starts no pool at all. The two do
not scale alike, which is why the legend says so: a process runs the whole
point, its integration and the python around it, while a thread of the core
integrates and the rest of the run - the result of a chunk, the
interpolation, the observables - stays in the one python process of the run,
so the more output a point has, the less a scan of the core gains from its
threads (`--steps`, measured on the HCTZ model at 1000 points and 8 workers:
at 26 output times the core takes 308 ms against roadrunner's 413 ms, at 101
output times 417 ms against 494 ms and at 401 output times 905 ms against
795 ms, while its serial scan is half to three fifths of roadrunner's at
every one of them, see `docs/benchmarks.md`). A parallel scan of the other engines
starts worker processes, so a script which calls `measure` needs the
`if __name__ == "__main__":` guard, as this one has.

`--steps` scans every model on another equidistant output grid, which is
what the parallel scan of sbmlsim-core depends on most and what the
section The width of the output grid of `docs/benchmarks.md` measures; the
legend of the table names the grid of every model, so a run says which one it
measured.

**The rule of the agreement.** Every engine simulates the simulation of the
model at atol 1e-12 and rtol 1e-10, where the engines agree, and its output
is compared with the one of sbmlsim-core, the engine of sbmlsim, over the
columns both have, column by column: the difference of a column is its
largest difference divided by the largest magnitude of that column in the
core, which is the metric the tests of the engines use (`_scaled_error` of
`tests/simulator/test_simulator_engines.py`) and the one of the measurement
JSON (`sbmlsim_compare.measurement.scaled_agreement`), and the largest of them
is `max rel. diff.`. A column which is identically zero in the core has no
relative difference - a naive `|c-u|/|c|` is
infinite or not a number there, and a value which passes through zero makes
it meaningless - so such a column is compared absolutely and enters
`max abs. diff.` instead. Both cells are therefore always numbers, and an
empty one means that the core has no column of that kind. An engine agrees
with the core when the largest difference of every column is at most 2.7e-7
of its largest magnitude plus the absolute tolerance 1e-12
(`measurement.scaled_agreement`, the mixed criterion), `diff. / bound` is the
largest difference of a column over that bound and at most 1 where the engine
agrees: a column whose magnitude is near the absolute tolerance, e.g. the flux
of a fast reaction near its equilibrium, is judged by the accuracy the
engines integrate it with. The core is the
reference, its own differences are 0. A result of COPASI is not bitwise
reproducible across loads of a model, so its cells move a little between
runs, while roadrunner, AMICI and the core are bitwise.

An engine which is not installed is skipped and named below the table, and a
model an engine refuses (`UnsupportedModelError`) keeps its row with the
refusal as its note, so neither is read as a measurement which was slow. The
refusal can come at the load of the model or when the plan of its comparison
is checked, and an output of other rows than the core's is noted the same
way (`agreement`): a cell which is noted after its load keeps what the load
measured and is not timed, so one awkward engine costs its own cells and not
the run.
"""

from __future__ import annotations

import argparse
import itertools
import json
import logging
import math
import statistics
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import Any, Final, Unpack

import numpy as np
from sbmlsim import log
from sbmlsim.cgroup import available_cpus
from sbmlsim.plot.chart import Chart, ChartAxis
from sbmlsim.resources import DEMO_SBML, HCTZ_SBML, MIDAZOLAM_SBML, REPRESSILATOR_SBML
from sbmlsim.result import TimecourseResult
from sbmlsim.simulation import Dimension, Scan, Simulation

from sbmlsim_compare import backends, machine
from sbmlsim_compare import measurement as m
from sbmlsim_compare.engine import UnsupportedModelError
from sbmlsim_compare.palette import engine_colour, engine_name
from sbmlsim_compare.simulator import IntegratorSettings


class Engine(StrEnum):
    """An engine of the benchmark: the engine core of sbmlsim and the engines of the package.

    The engine core is measured on its two model backends, the native C model
    (`CORE`, `native-c`) and the JIT (`CORE_JIT`, `native-jit`, the default
    of sbmlsim), which a measurement names as the engine `core` with its
    `engine.model_backend` (`engine_of`, `backend_of`, `engine_of_document`).
    """

    ROADRUNNER = "roadrunner"
    COPASI = "copasi"
    AMICI = "amici"
    CORE = "core"
    OPENCOR = "opencor"
    CORE_JIT = "core-jit"


#: the model backend of each engine of the benchmark which is the engine core
CORE_BACKENDS: Final[dict[Engine, str]] = {
    Engine.CORE: m.NATIVE_C,
    Engine.CORE_JIT: m.NATIVE_JIT,
}


def engine_of(engine: Engine) -> str:
    """Get the engine a measurement of an engine of the benchmark names, `core` for both backends of the core."""
    return "core" if engine in CORE_BACKENDS else engine.value


def backend_of(engine: Engine) -> str:
    """Get the model backend of the engine core an engine of the benchmark runs, `native-c` for another engine."""
    return CORE_BACKENDS.get(engine, m.NATIVE_C)


def engine_of_document(document: Mapping[str, Any]) -> Engine:
    """Get the engine of the benchmark of a measurement, the JIT of the core by its model backend."""
    name = document["engine"]["name"]
    if name == "core" and document["engine"].get("model_backend") == m.NATIVE_JIT:
        return Engine.CORE_JIT
    return Engine(name)


#: a model of an engine of the benchmark, of sbmlsim (the engine core,
#: `sbmlsim.model.SBMLModel`) or of the package (`EngineModel`)
Model = Any

#: a simulator of an engine of the benchmark, of sbmlsim or of the package
Simulator = Any


def resolve_engine(engine: Engine | str) -> Engine:
    """Resolve an engine of the benchmark from its name.

    Args:
        engine: an engine or its name.

    Returns:
        The engine.

    Raises:
        ValueError: for a name which is no engine.
    """
    try:
        return Engine(engine)
    except ValueError:
        names = ", ".join(e.value for e in Engine)
        raise ValueError(
            f"Unknown engine '{engine}', the engines are: {names}"
        ) from None


def simulator(
    engine: Engine, n_workers: int = 1, **settings: Unpack[IntegratorSettings]
) -> Simulator:
    """Get a simulator of an engine: sbmlsim's for the core, the package's otherwise.

    Args:
        engine: the engine.
        n_workers: the workers of a scan, processes or, for the engine core,
            threads of the engine.
        **settings: the settings of the integrator by their names in
            roadrunner.

    Returns:
        The simulator.

    Raises:
        ImportError: for an engine whose extra is not installed.
    """
    if engine in CORE_BACKENDS:
        return backends.core_simulator(backend_of(engine), n_workers, **settings)
    return backends.simulator(engine.value, n_workers=n_workers, **settings)


def load_model(
    source: Path, engine: Engine, *, parameter_jacobian: bool = False
) -> Model:
    """Load a model in an engine: in sbmlsim for the core, in the package otherwise.

    Args:
        source: the SBML file of the model.
        engine: the engine.
        parameter_jacobian: generate parameter derivatives for an explicit Core task.

    Returns:
        The loaded model.

    Raises:
        UnsupportedModelError: for a model the engine refuses.
    """
    return backends.load(
        engine_of(engine),
        source,
        parameter_jacobian=parameter_jacobian,
        backend=backend_of(engine),
    )


def engine_label(engine: Engine) -> str:
    """Get the name of an engine in the tables and the figures.

    Args:
        engine: the engine.

    Returns:
        Its name as the dashboard shows it (`palette.engine_name`), e.g.
        `sbmlsim-core` and `COPASI`, the JIT of the core `sbmlsim-core (JIT)`.
    """
    if engine is Engine.CORE_JIT:
        return f"{engine_name('core')} (JIT)"
    return engine_name(engine.value)


#: the engines in the order the table shows them, sbmlsim-core first, as
#: the documentation of sbmlsim names them; `Engine` declares them
#: in the order they were added, which is the order of `resolve_engine`
ENGINES: Final[tuple[Engine, ...]] = (
    Engine.CORE,
    Engine.CORE_JIT,
    Engine.ROADRUNNER,
    Engine.COPASI,
    Engine.AMICI,
    Engine.OPENCOR,
)

#: the engine every other one is compared with, see `agreement`: it is
#: simulated whether or not it is one of the measured engines, so its version
#: is part of every measurement, see `_versions`
REFERENCE: Final[Engine] = Engine.CORE

#: the engine the ratios of the speeds are taken against, see `_ratio_table`:
#: sbmlsim-core, the first engine of `ENGINES` and the one the
#: documentation names first
REFERENCE_RATIO: Final[Engine] = Engine.CORE

#: the settings of the integrator at which the engines agree, see `agreement`
#: and the section Engines of the documentation of sbmlsim
TIGHT: Final[IntegratorSettings] = {
    "absolute_tolerance": 1e-12,  # TIGHT_ABSOLUTE_TOLERANCE
    "relative_tolerance": 1e-10,
}

#: the absolute tolerance of `TIGHT`, the absolute term of the bound of every
#: column of the agreement, see `measurement.scaled_agreement`
TIGHT_ABSOLUTE_TOLERANCE: Final[float] = m.AGREEMENT_ATOL

#: the settings of the integrator the timed simulations run at, the defaults
#: of every simulator of `simulator`, which `TIMED` records as numbers so a
#: measurement says what its times were measured at: the absolute tolerance
#: of each state (sbmlsim's `AbsoluteTolerance()`, one value per kind) and
#: the relative tolerance. Every engine gets these, so a time is a time of
#: the same accuracy; COPASI, which has one absolute tolerance for every
#: state where the others have one per state, gets the smallest of them
#: times `model_copasi.COPASI_ATOL_FACTOR` and therefore never integrates
#: more loosely than its neighbour.
#: `tests/test_benchmark_relative.py` holds them to the defaults.
TIMED: Final[dict[str, float]] = {
    "absolute_tolerance": 1e-10,
    "relative_tolerance": 1e-10,
}

#: the distribution of an engine, whose version the measurement records
DISTRIBUTIONS: Final[dict[Engine, str]] = {
    Engine.ROADRUNNER: "libroadrunner",
    Engine.COPASI: "python-copasi",
    Engine.AMICI: "amici",
    Engine.CORE: "sbmlsim-core",
    Engine.OPENCOR: "libopencor",
    Engine.CORE_JIT: "sbmlsim-core",
}

#: the timed simulations of a round, the median of this many after `WARMUPS`
REPETITIONS: Final[int] = 20

#: the rounds of the timed simulations and the scans, whose medians are the
#: sample the median of a cell is taken over, so a cell is `rounds`
#: measurements and never fewer than `MIN_ROUNDS`
ROUNDS: Final[int] = 5

#: the rounds below which a median has too small a sample to ignore a round
#: which was slow because the machine was doing something else
MIN_ROUNDS: Final[int] = 3

#: the simulations before the timed ones of a round, which are not measured
WARMUPS: Final[int] = 3

#: the points of the scans of a cell, which a model of its own number of
#: points replaces (`ModelBenchmark.points`)
POINTS: Final[int] = 1000

#: the colour of every engine in the figure, the palette of the site
#: (`sbmlsim_compare.palette`), so one engine is one colour on every page of the
#: documentation and the dashboard. The engine of every row is named next to
#: it, so a mark is never told apart by its colour alone
ENGINE_COLOURS: Final[dict[Engine, str]] = {
    engine: engine_colour(engine_of(engine)) for engine in Engine
}

#: the resolution of the PNG of a figure, which `Chart.save` writes for a
#: `.png` file and ignores for an SVG
FIGURE_DPI: Final[int] = 200


@dataclass(frozen=True)
class _Measure:
    """One column of the figure, a timed field of `BenchmarkRow`.

    Attributes:
        field: the name of the field of the row.
        title: the title of the column; the field is drawn in seconds, its
            ticks with their unit (`seconds_tick`).
    """

    field: str
    title: str


#: the columns of the figure, a column which no cell was measured in left
#: out: the speed of a run, which is what the engines are compared on; the
#: loads of a model, which are paid once, are the table of `_loading_table`
MEASURES: Final[tuple[_Measure, ...]] = (
    _Measure("simulate_s", "one simulation"),
    _Measure("scan_serial_s", "a serial scan"),
    _Measure("scan_parallel_s", "a parallel scan"),
)

#: the models which are no part of the package, see `benchmarks/models/README.md`
BENCHMARK_MODELS: Final[Path] = (
    Path(__file__).resolve().parents[2] / "benchmarks" / "models"
)

#: the directory of the packaged models of sbmlsim, see `packaged_source`
PACKAGED_MODELS: Final[Path] = Path(REPRESSILATOR_SBML).resolve().parent

#: the liver of a machine perfusion, the large model of the benchmark
PERFUSION_SBML: Final[Path] = BENCHMARK_MODELS / "machine_perfusion_liver_flat.xml"


@dataclass(frozen=True)
class ModelBenchmark:
    """A model of the benchmark: what every engine loads, simulates and scans.

    Attributes:
        source: the SBML of the model, one of the packaged models.
        simulation: the simulation which is timed and compared.
        target: the entity the scan of the model sets, a dose or a parameter.
        low: the first value of the scan.
        high: the last value of the scan.
        points: the points of the scans of this model, `None` for the points
            of the measurement: a large model is scanned over fewer points,
            since one of its simulations is seconds in some engines.
        repetitions: the timed simulations of a round of this model, `None`
            for the ones of the measurement.
        warmups: the simulations before them, `None` for the ones of the
            measurement.
        rounds: the rounds of this model, `None` for the ones of the
            measurement; never fewer than `MIN_ROUNDS`, since the standard
            deviation of a cell is taken over them.
    """

    source: Path
    simulation: Simulation
    target: str
    low: float
    high: float
    points: int | None = None
    repetitions: int | None = None
    warmups: int | None = None
    rounds: int | None = None

    @property
    def output_times(self) -> int:
        """Get the number of output times of the simulation of the model.

        Every model of the benchmark has an equidistant output, `steps + 1`
        times, which every engine computes alike and which is what a point
        of a scan costs besides its integration, see `_output_line`.

        Returns:
            The number of output times.

        Raises:
            ValueError: if the simulation has no `steps`.
        """
        if self.simulation.steps is None:
            raise ValueError(
                f"The simulation which scans '{self.target}' has no steps, "
                "every model of the benchmark has an equidistant output."
            )
        return self.simulation.steps + 1

    def with_steps(self, steps: int) -> ModelBenchmark:
        """Get the model with another equidistant output grid, `--steps`.

        Every model of the benchmark has an equidistant output and no exact
        output times, see `MODELS`, so the grid is the one thing of its
        simulation which a measurement replaces.

        Args:
            steps: the steps of the output, `steps + 1` output times.

        Returns:
            The model with that output, the rest of its simulation kept: the
            pre-initialization is handed over as it was declared, an uncertain
            value as itself (`Simulation.uncertain_preinit`), so that a model
            of the benchmark which carries one keeps it.
        """
        simulation = Simulation(
            time_unit=self.simulation.time_unit,
            start=self.simulation.start,
            end=self.simulation.end,
            preinit_changes={
                **self.simulation.preinit_changes,
                **self.simulation.uncertain_preinit,
            },
            changes=list(self.simulation.changes),
            presimulation=self.simulation.presimulation,
            steps=steps,
            time_shift=self.simulation.time_shift,
        )
        return replace(self, simulation=simulation)

    def scan(self, points: int) -> Scan:
        """Get the scan of the model over `points` values of its target.

        Args:
            points: the points of the scan.

        Returns:
            The scan, the simulation of the model over one dimension.
        """
        values = np.linspace(self.low, self.high, points).tolist()
        return Scan(self.simulation, [Dimension("dim", values={self.target: values})])


#: the models of the benchmark, the packaged ones by their names: a day of an
#: oral dose of the two physiologically based models and 100 time units of
#: the two small ones, each with an equidistant output, which every engine
#: computes alike (the steps of the integrator are the engine's own)
MODELS: Final[dict[str, ModelBenchmark]] = {
    "repressilator": ModelBenchmark(
        source=REPRESSILATOR_SBML,
        simulation=Simulation(end=100, steps=100),
        target="n",
        low=1.5,
        high=4.0,
    ),
    "demo": ModelBenchmark(
        source=DEMO_SBML,
        simulation=Simulation(end=100, steps=100),
        target="Km_A",
        low=0.5,
        high=2.0,
    ),
    "midazolam": ModelBenchmark(
        source=MIDAZOLAM_SBML,
        simulation=Simulation(
            end=24 * 60, steps=100, preinit_changes={"PODOSE_mid": 10.0}
        ),
        target="PODOSE_mid",
        low=5.0,
        high=100.0,
    ),
    "hctz": ModelBenchmark(
        source=HCTZ_SBML,
        simulation=Simulation(
            end=24 * 60, steps=100, preinit_changes={"PODOSE_hctz": 25.0}
        ),
        target="PODOSE_hctz",
        low=5.0,
        high=100.0,
    ),
    # an hour of a normothermic machine perfusion of a liver, the large model:
    # 839 species and 1007 reactions against the 223 kB of HCTZ, scanned over
    # the flow of the pump, the input of such an experiment. One simulation of
    # it is tens of seconds in COPASI, so it is scanned over as many points as
    # the parallel scan has workers, one per worker, and measured in fewer and
    # shorter rounds; `MIN_ROUNDS` keeps the median a median of three
    "perfusion": ModelBenchmark(
        source=PERFUSION_SBML,
        simulation=Simulation(end=60, steps=100),
        target="Q_pump",
        low=0.0015,
        high=0.006,
        points=8,
        repetitions=3,
        warmups=1,
        rounds=MIN_ROUNDS,
    ),
}


@dataclass(frozen=True)
class Measurement:
    """A timing as the median of its rounds.

    A round is the median of the timed calls of that round (`_turns`), so one
    slow call does not move it, and the cell is the median of the rounds, so
    one slow round does not move it either. A measurement taken while the
    machine is doing something else is a few slow rounds among the others,
    which a mean carries into the cell and a median does not, so the median
    is what this benchmark reports, see the module.

    Attributes:
        median: the median of the rounds.
        rounds: the rounds it was taken over.
        values: the time of every round, which the measurement JSON keeps.
    """

    median: float
    rounds: int
    values: tuple[float, ...] = ()

    @classmethod
    def of(cls, values: Sequence[float]) -> Measurement:
        """Get the measurement of the times of the rounds.

        Args:
            values: the time of every round, at least one.

        Returns:
            The median of the rounds.

        Raises:
            ValueError: if there is not one round.
        """
        if not values:
            raise ValueError("A measurement needs the time of at least one round.")
        return cls(
            median=statistics.median(values),
            rounds=len(values),
            values=tuple(float(v) for v in values),
        )

    def scaled(self, factor: float) -> Measurement:
        """Get the measurement in another unit, e.g. milliseconds.

        Args:
            factor: what the median is multiplied by.

        Returns:
            The scaled measurement.
        """
        return replace(
            self,
            median=self.median * factor,
            values=tuple(v * factor for v in self.values),
        )


@dataclass(frozen=True)
class ModelConfiguration:
    """What one model was measured with, which a cell is read together with.

    A large model is scanned over fewer points and measured in fewer and
    shorter rounds than a small one (`ModelBenchmark`), so the configuration
    belongs to the model and not to the run, see the module.

    Attributes:
        output_times: the equidistant output times of its simulation.
        points: the points of its scans.
        repetitions: the timed simulations of a round.
        warmups: the simulations before them.
        rounds: the rounds the median is over.
    """

    output_times: int
    points: int
    repetitions: int
    warmups: int
    rounds: int


@dataclass(frozen=True)
class BenchmarkRow:
    """What was measured of one model and engine, see the module.

    A field is `None` for a measurement which was not made, which the table
    renders as an empty cell.

    Attributes:
        load_s: `load_model` with the model already compiled, seconds.
        compile_s: the compilation of the SBML by sbmlsim-core, seconds.
        instantiate_s: the instantiation of its module, seconds; of OpenCOR
            the load of the CellML in libOpenCOR and its instantiation, which
            compiles the code of the model.
        convert_s: the conversion of the SBML to CellML by sbml2cellml, the
            first step of the load of OpenCOR, seconds.
        first_compile_s: the first load of the process, which compiles,
            seconds.
        simulate_s: one simulation, seconds.
        scan_serial_s: the scan on one worker, seconds.
        scan_serial_cold_s: the first run of that scan in this process,
            `--cold`, seconds.
        scan_parallel_s: the scan on the workers of the run, seconds.
        scan_parallel_cold_s: the first run of that scan in this process,
            `--cold`, seconds.
        max_relative_difference: the agreement with sbmlsim-core over the
            columns which are not zero in the core, see `agreement`.
        max_absolute_difference: the agreement over the columns which are.
        agreement_ratio: the largest difference of a column over its bound,
            at most 1 where the engine agrees with sbmlsim-core, see
            `agreement`; `None` for a measurement of the criterion before it.
        note: why the cell was not measured, e.g. a model the engine
            refuses; a cell noted after its load keeps its load and has no
            simulation, no scan and no agreement, see the module.
        failed: whether the note is a failure of the engine, e.g. an
            integration which did not reach its end, and not a model the
            engine refuses: the measurement is `failed` with the outcome
            `simulation_error`, as a run of the corpora which fails is.
    """

    load_s: Measurement | None = None
    compile_s: Measurement | None = None
    instantiate_s: Measurement | None = None
    convert_s: Measurement | None = None
    first_compile_s: float | None = None
    simulate_s: Measurement | None = None
    scan_serial_s: Measurement | None = None
    scan_serial_cold_s: float | None = None
    scan_parallel_s: Measurement | None = None
    scan_parallel_cold_s: float | None = None
    max_relative_difference: float | None = None
    max_absolute_difference: float | None = None
    agreement_ratio: float | None = None
    note: str | None = None
    failed: bool = False
    absolute_tolerances: dict[str, list[dict[str, Any]]] | None = None
    native_model: dict[str, Any] | None = None
    # An archived comparison can fail even with small errors (e.g. missing outputs).
    agreement_passed: bool | None = None
    accompanying_checks: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BenchmarkResult:
    """The measurement of every model and engine, see the module.

    Attributes:
        rows: what was measured, by the model and the engine.
        repetitions: the timed simulations of a round.
        rounds: the rounds of the simulations and the scans.
        warmups: the simulations before the timed ones of a round.
        points: the points of the scans.
        workers: the workers of the parallel scan, processes or threads.
        cold: whether the first run of every scan is reported, `--cold`.
        steps: the output grid every model was scanned on, `--steps`, `None`
            for the grid of the model, see `MODELS`.
        configurations: what every model was measured with, by its name: a
            large model carries fewer points and shorter rounds of its own,
            so `points`, `repetitions`, `warmups` and `rounds` above are the
            defaults of the run and the configuration is the cell's, see
            `ModelConfiguration`.
        skipped: why an engine was not measured, by the engine.
        versions: the versions of python and of the engines.
    """

    rows: dict[tuple[str, Engine], BenchmarkRow]
    repetitions: int
    rounds: int
    warmups: int
    points: int
    workers: int
    cold: bool = False
    steps: int | None = None
    configurations: dict[str, ModelConfiguration] = field(default_factory=dict)
    skipped: dict[Engine, str] = field(default_factory=dict)
    versions: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class _Cell:
    """A model and an engine which is installed, prepared for the measurement.

    Attributes:
        name: the name of the model.
        engine: the engine.
        benchmark: the model of the benchmark.
        model: the model, loaded in the engine by the first, timed load.
        first_compile_s: that load, which compiled the model, seconds.
        scan: the scan of the model over the points of the measurement.
        serial: the simulator of the simulations and of the serial scan.
        parallel: the simulator of the parallel scan, `None` for one worker.
    """

    name: str
    engine: Engine
    benchmark: ModelBenchmark
    model: Model
    first_compile_s: float
    scan: Scan
    serial: Simulator
    parallel: Simulator | None

    @property
    def key(self) -> tuple[str, Engine]:
        """Get the key of the cell in the rows of a result."""
        return self.name, self.engine


def agreement(
    result: TimecourseResult, reference: TimecourseResult
) -> tuple[float | None, float | None, float | None]:
    """Compare the output of an engine with the one of sbmlsim-core, see the module.

    The columns both results have are compared one by one: a column which is
    not identically zero in the core by its largest difference divided by
    its largest magnitude in the core, and a column which is by its largest
    absolute difference, since a relative difference of it is undefined; and
    every column by its largest difference over its bound, 2.7e-7 of its
    largest magnitude plus the absolute tolerance of `TIGHT`, the mixed
    criterion. A value which is not finite in either result is left out of
    its column. The measure is `sbmlsim_compare.measurement.scaled_differences`,
    which the measurement JSON of every corpus shares.

    Args:
        result: the output of the engine.
        reference: the output of sbmlsim-core.

    Returns:
        The largest relative difference and the largest absolute difference,
        each `None` when the reference has no column of that kind, and the
        largest ratio of a difference to its bound, at most 1 where the
        engine agrees.

    Raises:
        ValueError: if a common column has a different number of rows, i.e.
            the two engines did not simulate the same output.
    """
    columns = set(result.columns)
    common = [column for column in reference.columns if column in columns]
    for column in common:
        if result[column].shape != reference[column].shape:
            raise ValueError(
                f"The column '{column}' has {result[column].shape[0]} rows and "
                f"{reference[column].shape[0]} rows in sbmlsim-core."
            )
    differences = m.scaled_differences(
        {column: reference[column] for column in common},
        {column: result[column] for column in common},
        TIGHT_ABSOLUTE_TOLERANCE,
    )
    return differences.max_rel, differences.max_abs, differences.ratio


def measure(
    models: Sequence[str],
    engines: Sequence[Engine],
    *,
    repetitions: int,
    rounds: int,
    warmups: int,
    points: int,
    workers: int,
    min_rounds: int = 1,
    cold: bool = False,
    steps: int | None = None,
    catalogue: Mapping[str, ModelBenchmark] | None = None,
    phases: frozenset[str] | None = None,
) -> BenchmarkResult:
    """Measure every model with every engine which is installed, see the module.

    Args:
        models: the names of the models, see `MODELS`, or of `catalogue`.
        engines: the engines; one which is not installed is skipped.
        repetitions: the timed simulations of a round.
        min_rounds: minimum warm rounds after applying model settings.
        rounds: the rounds of the simulations and of the scans.
        warmups: the simulations before the timed ones of a round.
        points: the points of the scans.
        workers: the workers of the parallel scan, processes or, for the
            sbmlsim-core, threads of the engine; `1` measures no parallel scan.
        cold: whether the first run of every scan is reported next to the
            warm median, see `_scans`.
        steps: the equidistant output grid of every model, `steps + 1` output
            times; `None` keeps the grid of the model, see `MODELS`.
        catalogue: the models by their names, `MODELS` without: any model of
            a corpus is measured by the same method as a `ModelBenchmark`,
            its SBML, a simulation with an equidistant output and the entity
            its scan sets.
        phases: the phases to measure (`load`, `simulate`, `scan_serial`,
            `scan_parallel`), every one without; the agreement with the
            engine core is checked whatever they are, so a measurement of one
            phase is of a simulation which was compared. The sweep measures
            `simulate` alone (`SWEEP_PHASES`).

    Returns:
        The measurement, see `markdown` for its table.

    Raises:
        ValueError: for a name which is no model of the benchmark, or an
            argument which is not positive.
    """
    _check(
        repetitions=repetitions,
        rounds=rounds,
        min_rounds=min_rounds,
        points=points,
        workers=workers,
    )
    if warmups < 0:
        raise ValueError(f"The warm ups must not be negative, not {warmups}.")
    if steps is not None:
        _check(steps=steps)
    measured = None if phases is None else frozenset(phases)
    if measured is not None and not measured <= set(PHASES):
        raise ValueError(
            f"The phases of a measurement are {sorted(PHASES)}, "
            f"not {sorted(measured - set(PHASES))}."
        )
    benchmarks = {name: _benchmark(name, steps, catalogue) for name in models}
    available, skipped = _installed(engines)
    rows: dict[tuple[str, Engine], BenchmarkRow] = {}
    configurations: dict[str, ModelConfiguration] = {}
    # one model after the other, its engines taking turns within it: a
    # comparison is read down a model, so that is where a change of the load
    # of the machine has to hit every engine alike, and a model carries its
    # own points and rounds, which a measurement of all models at once could
    # not give it, see `ModelConfiguration`
    for name, benchmark in benchmarks.items():
        configuration = ModelConfiguration(
            output_times=benchmark.output_times,
            points=points if benchmark.points is None else benchmark.points,
            repetitions=(
                repetitions if benchmark.repetitions is None else benchmark.repetitions
            ),
            warmups=warmups if benchmark.warmups is None else benchmark.warmups,
            rounds=max(
                min_rounds, rounds if benchmark.rounds is None else benchmark.rounds
            ),
        )
        configurations[name] = configuration
        prepared: list[_Cell] = []
        for engine in available:
            try:
                cell = _prepare(name, benchmark, engine, configuration.points, workers)
            except UnsupportedModelError as err:
                rows[name, engine] = BenchmarkRow(note=str(err))
                continue
            except Exception as err:
                # an engine which fails to load the model is the failure of
                # this cell and not of the run
                rows[name, engine] = BenchmarkRow(note=_failure(err), failed=True)
                continue
            prepared.append(cell)
        if not prepared:
            continue
        if measured is None or "load" in measured:
            rows.update(
                _loads(prepared, configuration.repetitions, configuration.rounds)
            )
        else:
            for cell in prepared:
                rows.setdefault(cell.key, BenchmarkRow())
        try:
            reference = _reference(benchmark)
        except Exception:
            # the core which fails to simulate the model leaves every cell
            # without an agreement; its own cell notes the failure below
            reference = None
        cells: list[_Cell] = []
        for cell in prepared:
            try:
                observed = _tight(cell)
                relative, absolute, ratio = (
                    agreement(observed, reference)
                    if reference is not None
                    else (None, None, None)
                )
            except ValueError as err:
                # a plan the engine refuses (`UnsupportedModelError`, which is
                # a `ValueError`) and an output of other rows than the core's
                # (`agreement`) are this cell and not the run: the cell keeps
                # its note and is not timed, as a model an engine refuses at
                # its load is, since the measurement would raise again
                rows[cell.key] = replace(rows[cell.key], note=str(err))
                continue
            except Exception as err:
                # an engine which fails to simulate the model, e.g. AMICI
                # which gives up an integration (`AMICI_TOO_MUCH_WORK`), is
                # the failure of this cell: it is noted and not timed, and the
                # other engines and models of the run are measured
                rows[cell.key] = replace(
                    rows[cell.key], note=_failure(err), failed=True
                )
                continue
            rows[cell.key] = replace(
                rows[cell.key],
                max_relative_difference=relative,
                max_absolute_difference=absolute,
                agreement_ratio=ratio,
            )
            if cell.engine == Engine.OPENCOR:
                weights = backends.applied_tolerances(
                    cell.model,
                    simulator(cell.engine, **TIGHT),
                    cell.benchmark.simulation,
                )
                rows[cell.key] = replace(
                    rows[cell.key], absolute_tolerances={"agreement": weights}
                )
            cells.append(cell)
        if not cells:
            continue
        failures: dict[tuple[str, Engine], str] = {}
        if measured is None or "simulate" in measured:
            simulations = _simulations(
                cells,
                configuration.repetitions,
                configuration.warmups,
                configuration.rounds,
                failures,
            )
            for key, measurement in simulations.items():
                rows[key] = replace(rows[key], simulate_s=measurement)
            cells = _without_failures(cells, failures, rows)
        for cell in cells:
            if cell.engine == Engine.OPENCOR:
                weights = backends.applied_tolerances(
                    cell.model, cell.serial, cell.benchmark.simulation
                )
                rows[cell.key] = replace(
                    rows[cell.key],
                    absolute_tolerances={
                        **(rows[cell.key].absolute_tolerances or {}),
                        "timed": weights,
                    },
                )
        for key, (first, warm) in (
            _scans(cells, configuration.rounds, failures, parallel=False).items()
            if measured is None or "scan_serial" in measured
            else ()
        ):
            rows[key] = replace(
                rows[key],
                scan_serial_s=warm,
                scan_serial_cold_s=first if cold else None,
            )
        cells = _without_failures(cells, failures, rows)
        if workers > 1 and (measured is None or "scan_parallel" in measured):
            for key, (first, warm) in _scans(
                cells, configuration.rounds, failures, parallel=True
            ).items():
                rows[key] = replace(
                    rows[key],
                    scan_parallel_s=warm,
                    scan_parallel_cold_s=first if cold else None,
                )
            _without_failures(cells, failures, rows)
    return BenchmarkResult(
        rows=rows,
        repetitions=repetitions,
        rounds=max(rounds, min_rounds),
        warmups=warmups,
        points=points,
        workers=workers,
        cold=cold,
        steps=steps,
        configurations=configurations,
        skipped=skipped,
        versions=_versions(available),
    )


def markdown(result: BenchmarkResult) -> str:
    """Render a measurement as the tables of the documentation.

    Every measurement of a cell in one table is thirteen columns of numbers
    which no page displays well, so the measurements are narrow tables of the
    same rows in the same order, sbmlsim-core first: what every model was
    measured with, the loads, the simulation and the scans, the agreement,
    and the cells which were not measured. The lines after them say with what
    the measurement was made and what every column is, see the module.

    Args:
        result: the measurement.

    Returns:
        The tables and their legend.
    """
    return (
        "\n".join(
            [
                *_configuration_table(result),
                *_loading_table(result),
                *_simulating_table(result),
                *_ratio_table(result),
                *_agreement_table(result),
                *_notes_table(result),
                *_legend(result),
            ]
        )
        + "\n"
    )


def _table(
    header: Sequence[str], aligned: Sequence[str], rows: Sequence[Sequence[str]]
) -> list[str]:
    """Render one markdown table and the empty line after it.

    Args:
        header: the names of the columns.
        aligned: the alignment of every column, `---` or `---:`.
        rows: the cells of every row.

    Returns:
        The lines of the table.
    """
    return [
        f"| {' | '.join(header)} |",
        f"|{'|'.join(aligned)}|",
        *(f"| {' | '.join(row)} |" for row in rows),
        "",
    ]


def _configuration_table(result: BenchmarkResult) -> list[str]:
    """Render what every model was measured with, see `ModelConfiguration`.

    Args:
        result: the measurement.

    Returns:
        The lines of the table.
    """
    rows = [
        [
            name,
            str(configuration.output_times),
            str(configuration.points),
            str(configuration.repetitions),
            str(configuration.warmups),
            str(configuration.rounds),
        ]
        for name, configuration in result.configurations.items()
    ]
    return [
        "### What every model was measured with",
        "",
        *_table(
            [
                "model",
                "output times",
                "scan points",
                "simulations",
                "warm ups",
                "rounds",
            ],
            ["---", "---:", "---:", "---:", "---:", "---:"],
            rows,
        ),
    ]


def _loading_table(result: BenchmarkResult) -> list[str]:
    """Render the loads of every cell.

    The column `convert s`, the conversion of OpenCOR, is shown when a cell
    has one.

    Args:
        result: the measurement.

    Returns:
        The lines of the table.
    """
    converts = any(row.convert_s is not None for row in result.rows.values())
    rows = [
        [
            name,
            engine_label(engine),
            _measurement(row.load_s),
            _number(row.first_compile_s),
            _measurement(row.compile_s),
            *([_measurement(row.convert_s)] if converts else []),
            _measurement(row.instantiate_s),
        ]
        for (name, engine), row in result.rows.items()
    ]
    header = ["model", "engine", "load s", "first compile s", "compile s"]
    header += ["convert s"] if converts else []
    header += ["instantiate s"]
    return [
        "### Loading a model",
        "",
        *_table(header, ["---", "---"] + ["---:"] * (len(header) - 2), rows),
    ]


def _simulating_table(result: BenchmarkResult) -> list[str]:
    """Render one simulation and the scans of every cell.

    Args:
        result: the measurement.

    Returns:
        The lines of the table.
    """
    header = ["model", "engine", "simulate ms", "scan serial s", "scan parallel s"]
    aligned = ["---", "---", "---:", "---:", "---:"]
    if result.cold:
        header[4:4] = ["scan serial cold s"]
        header.append("scan parallel cold s")
        aligned.extend(["---:", "---:"])
    rows = []
    for (name, engine), row in result.rows.items():
        cells = [
            name,
            engine_label(engine),
            _measurement(row.simulate_s, 1e3),
            _measurement(row.scan_serial_s),
            *([_number(row.scan_serial_cold_s)] if result.cold else []),
            _measurement(row.scan_parallel_s),
            *([_number(row.scan_parallel_cold_s)] if result.cold else []),
        ]
        rows.append(cells)
    return ["### One simulation and a scan", "", *_table(header, aligned, rows)]


#: the measures of the table of the ratios, the field of a row and its column
RATIO_MEASURES: Final[tuple[tuple[str, str], ...]] = (
    ("load_s", "load"),
    ("simulate_s", "one simulation"),
    ("scan_serial_s", "a serial scan"),
    ("scan_parallel_s", "a parallel scan"),
)


def relative(value: Measurement | None, reference: Measurement | None) -> float | None:
    """The time of an engine relative to the time of sbmlsim-core.

    Args:
        value: the measurement of the engine, `None` where it was not measured.
        reference: the measurement of sbmlsim-core on the same model and
            measure, `None` where the core was not measured.

    Returns:
        The median of the engine divided by the median of the core, exactly 1
        for the core itself, `None` where either side is missing or the
        median of the core is not positive.
    """
    if value is None or reference is None or not reference.median > 0:
        return None
    return value.median / reference.median


def _agrees(row: BenchmarkRow) -> bool:
    """Whether the agreement of a row with sbmlsim-core passes its criterion.

    The mixed criterion where the row has its ratio, the scaled criterion of
    the measurements recorded before it where it has none, see
    `measurement.strict_core_passed`.
    """
    if row.agreement_ratio is not None:
        return m.mixed_passed(row.agreement_ratio)
    return m.scaled_passed(
        row.max_relative_difference,
        row.max_absolute_difference,
        TIGHT_ABSOLUTE_TOLERANCE,
    )


def _row_relative(
    engine: Engine, row: BenchmarkRow, reference: BenchmarkRow, field: str
) -> float | None:
    """Compare measured times only when the two engines produced compatible results."""
    if row.note is not None or reference.note is not None:
        return None
    if not m.accompanying_checks_pass(
        row.accompanying_checks
    ) or not m.accompanying_checks_pass(reference.accompanying_checks):
        return None
    if engine is not REFERENCE_RATIO:
        if row.agreement_passed is False or (
            row.max_relative_difference is None and row.max_absolute_difference is None
        ):
            return None
        if not _agrees(row):
            return None
        if (
            engine is Engine.OPENCOR
            and m.timed_weights_equivalent(row.absolute_tolerances) is not True
        ):
            return None
    return relative(getattr(row, field), getattr(reference, field))


def geometric_mean(values: Sequence[float]) -> float:
    """The geometric mean of ratios, the mean which ratios are averaged with.

    The arithmetic mean of ratios does not survive swapping the reference: an
    engine which takes half the time of the core on one model and twice it on
    another has an arithmetic mean of 1.25 against the core, and the core has
    1.25 against it as well, so each would be slower than the other. The
    geometric mean is 1 both ways, so it is the mean a time relative to
    sbmlsim-core is averaged over the models with.

    Args:
        values: the ratios, every one positive and finite.

    Returns:
        `exp(mean(log(values)))`, exactly 1 for ratios which are all 1.

    Raises:
        ValueError: for no ratio or a ratio which is not positive and finite.
    """
    if not values:
        raise ValueError("A geometric mean needs at least one value.")
    if not all(math.isfinite(v) and v > 0 for v in values):
        raise ValueError(f"A geometric mean takes positive values, not {values}.")
    return math.exp(math.fsum(math.log(v) for v in values) / len(values))


@dataclass(frozen=True)
class RelativeMean:
    """The geometric mean over the models of the times relative to sbmlsim-core.

    Attributes:
        value: the geometric mean of the ratios.
        models: the models it was taken over, the ones where both the engine
            and sbmlsim-core were measured, in the order of the measurement.
    """

    value: float
    models: tuple[str, ...]


def relative_means(result: BenchmarkResult, field: str) -> dict[Engine, RelativeMean]:
    """The geometric mean over the models of the time of every engine relative to the core.

    A model enters the mean of an engine when both the engine and
    sbmlsim-core were measured on it, so a model without a time of the core
    is left out of every mean and a model an engine was not measured on is
    left out of the mean of that engine; the models of a mean are kept with
    it, so a mean over fewer models says so.

    Args:
        result: the measurement.
        field: the timed field of a row, e.g. `simulate_s`.

    Returns:
        The mean of every engine which has a ratio on any model, in the order
        of the rows; sbmlsim-core itself is exactly 1.
    """
    ratios: dict[Engine, list[tuple[str, float]]] = {}
    for (name, engine), row in result.rows.items():
        reference = result.rows.get((name, REFERENCE_RATIO))
        if reference is None:
            continue
        ratio = _row_relative(engine, row, reference, field)
        if ratio is not None:
            ratios.setdefault(engine, []).append((name, ratio))
    return {
        engine: RelativeMean(
            value=geometric_mean([r for _name, r in pairs]),
            models=tuple(name for name, _r in pairs),
        )
        for engine, pairs in ratios.items()
    }


def _ratio(value: float | None) -> str:
    """Render a time relative to sbmlsim-core.

    Args:
        value: the ratio, `None` where either side was not measured.

    Returns:
        The ratio with three significant digits, `1` for the core itself and
        an empty cell for a ratio which is missing.
    """
    return "" if value is None else f"{value:.3g}"


def _ratio_table(result: BenchmarkResult) -> list[str]:
    """Render every measure of every engine relative to sbmlsim-core.

    The time of an engine divided by the time of sbmlsim-core on the same
    model and measure, so the core is 1, a number above it is that many times
    the time of the core and a number below it is a cell the core loses. The
    ratios are what carries over from one machine to another, which the
    seconds of the tables above do not. The rows after the models are the
    geometric mean of every engine over the models, `relative_means`.

    Args:
        result: the measurement.

    Returns:
        The lines of the table, empty where sbmlsim-core was not measured.
    """
    if not any(engine is REFERENCE_RATIO for _name, engine in result.rows):
        return []
    header = ["model", "engine", *(column for _field, column in RATIO_MEASURES)]
    aligned = ["---", "---", *("---:" for _measure in RATIO_MEASURES)]
    rows = []
    for (name, engine), row in result.rows.items():
        reference = result.rows.get((name, REFERENCE_RATIO))
        if reference is None:
            continue
        rows.append(
            [
                name,
                engine_label(engine),
                *(
                    _ratio(_row_relative(engine, row, reference, field))
                    for field, _column in RATIO_MEASURES
                ),
            ]
        )
    if not rows:
        return []
    means = {field: relative_means(result, field) for field, _column in RATIO_MEASURES}
    models = len({name for name, engine in result.rows if engine is REFERENCE_RATIO})
    if models > 1:
        engines = list(dict.fromkeys(engine for _name, engine in result.rows))
        for engine in engines:
            cells = []
            for field, _column in RATIO_MEASURES:
                mean = means[field].get(engine)
                if mean is None:
                    cells.append("")
                elif len(mean.models) == models:
                    cells.append(_ratio(mean.value))
                else:
                    cells.append(f"{_ratio(mean.value)} ({len(mean.models)})")
            rows.append(
                [f"**geometric mean of {models}**", engine_label(engine), *cells]
            )
    return [
        f"### Relative to {engine_label(REFERENCE_RATIO)}",
        "",
        *_table(header, aligned, rows),
    ]


def _agreement_table(result: BenchmarkResult) -> list[str]:
    """Render the agreement of every cell with sbmlsim-core.

    Args:
        result: the measurement.

    Returns:
        The lines of the table.
    """
    rows = [
        [
            name,
            engine_label(engine),
            _difference(row.max_relative_difference),
            _difference(row.max_absolute_difference),
            _difference(row.agreement_ratio),
        ]
        for (name, engine), row in result.rows.items()
    ]
    return [
        "### The agreement with sbmlsim-core",
        "",
        *_table(
            ["model", "engine", "max rel. diff.", "max abs. diff.", "diff. / bound"],
            ["---", "---", "---:", "---:", "---:"],
            rows,
        ),
    ]


def _notes_table(result: BenchmarkResult) -> list[str]:
    """Render the cells which were not measured, nothing where every one was.

    Args:
        result: the measurement.

    Returns:
        The lines of the table, empty for a measurement without a note.
    """
    rows = [
        [name, engine_label(engine), row.note]
        for (name, engine), row in result.rows.items()
        if row.note
    ]
    if not rows:
        return []
    return [
        "### What was not measured",
        "",
        *_table(["model", "engine", "why"], ["---", "---", "---"], rows),
    ]


def _measurement(value: Measurement | None, factor: float = 1.0) -> str:
    """Render a measurement as its median.

    Args:
        value: the measurement, `None` for one which was not made.
        factor: what it is scaled by, e.g. `1e3` for milliseconds.

    Returns:
        The median of the rounds,
        and an empty cell for a measurement which was not made.
    """
    if value is None:
        return ""
    scaled = value.scaled(factor)
    return f"{scaled.median:.3g}"


def figure_paths(path: Path, models: Sequence[str]) -> list[Path]:
    """Get the file of every model a figure is written to.

    Args:
        path: the file `--figure` names, whose stem the files share; they are
            SVG files.
        models: the models in order.

    Returns:
        The files, a model each, in the order they are written.
    """
    return [path.with_name(f"{path.stem}-{model}.svg") for model in models]


def mean_figure_path(path: Path) -> Path:
    """Get the file of the figure of the geometric means over the models.

    Args:
        path: the file `--figure` names, whose stem the file shares.

    Returns:
        The SVG file `<stem>-geomean.svg` beside the figures of the models.
    """
    return path.with_name(f"{path.stem}-geomean.svg")


#: the label of the axis of a time relative to sbmlsim-core, as the dashboard
#: labels its axes of times relative to a reference
RELATIVE_LABEL: Final[str] = "time ÷ time of sbmlsim-core"

#: the label of the line at 1 of a time relative to sbmlsim-core
REFERENCE_LABEL: Final[str] = "sbmlsim-core = 1×"

#: the colour of the line at 1, the secondary ink of the figures
REFERENCE_COLOUR: Final[str] = "#52514e"

#: the width of a figure of three plots in pixels, about the width of the
#: column of a page of the site (688 px at 1440 px), so its text is drawn at
#: about its size and not scaled down
FIGURE_WIDTH: Final[int] = 720

#: the font sizes of the figures of the page in pixels of the SVG, which the
#: page shows at about their size: the tick labels at the 12.8 px of the text
#: of its tables
FIGURE_FONTS: Final[dict[str, float]] = {
    "title": 14.0,
    "plot_title": 13.0,
    "label": 12.5,
    "tick": 12.5,
    "legend": 12.5,
}

#: the steps within a decade of the ticks of a logarithmic axis, the coarsest
#: first: the decades alone, then 1-3, then 1-2-5, then finer for an axis of a
#: factor of a few
LOG_STEPS: Final[tuple[tuple[float, ...], ...]] = (
    (1.0,),
    (1.0, 3.0),
    (1.0, 2.0, 5.0),
    (1.0, 1.5, 2.0, 3.0, 5.0, 7.0),
)


#: the width of a plot of a figure of three plots in pixels, about
PLOT_WIDTH: Final[float] = 185.0

#: the width of a character of a tick label in pixels, about, at the tick size
#: of `FIGURE_FONTS`
CHARACTER_WIDTH: Final[float] = 7.0

#: the room between two tick labels in pixels
TICK_GAP: Final[float] = 10.0


def _candidates(low: float, high: float) -> list[list[float]]:
    """Get the ticks of every steps of `LOG_STEPS` in an axis, the coarsest first."""
    first, last = math.floor(math.log10(low)), math.ceil(math.log10(high))
    return [
        [
            float(f"{step * 10.0**decade:.6g}")
            for decade in range(first, last + 1)
            for step in steps
            if low <= step * 10.0**decade <= high
        ]
        for steps in LOG_STEPS
    ]


def log_ticks(
    low: float,
    high: float,
    tick: Callable[[float], str] | None = None,
    pixels: float = PLOT_WIDTH,
) -> list[float]:
    """Get the ticks of a logarithmic axis from `low` to `high`.

    Args:
        low: the start of the axis, positive.
        high: its end, larger than `low`.
        tick: the label of a tick; with it, the ticks are the ones whose
            labels do not overlap in `pixels`.
        pixels: the length of the axis in pixels.

    Returns:
        The ticks of the first steps of `LOG_STEPS` with at least three ticks
        in the axis (or of the finest): the decades of an axis of three
        decades or more, else 1-3, 1-2-5 or finer steps, so an axis is never
        read without a labelled tick near its values. With `tick`, the
        steps are the coarsest whose labels fit with three ticks or more, else
        the ones of most ticks which fit, and decades which do not fit are
        thinned to every second or third one, keeping 1.
    """
    candidates = _candidates(low, high)
    if tick is None:
        return next((c for c in candidates if len(c) >= 3), candidates[-1])
    span = math.log10(high) - math.log10(low)

    def fits(ticks: list[float]) -> bool:
        for a, b in itertools.pairwise(ticks):
            gap = (math.log10(b) - math.log10(a)) / span * pixels
            room = (len(tick(a)) + len(tick(b))) / 2 * CHARACTER_WIDTH + TICK_GAP
            if gap < room:
                return False
        return True

    decades = candidates[0]
    # thinned decades keep 1, the reference of an axis of ratios
    offset = decades.index(1.0) if 1.0 in decades else 0
    for every in (1, 2, 3, 4):
        thinned = decades[offset % every :: every]
        if fits(thinned):
            break
    if every > 1 or len(decades) >= 3:
        return thinned
    fitting = [c for c in candidates if fits(c)]
    if not fitting:
        return decades
    return next(
        (c for c in fitting if len(c) >= 3),
        max(fitting, key=len),
    )


def _tick_number(value: float) -> str:
    """Get a number of a tick, with the separators of thousands, e.g. `1,000` and `0.5`."""
    return f"{value:,.0f}" if value >= 1000 else f"{value:g}"


def ratio_tick(value: float) -> str:
    """Get the label of a tick of an axis of ratios, a multiple, e.g. `2×`, as the dashboard."""
    return f"{_tick_number(value)}×"


def seconds_tick(value: float) -> str:
    """Get the label of a tick of an axis of seconds with its unit, e.g. `200 µs`, `1 ms`, `10 s`."""
    for factor, unit in ((1e-6, "µs"), (1e-3, "ms")):
        if value < factor * 1000:
            return f"{_tick_number(value / factor)} {unit}"
    return f"{_tick_number(value)} s"


def log_axis(
    values: Sequence[float],
    label: str,
    tick: Callable[[float], str],
    around_one: bool = False,
    margin: float = 1.5,
    ticks_visible: bool = True,
) -> ChartAxis:
    """Get a logarithmic axis which spans the values, labelled at `log_ticks`.

    Args:
        values: the values of the plot, positive.
        label: the label of the axis.
        tick: the label of a tick, `ratio_tick` or `seconds_tick`.
        around_one: whether the axis spans 1 as well, an axis of ratios.
        margin: the factor the axis spans beyond the values on both sides.
        ticks_visible: whether the axis draws its ticks.

    Returns:
        The axis.
    """
    low, high = min(values), max(values)
    if around_one:
        low, high = min(low, 1.0), max(high, 1.0)
    low, high = low / margin, high * margin
    ticks = log_ticks(low, high, tick)
    return ChartAxis(
        label=label,
        scale="log",
        grid=True,
        min=low,
        max=high,
        ticks=ticks,
        tick_labels=[tick(t) for t in ticks],
        ticks_visible=ticks_visible,
    )


def figure(result: BenchmarkResult, path: Path) -> None:
    """Write the figures which compare the engines, one per model and one of the means.

    A model gets a figure of its own, since the models of this benchmark are
    five orders of magnitude apart and are not comparable with each other
    anyway: each is its own simulation over its own number of points. Within
    a figure a plot is a measure and a row is an engine, on a logarithmic
    axis of its own, so the engines of a model are read against each other,
    which is what the figure is for. Its upper row of plots is the time of a
    measure and its lower row that time relative to sbmlsim-core on the same
    model and measure (`relative`), with a line at 1 where the core is; a
    model without a time of the core has the upper row alone. With two or
    more models measured in the core, a figure of the geometric mean of the
    relative times over the models (`relative_means`, `mean_figure_path`)
    follows, the one aggregate of the page, since a ratio carries from one
    model to another where a time does not.

    The dot of an engine is the median of its rounds, a `Measurement` keeps
    no spread, see the section The run of `docs/benchmarks.md`. A dot and not
    a bar, since a bar on a logarithmic axis encodes its length as the
    logarithm of its value; the engine of every row is named on the axis with
    the version it was measured at (`figure_label`), so the identity of a mark
    is never its colour alone and a figure says on its own which versions it
    compares, and the numbers are the tables of `markdown`. The figures are
    drawn by the renderer of sbmlsim-core and written as SVG, `figure_paths`.

    Args:
        result: the measurement.
        path: the file `--figure` names; the files of the models are named
            after its stem, see `figure_paths` and `mean_figure_path`, and its
            directory is created.

    Raises:
        ValueError: for a measurement without a cell which was measured.
    """
    measures = [
        measure
        for measure in MEASURES
        if any(getattr(row, measure.field) for row in result.rows.values())
    ]
    models = [
        name
        for name in result.configurations
        if any(name == key[0] for key in result.rows)
    ]
    if not measures or not models:
        raise ValueError("The measurement has no cell to draw.")
    engines = list(dict.fromkeys(engine for _, engine in result.rows))
    path.parent.mkdir(parents=True, exist_ok=True)
    for model, target in zip(models, figure_paths(path, models), strict=True):
        _model_figure(result, model, engines, measures).save(target, dpi=FIGURE_DPI)
    measured = [name for name in models if (name, REFERENCE_RATIO) in result.rows]
    if len(measured) > 1:
        _mean_figure(result, measured, engines, measures).save(
            mean_figure_path(path), dpi=FIGURE_DPI
        )


def engine_axis(names: Sequence[str], labelled: bool = True) -> ChartAxis:
    """The axis of the engines of a plot, the first one on top.

    Args:
        names: the labels of the engines.
        labelled: whether the axis names the engines; the plots right of the
            first one of a row share its rows and leave the names out.

    Returns:
        A category axis whose labels are left to the row of the engine.
    """
    return ChartAxis(
        scale="category",
        categories=list(names),
        reverse=True,
        label_visible=False,
        ticks_visible=labelled,
    )


def _relative_axis(values: Sequence[float]) -> ChartAxis:
    """The logarithmic axis of times relative to sbmlsim-core.

    Args:
        values: the ratios of the plot, which the axis spans with 1.

    Returns:
        The axis, from a little below the smallest ratio or 1 to a little
        above the largest ratio or 1, so the line at 1 is always inside,
        labelled in multiples, e.g. `2×`.
    """
    return log_axis(values, RELATIVE_LABEL, ratio_tick, around_one=True)


def _reference_rule(plot: Any) -> None:
    """Draw the line at 1 of a plot of times relative to sbmlsim-core.

    Args:
        plot: the plot, a `ChartPlot`.
    """
    plot.rule(
        1.0,
        orientation="vertical",
        width=1.25,
        line="dashed",
        label=REFERENCE_LABEL,
        legend="reference",
        color=REFERENCE_COLOUR,
        z=-1,
    )


def _dot(plot: Any, value: float, engine: Engine, row: str) -> None:
    """Draw the dot of an engine in its row.

    Args:
        plot: the plot, a `ChartPlot`.
        value: the value of the dot.
        engine: the engine, whose colour the dot takes.
        row: the row of the engine on the axis, `figure_label`.
    """
    plot.curve(
        [value],
        [row],
        line="none",
        marker="circle",
        size=8,
        color=ENGINE_COLOURS[engine],
    )


def version_number(version: str | None) -> str | None:
    """Get the release of a recorded version, without the commit beside it.

    A version of a measurement carries the commit of a distribution which was
    installed from a repository (`measurement.exact_version`), e.g.
    `0.71.1 (git c16714b1)`; a figure names the release alone and the page
    names the commit next to it.

    Args:
        version: the version as a measurement records it, `None` for a
            distribution which was not installed.

    Returns:
        The release, e.g. `0.71.1`, `None` without a version.
    """
    return version.split(" ", 1)[0] if version else None


def figure_label(engine: Engine, versions: Mapping[str, str]) -> str:
    """Get the row of an engine in a figure: its name and the version measured.

    The figures are read away from the page which names the run and its
    versions, in a talk or a paper, so every row carries the version its dots
    were measured with (`BenchmarkResult.versions`, the versions of the
    measurements themselves).

    Args:
        engine: the engine.
        versions: the versions of the run by distribution.

    Returns:
        The name and the version, e.g. `sbmlsim-core 0.73.0`, the name alone
        for an engine whose version the measurement does not carry.
    """
    version = version_number(versions.get(DISTRIBUTIONS[engine]))
    return f"{engine_label(engine)} {version}" if version else engine_label(engine)


def _model_figure(
    result: BenchmarkResult,
    model: str,
    engines: Sequence[Engine],
    measures: Sequence[_Measure],
) -> Chart:
    """Draw the figure of one model.

    Args:
        result: the measurement.
        model: the model of the figure.
        engines: the engines in the order of the rows, the first one on top.
        measures: the measures, a plot each.

    Returns:
        The chart, a plot per measure, the times in the upper row and the
        times relative to sbmlsim-core in the lower one where the core was
        measured on the model; the rows carry the versions measured
        (`figure_label`).
    """
    configuration = result.configurations.get(model)
    points = f", scans of {configuration.points} points" if configuration else ""
    reference = result.rows.get((model, REFERENCE_RATIO))
    rows = 1 if reference is None else 2
    plot_height = 100 + 30 * len(engines)
    chart = Chart(
        width=FIGURE_WIDTH,
        height=50 + plot_height * rows + (34 if rows == 2 else 0),
        title=f"{model}{points}",
        rows=rows,
        columns=len(measures),
        wspace=0.12,
        hspace=0.45,
        fonts=FIGURE_FONTS,
        legends=(
            None
            if rows == 1
            else [{"groups": ["reference"], "position": "bottom", "frame": False}]
        ),
    )
    names = [figure_label(engine, result.versions) for engine in engines]
    rows_of = dict(zip(engines, names, strict=True))
    for column, measure in enumerate(measures):
        values = {
            engine: value.median
            for engine in engines
            if (
                value := getattr(
                    result.rows.get((model, engine), BenchmarkRow()), measure.field
                )
            )
            is not None
        }
        plot = chart.plot(
            0,
            column,
            title=measure.title,
            x=log_axis(list(values.values()), "time", seconds_tick),
            y=engine_axis(names, labelled=column == 0),
            legend=False,
        )
        for engine, value in values.items():
            _dot(plot, value, engine, rows_of[engine])
        if reference is None:
            continue
        ratios = {
            engine: _row_relative(
                engine,
                result.rows.get((model, engine), BenchmarkRow()),
                reference,
                measure.field,
            )
            for engine in engines
        }
        shown = [r for r in ratios.values() if r is not None]
        plot = chart.plot(
            1,
            column,
            x=_relative_axis(shown),
            y=engine_axis(names, labelled=column == 0),
            # the line at 1 goes into the legend of the figure, the dots into none
            legend=True,
        )
        _reference_rule(plot)
        for engine, ratio in ratios.items():
            if ratio is not None:
                _dot(plot, ratio, engine, rows_of[engine])
    return chart


def _mean_figure(
    result: BenchmarkResult,
    models: Sequence[str],
    engines: Sequence[Engine],
    measures: Sequence[_Measure],
) -> Chart:
    """Draw the figure of the geometric means over the models.

    Args:
        result: the measurement.
        models: the models with a time of sbmlsim-core, which the means are
            taken over.
        engines: the engines in the order of the rows, the first one on top.
        measures: the measures, a plot each.

    Returns:
        The chart, a plot per measure of the geometric mean of the time of
        every engine relative to sbmlsim-core over the models
        (`relative_means`); the rows carry the versions measured
        (`figure_label`).
    """
    chart = Chart(
        width=FIGURE_WIDTH,
        height=60 + 100 + 30 * len(engines) + 30,
        title=(
            f"The geometric mean over the {len(models)} models of the time "
            "relative to sbmlsim-core"
        ),
        columns=len(measures),
        wspace=0.12,
        fonts=FIGURE_FONTS,
        legends=[{"groups": ["reference"], "position": "bottom", "frame": False}],
    )
    names = [figure_label(engine, result.versions) for engine in engines]
    rows_of = dict(zip(engines, names, strict=True))
    for column, measure in enumerate(measures):
        means = relative_means(result, measure.field)
        plot = chart.plot(
            0,
            column,
            title=measure.title,
            x=_relative_axis([mean.value for mean in means.values()]),
            y=engine_axis(names, labelled=column == 0),
            # the line at 1 goes into the legend of the figure, the dots into none
            legend=True,
        )
        _reference_rule(plot)
        for engine in engines:
            mean = means.get(engine)
            if mean is not None:
                _dot(plot, mean.value, engine, rows_of[engine])
    return chart


#: the name of the benchmark as a corpus of the measurement JSON
CORPUS: Final[str] = "benchmark"

#: the version of the corpus: the models and simulations of `MODELS`, raised
#: when one of them changes
CORPUS_VERSION: Final[str] = "1"

#: the outcome of a cell whose engine failed to simulate its model, the one
#: of a run of the corpora which fails (`corpora.timecourse.SIMULATION_ERROR`)
SIMULATION_ERROR: Final[str] = "simulation_error"

#: the counts of the output times the sweep measures `simulate` at, powers
#: of two: the benchmark measures one grid (`steps=100`, 101 output times)
#: and says nothing about how an engine scales with the output, which is what
#: a reader of the dashboard asks of a simulator next. Every count is a
#: corpus of its own (`sweep_corpus`), since `publish` keys an entry by its
#: dataset, model, engine and path and drops a repeat without a word
SWEEP_POINTS: Final[tuple[int, ...]] = (
    8,
    16,
    32,
    64,
    128,
    256,
    512,
    1024,
    2048,
    4096,
    8192,
)

#: the prefix of the corpus of a count of the sweep
SWEEP_PREFIX: Final[str] = "sweep-"

#: the version of a corpus of the sweep: its models, its simulations and the
#: phases it measures, raised when one of them changes
SWEEP_VERSION: Final[str] = "1"

#: the phases the sweep measures: the timed simulation and nothing else. A
#: scan depends on its points as well as on the output grid, and the load and
#: the compilation of a model do not depend on the output at all, so neither
#: belongs in a figure of the output times
SWEEP_PHASES: Final[frozenset[str]] = frozenset({"simulate"})


def sweep_corpus(points: int) -> str:
    """Get the corpus of a count of output times of the sweep, `sweep-128`."""
    return f"{SWEEP_PREFIX}{points}"


def is_sweep(corpus: str) -> bool:
    """Whether a corpus is one of the sweep over the output times."""
    return corpus.startswith(SWEEP_PREFIX) and corpus[len(SWEEP_PREFIX) :].isdigit()


#: the timed fields of a row by the phase of the measurement JSON
PHASES: Final[dict[str, str]] = {
    "load": "load_s",
    "compile": "compile_s",
    "convert": "convert_s",
    "instantiate": "instantiate_s",
    "simulate": "simulate_s",
    "scan_serial": "scan_serial_s",
    "scan_parallel": "scan_parallel_s",
}

#: the fields of a row which are a single time, by their phase
SINGLE_PHASES: Final[dict[str, str]] = {
    "first_compile": "first_compile_s",
    "scan_serial_cold": "scan_serial_cold_s",
    "scan_parallel_cold": "scan_parallel_cold_s",
}

#: the outcome of an engine which is not installed
NOT_INSTALLED: Final[str] = "not_installed"


def packaged_source(source: str | Path) -> str | None:
    """Get the name of a packaged model of sbmlsim, `sbmlsim/resources/models/<file>`.

    The same wherever the package is installed: a virtual environment in the
    repository (`.venv`, as on hu-hpc) is not part of the name.

    Returns:
        The name, or None for a file which is no packaged model of sbmlsim.
    """
    path = Path(source).resolve()
    if not path.is_relative_to(PACKAGED_MODELS):
        return None
    return f"sbmlsim/resources/models/{path.relative_to(PACKAGED_MODELS).as_posix()}"


def _source(benchmark: ModelBenchmark, root: Path | None = None) -> str:
    """Get the file of a model of the benchmark as the measurement names it.

    Relative to the root of its corpus; a packaged model of sbmlsim by its
    name in the package (`packaged_source`); else relative to the
    repository, for the models of `benchmarks/models`.
    """
    path = Path(benchmark.source).resolve()
    if root is not None and path.is_relative_to(Path(root).resolve()):
        return str(path.relative_to(Path(root).resolve()))
    packaged = packaged_source(path)
    if packaged is not None:
        return packaged
    base = BENCHMARK_MODELS.parent.parent
    if path.is_relative_to(base):
        return str(path.relative_to(base))
    return f"sbmlsim/resources/models/{path.name}"


def measurements(
    result: BenchmarkResult,
    catalogue: Mapping[str, ModelBenchmark] | None = None,
    corpus: str = CORPUS,
    corpus_version: str = CORPUS_VERSION,
    root: Path | None = None,
) -> list[dict[str, Any]]:
    """Get the measurement JSON of a benchmark, one per model and engine.

    The timed phases are the medians of their rounds with the round values,
    the agreement is the one with the engine core, see `agreement`, and the
    settings of the run and the configuration of the model are the `values`
    of a measurement; an engine which is not installed is a measurement of
    the status `unsupported`.

    Args:
        result: the benchmark.
        catalogue: the models it measured by their names, `MODELS` without.
        corpus: the corpus of the models.
        corpus_version: its version.
        root: the root of the corpus, which the files of the models are
            relative to.

    Returns:
        The measurements, in the order of the rows.
    """
    documents: list[dict[str, Any]] = []
    names = list(result.configurations) or sorted({name for name, _ in result.rows})
    for name in names:
        benchmark = (MODELS if catalogue is None else catalogue)[name]
        configuration = result.configurations.get(name)
        values: dict[str, float | None] = {
            "workers": result.workers,
            "cold": float(result.cold),
            "steps": result.steps,
        }
        if configuration is not None:
            values.update(asdict(configuration))
        simulation = {
            "kind": "timecourse",
            "start": float(benchmark.simulation.start),
            "end": float(benchmark.simulation.end),
            "steps": benchmark.simulation.steps,
            "points": configuration.points if configuration else None,
            "tolerances": {
                "absolute": TIMED["absolute_tolerance"],
                "relative": TIMED["relative_tolerance"],
            },
            "agreement_tolerances": {
                "absolute": TIGHT["absolute_tolerance"],
                "relative": TIGHT["relative_tolerance"],
            },
            "changes": [change.to_dict() for change in benchmark.simulation.changes],
        }
        common: dict[str, Any] = {
            "corpus": corpus,
            "corpus_version": corpus_version,
            "model_id": name,
            "source": _source(benchmark, root),
            "sha256": m.file_sha256(Path(benchmark.source)),
            "simulation": simulation,
            "size": m.model_size(Path(benchmark.source)),
        }
        for engine in ENGINES:
            row = result.rows.get((name, engine))
            if row is None:
                if engine in result.skipped:
                    documents.append(
                        m.measurement(
                            **common,
                            engine=engine_of(engine),
                            model_backend=_jit_backend(engine),
                            status=m.status(
                                m.UNSUPPORTED, result.skipped[engine], NOT_INSTALLED
                            ),
                            values=values,
                        )
                    )
                continue
            timings: dict[str, dict[str, Any]] = {}
            for phase, attribute in PHASES.items():
                value = getattr(row, attribute)
                if value is not None:
                    timings[phase] = m.timing(
                        list(value.values) or [value.median],
                        calls=(
                            configuration.repetitions
                            if configuration
                            and not (row.native_model and phase == "compile")
                            and phase
                            in ("load", "compile", "convert", "instantiate", "simulate")
                            else 1
                        ),
                        warmups=configuration.warmups
                        if configuration and phase == "simulate"
                        else None,
                    )
            for phase, attribute in SINGLE_PHASES.items():
                value = getattr(row, attribute)
                if value is not None:
                    timings[phase] = m.timing([value], calls=1)
            against_core = None
            if (
                engine is not REFERENCE
                and not row.note
                and (
                    row.max_relative_difference is not None
                    or row.max_absolute_difference is not None
                )
            ):
                against_core = {
                    "max_abs": row.max_absolute_difference,
                    "max_rel": row.max_relative_difference,
                    **(
                        {"ratio": row.agreement_ratio}
                        if row.agreement_ratio is not None
                        else {}
                    ),
                    "worst": None,
                    "compared": None,
                    "criterion": {
                        "kind": m.SCALED if row.agreement_ratio is None else m.MIXED,
                        "absolute": TIGHT_ABSOLUTE_TOLERANCE,
                        "relative": m.AGREEMENT_RTOL,
                    },
                    "passed": row.agreement_passed is not False and _agrees(row),
                }
            values_of_row = dict(values)
            if engine is REFERENCE:
                # the reference agrees with itself; whether the model has a
                # column which is zero in it decides whether its absolute
                # cell is 0 or empty
                values_of_row["zero_columns"] = float(
                    row.max_absolute_difference is not None
                )
            if row.failed:
                status = m.status(m.FAILED, row.note, SIMULATION_ERROR)
            elif row.note:
                status = m.status(m.UNSUPPORTED, row.note, "unsupported")
            else:
                status = m.status(m.OK, outcome="ok")
            details = common.copy()
            if row.absolute_tolerances:
                details["simulation"] = {
                    **simulation,
                    "absolute_tolerances": row.absolute_tolerances,
                }
            documents.append(
                m.measurement(
                    **details,
                    engine=engine_of(engine),
                    model_backend=_jit_backend(engine),
                    native_models={name: row.native_model}
                    if row.native_model
                    else None,
                    engine_version=result.versions.get(DISTRIBUTIONS[engine]),
                    status=status,
                    timings=timings,
                    agreement_core=against_core,
                    agreement_reference=row.accompanying_checks.get("reference"),
                    values=values_of_row,
                )
            )
            if "python" in row.accompanying_checks:
                documents[-1]["agreement"]["python"] = row.accompanying_checks["python"]
    return documents


def _jit_backend(engine: Engine) -> str | None:
    """Get the model backend a measurement of an engine names without a native C build, the JIT's."""
    return m.NATIVE_JIT if engine is Engine.CORE_JIT else None


def result_from_measurements(
    documents: Sequence[Mapping[str, Any]], corpus: str = CORPUS
) -> BenchmarkResult:
    """Read a benchmark back from its measurement JSON, see `measurements`.

    The tables, the page and the figure of a run are written from its result,
    so a run which was stored is rendered again without measuring again.

    Args:
        documents: measurements; the ones of another corpus are left out, and
            so are the ones of the native benchmark (a native path, or a task
            of `sbmlsim_compare.native`), which measures other phases.
        corpus: the corpus of the benchmark, whose models are taken in the
            order of `MODELS` and then in the order of the documents.

    Returns:
        The benchmark.

    Raises:
        ValueError: without a measurement of the benchmark.
    """
    documents = [
        d
        for d in documents
        if d["corpus"]["name"] == corpus
        and d.get("path", "python") == "python"
        and "task" not in d
    ]
    if not documents:
        raise ValueError("There is no measurement of the benchmark.")

    def timed(document: Mapping[str, Any], phase: str) -> Measurement | None:
        timing = document["timings"].get(phase)
        if timing is None:
            return None
        return Measurement(
            median=float(timing["median"]),
            rounds=len(timing["rounds"]),
            values=tuple(float(v) for v in timing["rounds"]),
        )

    def single(document: Mapping[str, Any], phase: str) -> float | None:
        timing = document["timings"].get(phase)
        return None if timing is None else float(timing["median"])

    order = {engine: k for k, engine in enumerate(ENGINES)}
    for engine in Engine:  # an engine left out of `ENGINES` after them
        order.setdefault(engine, len(order))
    known = list(MODELS)
    names = list(dict.fromkeys(d["model"]["id"] for d in documents))
    names.sort(key=lambda name: known.index(name) if name in known else len(known))
    rows: dict[tuple[str, Engine], BenchmarkRow] = {}
    configurations: dict[str, ModelConfiguration] = {}
    skipped: dict[Engine, str] = {}
    versions: dict[str, str] = {}
    first = documents[0]
    versions["python"] = first["environment"]["python"]
    for name in names:
        for document in sorted(
            (d for d in documents if d["model"]["id"] == name),
            key=lambda d: order[engine_of_document(d)],
        ):
            engine = engine_of_document(document)
            status = document["status"]
            values = document.get("values", {})
            if name not in configurations and values.get("points") is not None:
                configurations[name] = ModelConfiguration(
                    **{
                        f.name: int(values[f.name])
                        for f in ModelConfiguration.__dataclass_fields__.values()
                    }
                )
            if status.get("outcome") == NOT_INSTALLED:
                skipped[engine] = str(status["message"])
                continue
            for distribution in (
                "sbmlsim-compare",
                "sbmlsim",
                DISTRIBUTIONS[REFERENCE],
                DISTRIBUTIONS[engine],
            ):
                version = m.exact_version(distribution, document["environment"])
                if version:
                    versions[distribution] = version
            agreement_core = document["agreement"].get("core") or {}
            rows[name, engine] = BenchmarkRow(
                absolute_tolerances=document["simulation"].get("absolute_tolerances"),
                agreement_passed=m.strict_core_passed(agreement_core),
                accompanying_checks={
                    k: v
                    for k, v in document["agreement"].items()
                    if k in ("reference", "python") and v is not None
                },
                load_s=timed(document, "load"),
                compile_s=timed(document, "compile"),
                native_model=document["environment"].get("native_model"),
                instantiate_s=timed(document, "instantiate"),
                convert_s=timed(document, "convert"),
                first_compile_s=single(document, "first_compile"),
                simulate_s=timed(document, "simulate"),
                scan_serial_s=timed(document, "scan_serial"),
                scan_serial_cold_s=single(document, "scan_serial_cold"),
                scan_parallel_s=timed(document, "scan_parallel"),
                scan_parallel_cold_s=single(document, "scan_parallel_cold"),
                max_relative_difference=(
                    (0.0 if status["code"] == m.OK else None)
                    if engine is REFERENCE
                    else agreement_core.get("max_rel")
                ),
                max_absolute_difference=(
                    (0.0 if values.get("zero_columns") else None)
                    if engine is REFERENCE
                    else agreement_core.get("max_abs")
                ),
                agreement_ratio=(
                    (0.0 if status["code"] == m.OK else None)
                    if engine is REFERENCE
                    else agreement_core.get("ratio")
                ),
                note=(status.get("message") or status["code"])
                if status["code"] != m.OK
                else None,
                failed=status["code"] == m.FAILED,
            )
    run = first.get("values", {})
    configuration = next(iter(configurations.values()), None)
    steps = run.get("steps")
    return BenchmarkResult(
        rows=rows,
        repetitions=configuration.repetitions if configuration else REPETITIONS,
        rounds=configuration.rounds if configuration else ROUNDS,
        warmups=configuration.warmups if configuration else WARMUPS,
        points=configuration.points if configuration else POINTS,
        workers=int(run.get("workers") or 1),
        cold=bool(run.get("cold")),
        steps=None if steps is None else int(steps),
        configurations=configurations,
        skipped=skipped,
        versions=versions,
    )


def merge(parts: Sequence[BenchmarkResult]) -> BenchmarkResult:
    """Merge the measurements of models measured one after the other.

    Args:
        parts: the measurements, of the same settings and of other models.

    Returns:
        One measurement of every model, in the order of the parts.

    Raises:
        ValueError: without a part.
    """
    if not parts:
        raise ValueError("There is no measurement to merge.")
    rows: dict[tuple[str, Engine], BenchmarkRow] = {}
    configurations: dict[str, ModelConfiguration] = {}
    skipped: dict[Engine, str] = {}
    versions: dict[str, str] = {}
    for part in parts:
        rows.update(part.rows)
        configurations.update(part.configurations)
        skipped.update(part.skipped)
        versions.update(part.versions)
    return replace(
        parts[0],
        rows=rows,
        configurations=configurations,
        skipped=skipped,
        versions=versions,
    )


def write_page(result: BenchmarkResult, page: Path) -> None:
    """Write the tables of a benchmark into its page, between the markers.

    The page keeps its prose; the lines between `TABLES_START` and
    `TABLES_END` are the tables of `markdown`.

    Raises:
        ValueError: if the page has not both markers.
    """
    text = page.read_text(encoding="utf-8")
    if TABLES_START not in text or TABLES_END not in text:
        raise ValueError(
            f"The page '{page}' has no markers {TABLES_START} and {TABLES_END}."
        )
    before, rest = text.split(TABLES_START, 1)
    _, after = rest.split(TABLES_END, 1)
    page.write_text(
        f"{before}{TABLES_START}\n\n{wrapped(markdown(result))}\n{TABLES_END}{after}",
        encoding="utf-8",
    )


#: the class of the block of the generated tables of the page, whose names of
#: models and engines do not wrap (`docs/stylesheets/extra.css`)
TABLES_CLASS: Final[str] = "benchmark-tables"


def wrapped(text: str) -> str:
    """Get generated tables as the block of the page, a `div` of `TABLES_CLASS` of markdown.

    Args:
        text: the markdown of the tables.

    Returns:
        The block, which `md_in_html` renders as markdown.
    """
    return f'<div class="{TABLES_CLASS}" markdown>\n\n{text.strip()}\n\n</div>\n'


#: the markers of the generated tables of the page of the benchmark
TABLES_START: Final[str] = (
    "<!-- the tables of the benchmark, written by `report --benchmark-page` -->"
)
TABLES_END: Final[str] = "<!-- the end of the tables -->"


def main(argv: list[str] | None = None) -> int:
    """Run the command line tool.

    Args:
        argv: the arguments, `sys.argv[1:]` by default.

    Returns:
        The exit code, 0, or 75 when the machine did not become quiet
        before a model (`--quiet`), after the models it measured.
    """
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--models",
        nargs="+",
        choices=list(MODELS),
        default=list(MODELS),
        help="the models of the benchmark, all of them by default",
    )
    parser.add_argument(
        "--engines",
        nargs="+",
        choices=[engine.value for engine in Engine],
        default=[engine.value for engine in ENGINES],
        help="the engines in the order of the table, every one which is "
        "installed by default (sbmlsim-core first, see ENGINES)",
    )
    parser.add_argument(
        "--repetitions",
        type=int,
        default=REPETITIONS,
        help=f"the timed simulations of a round (default {REPETITIONS})",
    )
    parser.add_argument(
        "--min-rounds", type=int, default=1, help="minimum warm rounds for every model"
    )
    parser.add_argument(
        "--rounds",
        type=int,
        default=ROUNDS,
        help=f"the rounds of the simulations and the scans (default {ROUNDS})",
    )
    parser.add_argument(
        "--points",
        type=int,
        default=POINTS,
        help=f"the points of the scans (default {POINTS})",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=available_cpus(),
        help="the workers of the parallel scan (default: every CPU)",
    )
    parser.add_argument(
        "--cold",
        action="store_true",
        help="report the first run of every scan next to its warm median",
    )
    parser.add_argument(
        "--steps",
        type=int,
        help="scan every model on an output of this many steps "
        "(default: the output of the model)",
    )
    parser.add_argument(
        "--measurements",
        type=Path,
        help="write the measurement JSON into this directory",
    )
    parser.add_argument(
        "--from-measurements",
        type=Path,
        help="write the table and the figure of the measurement JSON of "
        "this directory, without measuring again",
    )
    parser.add_argument(
        "--quiet",
        metavar="CPUS",
        help="before every model, wait until these CPUs (the pinned ones, e.g. "
        "120-127), their siblings and the machine are quiet "
        "(`sbmlsim_compare.machine.wait`), so a model is never started on a "
        "machine which became busy during the models before it",
    )
    parser.add_argument(
        "--max-load",
        type=float,
        default=32.0,
        help=(
            "with --quiet, the largest load: the CPUs of the machine busy on "
            "average over the window of a look (default 32)"
        ),
    )
    parser.add_argument(
        "--quiet-timeout",
        type=float,
        default=6 * 3600.0,
        help="with --quiet, the seconds the waits of all models take at most; "
        "the run ends with the exit code 75 after the models it measured",
    )
    parser.add_argument(
        "--conditions",
        type=Path,
        help="with --quiet, write the conditions of the wait before every model "
        "into this file, a JSON object by model",
    )
    parser.add_argument(
        "--sweep",
        action="store_true",
        help="measure the sweep over the output times instead of the benchmark: "
        f"the models simulated at {', '.join(str(p) for p in SWEEP_POINTS)} output "
        "times, the timed simulation alone, every count a corpus of its own",
    )
    parser.add_argument("--out", type=Path, help="write the table into this file")
    parser.add_argument(
        "--figure",
        type=Path,
        help="draw the comparison of the engines into this file, e.g. "
        "docs/images/benchmarks/engines.svg",
    )
    args = parser.parse_args(argv)
    waits = _Waits(args.quiet, args.max_load, args.quiet_timeout, args.conditions)
    if args.sweep:
        return sweep(args, waits)
    if args.from_measurements:
        result = result_from_measurements(list(m.read(args.from_measurements)))
    else:
        # a model after the other, as `measure` takes them, and the
        # measurement JSON of every model written once it is measured, so a
        # run which ends early keeps the models it measured
        parts = []
        for model in args.models:
            if not waits.before(model):
                break
            part = measure(
                [model],
                [resolve_engine(engine) for engine in args.engines],
                repetitions=args.repetitions,
                rounds=args.rounds,
                min_rounds=args.min_rounds,
                warmups=WARMUPS,
                points=args.points,
                workers=args.workers,
                cold=args.cold,
                steps=args.steps,
            )
            if args.measurements:
                for document in measurements(part):
                    m.write(document, args.measurements)
            parts.append(part)
        if not parts:
            return machine.TIMED_OUT
        result = merge(parts)
        if waits.timed_out:
            print(
                f"the machine did not become quiet before {waits.timed_out}, "
                "the models after it were not measured",
                file=sys.stderr,
            )
    table = markdown(result)
    print(table)
    if args.out:
        args.out.write_text(table, encoding="utf-8")
    if args.figure:
        figure(result, args.figure)
    return machine.TIMED_OUT if waits.timed_out else 0


def sweep(args: argparse.Namespace, waits: _Waits) -> int:
    """Measure the sweep over the output times, a corpus per count.

    Every count of `SWEEP_POINTS` is measured on every model of the run, the
    timed simulation alone (`SWEEP_PHASES`), and written under the corpus
    `sweep-<count>`: a model measured at eight counts is eight entries of the
    dashboard, since `publish` keys an entry by its dataset, model, engine
    and path and drops a repeat without a word. The model of a count is
    measured with its own configuration (its points, repetitions and rounds),
    as the benchmark measures it, and a count whose measurement failed is a
    failed measurement of its corpus, a gap of the figure, rather than
    carried over from another. An engine which fails at one count, e.g. AMICI
    which gives up an integration, fails that cell alone (`measure`): the
    other engines and counts are measured.

    The counts of a model follow one another and the models follow the
    counts, so the engines of a count take turns within it as they do in the
    benchmark, and the run waits for a quiet machine before every model.

    Args:
        args: the command line.
        waits: the waits for a quiet machine.

    Returns:
        The exit code, 0, or 75 when the machine did not become quiet.
    """
    engines = [resolve_engine(engine) for engine in args.engines]
    lines = [
        "| model | engine | output times | simulate s |",
        "| --- | --- | --: | --: |",
    ]
    for model in args.models:
        if not waits.before(model):
            break
        for points in SWEEP_POINTS:
            part = measure(
                [model],
                engines,
                repetitions=args.repetitions,
                rounds=args.rounds,
                min_rounds=args.min_rounds,
                warmups=WARMUPS,
                points=args.points,
                workers=args.workers,
                steps=points - 1,
                phases=SWEEP_PHASES,
            )
            if args.measurements:
                for document in measurements(
                    part, corpus=sweep_corpus(points), corpus_version=SWEEP_VERSION
                ):
                    m.write(document, args.measurements)
            for engine in engines:
                row = part.rows.get((model, engine))
                value = None if row is None else row.simulate_s
                lines.append(
                    f"| {model} | {engine_label(engine)} | {points} | "
                    f"{'-' if value is None else f'{value.median:.6g}'} |"
                )
    table = "\n".join(lines)
    print(table)
    if args.out:
        args.out.write_text(table + "\n", encoding="utf-8")
    if waits.timed_out:
        print(
            f"the machine did not become quiet before {waits.timed_out}, "
            "the models after it were not measured",
            file=sys.stderr,
        )
    return machine.TIMED_OUT if waits.timed_out else 0


class _Waits:
    """The waits for a quiet machine before the models of a run (`--quiet`).

    The run waits until its pinned CPUs, their siblings and the machine are
    quiet before every model, so a model does not start on a machine which
    other work started to load during the models before it; the waits of a
    run share one budget of seconds, and every wait is written into the file
    of the conditions (a JSON object by model) once it ends.
    """

    def __init__(
        self,
        cpus: str | None,
        max_load: float,
        timeout: float,
        conditions: Path | None,
        clock: Callable[[], float] = time.monotonic,
        wait: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        self.cpus = machine.parse_cpus(cpus) if cpus else None
        self.max_load = max_load
        self.deadline = clock() + timeout
        self.file = conditions
        self.clock = clock
        self.wait = wait or machine.wait
        self.found: dict[str, dict[str, Any]] = {}
        self.timed_out: str | None = None

    def before(self, model: str) -> bool:
        """Wait before a model; whether it may be measured."""
        if self.cpus is None:
            return True
        found = self.wait(
            self.cpus,
            max_load=self.max_load,
            timeout=max(0.0, self.deadline - self.clock()),
        )
        self.found[model] = found
        if self.file is not None:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(
                json.dumps(self.found, indent=1) + "\n", encoding="utf-8"
            )
        if not found["quiet"]:
            self.timed_out = model
        return bool(found["quiet"])


def _check(**arguments: int) -> None:
    """Refuse an argument of the measurement which is not positive.

    Args:
        **arguments: the arguments by their names.

    Raises:
        ValueError: for an argument below 1.
    """
    for name, value in arguments.items():
        if value < 1:
            raise ValueError(
                f"The {name} of the benchmark must be 1 or more, not {value}."
            )


def _benchmark(
    name: str,
    steps: int | None = None,
    catalogue: Mapping[str, ModelBenchmark] | None = None,
) -> ModelBenchmark:
    """Get the model of the benchmark of a name.

    Args:
        name: the name of the model.
        steps: the output grid of `--steps`, the one of the model if `None`.
        catalogue: the models by their names, `MODELS` without.

    Returns:
        The model.

    Raises:
        ValueError: for a name which is no model of the benchmark.
    """
    models = MODELS if catalogue is None else catalogue
    benchmark = models.get(name)
    if benchmark is None:
        raise ValueError(
            f"'{name}' is no model of the benchmark, the models are: "
            f"{', '.join(models)}."
        )
    return benchmark if steps is None else benchmark.with_steps(steps)


def _installed(
    engines: Sequence[Engine],
) -> tuple[list[Engine], dict[Engine, str]]:
    """Split the engines into the ones which are installed and the ones which are not.

    A simulator of an engine imports it when it is created, which is where an
    engine whose extra or bindings are missing names its install.

    Args:
        engines: the engines of the measurement, a repeated one once.

    Returns:
        The engines which are installed, in the order they were given, and
        why every other one was skipped.
    """
    available: list[Engine] = []
    skipped: dict[Engine, str] = {}
    for engine in dict.fromkeys(engines):
        try:
            simulator(engine)
        except ImportError as err:
            skipped[engine] = str(err)
            continue
        available.append(engine)
    return available, skipped


def _prepare(
    name: str,
    benchmark: ModelBenchmark,
    engine: Engine,
    points: int,
    workers: int,
) -> _Cell:
    """Prepare a model and an engine for the measurement, which loads the model.

    The load is timed here: it is the first load of the model in this engine
    and in this process, the one which compiles it, and it is the load an
    engine which refuses the model raises in.

    Args:
        name: the name of the model.
        benchmark: the model of the benchmark.
        engine: the engine.
        points: the points of the scans.
        workers: the workers of the parallel scan.

    Returns:
        The cell.

    Raises:
        UnsupportedModelError: for a model the engine refuses.
    """
    if engine is Engine.OPENCOR and (
        reason := backends.model_refusal(engine.value, m.model_size(benchmark.source))
    ):
        raise UnsupportedModelError(reason)
    if engine is Engine.AMICI:
        # AMICI compiles a model into its cache on disk, which takes minutes
        # and happens once per machine and not once per process: the cache is
        # warmed here, so that the timed load below is the import of the
        # compiled module, as the load of the other engines is the one of a
        # compiled model. It is announced because it is minutes in which the
        # logs of AMICI say nothing and the measurement looks like a hang
        print(
            f"warming the cache of AMICI for the model '{name}', which "
            "compiles it on the first run and takes minutes",
            file=sys.stderr,
            flush=True,
        )
        load_model(benchmark.source, engine)
    start = time.perf_counter()
    model = load_model(benchmark.source, engine)
    first = time.perf_counter() - start
    if engine in CORE_BACKENDS:
        try:
            backends.native_build(model.planning_model(), backend_of(engine))
        except ValueError as err:
            # a model the JIT does not compile runs on the C model, which is
            # measured as the native C model and not as the JIT
            raise UnsupportedModelError(str(err)) from err
    return _Cell(
        name=name,
        engine=engine,
        benchmark=benchmark,
        model=model,
        first_compile_s=first,
        scan=benchmark.scan(points),
        serial=simulator(engine),
        parallel=None if workers <= 1 else simulator(engine, n_workers=workers),
    )


def _loads(
    cells: Sequence[_Cell], repetitions: int, rounds: int
) -> dict[tuple[str, Engine], BenchmarkRow]:
    """Measure the load of the model of every cell.

    The model of a cell was loaded once when it was prepared, the first load
    of the process and the one which compiles the model; the engines take
    turns over the loads after it, which find the model compiled.

    Args:
        cells: the cells of one model.
        repetitions: the loads of a cell in a round.
        rounds: the rounds the median is over.

    Returns:
        The row of every cell with its loads.
    """
    warm = _rounds(
        {
            cell.key: lambda cell=cell: load_model(cell.benchmark.source, cell.engine)
            for cell in cells
        },
        repetitions=repetitions,
        warmups=0,
        rounds=rounds,
    )
    rows: dict[tuple[str, Engine], BenchmarkRow] = {}
    for cell in cells:
        compile_s = convert_s = instantiate_s = None
        if cell.engine in CORE_BACKENDS:
            compile_s, instantiate_s = _core_compilation(cell, repetitions, rounds)
        elif cell.engine is Engine.OPENCOR:
            convert_s, instantiate_s = _opencor_load_steps(cell, repetitions, rounds)
        rows[cell.key] = BenchmarkRow(
            load_s=warm[cell.key],
            compile_s=compile_s,
            native_model=backends.native_build(
                cell.model.planning_model(), backend_of(cell.engine)
            )
            if cell.engine in CORE_BACKENDS
            else None,
            instantiate_s=instantiate_s,
            convert_s=convert_s,
            first_compile_s=cell.first_compile_s,
        )
    return rows


def _opencor_load_steps(
    cell: _Cell, repetitions: int, rounds: int
) -> tuple[Measurement, Measurement]:
    """Measure the two steps of the load of a model by OpenCOR.

    The conversion of the SBML the model loads (`EngineModel.engine_sbml`)
    to CellML by sbml2cellml and the load of that CellML in libOpenCOR with
    its instantiation, which compiles the code of the model, see
    `sbmlsim_compare.model.model_opencor`; their sum is most of the load of a
    model of OpenCOR, which has no cache of its models.

    Args:
        cell: the cell of OpenCOR.
        repetitions: the conversions and loads of a round.
        rounds: the rounds the median is over.

    Returns:
        The conversion and the load in libOpenCOR.
    """
    from sbmlsim_compare.model.model_opencor import convert, load_document

    sbml = cell.model.engine_sbml()
    label = cell.model.label
    cellml, names = convert(sbml, label)
    times = _rounds(
        {
            "convert": lambda: convert(sbml, label),
            "instantiate": lambda: load_document(cellml, label, names),
        },
        repetitions=repetitions,
        warmups=0,
        rounds=rounds,
    )
    return times["convert"], times["instantiate"]


def _core_compilation(
    cell: _Cell, repetitions: int, rounds: int
) -> tuple[Measurement, Measurement]:
    """Measure the cold compilation of the model of the core and repeated native engine instantiation.

    The native C model is built once in an empty cache, a build of the C
    compiler which is seconds to a minute; the JIT compiles a model in
    milliseconds and again in every process, so its compilation in a fresh
    runtime is measured in rounds as the other phases are.
    """
    backend = backend_of(cell.engine)
    loaded = cell.model.planning_model()
    build = backends.native_build(loaded, backend)
    sbml = cell.model.engine_sbml()

    def cold() -> float:
        return backends.cold_native_compile(
            sbml, build, parameter_jacobian=False, backend=backend
        )

    if backend == m.NATIVE_JIT:
        compile_s = Measurement.of(
            [
                statistics.median(cold() for _ in range(repetitions))
                for _ in range(rounds)
            ]
        )
    else:
        compile_s = Measurement.of([cold()])
    instance = _rounds(
        {"instantiate": loaded.instance},
        repetitions=repetitions,
        warmups=0,
        rounds=rounds,
    )
    return compile_s, instance["instantiate"]


def _reference(benchmark: ModelBenchmark) -> TimecourseResult:
    """Simulate a model with sbmlsim-core at the tolerances of the agreement.

    Args:
        benchmark: the model of the benchmark.

    Returns:
        The output of sbmlsim-core, the reference of every engine.
    """
    return simulator(REFERENCE, **TIGHT).simulate(
        benchmark.source, benchmark.simulation
    )


def _tight(cell: _Cell) -> TimecourseResult:
    """Simulate the model of a cell at the tolerances of the agreement.

    Args:
        cell: the cell.

    Returns:
        The output of its engine.
    """
    return simulator(cell.engine, **TIGHT).simulate(
        cell.model, cell.benchmark.simulation
    )


def _simulations(
    cells: Sequence[_Cell],
    repetitions: int,
    warmups: int,
    rounds: int,
    failures: dict[tuple[str, Engine], str],
) -> dict[tuple[str, Engine], Measurement]:
    """Measure one simulation of every cell, the method of the module.

    Args:
        cells: the cells of one model, which take turns.
        repetitions: the timed simulations of a round.
        warmups: the simulations before them.
        rounds: the rounds the median is over.
        failures: where the failure of a cell is written, see `_rounds`.

    Returns:
        The measurement of one simulation of every cell which did not fail.
    """
    functions = {
        cell.key: lambda cell=cell: cell.serial.simulate(
            cell.model, cell.benchmark.simulation
        )
        for cell in cells
    }
    return _rounds(
        functions,
        repetitions=repetitions,
        warmups=warmups,
        rounds=rounds,
        failures=failures,
    )


def _scans(
    cells: Sequence[_Cell],
    rounds: int,
    failures: dict[tuple[str, Engine], str],
    *,
    parallel: bool,
) -> dict[tuple[str, Engine], tuple[float, Measurement]]:
    """Measure the scan of every cell, serially or on the workers of the run.

    A scan is run once before the timed ones, which pays the pool of the
    processes of a parallel run of roadrunner, COPASI or AMICI and the models
    its workers load, and the threads of a run of sbmlsim-core. That first
    run is timed as well and returned next to the warm measurement, so the
    two measurements of a run are the same whether or not `--cold` reports
    the first one.

    Args:
        cells: the cells of one model, which take turns.
        rounds: the timed runs, the sample of the mean and the deviation.
        failures: where the failure of a cell is written, see `_rounds`.
        parallel: whether the scan runs on the workers of the measurement.

    Returns:
        The seconds of the first run and the measurement of the warm scan of
        every cell; a cell without a parallel simulator, i.e. a measurement
        of one worker, and a cell which failed are left out.
    """
    functions: dict[tuple[str, Engine], Callable[[], object]] = {}
    for cell in cells:
        simulator = cell.parallel if parallel else cell.serial
        if simulator is None:
            continue
        functions[cell.key] = lambda simulator=simulator, cell=cell: simulator.run(
            cell.model, cell.scan, progress=False
        )
    # one run of every scan before the timed ones, and not one per round: a
    # scan is seconds; it is timed too, which is the cold run of `--cold`
    cold: dict[tuple[str, Engine], float] = {}
    for key, function in functions.items():
        try:
            cold[key] = _timed(function)
        except Exception as err:  # the failure of one cell, see `_rounds`
            failures[key] = _failure(err)
    warm = _rounds(
        {key: functions[key] for key in cold},
        repetitions=1,
        warmups=0,
        rounds=rounds,
        failures=failures,
    )
    return {key: (cold[key], measurement) for key, measurement in warm.items()}


def _rounds[K](
    functions: Mapping[K, Callable[[], object]],
    *,
    repetitions: int,
    warmups: int,
    rounds: int,
    failures: dict[K, str] | None = None,
) -> dict[K, Measurement]:
    """Get the median of the rounds of every function.

    A round is the median of its timed calls (`_turns`), so one slow call does
    not move it, and the rounds are the sample, see `Measurement`.

    Args:
        functions: the functions by their keys.
        repetitions: the timed calls of a round.
        warmups: the calls before them, which are not timed.
        rounds: the rounds.
        failures: where a function which raises is written with its error,
            after which it is called no more and has no measurement, so the
            others keep their turns; `None` lets the error propagate.

    Returns:
        The measurement of every function which did not fail.
    """
    medians: dict[K, list[float]] = {key: [] for key in functions}
    for _ in range(rounds):
        for key, median in _turns(
            functions, repetitions=repetitions, warmups=warmups, failures=failures
        ).items():
            medians[key].append(median)
    return {
        key: Measurement.of(values)
        for key, values in medians.items()
        if failures is None or key not in failures
    }


def _turns[K](
    functions: Mapping[K, Callable[[], object]],
    *,
    repetitions: int,
    warmups: int,
    failures: dict[K, str] | None = None,
) -> dict[K, float]:
    """Get the median time of every function, the functions taking turns.

    The functions are called one after the other, so a change of the load of
    the machine hits every one of them alike, as the benchmarks of
    `tests/simulator/test_benchmark.py` and of `bench/RESULTS.md` measure it.

    Args:
        functions: the functions by their keys.
        repetitions: the timed calls of every function.
        warmups: the calls before them, which are not timed.
        failures: see `_rounds`; a function in it is not called.

    Returns:
        The median of the timed calls of every function which did not fail.
    """
    times: dict[K, list[float]] = {key: [] for key in functions}
    for repetition in range(warmups + repetitions):
        for key, function in functions.items():
            if failures is not None and key in failures:
                continue
            try:
                seconds = _timed(function)
            except Exception as err:
                if failures is None:
                    raise
                failures[key] = _failure(err)
                continue
            if repetition >= warmups:
                times[key].append(seconds)
    return {
        key: statistics.median(values)
        for key, values in times.items()
        if values and (failures is None or key not in failures)
    }


def _failure(err: BaseException) -> str:
    """Get the note of a cell whose engine failed, the first line of its error.

    Args:
        err: the error the engine raised.

    Returns:
        The note: the error, its type when it has no message.
    """
    text = str(err).strip()
    return text.splitlines()[0] if text else type(err).__name__


def _without_failures(
    cells: Sequence[_Cell],
    failures: Mapping[tuple[str, Engine], str],
    rows: dict[tuple[str, Engine], BenchmarkRow],
) -> list[_Cell]:
    """Note the cells which failed and get the others, the ones measured on.

    A cell which failed in a phase keeps what the phases before it measured,
    e.g. its load and its simulation when its scan fails, and is measured no
    further: the engine raised, and a later phase would raise again.

    Args:
        cells: the cells of one model.
        failures: the failures of its phases so far, by the key of a cell.
        rows: the rows of the measurement, in which a failed cell is noted.

    Returns:
        The cells which did not fail.
    """
    for key, note in failures.items():
        if key in rows and not rows[key].failed:
            rows[key] = replace(rows[key], note=note, failed=True)
    return [cell for cell in cells if cell.key not in failures]


def _timed(function: Callable[[], object]) -> float:
    """Get the seconds one call of a function takes.

    Args:
        function: the function.

    Returns:
        The seconds.
    """
    start = time.perf_counter()
    function()
    return time.perf_counter() - start


def _versions(engines: Sequence[Engine]) -> dict[str, str]:
    """Get the versions of python, of sbmlsim and of the engines of a measurement.

    The reference engine is always one of them, also when it was not
    measured: it simulates the reference of the agreement of every table,
    see `REFERENCE`, so a measurement of sbmlsim-core alone still names
    the sbmlsim-core its agreement column was computed against.

    Args:
        engines: the engines which were measured.

    Returns:
        The version by name, without a distribution which is not installed.
    """
    names = [
        "sbmlsim",
        DISTRIBUTIONS[REFERENCE],
        *(DISTRIBUTIONS[engine] for engine in engines),
    ]
    versions = {"python": sys.version.split()[0]}
    for name in dict.fromkeys(["sbmlsim-compare", *names]):
        # with the commit of a distribution installed from a repository,
        # which its version alone does not tell
        version = m.exact_version(
            name,
            {
                "packages": {name: m.version_of(name)},
                "sources": {name: m.source_of(name)} if m.source_of(name) else {},
            },
        )
        if version is not None:
            versions[name] = version
    return versions


def _number(value: float | None) -> str:
    """Render a time of the table, an empty cell for a measurement which was not made.

    Args:
        value: the time.

    Returns:
        The cell.
    """
    return "" if value is None else f"{value:.3g}"


def _difference(value: float | None) -> str:
    """Render a difference of the agreement, see `agreement`.

    Args:
        value: the difference.

    Returns:
        The cell, `0` for an engine which agrees bitwise.
    """
    if value is None:
        return ""
    return "0" if value == 0.0 else f"{value:.2e}"


def _count(number: int, word: str) -> str:
    """Render a number of things, the word in the plural for every other number.

    Args:
        number: the number.
        word: the word in the singular.

    Returns:
        The number and the word, e.g. `1 round` or `3 rounds`.
    """
    return f"{number} {word}" if number == 1 else f"{number} {word}s"


def _scan_line() -> str:
    """Get the legend line which says that the scan times are warm.

    The scans of a cell run once before they are timed, see
    `_scans`, and the pool of a parallel run is kept per process and number
    of workers (`sbmlsim.parallel.pool`), so the timed runs pay neither the
    pool, nor the model every worker loads and compiles, nor the first batch
    of the threads of sbmlsim-core. A reader who compares a figure of
    another measurement, which includes the first run, with a column of this
    table would otherwise read the difference as a contradiction. The line
    says this qualitatively and names no number: it is rendered into the
    table of every run, whatever its points, workers, models and machine,
    while a cold figure belongs to one of them, see `docs/benchmarks.md`.

    Returns:
        The line.
    """
    return (
        "The scan times are warm: every scan runs once before it is "
        "timed, so they exclude the pool of worker processes, which is kept "
        "per process and number of workers, the model every worker loads and "
        "compiles and the first batch of the threads of sbmlsim-core. A "
        "measurement which includes that first run is not the same "
        "measurement: it is several times larger for an engine whose "
        "parallel scan runs in worker processes, which carries the pool and "
        "one compilation of the model per worker, while sbmlsim-core, "
        "which starts no pool, pays only its own compilation there."
    )


def _cold_line() -> str:
    """Get the legend line of the cold columns of `--cold`.

    The first run of a scan in a process is a cold run only for the first
    model and engine which runs one: the pool of worker processes is kept per
    process and number of workers (`sbmlsim.parallel.pool`) and the runtime
    of sbmlsim-core is created once per process, so a later cell finds
    them and pays only what is its own. The line says so, since a reader
    would otherwise compare the cold cells of two engines of one run.

    Returns:
        The line.
    """
    return (
        "`scan serial cold s` and `scan parallel cold s` are that first run, "
        "timed: what the scan costs in a process which has not run one yet. "
        "They are a cold measurement of the first model and engine of the "
        "run only, since the pool of worker processes is kept per process "
        "and number of workers and the runtime of sbmlsim-core is created "
        "once per process, so every later cell finds them started. A cold "
        "figure of one engine is therefore a run of its own, with that "
        "engine alone."
    )


def _output_line(result: BenchmarkResult) -> str:
    """Get the legend line of the simulation and the scan of every model.

    What a point of the table costs depends on the horizon and the output of
    its simulation, which the parallel scan of sbmlsim-core depends on
    most: the line names them, so a row can be placed and reproduced.

    Args:
        result: the measurement.

    Returns:
        The line.
    """
    parts: list[str] = []
    for name in dict.fromkeys(name for name, _ in result.rows):
        benchmark = MODELS.get(name)
        if benchmark is None:
            continue
        if result.steps is not None:
            benchmark = benchmark.with_steps(result.steps)
        parts.append(
            f"`{name}` to {benchmark.simulation.end} in "
            f"{_count(benchmark.output_times, 'output time')}, its scan over "
            f"`{benchmark.target}` from {benchmark.low} to {benchmark.high}"
        )
    return (
        "The simulation of a model is its horizon with an equidistant "
        "output, which every engine computes alike (the steps of the "
        "integrator are each engine's own), in the time unit of the model: "
        + "; ".join(parts)
        + ". How much output a point has matters for the parallel scan of "
        "sbmlsim-core, see the workers of a parallel scan below."
    )


def _legend(result: BenchmarkResult) -> list[str]:
    """Get the lines which follow the table of a measurement.

    Args:
        result: the measurement.

    Returns:
        What it was measured with, what every column is and which engines
        were not measured.
    """
    versions = ", ".join(
        f"{name} {version}" for name, version in result.versions.items()
    )
    lines = [
        f"Measured with {versions}: every cell is the median of its rounds, "
        f"a round the median of its timed calls after its warm ups, and the "
        f"engines take turns within a "
        f"model, so a change of the load of the machine which outlasts their "
        f"turns reaches every engine of a comparison alike, and one which is "
        f"shorter than a phase of the run can still move a single cell. The "
        f"run measured "
        f"{_count(result.repetitions, 'simulation')} after "
        f"{_count(result.warmups, 'warm up')} in "
        f"{_count(result.rounds, 'round')} and scanned "
        f"{_count(result.points, 'point')} unless the model above says "
        f"otherwise, and the parallel scans ran on "
        f"{_count(result.workers, 'worker')}.",
        "",
        "- A cell is the median of the rounds of its model, each round the "
        "median of its timed calls: a round which was slow because the "
        "machine was doing something else moves a mean and not a median, "
        "which is why the tables report medians and no deviation.",
        f"- Comparisons require passing agreement with {engine_label(REFERENCE_RATIO)}. OpenCOR also requires equivalent timed physical tolerance weights. The table relative to {engine_label(REFERENCE_RATIO)} is the "
        f"median of an engine divided by the median of "
        f"{engine_label(REFERENCE_RATIO)} on the same model and measure, so "
        f"{engine_label(REFERENCE_RATIO)} is exactly 1, a number above it is "
        "that many times its time and a number below it is a cell it loses. "
        "The rows `geometric mean` are the geometric mean of those ratios "
        "over the models, the mean of ratios, which does not depend on which "
        "side is the reference (a number in brackets is the models of a mean "
        "over fewer of them). The ratios are what carries from one machine to "
        "another; the seconds of the tables above belong to this one.",
        "- `load s` is `load_model` with the model already compiled, "
        "`first compile s` the first load of that model in this process, "
        "the one which compiles it (the LLJIT of roadrunner, the module of "
        "sbmlsim-core); the runtime of sbmlsim-core is created once "
        "per process, so only the first model of a run pays it in this "
        "column. AMICI is loaded from a cache which was warmed before the "
        "measurement, so its compilation from cold, minutes per model, is "
        "not measured, and COPASI, which compiles the model on every load, "
        "and OpenCOR, which converts the model to CellML and compiles it on "
        "every load, have the same measurement twice.",
        "- `compile s` and `instantiate s` are the compilation of the SBML "
        "into the module of sbmlsim-core and its instantiation in the "
        "runtime, which `load s` of the other engines does not break out. "
        "They are no part of `load s` of the core either, which finds the "
        "module compiled and instantiated (the engine keeps it per SBML and "
        "process), and they are part of its `first compile s`. For OpenCOR, "
        "`convert s` is "
        "the conversion of the SBML to CellML by sbml2cellml and "
        "`instantiate s` the load of the CellML in libOpenCOR with its "
        "instantiation, which compiles the code of the model; both are part "
        "of its `load s`.",
        "- `simulate ms` is one `Simulator.simulate` at the defaults of "
        "`Simulator`, i.e. the tolerances a run has and not the tighter ones "
        "of the agreement below, which is measured in simulations of its "
        "own: every speed of this table is the speed of a run as a user gets "
        "it. `scan serial s` and `scan parallel s` are that simulation over "
        "the points of the scan on one worker and on the workers of "
        "the parallel scan below.",
        "- " + _scan_line(),
        *(["- " + _cold_line()] if result.cold else []),
        "- " + _output_line(result),
        f"- The workers of a parallel scan are {result.workers} python "
        "processes for roadrunner, COPASI, AMICI and OpenCOR, which load the "
        "model in "
        "every worker, and for sbmlsim-core the threads of the engine "
        f"inside one python process: `Simulator.run` hands the scan to the "
        "planner of sbmlsim-core, which integrates its points in batches on "
        f"{result.workers} threads of the engine (`scan_core.run_core`), so "
        "a run of the engine core starts no pool of processes at all and "
        "loads the model once. "
        "The two do not scale alike: a process runs the whole point, its "
        "integration and the python around it, while a thread of the engine "
        "integrates only and the one python process of the run assembles the "
        "result of every point itself, so the more output a point has, the "
        "less the threads gain.",
        "- `max rel. diff.` and `max abs. diff.` are the agreement with "
        "sbmlsim-core at atol 1e-12 and rtol 1e-10: the largest difference of "
        "a column divided by the largest magnitude of that column in the "
        "core, and, for a column which is identically zero in the core, where "
        "a relative difference is undefined, the largest absolute difference. "
        "sbmlsim-core is the reference, COPASI is not bitwise reproducible "
        "across loads of a model. An empty `max abs. diff.` is a model without "
        "a column which is zero in the core. `diff. / bound` is the largest "
        "difference of a column over 2.7e-7 of its largest magnitude plus the "
        "absolute tolerance 1e-12, the criterion of the agreement: an engine "
        "agrees with the core where it is at most 1.",
        "- Another empty cell is a measurement which was not made. The "
        "dashboard sums these phases into its own, see "
        "[What the phases measure](#what-the-phases-measure).",
    ]
    if any(row.note for row in result.rows.values()):
        lines.append(
            "- A `note` is why a row is missing measurements, e.g. a model "
            "the engine refuses or a simulation the engine failed."
        )
    for engine, reason in result.skipped.items():
        lines.append(
            f"- The engine `{engine_label(engine)}` was not measured: {reason}"
        )
    return lines


if __name__ == "__main__":
    # the warnings of the engines, e.g. a setting of roadrunner another engine
    # ignores, and not the messages of every one of the many loads of a model
    log.enable_rich_logging(level=logging.WARNING)
    sys.exit(main())

"""Record the results of pkdb_models which run on libroadrunner, before the switch to the engine core.

Run it in the environment of a checkout of pkdb_models (its venv has
libroadrunner, sbmlsim, pkpdsim and the models; its tests are used):

    cd ~/git/pkdb_models && uv run --no-sync python ~/git/sbmlsim-compare/scripts/record_pkdb_models.py --repository . [--check]

The parts (`--parts`, all without):

- `tests`: the tests of pkdb_models (the default selection, without `slow`)
  with the plugin `recording.capture`: per test its outcome, its calls of
  roadrunner and every value it compares (`tests.json.gz`).
- `tests_slow`: the slow tests which compare values (the machine perfusion and
  the HCTZ model); the runs of every experiment and the starts of every fit
  compare no value and run on the engine core, the assessment of the
  credibility is the part `credibility` (`tests_slow.json.gz`).
- `credibility/<model>`: the credibility assessment of every model which
  declares its contexts of use (`credibility.json` of
  `pkpdsim.cli.credibility_command`, as `tests/models/test_credibility.py`
  writes it) and the simulations of roadrunner of its battery on the grid
  (`credibility/<model>.json.gz`, `--parts credibility` runs all of them).
- `tpm/<script>`: what roadrunner answers the scripts of the tissue models of
  `pkdb_models/tpm` which `tpm/common/simulation.py` drives
  (`tpm/<script>/<piece>.json.gz`, `--parts tpm` runs all of them);
  the `oneStep` chain of `tpm/fat/simulations/iri_droplets_liver.py` is the
  oracle of the stepper of sbmlsim-core (`testdata/stepper` of sbmlsim-core,
  `scripts/stepper_oracle.py`) and not recorded again.
- `parameters`: the tables of `parameters_from_sbml` of the model of every
  model package, the input of its sensitivity analysis (`parameters.json.gz`).
- `equilibration`: the groups of the sensitivity analysis of HCTZ, the one
  model which equilibrates its simulations, equilibrated as the analysis does
  and simulated with roadrunner, with the observables of the analysis
  (`equilibration.json.gz`).

`--check` runs the parts again and compares them with the records: every value
the same double (roadrunner is deterministic on one machine).
"""

from __future__ import annotations

import argparse
import dataclasses
import importlib
import json
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from recording.battery import battery_runs
from recording.common import encode
from recording.store import RECORDS, TEST_RULE, Part, Store
from recording.suite import check_suite, merge_suite, run_suite, split_suite
from recording.trace import merge_trace, split_trace, traced

#: the distributions whose versions a record names
PACKAGES = (
    "pkdb-models",
    "pkpdsim",
    "sbmlsim",
    "sbmlsim-core",
    "libroadrunner",
    "python-copasi",
    "sbmlutils",
    "pkpdutils",
    "numpy",
)

#: the scripts of `pkdb_models.tpm` which `tpm/common/simulation.py` drives, but
#: `fat.simulations.iri_droplets_liver`, the oracle of the stepper
TPM_SCRIPTS = (
    "acetaminophen.simulations.apap_liver_minimal",
    "fat.simulations.droplets_liver",
    "fat.simulations.fat_liver",
    "iri.simulations.iri_liver_core",
    "iri.simulations.simulate_model",
    "spt.simulations.spt_liver_core",
    "spt.simulations.spt_liver_perfusion",
    "spt.simulations.spt_liver_substrate_scan",
    "spt.simulations.spt_liver_zonation_patterns",
    "spt.simulations.tumor.spt_liver_tumor",
    "tumor_growth.simulations.simulate_model",
)

#: the models which declare their contexts of use, the keys of `VERDICTS` of
#: `tests/models/test_credibility.py`
CREDIBILITY_MODELS = (
    "apixaban",
    "creatinine",
    "gdeobdtpa",
    "glimepiride",
    "hctz",
    "inulin",
    "lenvatinib",
    "torasemide",
)

#: the rule of the traces of the tissue models: judged against the tight reference
TPM_RULE = (
    "After the switch the result of the engine core equals the reference of the "
    "core of this trace (`core`) within the native rule of sbmlsim (the same "
    "double where the C library is glibc, 1e-7 relative elsewhere) as long as "
    "sbmlsim-core is unchanged, that is the version of sbmlsim-core in the "
    "provenance of the record is the installed one, and the core runs with the "
    "settings of `core_settings` (maximum_num_steps 1e7 per advance included); "
    "otherwise every value lies within max(2 x the recorded difference of the "
    "core and the tight reference of that value, 2.7e-7 x the largest magnitude "
    "of its quantity, the floor of the value) of the tight reference (`tight`: "
    "the same calls on the engine core at the relative tolerance 1e-12 and the "
    "absolute tolerances scaled by the same factor, `tight_settings`). The "
    "largest magnitude of a quantity is the largest absolute value of its column "
    "over every recorded row of every call of the whole trace in the tight "
    "reference (the rows as recorded, thinned), of a state of a oneStep the "
    "largest absolute value of that state over the trace, and for a scalar "
    "record the magnitude of the value itself (a getValue). The floor of a value "
    "is the absolute tolerance the record ran with: for a column which is a "
    "state (the amount `S` of a species or the variable of a rate rule) its "
    "entry of `per_state` (whose states are `state_ids` of the settings, in the "
    "same order); for a concentration `[S]` the entry of `S` divided by the size "
    "of the compartment of `S` (`species_compartments`) at that row "
    "(`tight_volumes`); for every other column (time, a reaction rate, a "
    "parameter, a rate of change `X'`, an elasticity `uec`) the smallest entry "
    "of `per_state` (the scalar where the settings give a scalar). A call of a "
    "trace without settings of a mirror (every call of the scripts of spt, whose "
    "model the core does not compile) takes as the floor of every column the "
    "scalar `absolute_tolerance` of the settings of the integrator of roadrunner "
    "(`integrator`) the trace recorded last before it. The settings, "
    "`state_ids`, `species_compartments` and `integrator` hold for the calls "
    "after the call which records them until a later call records them anew, "
    "across the pieces of a trace: a piece after `01` inherits the ones its "
    "trace recorded last in the pieces before it, they are not written again. "
    "A call with "
    "`core_error` and without `tight_error` is a known failure of the core at "
    "the recorded settings: a core which still fails after the switch is no "
    "finding (the migration changes the settings or the stepping); a core which "
    "now succeeds lies within max(2.7e-7 x the largest magnitude, the floor) of "
    "the tight reference. A call with `core_error` and `tight_error` (the "
    "scripts of spt, whose model draws with distrib) has no reference of the "
    "core: its values after the switch, where the migration makes them "
    "computable, lie within max(10 x the relative tolerance of the run x the "
    "largest magnitude of the quantity in roadrunner, the floor) of the values "
    "of roadrunner. Both mirrors repeat roadrunner like for like on a stepper of "
    "sbmlsim-core (recording.trace.CoreMirror): a simulate, one continuous run "
    "of CVODE in roadrunner, is one continuous integration over its output "
    "times (`core_mode` continuous), a oneStep one advance (`core_mode` step). "
    "Otherwise the values of roadrunner stay recorded for information: on the "
    "exchange rates of the cell models they carry roadrunner's own error at its "
    "tolerances. A value beyond is a finding, never a new record."
)

#: the most rows of the grid of the battery kept of a simulation of a model
CREDIBILITY_ROWS = 11

#: the slow tests which compare no value, run on the engine core or are a part
SLOW_EXCLUDED = ("test_experiments_run", "test_fits_start", "test_the_assessment")


def _tests_module(repository: Path, name: str) -> Any:
    """Import a module of the tests of pkdb_models (their directory on the path)."""
    tests = str(repository / "tests")
    if tests not in sys.path:
        sys.path.insert(0, tests)
    return importlib.import_module(name)


def credibility(repository: Path, model: str) -> dict[str, Any]:
    """Get the assessment of a model which declares its contexts of use."""
    cli = importlib.import_module("pkpdsim.cli")
    tests = _tests_module(repository, "models.test_credibility")
    if set(tests.VERDICTS) != set(CREDIBILITY_MODELS):
        raise ValueError(f"the declaring models are {sorted(tests.VERDICTS)}")
    obj = tests.declared(model)
    with tempfile.TemporaryDirectory(prefix=f"credibility-{model}-") as tmp:
        path = cli.credibility_command(obj, ["-o", tmp])
        assessment = json.loads((path / "credibility.json").read_text("utf-8"))
    assessment.pop("provenance", None)
    return {
        "verdicts": tests.VERDICTS[model],
        "assessment": assessment,
        "battery": battery_runs(obj, max_rows=CREDIBILITY_ROWS),
    }


def credibility_part(repository: Path, model: str) -> Part:
    """Get the part of the assessment of a model, `credibility/<model>.json.gz`."""
    integrators = (
        "within the agreement of the integrators (docs/benchmarks.md of sbmlsim)"
    )
    return Part(
        name=f"credibility/{model}",
        what=(
            f"the credibility assessment of {model} (credibility.json of "
            "pkpdsim.cli.credibility_command without its provenance, as "
            "tests/models/test_credibility.py writes it, with the PK battery), the "
            "verdicts the test expects and the simulations of roadrunner of the "
            "battery of every build on the grid, thinned to at most 11 rows"
        ),
        guards=(
            "sbmlsim.credibility.battery with the PK battery hook of pkpdsim, "
            "the verification and the verdicts of the model"
        ),
        after=(
            "the assessment on the engine core with cross_simulator retired: the "
            "same verdicts, every other check the same status, its numbers and "
            f"the simulations {integrators}"
        ),
        compute=lambda: credibility(repository, model),
        compressed=True,
    )


def tpm_part(script: str) -> Part:
    """Get the part of a script of the tissue models, `tpm/<script>.json.gz`."""
    return Part(
        name=f"tpm/{script}",
        what=(
            f"the calls of roadrunner of `python -m pkdb_models.tpm.{script}`: every "
            "simulate (its rows thinned) and oneStep with the settings of the "
            "integrator, getValue, steadyState, getReducedJacobian and the inputs "
            "setValue, Integrator.setValue and the resets, in their order, each "
            "repeated like for like on the engine core with the settings of "
            "roadrunner (`core`) and as the tight reference at rtol 1e-12 (`tight`), "
            "with their settings and errors"
        ),
        guards=(
            "pkdb_models/tpm/common/simulation.py and the scripts of the tissue "
            "models on roadrunner (load_model, set_values, load_instances)"
        ),
        after=(
            "the script on the engine core: every value of a call by the rule, "
            "against the tight reference of the same call"
        ),
        compute=lambda: traced(f"pkdb_models.tpm.{script}"),
        compressed=True,
        rule=TPM_RULE,
        split=split_trace,
        merge=merge_trace,
    )


def parameters(repository: Path) -> dict[str, Any]:
    """Get the tables of `parameters_from_sbml` of the model of every package."""
    import libsbml
    from sbmlsim.engine import Engine
    from sbmlsim.model.model_sbml import load_model
    from sbmlsim.sensitivity.parameters import parameters_from_sbml

    packages = _tests_module(repository, "model_packages")
    record: dict[str, Any] = {
        "settings": (
            "roadrunner compiled at O0 (LLJIT), the values after the "
            "initialization, no integration; the core the model as loaded "
            "(load_model(path, Engine.CORE).loaded_value)"
        )
    }
    for model in packages.PACKAGES:
        obj = packages.model_object(model)
        if obj is None or obj.model_path is None:
            continue
        path = Path(obj.model_path)
        sbml = libsbml.readSBMLFromFile(str(path)).getModel()
        only_substance = {
            s.getId() for s in sbml.getListOfSpecies() if s.getHasOnlySubstanceUnits()
        }
        try:
            core: Any = load_model(path, Engine.CORE)
        except Exception as err:
            core = f"{type(err).__name__}: {err}"[:300]
        record[model] = {
            "model": str(path.relative_to(repository)),
            "parameters": [
                {
                    "uid": p.uid,
                    "name": p.name,
                    "value": p.value,
                    "core": _core_value(core, p.uid, only_substance),
                    "unit": p.unit,
                }
                for p in parameters_from_sbml(path)
            ],
        }
        if isinstance(core, str):
            record[model]["core_error"] = core
    return record


def _core_value(core: Any, uid: str, only_substance: set[str]) -> float | None:
    """Get the value of a parameter of `parameters_from_sbml` in the core as loaded."""
    if isinstance(core, str):
        return None
    selection = f"[{uid}]" if uid in only_substance else uid
    try:
        return float(core.loaded_value(selection))
    except Exception:
        return None


def equilibration(repository: Path) -> dict[str, Any]:
    """Get the equilibrated groups of the sensitivity analysis of HCTZ.

    On roadrunner and, as the reference of the core (`core`), on the engine
    core, both with the settings of the project.
    """
    from sbmlsim.model import AbstractModel
    from sbmlsim.simulator import Simulator

    equilibrated_simulation = importlib.import_module(
        "pkpdsim.pbpk.equilibration"
    ).equilibrated_simulation
    hctz = importlib.import_module("pkdb_models.models.hctz")
    analysis = importlib.import_module(
        "pkdb_models.models.hctz.sensitivity.sensitivity_analysis"
    )
    experiment = importlib.import_module(
        "pkdb_models.models.hctz.experiments.base_experiment"
    ).HCTZSimulationExperiment
    model_path = Path(hctz.MODEL.model_path)
    settings = hctz.MODEL.simulator
    record: dict[str, Any] = {
        "model": str(model_path.relative_to(repository)),
        "settings": encode(settings.integrator_settings()),
        "groups": {},
    }
    simulators = {
        engine: Simulator(n_workers=1, engine=engine, **settings.integrator_settings())
        for engine in ("roadrunner", "core")
    }
    models = {
        engine: simulator.load(AbstractModel(source=model_path))
        for engine, simulator in simulators.items()
    }
    timecourses = ["Carm_hctz", *(sid for _, sid, _ in analysis.EXTREMES.values())]
    for group in analysis.SENSITIVITY_GROUPS:
        simulation = equilibrated_simulation(
            group.simulation, model_path, resets=experiment.urine_reset
        )
        entry: dict[str, Any] = {
            "preinit_changes": encode(dict(group.simulation.preinit_changes))
        }
        for engine, simulator in simulators.items():
            try:
                result = _equilibration_run(
                    simulator, models[engine], simulation, timecourses, analysis
                )
            except Exception as err:
                result = {"error": f"{type(err).__name__}: {err}"[:300]}
            if engine == "roadrunner":
                entry.update(result)
            else:
                entry["core"] = result
        record["groups"][group.uid] = entry
    return record


def _equilibration_run(
    simulator: Any, model: Any, simulation: Any, timecourses: list[str], analysis: Any
) -> dict[str, Any]:
    """Get a group of the equilibration of HCTZ simulated by a simulator."""
    ds = simulator.run(model, simulation).ds
    time = ds["time"].values
    rows = _thinned_rows(len(time), EQUILIBRATION_ROWS)
    observed = simulator.run(model, simulation, observables=analysis.OBSERVABLES).ds
    return {
        "start": {str(k): encode(ds[k].values[0]) for k in _timecourses(ds)},
        "end": {str(k): encode(ds[k].values[-1]) for k in _timecourses(ds)},
        "rows": rows,
        "time": encode(time[rows]),
        "timecourses": {sid: encode(ds[sid].values[rows]) for sid in timecourses},
        "observables": {
            str(k): encode(observed[k].values)
            for k in observed.data_vars
            if "time" not in observed[k].dims
        },
    }


#: the most rows of a timecourse of the equilibration
EQUILIBRATION_ROWS = 121


def _thinned_rows(n: int, limit: int) -> list[int]:
    """Get every `stride`-th of `n` rows and the last one, at most `limit` rows."""
    stride = max(1, -(-(n - 1) // (limit - 1)))
    rows = list(range(0, n, stride))
    if rows[-1] != n - 1:
        rows.append(n - 1)
    return rows


def _timecourses(ds: Any) -> list[str]:
    """Get the variables of a result over the time."""
    return [str(k) for k in ds.data_vars if ds[k].dims and ds[k].dims[-1] == "time"]


def main(argv: list[str] | None = None) -> int:
    """Record or check the parts, see the module."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=RECORDS / "pkdb_models")
    parser.add_argument("--parts", nargs="*", default=None)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--slow-workers", type=int, default=3)
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--describe",
        action="store_true",
        help="write the descriptions and rules of the parts into the manifest only",
    )
    parser.add_argument(
        "--select",
        nargs="*",
        default=None,
        help="the paths or ids of the tests the parts of the tests run, all without",
    )
    args = parser.parse_args(argv)
    repository = args.repository.resolve()
    sys.path.insert(0, str(repository))
    integrators = (
        "within the agreement of the integrators (docs/benchmarks.md of sbmlsim)"
    )
    tests_after = (
        f"the same test on the engine core: every recorded actual value {integrators}; "
        "a re-baselined expectation keeps the recorded value as its reference"
    )
    slow = " and ".join(f"not {name}" for name in SLOW_EXCLUDED)
    parts = [
        Part(
            name="tests",
            what=(
                "every test of pkdb_models (the default selection, without slow) "
                "which compares a value or calls libroadrunner: its outcome, its "
                "calls of roadrunner and the values it compares; the ids of the "
                "other tests"
            ),
            guards=(
                "the results of the models on roadrunner which the tests assert: the "
                "tissue models of tpm, the machine perfusion, the panels, the models "
                "and the factories which read values of roadrunner (pkpdsim)"
            ),
            after=tests_after,
            compute=lambda: run_suite(
                repository, args.select or [], workers=args.workers
            ),
            compressed=True,
            compare=check_suite,
            rule=TEST_RULE,
            split=split_suite,
            merge=merge_suite,
        ),
        Part(
            name="tests_slow",
            what=(
                "the slow tests of pkdb_models which compare values (-m slow without "
                f"{', '.join(SLOW_EXCLUDED)}), as the part tests"
            ),
            guards="the machine perfusion and the HCTZ model on roadrunner",
            after=tests_after,
            compute=lambda: run_suite(
                repository,
                ["-m", "slow", "-k", slow, *(args.select or [])],
                workers=args.slow_workers,
            ),
            compressed=True,
            compare=check_suite,
            rule=TEST_RULE,
            split=split_suite,
            merge=merge_suite,
        ),
        *(credibility_part(repository, model) for model in CREDIBILITY_MODELS),
        *(tpm_part(script) for script in TPM_SCRIPTS),
        Part(
            name="parameters",
            what=(
                "the table of parameters_from_sbml of the model of every model "
                "package (its default build), the input of its sensitivity analysis"
            ),
            guards="sbmlsim.sensitivity.parameters.parameters_from_sbml (roadrunner at O0)",
            after=(
                "parameters_from_sbml from the SBML and the references of the core: "
                "the same parameters in the same order, a value of the SBML the same "
                f"double, a value an initial assignment computes {integrators}"
            ),
            compute=lambda: parameters(repository),
            compressed=True,
        ),
        Part(
            name="equilibration",
            what=(
                "the groups of the sensitivity analysis of HCTZ (control and the "
                "stages of renal impairment) equilibrated by "
                "pkpdsim.pbpk.equilibration.equilibrated_simulation with the urine "
                "reset of the experiments and simulated with roadrunner: every "
                "variable at the start (the equilibrated state) and at the end, the "
                "plasma concentration and the selections of the extremes on a "
                "thinned grid, and the observables of the analysis (the PK "
                "parameters and the extremes) at the nominal values"
            ),
            guards=(
                "the drug-free equilibration of pkpdsim (the steady state of the "
                "presimulation, the growing states on roadrunner)"
            ),
            after=f"the same groups on the engine core: every value {integrators}",
            compute=lambda: equilibration(repository),
            compressed=True,
        ),
    ]
    if args.parts:
        parts = [
            p
            for p in parts
            if p.name in args.parts or p.name.split("/")[0] in args.parts
        ]
    parts = [
        dataclasses.replace(part, compute=_restoring(repository, part.compute))
        for part in parts
    ]
    store = Store("pkdb_models", repository, PACKAGES, out=args.out)
    if args.describe:
        return store.describe(parts)
    return store.run(parts, check=args.check)


def _restoring(repository: Path, compute: Callable[[], Any]) -> Callable[[], Any]:
    """Run a part and restore the files of the checkout it rewrote.

    The scripts of the tissue models write their figures and tables into the
    checkout (e.g. `tpm/iri/models/output/iri_liver.tsv`); the tracked files a
    part changed are checked out again before its record is written, so the
    commit of the provenance is the clean commit of the checkout.
    """

    def run() -> Any:
        data = compute()
        changed = subprocess.run(
            ["git", "-C", str(repository), "diff", "--name-only"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.split()
        if changed:
            print(f"[pkdb_models] restore {len(changed)} files the part rewrote")
            subprocess.run(
                ["git", "-C", str(repository), "checkout", "--", *changed], check=True
            )
        return data

    return run


if __name__ == "__main__":
    sys.exit(main())

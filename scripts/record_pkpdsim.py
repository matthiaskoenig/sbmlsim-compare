"""Record the results of pkpdsim which run on libroadrunner, before the switch to the engine core.

Run it in the environment of a checkout of pkpdsim (its venv has libroadrunner,
sbmlsim and pkpdsim; the tests and the toy packages of the checkout are used):

    cd ~/git/pkpdsim && uv run --no-sync python ~/git/sbmlsim-compare/scripts/record_pkpdsim.py --repository . [--check]

The parts (`--parts`, all without):

- `tests`: the tests of pkpdsim (every test, `slow` included) with the plugin
  `recording.capture`: per test its outcome, its calls of roadrunner and
  every value it compares (`tests.json.gz`).
- `battery`: the battery of sbmlsim with the battery hook of pkpdsim
  (`pkpdsim.credibility.PK_BATTERY`) on the sound drug model of the tests of
  the battery, the toy model and the toy credibility package, with the
  simulations of roadrunner on the grid of the battery (`battery.json.gz`).
- `equilibration`: the builds of `tests/pbpk/test_equilibration.py`, their
  accumulating, growing and drug-free zero states and their equilibrated state
  with roadrunner and the core (`equilibration.json.gz`).
- `sensitivity`: the tables of the sensitivity runner of the toy model per sex
  (`tests/pkpdsim_sexes`, a local analysis and a Latin hypercube of 8 points),
  whose parameters `parameters_from_sbml` reads with roadrunner
  (`sensitivity.json`).

`--check` runs the parts again and compares them with the records: every value
the same double (roadrunner is deterministic on one machine).
"""

from __future__ import annotations

import argparse
import dataclasses
import importlib
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from recording.battery import battery_record
from recording.store import RECORDS, TEST_RULE, Part, Store
from recording.suite import check_suite, merge_suite, run_suite, split_suite

#: the distributions whose versions a record names
PACKAGES = (
    "pkpdsim",
    "sbmlsim",
    "sbmlsim-core",
    "libroadrunner",
    "python-copasi",
    "sbmlutils",
    "pkpdutils",
    "numpy",
)


def tests_part(repository: Path, workers: int, select: list[str] | None) -> Part:
    """Get the part of the tests of pkpdsim."""
    return Part(
        name="tests",
        what=(
            "every test of pkpdsim which compares a value or calls libroadrunner: "
            "its outcome, its calls of roadrunner and the values it compares "
            "(pytest.approx, the comparisons of numpy, math.isclose), the actual "
            "and the expected value and the tolerances; the ids of the other tests"
        ),
        guards=(
            "the results of pkpdsim on roadrunner: load_roadrunner, the flat models "
            "of the library (flat_model.loaded_model), the kidney validity, the "
            "individual values, the stationary initial values, the regional "
            "absorption, the timecourses of pkpdsim.timecourse, the zonation and "
            "the machine perfusion, the battery hook"
        ),
        after=(
            "the same test on the engine core: every recorded actual value within "
            "the agreement of the integrators (docs/benchmarks.md of sbmlsim); a "
            "re-baselined expectation keeps the recorded value as its reference"
        ),
        compute=lambda: run_suite(repository, select or ["tests"], workers=workers),
        compressed=True,
        compare=check_suite,
        rule=TEST_RULE,
        split=split_suite,
        merge=merge_suite,
    )


def _toy_models(repository: Path) -> None:
    """Create the SBML of the toy packages, as `tests/conftest.py` does."""
    tests = repository / "tests"
    if str(tests) not in sys.path:
        sys.path.insert(0, str(tests))
    credibility = importlib.import_module("pkpdsim_credibility")
    toy = importlib.import_module("pkpdsim_toy")
    sexes = importlib.import_module("pkpdsim_sexes")
    importlib.import_module("pkpdsim_toy.factory").create_toy_models(
        toy.MODEL_BASE_PATH
    )
    importlib.import_module("pkpdsim_toy.factory").create_toy_models(
        credibility.MODEL_BASE_PATH
    )
    importlib.import_module("pkpdsim_sexes.factory").create_sexes_models(
        sexes.MODEL_BASE_PATH
    )


def battery(repository: Path) -> dict[str, Any]:
    """Get the batteries of the drug model, the toy and the toy credibility package."""
    _toy_models(repository)
    tests = importlib.import_module("test_credibility_battery")
    toy = importlib.import_module("pkpdsim_toy").MODEL
    credibility = importlib.import_module("pkpdsim_credibility").MODEL
    with tempfile.TemporaryDirectory(prefix="drug-") as tmp:
        drug = tests._model(Path(tmp))
        records = {"drug": battery_record(drug, rebuild=False)}
    records["toy"] = battery_record(toy, rebuild=False)
    records["credibility"] = battery_record(credibility)
    return records


def sensitivity(repository: Path) -> dict[str, Any]:
    """Get the tables of the sensitivity runner of the toy model per sex."""
    import pandas as pd
    from recording.common import encode
    from sbmlsim.engine import Engine
    from sbmlsim.model.model_sbml import load_model

    _toy_models(repository)
    sexes = importlib.import_module("pkpdsim_sexes")
    runner = importlib.import_module("pkpdsim_sexes.sensitivity").SENSITIVITY
    tables: dict[str, Any] = {
        "settings": encode(
            {
                "parameters": "parameters_from_sbml: roadrunner at O0, the values "
                "after the initialization",
                "simulator": sexes.MODEL.simulator.integrator_settings(),
                "engine": str(sexes.MODEL.simulator.engine),
            }
        ),
        "core": {},
    }
    for variant, path in sexes.MODEL.variants.items():
        core = load_model(Path(path), Engine.CORE)
        tables["core"][str(variant)] = {
            uid: _loaded(core, uid) for uid in ("A0", "Vc", "k")
        }
    with tempfile.TemporaryDirectory(prefix="sensitivity-") as tmp:
        out = Path(tmp) / "sensitivity"
        model = sexes.MODEL.replace(
            sensitivities={"decay": dataclasses.replace(runner, out=out)}
        )
        model.sensitivity("decay").run(["local", "sampling"], workers=1)
        for path in sorted(out.rglob("*.tsv")):
            frame = pd.read_csv(path, sep="\t")
            tables[str(path.relative_to(out))] = {
                "columns": [str(c) for c in frame.columns],
                "rows": encode(frame.to_numpy().tolist()),
            }
    return tables


def _loaded(model: Any, selection: str) -> float | None:
    """Get the value of a selection of a model as loaded, `None` without one."""
    try:
        return float(model.loaded_value(selection))
    except Exception:
        return None


#: the condition of the homeostasis of the tests of the equilibration
CONDITION = {"HOMEO__f": 0.5}


def equilibration(repository: Path) -> dict[str, Any]:
    """Get the equilibration of the builds of `tests/pbpk/test_equilibration.py`.

    The builds of its fixture `builds` (a homeostasis, the homeostasis with an
    accumulating sink, male and female, an oscillator without a steady state
    and the endogenous reference), built again into a temporary directory:
    per build the accumulating states, the growing states in the condition,
    the drug-free zeros and the equilibrated simulation of a dose in the
    condition (`_dosed` of the tests, the sink reset), simulated with
    roadrunner and, as the reference of the core, with the engine core: every
    variable at the start (the equilibrated state) and at the end.
    """
    from recording.common import encode
    from sbmlsim.model import AbstractModel
    from sbmlsim.simulation import Simulation, SteadyState
    from sbmlsim.simulator import Simulator

    tests = str(repository / "tests")
    if tests not in sys.path:
        sys.path.insert(0, tests)
    module = importlib.import_module("pbpk.test_equilibration")
    conftest = importlib.import_module("pbpk.conftest")
    pbpk = importlib.import_module("pkpdsim.pbpk")
    eq = importlib.import_module("pkpdsim.pbpk.equilibration")
    absolute, relative, max_time = eq.EQUILIBRATION_TOLERANCES
    steady = SteadyState(
        absolute_tolerance=absolute, relative_tolerance=relative, max_time=max_time
    )
    simulators = {
        "roadrunner": Simulator(
            n_workers=1,
            engine="roadrunner",
            absolute_tolerance=1e-10,
            relative_tolerance=1e-10,
        ),
        "core": Simulator(
            n_workers=1,
            engine="core",
            absolute_tolerance=1e-10,
            relative_tolerance=1e-10,
        ),
    }
    record: dict[str, Any] = {
        "settings": encode(
            {
                "steady_state": {
                    "absolute_tolerance": absolute,
                    "relative_tolerance": relative,
                    "max_time": max_time,
                },
                "simulators": {k: v.integrator_settings for k, v in simulators.items()},
                "condition": CONDITION,
                "dose": "IVDOSE_drg 10 mg before the initialization (`_dosed`)",
            }
        ),
        "builds": {},
    }
    with tempfile.TemporaryDirectory(prefix="equilibration-") as tmp:
        out = Path(tmp)
        homeostasis, oscillator = module.homeostasis, module.oscillator
        definitions = {
            "homeostasis": conftest.definition(
                sid="homeostasis", pd=[homeostasis(sink=False)]
            ),
            "sink": conftest.definition(sid="sink", pd=[homeostasis(sink=True)]),
            "sink_female": conftest.definition(
                sid="sink_female", sex=pbpk.Sex.FEMALE, pd=[homeostasis(sink=True)]
            ),
            "oscillator": conftest.definition(sid="oscillator", pd=[oscillator()]),
            "endogenous": dataclasses.replace(
                conftest.endogenous_reference_definition(),
                deltas=(pbpk.ids.arm("end"),),
            ),
        }
        for name, definition in definitions.items():
            path = Path(pbpk.build(definition, out).flat_path)
            homeo = name != "endogenous"
            condition = dict(CONDITION) if homeo and name != "oscillator" else {}
            entry: dict[str, Any] = {
                "accumulating": list(eq.accumulating_states(path.read_text("utf-8"))),
                "drug_free_zeros": list(eq.drug_free_zeros(path)),
            }
            try:
                entry["growing"] = list(eq.growing_states(path, condition, steady))
            except Exception as err:
                entry["growing_error"] = f"{type(err).__name__}: {err}"[:300]
            simulation = (
                module._dosed()
                if condition
                else Simulation(end=600, preinit_changes=dict(condition))
            )
            resets = {"HOMEO__V": 0.0} if name.startswith("sink") else None
            try:
                equilibrated = eq.equilibrated_simulation(
                    simulation, path, resets=resets
                )
            except Exception as err:
                entry["equilibration_error"] = f"{type(err).__name__}: {err}"[:300]
                record["builds"][name] = entry
                continue
            for engine, simulator in simulators.items():
                try:
                    model = simulator.load(AbstractModel(source=path))
                    ds = simulator.run(model, equilibrated).ds
                    names = [
                        str(k)
                        for k in ds.data_vars
                        if ds[k].dims and ds[k].dims[-1] in ("time", "_point")
                    ]
                    result = {
                        "start": {k: encode(ds[k].values[..., 0]) for k in names},
                        "end": {k: encode(ds[k].values[..., -1]) for k in names},
                    }
                except Exception as err:
                    result = {"error": f"{type(err).__name__}: {err}"[:300]}
                entry[engine] = result
            record["builds"][name] = entry
    return record


def main(argv: list[str] | None = None) -> int:
    """Record or check the parts, see the module."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=RECORDS / "pkpdsim")
    parser.add_argument("--parts", nargs="*", default=None)
    parser.add_argument("--workers", type=int, default=8)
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
    parts = [
        tests_part(repository, args.workers, args.select),
        Part(
            name="battery",
            what=(
                "the credibility battery with the PK battery hook of pkpdsim on the "
                "sound drug model of tests/test_credibility_battery.py, the toy "
                "model and the toy credibility package: every check with its "
                "numbers, the sections of the hook (the fates of the doses) and per "
                "build the simulations of roadrunner on the grid of the battery"
            ),
            guards=(
                "pkpdsim.credibility.battery (PK_BATTERY) on "
                "sbmlsim.credibility.battery, whose simulations run on roadrunner"
            ),
            after=(
                "the battery on the engine core, cross_simulator retired: the status "
                "of every other check the same, its largest deviation and every "
                "simulation within the agreement of the integrators"
            ),
            compute=lambda: battery(repository),
            compressed=True,
        ),
        Part(
            name="sensitivity",
            what=(
                "the TSV tables of the sensitivity runner of tests/pkpdsim_sexes "
                "(the parameter table, the local analysis and the Latin hypercube "
                "of 8 points per sex)"
            ),
            guards=(
                "sbmlsim.sensitivity.parameters.parameters_from_sbml (the values of "
                "roadrunner at O0) and the runner of the PK observables of pkpdsim"
            ),
            after=(
                "the same runner after the switch: the parameter values the same "
                "doubles where no rule computes them, else within the agreement of "
                "the integrators, every index and sample within it"
            ),
            compute=lambda: sensitivity(repository),
        ),
        Part(
            name="equilibration",
            what=(
                "the builds of tests/pbpk/test_equilibration.py (homeostasis, with "
                "a sink male and female, an oscillator, the endogenous reference): "
                "the accumulating and the growing states, the drug-free zeros and "
                "the equilibrated simulation of a dose in the condition, every "
                "variable at the start and at the end, with roadrunner and the core"
            ),
            guards=(
                "pkpdsim.pbpk.equilibration (the growing states on roadrunner, "
                "flat_model.loaded_model, the steady state of the presimulation)"
            ),
            after=(
                "the equilibration on the engine core: the same accumulating, "
                "growing and zero states, the same errors, every value by the rule"
            ),
            compute=lambda: equilibration(repository),
            compressed=True,
        ),
    ]
    if args.parts:
        parts = [p for p in parts if p.name in args.parts]
    store = Store("pkpdsim", repository, PACKAGES, out=args.out)
    if args.describe:
        return store.describe(parts)
    return store.run(parts, check=args.check)


if __name__ == "__main__":
    sys.exit(main())

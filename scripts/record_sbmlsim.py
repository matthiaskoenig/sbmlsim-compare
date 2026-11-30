"""Record the results of sbmlsim which run on libroadrunner, before the switch to the engine core.

Run it in the environment of a checkout of sbmlsim 0.59.0, the last release
with libroadrunner (its tests, test packages and examples are used):

    cd ~/git/sbmlsim && uv run --no-sync python ~/git/sbmlsim-compare/scripts/record_sbmlsim.py --repository . [--check]

The parts (`--parts`, all without):

- `tests`: the tests of sbmlsim (the default selection of `pyproject.toml`) with
  the plugin `recording.capture`: per test its outcome, its calls of
  roadrunner and every value it compares (`tests.json.gz`).
- `battery`: the credibility battery of the toy credibility package (with its
  adopted fit, fitted as `tests/credibility/conftest.py` fits it) and of the
  toy project, every check with its numbers (`cross_simulator` as it ran) and
  the simulations of roadrunner on the grid of the battery (`battery.json`).
- `scales`: `typical_scales` of the packaged models (the simulations of
  `scripts/engine_benchmark.py` in the steps of the integrator) and of the
  test model of `tests/simulator/test_scales.py`, with a simulator of
  roadrunner and one of the default engine (`scales.json`).
- `parameters`: the tables of `parameters_from_sbml` of the packaged models and
  of the variants of the toy project (`parameters.json`).
- `models`: what `load_model(..., Engine.ROADRUNNER)` and
  `Project.load_roadrunner` give: the values as loaded, the states, the default
  selections and the absolute tolerances of the states (`models.json`).
- `panels`: the settings and the absolute tolerances of every model of the
  panel bundles of the HCTZ panel examples (`sbmlsim.serve.export`, read from
  roadrunner, `panels.json`).
- `verify`: the dump of `python -m sbmlsim.run verify dump` of the toy project
  and the toy credibility package on roadrunner (`verify.json`).

`--check` runs the parts again and compares them with the records: every value
the same double (roadrunner is deterministic on one machine).
"""

from __future__ import annotations

import argparse
import importlib
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from recording.battery import battery_record
from recording.common import encode
from recording.store import RECORDS, Part, Store
from recording.suite import check_suite, merge_suite, run_suite, split_suite

#: the distributions whose versions a record names
PACKAGES = (
    "sbmlsim",
    "sbmlsim-core",
    "libroadrunner",
    "python-copasi",
    "sbmlutils",
    "numpy",
)

#: the fit of the toy credibility package, as `tests/credibility/conftest.py` fits it
CREDIBILITY_FIT = {
    "project": "tests.credibility_toy:PROJECT",
    "subset": "DECAY",
    "repeats": 1,
    "seed": 1,
    "identifiability": True,
    "profile": {"max_points": 5},
    "fisher": False,
    "report": True,
    "mapping_figures": False,
    "adopt": True,
}

#: the simulations of the packaged models of `scripts/engine_benchmark.py`, in
#: the steps of the integrator: end and the changes before the initialization
PACKAGED = {
    "repressilator": ("REPRESSILATOR_SBML", 100.0, {}),
    "demo": ("DEMO_SBML", 100.0, {}),
    "midazolam": ("MIDAZOLAM_SBML", 24 * 60.0, {"PODOSE_mid": 10.0}),
    "hctz": ("HCTZ_SBML", 24 * 60.0, {"PODOSE_hctz": 25.0}),
}


def _module(name: str) -> Any:
    """Import a module of the checkout of sbmlsim (its tests and examples)."""
    return importlib.import_module(name)


def _models(repository: Path) -> dict[str, Path]:
    """Get the packaged models and the variants of the toy project by a name."""
    from sbmlsim import resources

    models = {
        name: Path(getattr(resources, attr)) for name, (attr, _, _) in PACKAGED.items()
    }
    toy = _module("tests.project_toy").PROJECT
    for variant, path in toy.variants.items():
        models[f"toy/{variant}"] = Path(path)
    return models


def battery(repository: Path) -> dict[str, Any]:
    """Get the batteries of the toy credibility package and of the toy project."""
    from sbmlsim import run

    credibility = _module("tests.credibility_toy").PROJECT
    toy = _module("tests.project_toy").PROJECT
    with tempfile.TemporaryDirectory(prefix="credibility-") as tmp:
        out = Path(tmp) / "out"
        run.execute("fit", CREDIBILITY_FIT, out, workers=1)
        project = credibility.replace(
            fits_dir=out / "fits", adopted=out / "adopted.json"
        )
        records = {"credibility_toy": battery_record(project)}
    records["project_toy"] = battery_record(toy)
    return records


def scales(repository: Path) -> dict[str, Any]:
    """Get the typical scales of the packaged models and of the test model."""
    import numpy as np
    from sbmlsim import resources
    from sbmlsim.model import AbstractModel
    from sbmlsim.simulation import Change, Dimension, Scan, Simulation
    from sbmlsim.simulator import Simulator
    from sbmlsim.simulator.scales import typical_scales

    simulators: dict[str, Callable[[], Simulator]] = {
        "roadrunner": lambda: Simulator(n_workers=1, engine="roadrunner"),
        "default": lambda: Simulator(n_workers=1),
    }
    record: dict[str, Any] = {}
    for name, (attr, end, preinit) in PACKAGED.items():
        model = AbstractModel(source=Path(getattr(resources, attr)))
        simulation = Simulation(end=end, preinit_changes=dict(preinit))
        record[name] = {
            "simulation": {"end": end, "preinit_changes": preinit},
            "scales": {
                label: typical_scales(make(), model, simulation)
                for label, make in simulators.items()
            },
        }
    tests = _module("tests.simulator.test_scales")
    drug = AbstractModel(source=_module("tests.simulator.models").sbml(tests.DRUG))
    dose = Simulation(end=5, changes=[Change(0, {"[drug]": 1e-6})])
    scan = Scan(dose, [Dimension("d", values={"[drug]": np.array([1e-6, 3e-6])}, at=0)])
    cases = {
        "dose": [dose],
        "dose_and_scan": [dose, scan],
        "no_dose": [Simulation(end=5)],
    }
    record["test_scales.DRUG"] = {
        "simulation": "tests/simulator/test_scales.py: the dose, the dose and its scan, no dose",
        "scales": {
            label: {
                case: typical_scales(make(), drug, sims) for case, sims in cases.items()
            }
            for label, make in simulators.items()
        },
    }
    return record


def parameters(repository: Path) -> dict[str, Any]:
    """Get the tables of `parameters_from_sbml` of the packaged and the toy models."""
    from sbmlsim.sensitivity.parameters import parameters_from_sbml

    record: dict[str, Any] = {}
    for name, path in _models(repository).items():
        tables = {
            "default": parameters_from_sbml(path),
            "every": parameters_from_sbml(path, exclude_na=False, exclude_zero=False),
            "without_derived": parameters_from_sbml(path, exclude_derived=True),
        }
        record[name] = {
            options: [
                {"uid": p.uid, "name": p.name, "value": p.value, "unit": p.unit}
                for p in table
            ]
            for options, table in tables.items()
        }
    return record


def models(repository: Path) -> dict[str, Any]:
    """Get the values as loaded, the states, the selections and the tolerances on roadrunner."""
    from sbmlsim.engine import Engine
    from sbmlsim.model.model_sbml import load_model
    from sbmlsim.simulator import Simulator

    record: dict[str, Any] = {}
    for name, path in _models(repository).items():
        model = load_model(path, Engine.ROADRUNNER)
        symbols = model.symbols
        values: dict[str, float] = {}
        for sid in sorted(symbols.parameters | symbols.compartments):
            values[sid] = model.loaded_value(sid)
        for sid in sorted(symbols.species):
            values[sid] = model.loaded_value(sid)
            values[f"[{sid}]"] = model.loaded_value(f"[{sid}]")
        loaded: Any = Simulator(n_workers=1, engine="roadrunner").load(path)
        tolerances = loaded.tolerances()
        record[name] = {
            "values": encode(values),
            "state_ids": list(model.state_ids()),
            "default_selections": sorted(model.default_selections()),
            "tolerances": {
                str(row["sid"]): encode(row["absolute_tolerance"])
                for _, row in tolerances.iterrows()
            },
        }
    toy = _module("tests.project_toy").PROJECT
    loaded: dict[str, Any] = {}
    for variant in toy.variants:
        r = toy.load_roadrunner(variant)
        ids = [*r.model.getGlobalParameterIds(), *r.model.getFloatingSpeciesIds()]
        loaded[str(variant)] = {sid: float(r.getValue(sid)) for sid in ids}
    record["Project.load_roadrunner toy"] = loaded
    return record


def panels(repository: Path) -> dict[str, Any]:
    """Get the settings and tolerances of the models of the panel bundles."""
    from sbmlsim.serve.export import build_bundle
    from sbmlsim.serve.runner import ModelRegistry

    projects = {
        "hctz": "examples.panels.hctz:PROJECT",
        "hctz_variants": "examples.panels.hctz_variants:PROJECT_VARIANTS",
    }
    record: dict[str, Any] = {}
    for name, reference in projects.items():
        registry = ModelRegistry.of({"hctz": reference})
        bundle = build_bundle(registry, "hctz", stamped=False)
        record[name] = {
            key: {
                "variant": model["variant"],
                "settings": encode(model["settings"]),
                "absolute_tolerances": encode(model["absolute_tolerances"]),
            }
            for key, model in bundle.content["models"].items()
        }
    return record


def verify(repository: Path) -> dict[str, Any]:
    """Get the dumps of `verify dump` of the toy packages on roadrunner."""
    from sbmlsim.verify.dump import load

    record: dict[str, Any] = {}
    for name in ("project_toy", "credibility_toy"):
        with tempfile.TemporaryDirectory(prefix="verify-") as tmp:
            out = Path(tmp) / "dump.pkl"
            command = [
                sys.executable,
                "-m",
                "sbmlsim.run",
                "verify",
                "dump",
                "--project",
                f"tests.{name}:PROJECT",
                "--root",
                str(repository),
                "--engine",
                "roadrunner",
                "--out",
                str(out),
            ]
            subprocess.run(command, cwd=repository, check=True)
            dump = load(str(out))
        record[name] = {
            "order": dump["order"],
            "errors": sorted(dump["errors"]),
            "simulator": dump.get("simulator"),
            "results": {
                "|".join(key): {"dims": list(dims), "values": encode(values)}
                for key, (dims, values) in sorted(dump["results"].items())
            },
            "ranges": encode(dump["ranges"]),
        }
    return record


def main(argv: list[str] | None = None) -> int:
    """Record or check the parts, see the module."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=RECORDS / "sbmlsim")
    parser.add_argument("--parts", nargs="*", default=None)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--check", action="store_true")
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
    parts = [
        Part(
            name="tests",
            what=(
                "every test of sbmlsim (the default selection) which compares a "
                "value or calls libroadrunner: its outcome, its calls of roadrunner "
                "and the values it compares (pytest.approx, the comparisons of "
                "numpy, math.isclose); the ids of the other tests"
            ),
            guards=(
                "every result of sbmlsim on roadrunner which a test asserts: the "
                "helpers which load roadrunner (load_roadrunner, parameters_from_sbml, "
                "the battery, typical_scales, the panel export) and the tests of the "
                "engine roadrunner itself, which move to sbmlsim-compare"
            ),
            after=(
                "a test which stays in sbmlsim on the engine core: every recorded "
                f"actual value {integrators}; a re-baselined expectation keeps the "
                "recorded value as its reference"
            ),
            compute=lambda: run_suite(
                repository, args.select or [], workers=args.workers
            ),
            compressed=True,
            compare=check_suite,
            split=split_suite,
            merge=merge_suite,
        ),
        Part(
            name="battery",
            what=(
                "the credibility battery of tests/credibility_toy (with its adopted "
                "fit) and of tests/project_toy: every check with its numbers, "
                "cross_simulator as it ran, the sections of the hook, and per variant "
                "the simulations of roadrunner at O0 on the grid of the battery"
            ),
            guards="sbmlsim.credibility.battery (run_battery, BatteryRun on roadrunner)",
            after=(
                "the battery on the engine core with cross_simulator retired: the "
                "status of every other check the same, its largest deviation and "
                f"every simulation {integrators}"
            ),
            compute=lambda: battery(repository),
        ),
        Part(
            name="scales",
            what=(
                "typical_scales of the packaged models (the simulations of "
                "scripts/engine_benchmark.py in the steps of the integrator) and of "
                "the test model of tests/simulator/test_scales.py, with a simulator "
                "of roadrunner and one of the default engine (the states of roadrunner)"
            ),
            guards="sbmlsim.simulator.scales.typical_scales (the states of roadrunner)",
            after=f"typical_scales on the engine core: the same states, every scale {integrators}",
            compute=lambda: scales(repository),
        ),
        Part(
            name="parameters",
            what=(
                "the tables of parameters_from_sbml (default, every parameter, "
                "without the derived ones) of the packaged models and the variants "
                "of the toy project"
            ),
            guards="sbmlsim.sensitivity.parameters.parameters_from_sbml (roadrunner at O0)",
            after=(
                "parameters_from_sbml from the SBML and the references of the core: "
                "the same parameters in the same order, a value of the SBML the same "
                f"double, a value an initial assignment computes {integrators}"
            ),
            compute=lambda: parameters(repository),
        ),
        Part(
            name="models",
            what=(
                "load_model(path, Engine.ROADRUNNER) of the packaged models and the "
                "toy variants: the values as loaded of every parameter, compartment "
                "and species (amount and concentration), the states, the default "
                "selections and the absolute tolerances of the states with the "
                "default settings; the global parameters and species of "
                "Project.load_roadrunner of the toy variants"
            ),
            guards=(
                "sbmlsim.model.model_sbml.load_model of roadrunner, "
                "RoadrunnerSBMLModel.tolerances and Project.load_roadrunner"
            ),
            after=(
                "load_model and Project.load_model on the engine core: the values as "
                "loaded the same doubles where the SBML states them, an initial "
                f"assignment {integrators}; the tolerances of the core per state "
                "the same doubles"
            ),
            compute=lambda: models(repository),
        ),
        Part(
            name="panels",
            what=(
                "the settings of the integrator and the absolute tolerance of every "
                "state of every model of the panel bundles of examples/panels/hctz.py "
                "and examples/panels/hctz_variants.py (build_bundle)"
            ),
            guards="sbmlsim.serve.export (the tolerances of RoadrunnerSBMLModel.tolerances)",
            after=(
                "the bundle with the tolerances of the core: the same states and the "
                "same doubles"
            ),
            compute=lambda: panels(repository),
        ),
        Part(
            name="verify",
            what=(
                "the dumps of `python -m sbmlsim.run verify dump --engine roadrunner` "
                "of tests/project_toy and tests/credibility_toy: the results of every "
                "task in the steps of the integrator and the ranges of the mappings"
            ),
            guards="sbmlsim.verify (dump) with the engine roadrunner",
            after=(
                "a dump on the engine core compared with this one as `verify compare` "
                f"compares two dumps, every result {integrators}"
            ),
            compute=lambda: verify(repository),
        ),
    ]
    if args.parts:
        parts = [p for p in parts if p.name in args.parts]
    store = Store("sbmlsim", repository, PACKAGES, out=args.out)
    return store.run(parts, check=args.check)


if __name__ == "__main__":
    sys.exit(main())

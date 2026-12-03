"""The current results of the records which sbmlsim-compare computes itself.

The same computation as the record, on the engine core of the installed
sbmlsim, in the format of the record (`{"provenance": ..., "data": ...}`):

| package | record | computation | inputs |
| --- | --- | --- | --- |
| sbmlsim | `battery.json` | the credibility battery of `tests/credibility_toy` (its fit adopted as `tests/credibility/conftest.py` fits it) and of `tests/project_toy`, the simulations of every case on the grid at the recorded rows | the toy packages of the source of the installed sbmlsim |
| sbmlsim | `parameters.json` | `parameters_from_sbml` of the packaged models and the toy variants, by default, of every parameter and without the derived ones | the same |
| sbmlsim | `models.json` | `load_model` of the packaged models and the toy variants (values as loaded, states, default selections) and the absolute tolerance of every state of a `Simulator` | the same |
| sbmlsim | `panels.json` | the absolute tolerance of every state of every model of the panel bundles of `examples/panels` (`build_bundle`) | the examples of the source of the installed sbmlsim |
| sbmlsim | `verify.json` | `python -m sbmlsim.run verify dump` of the toy packages | the toy packages |
| sbmlsim | `scales.json` | `typical_scales` of the packaged models in the simulations of the record and of the test model of `tests/simulator/test_scales.py` with a simulator of the core | the same |
| pkdb_models | `parameters.json.gz` | `parameters_from_sbml` of the model of every model package | the model files of the record at the commit of pkdb_models it names |

The value of the core now stands where the record has its reference of the
core (`core`); a result which the record has without one (the status of a
check, its largest deviation) stands in its own place, see
`results`. The toy packages of sbmlsim are the `tests` of its source at the
commit of the installed sbmlsim (`SBMLSIM_COMPARE_SBMLSIM` a checkout
instead), downloaded once into the cache; a computation with them runs in a
process of its own in that source, since its package `tests` is not the one
of this repository. pkdb_models is read from a sparse clone at the commit of
the record (`pkdb_models_files`), with the credentials of git of the person
who produces the record, since the repository of pkdb_models is not public;
the corpus of the complex models reads no clone of it.

`python -m sbmlsim_compare.records.produce <package> <record> --out FILE
[--repository DIR]` is the process of one computation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare.records import Manifest
from sbmlsim_compare.records.recipes import (
    CREDIBILITY_FIT,
    DRUG_CASES,
    DRUG_DESCRIPTION,
    PACKAGED,
)

#: the environment variable of a checkout of sbmlsim instead of its source in the cache
SBMLSIM_VARIABLE: Final = "SBMLSIM_COMPARE_SBMLSIM"

#: the repository of sbmlsim
SBMLSIM_REPOSITORY: Final = "https://github.com/matthiaskoenig/sbmlsim"

#: the parts of the source of sbmlsim the computations read
SBMLSIM_SOURCE: Final = (
    "tests/__init__.py",
    "tests/credibility_toy",
    "tests/project_toy",
    "tests/simulator/__init__.py",
    "tests/simulator/models.py",
    "tests/simulator/test_scales.py",
    "examples/__init__.py",
    "examples/hctz_fitting",
    "examples/panels",
)

#: the panel bundles of the record of the panels, the projects of the examples
PANEL_PROJECTS: Final = {
    "hctz": "examples.panels.hctz:PROJECT",
    "hctz_variants": "examples.panels.hctz_variants:PROJECT_VARIANTS",
}

#: the distributions whose versions a current result names
PACKAGES: Final = (
    "sbmlsim",
    "sbmlsim-core",
    "sbmlsim-compare",
    "libroadrunner",
    "sbmlutils",
    "numpy",
)


def encode(value: Any) -> Any:
    """Get a value as the JSON data of a record, the numbers as doubles."""
    if value is None or isinstance(value, bool | str):
        return value
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, int | np.integer):
        return int(value)
    if isinstance(value, float | np.floating):
        return float(value)
    if isinstance(value, np.ndarray):
        if value.dtype.kind in "biuf":
            return {"__ndarray__": value.tolist(), "dtype": str(value.dtype)}
        return {"__ndarray__": encode(value.tolist()), "dtype": str(value.dtype)}
    if hasattr(value, "magnitude") and hasattr(value, "units"):
        return {"magnitude": encode(value.magnitude), "unit": str(value.units)}
    if isinstance(value, Mapping):
        return {str(k): encode(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [encode(v) for v in value]
    if isinstance(value, set | frozenset):
        return [encode(v) for v in sorted(value, key=repr)]
    if isinstance(value, Path):
        return str(value)
    return {"__repr__": repr(value)}


def provenance(package: str, part: str, **fields: Any) -> dict[str, Any]:
    """Get the provenance of a current result: the computation and the versions."""
    from sbmlsim_compare.measurement import exact_version, version_of

    versions = {name: version_of(name) or "missing" for name in PACKAGES}
    versions["sbmlsim (exact)"] = exact_version("sbmlsim") or "missing"
    versions["python"] = platform.python_version()
    versions["platform"] = platform.platform()
    return {
        "package": package,
        "part": part,
        "producer": "sbmlsim_compare.records.produce",
        "versions": versions,
        **fields,
    }


# -- the sources --------------------------------------------------------------


def sbmlsim_source() -> Path:
    """Get the source of the installed sbmlsim with its toy packages, downloaded once."""
    if os.environ.get(SBMLSIM_VARIABLE):
        return Path(os.environ[SBMLSIM_VARIABLE])
    from sbmlsim_compare.corpora import cache
    from sbmlsim_compare.measurement import source_of, version_of

    source = source_of("sbmlsim") or {}
    revision = source.get("commit") or version_of("sbmlsim")
    if not revision:
        raise RuntimeError("sbmlsim is not installed.")
    target = cache.corpus_path("sbmlsim-source", str(revision))
    url = f"https://codeload.github.com/matthiaskoenig/sbmlsim/zip/{revision}"
    return cache.fetch_archive(url, target, keep=SBMLSIM_SOURCE)


def _in_source(package: str, record: str, repository: Path) -> dict[str, Any]:
    """Compute a current result in a process of its own in a source of sbmlsim."""
    with tempfile.TemporaryDirectory(prefix="current-") as tmp:
        out = Path(tmp) / "current.json"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "sbmlsim_compare.records.produce",
                package,
                record,
                "--repository",
                str(repository),
                "--out",
                str(out),
            ],
            cwd=repository,
            check=True,
        )
        return json.loads(out.read_text(encoding="utf-8"))


# -- the computations, in the source -------------------------------------------


def thinned(values: np.ndarray, rows: Sequence[int]) -> np.ndarray:
    """Get the recorded rows of a result."""
    return np.asarray(values)[list(rows)]


def battery_runs(project: Any, recorded: Mapping[str, Any]) -> dict[str, Any]:
    """Get the simulations of the battery of a project on the core at the recorded rows."""
    from sbmlsim.credibility.battery import BatteryRun, battery_settings_of, read_build

    hook = project.battery_hook()
    settings = battery_settings_of(project, hook)
    runs: dict[str, Any] = {}
    for name, path in project.variants.items():
        build = read_build(name, path, hook)
        battery_run = BatteryRun(build, settings)
        simulations: dict[str, Any] = {}
        recorded_run = recorded.get(str(name), {}).get("simulations", {})
        for label, result in battery_run.results():
            rows = recorded_run.get(label, {}).get("rows") or list(range(len(result)))
            rows = [row for row in rows if row < len(result)]
            simulations[label] = {"rows": rows, "core": encode(thinned(result, rows))}
        runs[str(name)] = {
            "columns": list(battery_run.columns),
            "parameters": encode(battery_run.values),
            "simulations": simulations,
        }
    return runs


def _battery(repository: Path, recorded: Mapping[str, Any]) -> dict[str, Any]:
    """Get the current batteries of the toy packages of sbmlsim."""
    import importlib

    from sbmlsim.credibility.battery import run_battery
    from sbmlsim.run import execute

    sys.path.insert(0, str(repository))
    credibility = importlib.import_module("tests.credibility_toy").PROJECT
    toy = importlib.import_module("tests.project_toy").PROJECT
    data: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="credibility-") as tmp:
        out = Path(tmp) / "out"
        execute("fit", CREDIBILITY_FIT, out, workers=1)
        fitted = credibility.replace(
            fits_dir=out / "fits", adopted=out / "adopted.json"
        )
        for name, project in (("credibility_toy", fitted), ("project_toy", toy)):
            battery = run_battery(project)
            data[name] = {
                "options": {},
                "battery": encode(battery.to_dict()),
                "runs": battery_runs(project, recorded.get(name, {}).get("runs", {})),
            }
    return data


def _models(repository: Path) -> dict[str, Path]:
    """Get the packaged models of sbmlsim and the variants of its toy project by a name."""
    import importlib

    from sbmlsim import resources

    sys.path.insert(0, str(repository))
    models = {
        name: Path(getattr(resources, attr)) for name, (attr, _, _) in PACKAGED.items()
    }
    toy = importlib.import_module("tests.project_toy").PROJECT
    for variant, path in toy.variants.items():
        models[f"toy/{variant}"] = Path(path)
    return models


def parameter_tables(path: Path) -> dict[str, list[dict[str, Any]]]:
    """Get the tables of `parameters_from_sbml` of a model on the core now."""
    from sbmlsim.sensitivity.parameters import parameters_from_sbml

    tables = {
        "default": parameters_from_sbml(path),
        "every": parameters_from_sbml(path, exclude_na=False, exclude_zero=False),
        "without_derived": parameters_from_sbml(path, exclude_derived=True),
    }
    return {
        options: [
            {"uid": p.uid, "name": p.name, "core": _number(p.value), "unit": p.unit}
            for p in table
        ]
        for options, table in tables.items()
    }


def _number(value: Any) -> float | None:
    """Get a value as a float, `None` for one which is none."""
    try:
        return float(value)
    except TypeError, ValueError:
        return None


def _parameters(repository: Path, recorded: Mapping[str, Any]) -> dict[str, Any]:
    """Get the current tables of `parameters_from_sbml` of sbmlsim's models."""
    return {name: parameter_tables(path) for name, path in _models(repository).items()}


def _scales(repository: Path, recorded: Mapping[str, Any]) -> dict[str, Any]:
    """Get the current typical scales of the packaged models and of the test model of sbmlsim."""
    import importlib

    from sbmlsim import resources
    from sbmlsim.model import AbstractModel
    from sbmlsim.simulation import Change, Dimension, Scan, Simulation
    from sbmlsim.simulator import Simulator
    from sbmlsim.simulator.scales import typical_scales

    sys.path.insert(0, str(repository))
    data: dict[str, Any] = {}
    for name, (attr, end, preinit) in PACKAGED.items():
        model = AbstractModel(source=Path(getattr(resources, attr)))
        simulation = Simulation(end=end, preinit_changes=dict(preinit))
        data[name] = {
            "simulation": {"end": end, "preinit_changes": preinit},
            "scales": {
                "default": typical_scales(Simulator(n_workers=1), model, simulation)
            },
        }
    tests = importlib.import_module("tests.simulator.test_scales")
    models = importlib.import_module("tests.simulator.models")
    drug = AbstractModel(source=models.sbml(tests.DRUG))
    dose = Simulation(end=5, changes=[Change(0, {"[drug]": 1e-6})])
    scan = Scan(dose, [Dimension("d", values={"[drug]": np.array([1e-6, 3e-6])}, at=0)])
    cases = {
        "dose": [dose],
        "dose_and_scan": [dose, scan],
        "no_dose": [Simulation(end=5)],
    }
    if list(cases) != list(DRUG_CASES):
        raise ValueError(f"The cases {list(cases)} are not {list(DRUG_CASES)}.")
    data["test_scales.DRUG"] = {
        "simulation": DRUG_DESCRIPTION,
        "scales": {
            "default": {
                case: typical_scales(Simulator(n_workers=1), drug, simulations)
                for case, simulations in cases.items()
            }
        },
    }
    return data


def _models_loaded(repository: Path, recorded: Mapping[str, Any]) -> dict[str, Any]:
    """Get the current values as loaded, states, selections and tolerances of sbmlsim's models.

    The core now in the place of the reference of the core of the record:
    `load_model` (the values as loaded of every parameter, compartment and
    species, its states and default selections) and the absolute tolerance of
    every state of the request of a `Simulator` with its default settings;
    the values of the variants of the toy project as loaded, for the ids the
    record has.
    """
    from sbmlsim.model import load_model
    from sbmlsim.simulator import Simulator

    data: dict[str, Any] = {}
    for name, path in _models(repository).items():
        model = load_model(path)
        symbols = model.symbols
        values: dict[str, float] = {}
        for sid in sorted(symbols.parameters | symbols.compartments):
            values[sid] = model.loaded_value(sid)
        for sid in sorted(symbols.species):
            values[sid] = model.loaded_value(sid)
            values[f"[{sid}]"] = model.loaded_value(f"[{sid}]")
        loaded: Any = Simulator(n_workers=1).load(path)
        per_state = loaded.request_settings()["absolute_tolerance"]["per_state"]
        data[name] = {
            "core": {
                "values": encode(values),
                "state_ids": list(model.state_ids()),
                "default_selections": sorted(model.default_selections()),
                "tolerances": dict(
                    zip(loaded.state_ids(), encode(list(per_state)), strict=True)
                ),
            }
        }
    import importlib

    toy = importlib.import_module("tests.project_toy").PROJECT
    toy_values: dict[str, Any] = {}
    for variant, ids in recorded["Project.load_roadrunner toy"].items():
        model = load_model(toy.variant_path(variant))
        toy_values[variant] = {sid: {"core": _loaded(model, sid)} for sid in ids}
    data["Project.load_roadrunner toy"] = toy_values
    return data


def _loaded(model: Any, sid: str) -> float | None:
    """Get the value of a selection of a model as loaded, `None` for one it has not."""
    try:
        return float(model.loaded_value(sid))
    except Exception:  # a selection of roadrunner the core has not
        return None


def _panels(repository: Path, recorded: Mapping[str, Any]) -> dict[str, Any]:
    """Get the current tolerances of every model of the panel bundles of the examples.

    The bundle of `sbmlsim.serve.export.build_bundle` names the absolute
    tolerance of every state of a model of the core now
    (`absolute_tolerances`), the reference of the core of the record.
    """
    from sbmlsim.serve.export import build_bundle
    from sbmlsim.serve.runner import ModelRegistry

    sys.path.insert(0, str(repository))
    data: dict[str, Any] = {}
    for name, reference in PANEL_PROJECTS.items():
        registry = ModelRegistry.of({"hctz": reference})
        bundle = build_bundle(registry, "hctz", stamped=False)
        data[name] = {
            key: {
                "variant": model["variant"],
                "core": encode(model["absolute_tolerances"]),
            }
            for key, model in bundle.content["models"].items()
        }
    return data


def _verify(repository: Path, recorded: Mapping[str, Any]) -> dict[str, Any]:
    """Get the current dumps of `verify dump` of the toy packages on the core."""
    from sbmlsim.verify.dump import load

    data: dict[str, Any] = {}
    for name in ("project_toy", "credibility_toy"):
        with tempfile.TemporaryDirectory(prefix="verify-") as tmp:
            out = Path(tmp) / "dump.pkl"
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "sbmlsim.run",
                    "verify",
                    "dump",
                    "--project",
                    f"tests.{name}:PROJECT",
                    "--root",
                    str(repository),
                    "--out",
                    str(out),
                ],
                cwd=repository,
                check=True,
            )
            dump = load(str(out))
        data[name] = {
            "core": {
                "order": dump["order"],
                "errors": sorted(dump["errors"]),
                "simulator": dump.get("simulator"),
                "results": {
                    "|".join(key): {"dims": list(dims), "values": encode(values)}
                    for key, (dims, values) in sorted(dump["results"].items())
                },
                "ranges": encode(dump["ranges"]),
            }
        }
    return data


#: the computations in a source of sbmlsim by package and record
IN_SOURCE: Final[dict[tuple[str, str], Callable[[Path, Mapping[str, Any]], Any]]] = {
    ("sbmlsim", "battery.json"): _battery,
    ("sbmlsim", "parameters.json"): _parameters,
    ("sbmlsim", "scales.json"): _scales,
    ("sbmlsim", "models.json"): _models_loaded,
    ("sbmlsim", "panels.json"): _panels,
    ("sbmlsim", "verify.json"): _verify,
}


# -- pkdb_models ---------------------------------------------------------------


#: the repository of pkdb_models, whose results the record of pkdb_models holds
PKDB_MODELS_REPOSITORY: Final = "https://github.com/matthiaskoenig/pkdb_models"


def pkdb_models_files(commit: str, files: Sequence[str]) -> Path:
    """Get files of a commit of pkdb_models, a sparse clone into the cache once.

    The clone uses the credentials of git of the caller, the repository is
    not public.

    Args:
        commit: the commit.
        files: the files, relative to the root of the repository.

    Returns:
        The checkout, `<cache>/pkdb_models/<commit>-<hash of the files>`.
    """
    from sbmlsim_compare.corpora import cache

    digest = hashlib.sha256("\n".join(files).encode()).hexdigest()[:12]
    target = cache.corpus_path("pkdb_models", f"{commit}-{digest}")
    if target.is_dir():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}.", dir=target.parent))
    try:
        clone = staging / "pkdb_models"

        def git(*arguments: str, cwd: Path | None = None) -> None:
            subprocess.run(
                ["git", *arguments], cwd=cwd, check=True, capture_output=True
            )

        git(
            "clone",
            "--quiet",
            "--filter=blob:none",
            "--no-checkout",
            "--sparse",
            PKDB_MODELS_REPOSITORY,
            str(clone),
        )
        git("sparse-checkout", "set", "--no-cone", *(f"/{f}" for f in files), cwd=clone)
        git("checkout", "--quiet", commit, cwd=clone)
        shutil.rmtree(clone / ".git")
        if not target.exists():
            clone.replace(target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return target


def pkdb_models_parameters(recorded: Mapping[str, Any], commit: str) -> dict[str, Any]:
    """Get the current table of `parameters_from_sbml` of the model of every package of pkdb_models.

    Args:
        recorded: the data of the record, which names the model files.
        commit: the commit of pkdb_models of the record.
    """
    from sbmlsim.sensitivity.parameters import parameters_from_sbml

    files = [
        str(entry["model"])
        for entry in recorded.values()
        if isinstance(entry, Mapping) and "model" in entry
    ]
    checkout = pkdb_models_files(commit, files)
    data: dict[str, Any] = {}
    for name, entry in recorded.items():
        if not isinstance(entry, Mapping) or "model" not in entry:
            continue
        path = checkout / str(entry["model"])
        try:
            table = parameters_from_sbml(path)
        except Exception as err:  # the error of the core is the current result
            data[name] = {
                "model": entry["model"],
                "core_error": f"{type(err).__name__}: {err}"[:300],
            }
            continue
        data[name] = {
            "model": entry["model"],
            "parameters": [
                {"uid": p.uid, "name": p.name, "core": _number(p.value), "unit": p.unit}
                for p in table
            ],
        }
    return data


# -- the producer -------------------------------------------------------------


#: the records the producer computes, by package
PRODUCED: Final[dict[str, tuple[str, ...]]] = {
    "sbmlsim": (
        "battery.json",
        "models.json",
        "panels.json",
        "parameters.json",
        "scales.json",
        "verify.json",
    ),
    "pkdb_models": ("parameters.json.gz",),
}


def produce(
    manifest: Manifest,
    names: Sequence[str] | None = None,
    repository: Path | None = None,
) -> dict[str, Any]:
    """Compute the current results of the records of a package which this package computes.

    Args:
        manifest: the manifest of the package.
        names: the records, every one of `PRODUCED` of the package without.
        repository: a checkout of sbmlsim, its source at the installed commit
            without.

    Returns:
        The documents by the names of their records.

    Raises:
        ValueError: for a record which is not computed here.
    """
    available = PRODUCED.get(manifest.package, ())
    if not available:
        raise ValueError(
            f"The records of {manifest.package} are computed by the runs of their "
            "package, not here; give them with --current."
        )
    wanted = list(names) if names else list(available)
    refused = [name for name in wanted if name not in available]
    if refused:
        raise ValueError(
            f"The records {', '.join(refused)} of {manifest.package} are computed "
            "by the runs of their package, not here."
        )
    documents: dict[str, Any] = {}
    for name in wanted:
        record = manifest.record(name)
        if manifest.package == "sbmlsim":
            documents[name] = _in_source(
                manifest.package, name, repository or sbmlsim_source()
            )
        else:
            commit = str(record["provenance"]["commit"])
            documents[name] = {
                "provenance": provenance(manifest.package, name, commit=commit),
                "data": pkdb_models_parameters(record["data"], commit),
            }
    return documents


def main(argv: list[str] | None = None) -> int:
    """Compute one current result in a source of sbmlsim, see the module."""
    parser = argparse.ArgumentParser(prog="python -m sbmlsim_compare.records.produce")
    parser.add_argument("package")
    parser.add_argument("record")
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args(argv)
    key = (arguments.package, arguments.record)
    if key not in IN_SOURCE:
        parser.error(f"no computation of {arguments.record} of {arguments.package}")
    manifest = Manifest.read(arguments.package)
    recorded = manifest.record(arguments.record)["data"]
    data = IN_SOURCE[key](arguments.repository.resolve(), recorded)
    document = {
        "provenance": provenance(arguments.package, arguments.record),
        "data": data,
    }
    arguments.out.write_text(json.dumps(document) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

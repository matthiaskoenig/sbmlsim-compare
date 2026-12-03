"""The corpus of the complex models: the models of the benchmark and the released models of pkdb_models.

The models of the benchmark (`benchmark.MODELS`: the packaged models of
sbmlsim, HCTZ among them, and the liver of a machine perfusion of
`benchmarks/models`) are run with the simulation the benchmark times
(`benchmark/<name>`), and every SBML variant of the models of pkdb_models
committed in `corpora/complex-models` (`MODELS`) with the simulations of its
panels (`pkdb_models/<project>/<variant>/<panel>`), the physiologically based
models of the model packages which cite this corpus as the verification of
their code.

The models of pkdb_models are copies of the files of the public release
repository of every model (`<project>/SOURCES.json`: the repository, the
release, its commit, the path, the SHA-256 and the license of every file),
with the simulations of their panels in `<project>/simulations.json`, which
`releases.refresh` derives from the panels the SBML of a release declares
(the knobs at their defaults, the run sbmlsim's service of the panels gives
them), so the corpus is read from this repository without a download and
without credentials. `python scripts/refresh_complex_models.py` copies a
newer release on purpose, see `docs/corpora.md`.

The panels of a variant which share a simulation are one run, named by the
first of them, with the curves of all of them; a variant whose `runs` names
another one is simulated by the runs of that one (the hierarchical model of a
project, by the runs of its flattened variant). Every engine is compared with
the engine core on the curves of the panels (`timecourse.run_engines`). The
version of the corpus is the first 12 hex digits of the SHA-256 of the
manifests (`version`).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare.corpora import timecourse

#: the name of the corpus
CORPUS: Final = "complex-models"

#: the committed models of pkdb_models, a directory per project
MODELS: Final[Path] = Path(__file__).resolve().parents[3] / "corpora" / "complex-models"

#: the manifest of the sources of a project
SOURCES_FILE: Final = "SOURCES.json"

#: the package of the models of pkdb_models, the tag of their measurements
PACKAGE: Final = "pkdb_models"

#: the smoke set: two models of the benchmark
SMOKE: Final = ("benchmark/demo", "benchmark/hctz")


def manifests(root: Path = MODELS) -> list[Path]:
    """Get the manifests of the projects of a directory, in the order of their projects."""
    return sorted(Path(root).glob(f"*/{SOURCES_FILE}"))


def version(root: Path = MODELS) -> str:
    """Get the version of the corpus: the first 12 hex digits of the SHA-256 of the manifests.

    A manifest names the SHA-256 of every file of its project, its models and
    its simulations, so the version changes with every file of the corpus.
    """
    digest = hashlib.sha256()
    for path in manifests(root):
        digest.update(path.parent.name.encode("utf-8") + b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def fetch() -> Path:
    """Get the directory of the committed models, which needs no download."""
    return MODELS


def read_json(path: Path) -> dict[str, Any]:
    """Read a JSON file of the corpus."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _run_of(
    entry: dict[str, Any], key: str, reference: str, tags: tuple[str, ...]
) -> timecourse.TimecourseRun:
    """Get a run of a variant from an entry of `simulations.json`."""
    return timecourse.TimecourseRun(
        id=f"{key}/{entry['id']}",
        start=float(entry["start"]),
        times=tuple(float(t) for t in entry["times"]),
        preinit={str(k): float(v) for k, v in entry["preinit"].items()},
        changes=tuple(
            (
                tuple(float(t) for t in change["times"]),
                {
                    str(k): v if isinstance(v, str) else float(v)
                    for k, v in change["values"].items()
                },
            )
            for change in entry["changes"]
        ),
        selections=tuple(str(s) for s in entry["selections"]),
        reference=reference,
        tags=(*tags, f"panel:{entry['id']}"),
    )


def pkdb_models(
    root: Path = MODELS, package: str = PACKAGE
) -> list[timecourse.TimecourseModel]:
    """Get the variants of the committed projects and their simulations.

    Args:
        root: the directory of the projects, see `MODELS`.
        package: the tag of the package of the measurements.

    Returns:
        A model per variant, in the order of the projects and of the variants
        of their manifests.
    """
    root = Path(root)
    models = []
    for manifest_path in manifests(root):
        directory = manifest_path.parent
        project = directory.name
        manifest = read_json(manifest_path)
        simulations_file = directory / manifest["simulations"]["file"]
        simulations = read_json(simulations_file)["variants"]
        reference = str(simulations_file.relative_to(root))
        source = (
            f"source:{manifest['repository'].rsplit('/', 1)[-1]}@{manifest['release']}"
        )
        for stem, variant in manifest["variants"].items():
            key = f"{package}/{project}/{stem}"
            tags = (
                f"package:{package}",
                f"project:{project}",
                f"variant:{stem}",
                source,
            )
            entries = simulations[variant.get("runs", stem)]
            models.append(
                timecourse.TimecourseModel(
                    key=key,
                    source=directory / variant["file"],
                    root=root,
                    runs=tuple(_run_of(e, key, reference, tags) for e in entries),
                )
            )
    return models


def benchmark_models() -> list[timecourse.TimecourseModel]:
    """Get the models of the benchmark with the simulation the benchmark times."""
    from sbmlsim_compare import benchmark

    models = []
    root = benchmark.BENCHMARK_MODELS.parent.parent
    for name, model in benchmark.MODELS.items():
        simulation = model.simulation
        steps = int(simulation.steps or 100)
        times = np.linspace(float(simulation.start), float(simulation.end), steps + 1)
        source = Path(model.source)
        models.append(
            timecourse.TimecourseModel(
                key=f"benchmark/{name}",
                source=source,
                root=root if source.resolve().is_relative_to(root) else source.parent,
                runs=(
                    timecourse.TimecourseRun(
                        id=f"benchmark/{name}",
                        start=float(simulation.start),
                        times=tuple(float(t) for t in times),
                        preinit={
                            k: float(v) for k, v in simulation.preinit_changes.items()
                        },
                        selections=None,
                        tags=("package:sbmlsim", f"project:{name}"),
                    ),
                ),
            )
        )
    return models


def models(
    root: Path, ids: Sequence[str] | None = None
) -> Iterator[timecourse.TimecourseModel]:
    """Get the models of the corpus, a selection of ids or all.

    An id selects a model (`benchmark/hctz`, `pkdb_models/hctz/hctz_body_flat`)
    or every model below it (`pkdb_models/hctz`).

    Args:
        root: the directory of the projects, see `MODELS`.
        ids: the selection, every model without.

    Raises:
        ValueError: for an id which selects no model.
    """
    wanted = list(ids or ())
    every = benchmark_models()
    if not wanted or any(not i.startswith("benchmark") for i in wanted):
        every = [*every, *pkdb_models(root)]
    if not wanted:
        yield from every
        return
    ids = wanted
    unknown = [
        i
        for i in ids
        if not any(m.key == i or m.key.startswith(f"{i}/") for m in every)
    ]
    if unknown:
        raise ValueError(f"No complex models: {', '.join(unknown)}")
    for model in every:
        if any(model.key == i or model.key.startswith(f"{i}/") for i in ids):
            yield model


def catalogue(
    models: Sequence[timecourse.TimecourseModel],
) -> dict[str, Any]:
    """Get the variants of the models of pkdb_models as models of the benchmark, `benchmark.measure(catalogue=)`.

    The first simulation of every variant on an equidistant output of its
    points, scanned over the first value it sets before the initialization
    from half to twice that value (0 to 1 for a value of 0), so the Python
    benchmark measures the complex models by the method of its own models.

    Args:
        models: the variants, see `pkdb_models`.

    Returns:
        The models of the benchmark by the keys of the variants; a variant
        whose simulation sets no value is left out.
    """
    from sbmlsim.simulation import Change, Simulation

    from sbmlsim_compare.benchmark import ModelBenchmark

    found: dict[str, Any] = {}
    for model in models:
        run = model.runs[0]
        if not run.preinit:
            continue
        target, value = next(iter(run.preinit.items()))
        low, high = (0.5 * value, 2.0 * value) if value else (0.0, 1.0)
        simulation = Simulation(
            start=run.start,
            end=run.end,
            preinit_changes=dict(run.preinit),
            changes=[Change(list(t), dict(v)) for t, v in run.changes],
            steps=len(run.times) - 1,
        )
        found[model.key] = ModelBenchmark(
            source=model.source,
            simulation=simulation,
            target=target,
            low=low,
            high=high,
        )
    return found

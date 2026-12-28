"""The corpus of the complex models: the models of the benchmark on every engine.

The models of the benchmark (`benchmark.MODELS`: the packaged models, HCTZ
among them, and the liver of a machine perfusion of `benchmarks/models`) are
run with the simulation the benchmark times (`benchmark/<name>`), so the
times of the benchmark stand beside a verification of what was timed: every
engine is compared with the engine core on every column the core gives
(`timecourse.run_engines`).

The models are files of this repository, so the corpus is read without a
download. The version of the corpus is the first 12 hex digits of the SHA-256
of the models and their simulations (`version`).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Final

import numpy as np

from sbmlsim_compare.corpora import timecourse

#: the name of the corpus
CORPUS: Final = "complex-models"

#: the tag of the package of the measurements of the models of the benchmark
PACKAGE: Final = "sbmlsim-compare"

#: the smoke set: two models of the benchmark
SMOKE: Final = ("benchmark/demo", "benchmark/hctz")


def version() -> str:
    """Get the version of the corpus: the first 12 hex digits of the SHA-256 of its models.

    The name, the SBML and the simulation of every model of the benchmark
    enter the hash, so the version changes with every one of them.
    """
    from sbmlsim_compare import benchmark

    digest = hashlib.sha256()
    for name, model in benchmark.MODELS.items():
        digest.update(name.encode("utf-8") + b"\0")
        digest.update(hashlib.sha256(Path(model.source).read_bytes()).digest())
        digest.update(
            json.dumps(model.simulation.to_dict(), sort_keys=True).encode("utf-8")
        )
    return digest.hexdigest()[:12]


def fetch() -> Path:
    """Get the directory of the models, which needs no download."""
    from sbmlsim_compare import benchmark

    return benchmark.BENCHMARK_MODELS.parent.parent


def benchmark_models() -> list[timecourse.TimecourseModel]:
    """Get the models of the benchmark with the simulation the benchmark times."""
    from sbmlsim_compare import benchmark

    models = []
    root = fetch()
    large = benchmark.BENCHMARK_MODELS.resolve()
    for name, model in benchmark.MODELS.items():
        simulation = model.simulation
        steps = int(simulation.steps or 100)
        times = np.linspace(float(simulation.start), float(simulation.end), steps + 1)
        source = Path(model.source)
        models.append(
            timecourse.TimecourseModel(
                key=f"benchmark/{name}",
                source=source,
                # a packaged model by its file name, wherever the package is installed
                root=root if source.resolve().is_relative_to(large) else source.parent,
                runs=(
                    timecourse.TimecourseRun(
                        id=f"benchmark/{name}",
                        start=float(simulation.start),
                        times=tuple(float(t) for t in times),
                        preinit={
                            k: float(v) for k, v in simulation.preinit_changes.items()
                        },
                        selections=None,
                        tags=(f"package:{PACKAGE}", f"project:{name}"),
                    ),
                ),
            )
        )
    return models


def models(
    root: Path, ids: Sequence[str] | None = None
) -> Iterator[timecourse.TimecourseModel]:
    """Get the models of the corpus, a selection of ids or all.

    An id selects a model (`benchmark/hctz`) or every model below it
    (`benchmark`).

    Args:
        root: the directory of the corpus, see `fetch`.
        ids: the selection, every model without.

    Raises:
        ValueError: for an id which selects no model.
    """
    every = benchmark_models()
    wanted = list(ids or ())
    if not wanted:
        yield from every
        return
    unknown = [
        i
        for i in wanted
        if not any(m.key == i or m.key.startswith(f"{i}/") for m in every)
    ]
    if unknown:
        raise ValueError(f"No complex models: {', '.join(unknown)}")
    for model in every:
        if any(model.key == i or model.key.startswith(f"{i}/") for i in wanted):
            yield model

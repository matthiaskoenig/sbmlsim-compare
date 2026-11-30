"""The measurement JSON: one model of a corpus, simulated by one engine on one path.

Every benchmark and every runner of a corpus writes the same document,
`measurement/1`, whose JSON Schema is `resources/measurement-1.schema.json`
of the package (`SCHEMA_FILE`, `schema`): the corpus and its pinned version,
the model (its id in the corpus, its file and the sha256 of the file), the
simulation (start, end, output, tolerances, changes or the file of the corpus
it is read from), the engine and its version, the path it was driven through
(`python`, and the native paths `rust` and `cpp`), the timings of its phases
as the median of rounds with the round values, the agreement with the engine
core and with the reference of the corpus, the status (`ok`, `unsupported`
with the reason, `failed` with the message, and the outcome in the words of
the corpus) and the environment (python, the machine and the version of every
package). The report and the dashboard read it.

A measurement is a dictionary of JSON types, built with the functions of this
module (`measurement`, `timing`, `scaled_agreement`, `pointwise_agreement`),
checked with `validate` and written with `write` into a directory as
`<corpus>/<engine>/<path>/<model id>.json`.
"""

from __future__ import annotations

import datetime
import functools
import hashlib
import json
import math
import os
import platform
import statistics
from collections.abc import Iterable, Iterator, Mapping, Sequence
from importlib import metadata, resources
from pathlib import Path
from typing import Any

import numpy as np

#: the version of the document
SCHEMA_VERSION = "measurement/1"

#: the JSON Schema of the document, a resource of the package
SCHEMA_FILE = "measurement-1.schema.json"

#: the engines a measurement names
ENGINE_NAMES: tuple[str, ...] = ("core", "roadrunner", "copasi", "amici")

#: the paths an engine is driven through
PATHS: tuple[str, ...] = ("python", "rust", "cpp")

#: the codes of the status of a measurement
OK = "ok"
UNSUPPORTED = "unsupported"
FAILED = "failed"

#: the distribution of every engine, whose version a measurement records
ENGINE_DISTRIBUTIONS: dict[str, str] = {
    "core": "sbmlsim-core",
    "roadrunner": "libroadrunner",
    "copasi": "python-copasi",
    "amici": "amici",
}

#: the packages whose versions the environment of a measurement records
PACKAGES: tuple[str, ...] = (
    "sbmlsim-compare",
    "sbmlsim",
    "sbmlsim-core",
    "libroadrunner",
    "python-copasi",
    "amici",
    "python-libsbml",
    "sbmlutils",
    "petab",
    "numpy",
    "scipy",
    "pandas",
    "xarray",
)

#: the largest relative difference of a column at which two engines agree,
#: at atol 1e-12 and rtol 1e-10: the agreement of the engines on the packaged
#: models of sbmlsim (docs/benchmarks.md)
AGREEMENT_RTOL = 2.7e-7


@functools.cache
def schema() -> dict[str, Any]:
    """Get the JSON Schema of the document."""
    text = (
        resources.files("sbmlsim_compare")
        .joinpath("resources", SCHEMA_FILE)
        .read_text(encoding="utf-8")
    )
    return json.loads(text)


def validate(document: Mapping[str, Any]) -> None:
    """Check a measurement against its JSON Schema.

    Args:
        document: the measurement.

    Raises:
        jsonschema.ValidationError: if it is no measurement of this version.
    """
    import jsonschema

    jsonschema.Draft202012Validator(
        schema(), format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER
    ).validate(dict(document))


def version_of(distribution: str) -> str | None:
    """Get the installed version of a distribution, `None` without it."""
    try:
        return metadata.version(distribution)
    except metadata.PackageNotFoundError:
        return None


@functools.cache
def _environment() -> str:
    """Get the environment of this process as JSON (cached, it does not change)."""
    return json.dumps(
        {
            "python": platform.python_version(),
            "machine": {
                "system": platform.system(),
                "release": platform.release(),
                "architecture": platform.machine(),
                "processor": platform.processor() or platform.machine(),
                "cpus": os.cpu_count() or 1,
            },
            "packages": {name: version_of(name) for name in PACKAGES},
        }
    )


def environment() -> dict[str, Any]:
    """Get the environment of this process: python, the machine and the packages."""
    return json.loads(_environment())


def file_sha256(path: Path) -> str:
    """Get the sha256 of a file."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _number(value: float | None) -> float | None:
    """Get a number as JSON has it, `None` for one which is not finite."""
    if value is None:
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def timing(
    rounds: Sequence[float], calls: int | None = None, warmups: int | None = None
) -> dict[str, Any]:
    """Get the timing of a phase: the median of its rounds and the rounds.

    Args:
        rounds: the seconds of every round, each the median of its timed calls.
        calls: the timed calls of a round.
        warmups: the untimed calls before them.

    Returns:
        The timing.

    Raises:
        ValueError: without a round.
    """
    if not rounds:
        raise ValueError("A timing needs at least one round.")
    values = [float(r) for r in rounds]
    result: dict[str, Any] = {"median": statistics.median(values), "rounds": values}
    if calls is not None:
        result["calls"] = int(calls)
    if warmups is not None:
        result["warmups"] = int(warmups)
    return result


def scaled_agreement(
    reference: Mapping[str, np.ndarray],
    observed: Mapping[str, np.ndarray],
    relative: float = AGREEMENT_RTOL,
) -> dict[str, Any]:
    """Get the agreement of two results by the measure of sbmlsim's benchmark.

    The difference of a column is its largest difference divided by the
    largest magnitude of the column in the reference; a column which is zero
    everywhere in the reference has no relative difference and enters the
    largest absolute difference instead. The columns both have are compared,
    the values of a column at the same positions. A value which is `NaN` in
    both is equal, a value which is `NaN` in one only is a difference without
    magnitude, which fails the agreement.

    Args:
        reference: the columns of the reference, e.g. of the engine core.
        observed: the columns of the other result.
        relative: the largest relative difference which agrees.

    Returns:
        The agreement, `passed` when the largest relative difference is at
        most `relative` and no value is missing in one of them.
    """
    max_rel: float | None = None
    max_abs: float | None = None
    rel_name: str | None = None
    abs_name: str | None = None
    mismatch: str | None = None
    compared = 0
    for name, ref in reference.items():
        if name not in observed:
            continue
        a = np.asarray(ref, dtype=float).ravel()
        b = np.asarray(observed[name], dtype=float).ravel()
        if a.size != b.size:
            mismatch = mismatch or name
            n = min(a.size, b.size)
            a, b = a[:n], b[:n]
        if np.any(np.isnan(a) ^ np.isnan(b)):
            mismatch = mismatch or name
        valid = ~(np.isnan(a) | np.isnan(b))
        compared += int(a.size)
        if not valid.any():
            continue
        difference = np.abs(a[valid] - b[valid])
        difference = np.where(np.isnan(difference), np.inf, difference)
        largest = float(np.max(difference))
        scale = float(np.max(np.abs(a[valid])))
        if scale > 0 and math.isfinite(scale):
            rel = largest / scale
            if max_rel is None or rel > max_rel:
                max_rel, rel_name = rel, name
        elif max_abs is None or largest > max_abs:
            max_abs, abs_name = largest, name
    worst = mismatch or rel_name or abs_name
    passed = (
        mismatch is None
        and (max_rel is None or max_rel <= relative)
        and (max_abs is None or max_abs == 0.0 or math.isfinite(max_abs))
    )
    return {
        "max_abs": _number(max_abs),
        "max_rel": _number(max_rel),
        "worst": worst,
        "compared": compared,
        "criterion": {"kind": "scaled", "absolute": None, "relative": relative},
        "passed": bool(passed),
    }


def pointwise_agreement(
    expected: Mapping[str, np.ndarray],
    observed: Mapping[str, np.ndarray],
    absolute: float,
    relative: float,
) -> dict[str, Any]:
    """Get the agreement with expected values by `|c - u| <= absolute + relative |c|`.

    The criterion of the SBML Test Suite at every point; an expected value
    which is `NaN` (or infinite) agrees with the same value. The largest
    differences are reported as they are, the largest relative one over the
    points whose expected value is not zero.

    Args:
        expected: the expected columns.
        observed: the simulated columns, at the same positions.
        absolute: the absolute tolerance.
        relative: the relative tolerance.

    Returns:
        The agreement, `passed` when every point of every expected column is
        within the tolerances; a column which was not simulated fails it.
    """
    max_abs: float | None = None
    max_rel: float | None = None
    worst: str | None = None
    worst_excess = -math.inf
    compared = 0
    passed = True
    for name, c_values in expected.items():
        c = np.asarray(c_values, dtype=float).ravel()
        if name not in observed:
            passed = False
            worst = worst or name
            continue
        u = np.asarray(observed[name], dtype=float).ravel()
        if u.size != c.size:
            passed = False
            worst = worst or name
            continue
        undefined = (np.isnan(c) & np.isnan(u)) | (np.isinf(c) & (c == u))
        with np.errstate(invalid="ignore"):
            difference = np.abs(c - u)
            ok = (difference <= absolute + relative * np.abs(c)) | undefined
            excess = np.where(ok, -np.inf, difference - absolute - relative * np.abs(c))
        excess = np.where(np.isnan(excess), np.inf, excess)
        compared += int(c.size)
        if not ok.all():
            passed = False
        if excess.size and float(np.max(excess)) > worst_excess:
            worst_excess = float(np.max(excess))
            worst = name
        finite = np.isfinite(difference) & ~undefined
        if finite.any():
            largest = float(np.max(difference[finite]))
            max_abs = largest if max_abs is None else max(max_abs, largest)
            nonzero = finite & (c != 0)
            if nonzero.any():
                rel = float(np.max(difference[nonzero] / np.abs(c[nonzero])))
                max_rel = rel if max_rel is None else max(max_rel, rel)
    return {
        "max_abs": _number(max_abs),
        "max_rel": _number(max_rel),
        "worst": worst,
        "compared": compared,
        "criterion": {"kind": "pointwise", "absolute": absolute, "relative": relative},
        "passed": passed,
    }


def status(
    code: str = OK, message: str | None = None, outcome: str | None = None
) -> dict[str, Any]:
    """Get the status of a measurement.

    Args:
        code: `ok`, `unsupported` or `failed`.
        message: the reason of a status which is not `ok`.
        outcome: the outcome in the words of the corpus.

    Returns:
        The status.

    Raises:
        ValueError: for an unknown code, or one which is not `ok` without a
            message.
    """
    if code not in (OK, UNSUPPORTED, FAILED):
        raise ValueError(f"Unknown status '{code}'.")
    if code != OK and not message:
        raise ValueError(f"A measurement which is '{code}' needs a message.")
    result: dict[str, Any] = {"code": code, "message": message}
    if outcome is not None:
        result["outcome"] = outcome
    return result


def measurement(
    *,
    corpus: str,
    corpus_version: str,
    model_id: str,
    source: str,
    sha256: str | None,
    simulation: Mapping[str, Any],
    engine: str,
    engine_version: str | None = None,
    path: str = "python",
    status: Mapping[str, Any],
    timings: Mapping[str, Mapping[str, Any]] | None = None,
    agreement_core: Mapping[str, Any] | None = None,
    agreement_reference: Mapping[str, Any] | None = None,
    values: Mapping[str, float | None] | None = None,
    tags: Iterable[str] = (),
) -> dict[str, Any]:
    """Build a measurement.

    Args:
        corpus: the name of the corpus.
        corpus_version: its pinned version.
        model_id: the id of the model in the corpus.
        source: the file of the model relative to the root of the corpus.
        sha256: the sha256 of the file of the model.
        simulation: the simulation, see the schema.
        engine: the name of the engine.
        engine_version: its version, the one of its installed distribution by
            default (Python path).
        path: the path the engine was driven through.
        status: the status, see `status`.
        timings: the phases by name, see `timing`.
        agreement_core: the agreement with the engine core.
        agreement_reference: the agreement with the reference of the corpus.
        values: further numbers of the corpus.
        tags: tags of the model in the corpus.

    Returns:
        The measurement, valid against the schema.
    """
    if engine not in ENGINE_NAMES:
        raise ValueError(f"Unknown engine '{engine}', the engines are {ENGINE_NAMES}.")
    if engine_version is None and path == "python":
        engine_version = version_of(ENGINE_DISTRIBUTIONS[engine])
    model: dict[str, Any] = {"id": model_id, "source": source, "sha256": sha256}
    tagged = sorted(tags)
    if tagged:
        model["tags"] = tagged
    document: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "created": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "corpus": {"name": corpus, "version": corpus_version},
        "model": model,
        "simulation": dict(simulation),
        "engine": {"name": engine, "version": engine_version},
        "path": path,
        "status": dict(status),
        "timings": {name: dict(t) for name, t in (timings or {}).items()},
        "agreement": {
            "core": dict(agreement_core) if agreement_core is not None else None,
            "reference": (
                dict(agreement_reference) if agreement_reference is not None else None
            ),
        },
        "environment": environment(),
    }
    if values:
        document["values"] = {k: _number(v) for k, v in values.items()}
    return document


def file_of(document: Mapping[str, Any], out: Path) -> Path:
    """Get the file of a measurement in a directory.

    It is `<corpus>/<engine>/<path>/<model id>.json`, a `/` of the model id a
    directory.
    """
    model_id = str(document["model"]["id"])
    parts = [part for part in model_id.split("/") if part not in ("", ".", "..")]
    return (
        Path(out)
        / document["corpus"]["name"]
        / document["engine"]["name"]
        / document["path"]
        / Path(*parts[:-1], f"{parts[-1]}.json")
    )


def write(document: Mapping[str, Any], out: Path) -> Path:
    """Validate a measurement and write it into a directory.

    Args:
        document: the measurement.
        out: the directory of the measurements, see `file_of`.

    Returns:
        The file written.
    """
    validate(document)
    path = file_of(document, out)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    return path


def read(out: Path) -> Iterator[dict[str, Any]]:
    """Read every measurement of a directory, in the order of their files."""
    for path in sorted(Path(out).rglob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(document, dict) and document.get("schema") == SCHEMA_VERSION:
            yield document

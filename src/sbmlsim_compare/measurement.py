"""The measurement JSON: one model of a corpus, simulated by one engine on one path.

Every benchmark and every runner of a corpus writes the same document,
`measurement/1`, whose JSON Schema is `resources/measurement-1.schema.json`
of the package (`SCHEMA_FILE`, `schema`): the corpus and its pinned version,
the model (its id in the corpus, its file, the sha256 of the file and the
size of its SBML, `model_size`), the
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

The engine core runs the code of a model on one of its model backends
(`engine.model_backend`): the native C model (`native-c`), compiled by the C
compiler of the machine, or the JIT of sbmlsim-core (`native-jit`),
which compiles the same functions in the process. The two
compute the same bits and solver counters and differ in the time to compile a
model and the time of a call, so the benchmarks measure both side by side: a
measurement of the JIT is a row of its own, its path followed by `-jit`
(`row_path`, e.g. `python-jit` and `rust-jit`), and so is its file.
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
from dataclasses import dataclass
from importlib import metadata, resources
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare.machine import format_cpus

#: the version of the document
SCHEMA_VERSION = "measurement/1"

#: the JSON Schema of the document, a resource of the package
SCHEMA_FILE = "measurement-1.schema.json"

#: the engines a measurement names
ENGINE_NAMES: tuple[str, ...] = ("core", "roadrunner", "copasi", "amici", "opencor")

#: the paths an engine is driven through: Python, the Rust crates of the
#: engine core, the C++ of an engine, and the npm package of the engine core
#: in headless Chromium and in Node (`native.wasm_path`)
PATHS: tuple[str, ...] = ("python", "rust", "cpp", "wasm-chromium", "wasm-node")

#: the native C model of the engine core, compiled by the C compiler of the machine
NATIVE_C: Final = "native-c"

#: the JIT of the engine core, which compiles the functions of the C model in the process
NATIVE_JIT: Final = "native-jit"

#: the engine and the model of the engine core compiled to WebAssembly and run by
#: the WebAssembly engine of a browser or of Node (`engine.integrator_backend`
#: and `engine.model_backend` of the WebAssembly paths)
WASM: Final = "wasm"

#: the model backends of the engine core a measurement records
#: (`engine.model_backend`), the historical Wasmtime-JIT model last
MODEL_BACKENDS: Final[tuple[str, ...]] = (NATIVE_C, NATIVE_JIT, WASM, "wasmtime-jit")

#: what follows the path of a measurement of a model backend which is a row of
#: its own beside the native C model (`row_path`)
ROW_SUFFIXES: Final[Mapping[str, str]] = {NATIVE_JIT: "-jit"}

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
    "opencor": "libopencor",
}

#: the packages whose versions the environment of a measurement records
PACKAGES: tuple[str, ...] = (
    "sbmlsim-compare",
    "sbmlsim-core",
    "libroadrunner",
    "python-copasi",
    "amici",
    "libopencor",
    "sbml2cellml",
    "python-libsbml",
    "numpy",
    "scipy",
    "sympy",
)

#: the variable which declares the source of a distribution built from a
#: repository outside of its installer and installed from its wheel, e.g. the
#: bindings of libroadrunner built at a commit of its branch by the benchmark on
#: the heads of the engines (`scripts/benchmark/run.sh`): a JSON object by
#: distribution of `url`, `commit` and `requested_revision` (`source_of`)
SOURCES_VARIABLE: Final = "SBMLSIM_COMPARE_SOURCES"

#: the largest relative difference of a column at which two engines agree,
#: at atol 1e-12 and rtol 1e-10: the agreement of the engines on the packaged
#: models (docs/benchmarks.md)
AGREEMENT_RTOL = 2.7e-7
#: the absolute tolerance of the integrations of the benchmark, the absolute
#: term of the bound of every column at its strict settings (`mixed_bound`)
AGREEMENT_ATOL = 1e-12

#: the criterion of an agreement of two engines: the largest difference of a
#: column at most `AGREEMENT_RTOL` of its largest magnitude in the reference
#: plus the absolute tolerance of the integration (`scaled_agreement`)
MIXED: Final = "mixed"
#: the criterion of the agreements recorded before it: the relative
#: difference alone, the absolute tolerance for a column which is zero in the
#: reference only (`scaled_passed`), which archived measurements carry
SCALED: Final = "scaled"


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


def source_of(distribution: str) -> dict[str, Any] | None:
    """Get where a distribution was installed from, `None` for an index.

    The record of PEP 610 (`direct_url.json`) of a distribution installed
    from a version control system, a directory or an archive: for a
    repository its url and the commit (`vcs_info.commit_id`), which the
    version alone does not tell (every commit of a branch of sbmlsim-core has the
    version of its last release); for a directory whether it is editable and,
    when it is a checkout of git, its commit and whether it has changes. The
    path of a directory is not recorded.

    A distribution installed from a wheel (an archive) which `SOURCES_VARIABLE`
    declares has the repository and the commit it declares, a source of the
    kind `vcs`: the wheel was built from that commit outside of the installer,
    whose record names the file of the wheel only. The declaration applies to
    a distribution installed from an archive alone, so it never replaces the
    record of a package index, of a repository or of a directory.

    Args:
        distribution: the name of the distribution.

    Returns:
        The source, `None` for a distribution of a package index or one which
        is not installed.
    """
    try:
        text = metadata.distribution(distribution).read_text("direct_url.json")
    except metadata.PackageNotFoundError:
        return None
    if not text:
        return None
    info = json.loads(text)
    if "archive_info" in info and (declared := declared_source(distribution)):
        return declared
    if "vcs_info" in info:
        vcs = info["vcs_info"]
        return {
            "kind": "vcs",
            "url": info.get("url"),
            "vcs": vcs.get("vcs"),
            "commit": vcs.get("commit_id"),
            "requested_revision": vcs.get("requested_revision"),
        }
    if "dir_info" in info:
        source: dict[str, Any] = {
            "kind": "directory",
            "editable": bool(info["dir_info"].get("editable", False)),
        }
        url = str(info.get("url", ""))
        if url.startswith("file://"):
            source.update(_git_state(Path(url.removeprefix("file://"))))
        return source
    return {"kind": "archive", "url": info.get("url")}


def declared_source(
    distribution: str, text: str | None = None
) -> dict[str, Any] | None:
    """Get the source `SOURCES_VARIABLE` declares for a distribution, `None` without one.

    Args:
        distribution: the name of the distribution.
        text: the value of the variable, the one of the environment without.

    Returns:
        The source of the kind `vcs` of git, with the `url`, the `commit` and
        the `requested_revision` of the declaration.

    Raises:
        ValueError: for a value which is no JSON object of declarations, or a
            declaration without a commit of 40 hexadecimal digits.
    """
    if text is None:
        text = os.environ.get(SOURCES_VARIABLE)
    if not text:
        return None
    declared = json.loads(text)
    if not isinstance(declared, dict) or not all(
        isinstance(v, dict) for v in declared.values()
    ):
        raise ValueError(f"{SOURCES_VARIABLE} is no JSON object of sources: {text!r}")
    source = declared.get(distribution)
    if source is None:
        return None
    commit = str(source.get("commit") or "")
    if len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
        raise ValueError(
            f"The source of {distribution} in {SOURCES_VARIABLE} has no commit: {source!r}"
        )
    return {
        "kind": "vcs",
        "url": source.get("url"),
        "vcs": "git",
        "commit": commit,
        "requested_revision": source.get("requested_revision"),
    }


#: the engines of a run of the benchmark: the newest release of every engine,
#: or the heads of their development branches built from source
#: (`scripts/benchmark/run.sh`, `BENCHMARK_ENGINES`)
CHANNELS: Final[tuple[str, ...]] = ("release", "develop")


def engines_record(channel: str) -> dict[str, Any]:
    """Get the engines of this environment as a run of the benchmark records them.

    Args:
        channel: the engines of the run (`CHANNELS`).

    Returns:
        The channel and, of the distribution of every engine and
        of sbml2cellml, the converter of OpenCOR, the exact version (`exact_version`) and the source (`source_of`);
        in a run of GitHub Actions also the id of the workflow run (`run`,
        `GITHUB_RUN_ID`), by which the page of the benchmark names the run
        it was written from.

    Raises:
        ValueError: for an unknown channel.
    """
    if channel not in CHANNELS:
        raise ValueError(f"Unknown engines '{channel}', they are {CHANNELS}.")
    # sbml2cellml converts the models of OpenCOR to CellML, part of its engine
    names = (*ENGINE_DISTRIBUTIONS.values(), "sbml2cellml")
    record: dict[str, Any] = {"engines": channel}
    if run := os.environ.get("GITHUB_RUN_ID"):
        record["run"] = run
    record["versions"] = {
        name: {"version": exact_version(name), "source": source_of(name)}
        for name in names
    }
    return record


def _git_state(directory: Path) -> dict[str, Any]:
    """Get the commit of a checkout of git and whether it has changes, nothing else."""
    import subprocess

    try:
        commit = subprocess.run(
            ["git", "-C", str(directory), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
        changes = subprocess.run(
            [
                "git",
                "-C",
                str(directory),
                "status",
                "--porcelain",
                "--untracked-files=no",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
    except OSError, subprocess.SubprocessError:
        return {}
    return {"commit": commit, "dirty": bool(changes)}


def exact_version(
    distribution: str, env: Mapping[str, Any] | None = None
) -> str | None:
    """Get the version of a distribution with the commit it was installed from.

    Args:
        distribution: the name of the distribution.
        env: the environment of a measurement, the one of this process without.

    Returns:
        The version, e.g. `0.59.1 (git b31b9a00)` for a distribution of a
        commit of a repository, `None` for one which is not installed.
    """
    if env is None:
        env = environment()
    version = env["packages"].get(distribution)
    source = env.get("sources", {}).get(distribution)
    if version is None or not source or not source.get("commit"):
        return version
    dirty = " with changes" if source.get("dirty") else ""
    return f"{version} (git {source['commit'][:8]}{dirty})"


def runner() -> str:
    """Get the runner this process runs on, which the note of the timings of a published run names.

    Returns:
        `github-hosted` for a shared runner of GitHub Actions,
        `github-self-hosted` for a runner of GitHub Actions on a machine of
        its own, `local` outside of GitHub Actions.
    """
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return "local"
    if os.environ.get("RUNNER_ENVIRONMENT") == "self-hosted":
        return "github-self-hosted"
    return "github-hosted"


#: the features of a CPU a measurement records, in this order: the vector
#: extensions whose kernels a library may pick at run time (OpenBLAS, the JIT
#: of roadrunner), so two runs on different CPUs tell why their bits differ
CPU_FEATURES: tuple[str, ...] = (
    "sse4_2",
    "avx",
    "avx2",
    "fma",
    "avx512f",
    "avx512dq",
    "avx512bw",
    "avx512vl",
    "avx512_vnni",
    "avx512_bf16",
    "avx512_fp16",
    "amx_tile",
)


def cpu_of_cpuinfo(text: str) -> dict[str, Any]:
    """Get the CPU of the text of `/proc/cpuinfo`: its vendor, model and features of `CPU_FEATURES`."""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            if fields:
                break  # the first processor tells the CPU
            continue
        key, _, value = line.partition(":")
        fields.setdefault(key.strip(), value.strip())
    flags = set(fields.get("flags", "").split())
    return {
        "vendor": fields.get("vendor_id") or None,
        "model": fields.get("model name") or None,
        "features": [f for f in CPU_FEATURES if f in flags],
    }


def cpu() -> dict[str, Any]:
    """Get the CPU of this machine, see `cpu_of_cpuinfo`; on a system without `/proc/cpuinfo` the processor of python."""
    try:
        return cpu_of_cpuinfo(Path("/proc/cpuinfo").read_text(encoding="utf-8"))
    except OSError:
        return {"vendor": None, "model": platform.processor() or None, "features": []}


def memory() -> int | None:
    """Get the physical memory of this machine in bytes, `None` where the system does not tell it."""
    try:
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"))
    except AttributeError, ValueError, OSError:
        return None


def operating_system() -> str | None:
    """Get the name of the operating system, e.g. `Ubuntu 24.04.5 LTS` (`PRETTY_NAME` of os-release), else of python."""
    try:
        release = platform.freedesktop_os_release()
    except OSError:
        name = f"{platform.system()} {platform.release()}".strip()
        return name or None
    return release.get("PRETTY_NAME") or release.get("NAME")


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
                "libc": platform.libc_ver()[0] or None,
                "runner": runner(),
                "cpu": cpu(),
                "memory": memory(),
                "os": operating_system(),
            },
            "packages": {name: version_of(name) for name in PACKAGES},
            "sources": {
                name: source
                for name in PACKAGES
                if (source := source_of(name)) is not None
            },
        }
    )


def environment() -> dict[str, Any]:
    """Get the environment of this process: python, the machine and the packages.

    The machine records the CPUs the process may run on (`affinity`, e.g. the
    CPUs of `taskset`) and the load average of the last minute when the
    measurement was made (`load`), so a speed measurement says what it shared
    the machine with.
    """
    found = json.loads(_environment())
    machine = found["machine"]
    if hasattr(os, "sched_getaffinity"):
        machine["affinity"] = format_cpus(os.sched_getaffinity(0))
    if hasattr(os, "getloadavg"):
        machine["load"] = round(os.getloadavg()[0], 2)
    return found


def file_sha256(path: Path) -> str:
    """Get the sha256 of a file."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


#: the counts of the size of a model (`model_size`)
SIZE_FIELDS: Final[tuple[str, ...]] = (
    "species",
    "parameters",
    "compartments",
    "reactions",
    "events",
)


def model_size(path: Path | str) -> dict[str, int] | None:
    """Get the size of the SBML model of a file, which the dashboard plots the timings over.

    The counts of `SIZE_FIELDS`: the species, the global parameters, the
    compartments, the reactions and the events of the model, of a
    hierarchical model (comp) the flattened one; a model which libsbml cannot
    flatten is counted as it is. A file is read once per process for its
    content (the sha256 of its bytes), so the engines of one model share it.

    Args:
        path: the SBML file.

    Returns:
        The counts by name, `None` for a file which is missing or holds no
        SBML model.
    """
    return model_digest_and_size(path)[1]


def model_digest_and_size(path: Path | str) -> tuple[str | None, dict[str, int] | None]:
    """Get the digest and model size from the same file bytes."""
    file = Path(path)
    if not file.is_file():
        return None, None
    content = file.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    if digest not in _SIZES:
        _SIZES[digest] = _counted_size(content)
    size = _SIZES[digest]
    return digest, dict(size) if size is not None else None


#: the sizes of the models this process counted, by the sha256 of their files
_SIZES: dict[str, dict[str, int] | None] = {}


def _counted_size(content: bytes) -> dict[str, int] | None:
    """Count the size of an SBML model, see `model_size`."""
    import libsbml

    document = libsbml.readSBMLFromString(content.decode("utf-8", errors="replace"))
    model = document.getModel()
    if model is None:
        return None
    comp = model.getPlugin("comp")
    if comp is not None and comp.getNumSubmodels() > 0:
        properties = libsbml.ConversionProperties()
        properties.addOption("flatten comp", True)
        properties.addOption("leavePorts", False)
        if document.convert(properties) == libsbml.LIBSBML_OPERATION_SUCCESS:
            model = document.getModel() or model
    return {
        "species": int(model.getNumSpecies()),
        "parameters": int(model.getNumParameters()),
        "compartments": int(model.getNumCompartments()),
        "reactions": int(model.getNumReactions()),
        "events": int(model.getNumEvents()),
    }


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


@dataclass(frozen=True)
class ScaledDifferences:
    """The differences of two results by the measure of the benchmark.

    Attributes:
        max_rel: the largest difference of a column over the largest
            magnitude of the column in the reference, `None` without a column
            which is not zero in the reference.
        max_abs: the largest difference of a column which is zero everywhere
            in the reference, `None` without one.
        worst_rel: the column of `max_rel`.
        worst_abs: the column of `max_abs`.
        compared: the values compared, finite in both results.
        missing: the columns of the reference the other result lacks, and the
            ones whose number of values differs.
        ratio: the largest difference of a column over its bound
            (`mixed_bound`), `None` without a column compared or without the
            tolerances of the bound.
        worst_ratio: the column of `ratio`.
    """

    max_rel: float | None
    max_abs: float | None
    worst_rel: str | None
    worst_abs: str | None
    compared: int
    missing: tuple[str, ...]
    ratio: float | None = None
    worst_ratio: str | None = None


def mixed_bound(
    scale: float, absolute: float, relative: float = AGREEMENT_RTOL
) -> float:
    """Get the largest difference at which a column agrees, see `scaled_agreement`.

    Args:
        scale: the largest magnitude of the column in the reference.
        absolute: the absolute tolerance the simulations were integrated with.
        relative: the largest relative difference which agrees.

    Returns:
        `relative * scale + absolute`.
    """
    return relative * scale + absolute


def scaled_differences(
    reference: Mapping[str, np.ndarray],
    observed: Mapping[str, np.ndarray],
    absolute: float | None = None,
    relative: float = AGREEMENT_RTOL,
) -> ScaledDifferences:
    """Get the differences of two results by the measure of the benchmark.

    The measure of `agreement` of the engine benchmark (`sbmlsim_compare.benchmark`):
    the columns of the reference are compared one by one with the ones of the
    other result, the values which are finite in both (a value which is not
    finite in either result is left out of its column); a column which is not
    identically zero in the reference by its largest difference divided by its
    largest magnitude in the reference, a column which is by its largest
    absolute difference, since a relative difference of it is undefined. With
    the absolute tolerance of the integration, every column is also compared
    with its bound (`mixed_bound`), the measure of the criterion.

    Args:
        reference: the columns of the reference, e.g. of the engine core.
        observed: the columns of the other result.
        absolute: the absolute tolerance the simulations were integrated
            with, `None` for the differences without the ratio.
        relative: the relative term of the bound.

    Returns:
        The differences.
    """
    max_rel: float | None = None
    max_abs: float | None = None
    worst_rel: str | None = None
    worst_abs: str | None = None
    ratio: float | None = None
    worst_ratio: str | None = None
    compared = 0
    missing: list[str] = []
    for name, ref in reference.items():
        if name not in observed:
            missing.append(name)
            continue
        a = np.asarray(ref, dtype=float).ravel()
        b = np.asarray(observed[name], dtype=float).ravel()
        if a.size != b.size:
            missing.append(name)
            continue
        finite = np.isfinite(a) & np.isfinite(b)
        if not finite.any():
            continue
        a, b = a[finite], b[finite]
        compared += int(a.size)
        largest = float(np.max(np.abs(a - b)))
        scale = float(np.max(np.abs(a)))
        if scale > 0.0:
            rel = largest / scale
            if max_rel is None or rel > max_rel:
                max_rel, worst_rel = rel, name
        elif max_abs is None or largest > max_abs:
            max_abs, worst_abs = largest, name
        if absolute is not None:
            bound = mixed_bound(scale, absolute, relative)
            column = (
                largest / bound
                if bound > 0.0
                else (0.0 if largest == 0.0 else math.inf)
            )
            if ratio is None or column > ratio:
                ratio, worst_ratio = column, name
    return ScaledDifferences(
        max_rel,
        max_abs,
        worst_rel,
        worst_abs,
        compared,
        tuple(missing),
        ratio,
        worst_ratio,
    )


def mixed_passed(ratio: float | None) -> bool:
    """Whether the differences of the mixed criterion agree.

    Every column is within its bound (`mixed_bound`), the ratio of the
    largest difference of a column to its bound is at most 1. Without a
    ratio nothing was compared, and a ratio which is not a number agrees with
    nothing.
    """
    return ratio is not None and ratio <= 1.0


def scaled_passed(
    max_rel: float | None,
    max_abs: float | None,
    absolute: float,
    relative: float = AGREEMENT_RTOL,
) -> bool:
    """Whether the differences of the scaled measure agree, the criterion recorded before the mixed one.

    Archived measurements of the criterion `scaled` are judged by it, see
    `strict_core_passed`.

    The largest relative difference is at most `relative` (2.7e-7, the
    agreement of the engines on the packaged models at atol 1e-12
    and rtol 1e-10, docs/benchmarks.md) and the largest difference of a
    column which is zero in the reference at most `absolute`, the absolute
    tolerance the simulations were integrated with (the absolute term of the
    rule of the records before the switch to the engine core,
    `records/before-switch`). A difference which is not a number agrees with
    nothing.
    """
    return (max_rel is None or max_rel <= relative) and (
        max_abs is None or max_abs <= absolute
    )


def timed_weights_equivalent(reports: Mapping[str, Any] | None) -> bool | None:
    """Get the physical equivalence of OpenCOR weights for all timed integrations."""
    weights = (report["weights"] for report in (reports or {}).get("timed", []))
    values = [w.get("equivalent") for w in weights if not w.get("initial_sample")]
    if any(v is False for v in values):
        return False
    return True if values and all(v is True for v in values) else None


def accompanying_checks_pass(agreement: Mapping[str, Any]) -> bool:
    """Allow absent external checks but exclude an explicit reference or Python failure."""
    return all(
        (agreement.get(key) or {}).get("passed") is not False
        for key in ("reference", "python")
    )


def strict_core_passed(agreement: Mapping[str, Any] | None) -> bool:
    """Check that the recorded comparison passed the benchmark's criterion at its strict settings.

    A comparison of the mixed criterion is judged by its ratio, an archived
    one of the scaled criterion by its largest differences, the rule it was
    recorded under; both at the relative and absolute terms of the benchmark.
    """
    if not agreement or agreement.get("passed") is not True:
        return False
    criterion = agreement.get("criterion") or {}
    if (
        criterion.get("relative") != AGREEMENT_RTOL
        or criterion.get("absolute") != AGREEMENT_ATOL
    ):
        return False
    if criterion.get("kind") == MIXED:
        return mixed_passed(agreement.get("ratio"))
    return (
        criterion.get("kind") == SCALED
        and (
            agreement.get("max_rel") is not None or agreement.get("max_abs") is not None
        )
        and scaled_passed(
            agreement.get("max_rel"), agreement.get("max_abs"), AGREEMENT_ATOL
        )
    )


def scaled_agreement(
    reference: Mapping[str, np.ndarray],
    observed: Mapping[str, np.ndarray],
    absolute: float,
    relative: float = AGREEMENT_RTOL,
) -> dict[str, Any]:
    """Get the agreement of two results by the measure of the benchmark.

    The criterion is mixed: a column agrees when its largest difference is
    at most `relative` times its largest magnitude in the reference plus
    `absolute`, the absolute tolerance the simulations were integrated with
    (`mixed_bound`), the form of the criterion of the SBML Test Suite with the
    magnitude of the column in place of the value of a point. A column whose
    magnitude is near the absolute tolerance, e.g. the flux of a fast
    reaction near its equilibrium, a difference of two nearly equal terms, is
    thereby judged by the accuracy the engines integrate it with, and not by a
    relative difference neither engine can reach; a column which is zero in
    the reference by the absolute tolerance alone. `ratio` is the largest
    difference of a column over its bound and the agreement passes when it is
    at most 1. `max_rel` and `max_abs` are reported as before
    (`scaled_differences`). A column of the reference the other result lacks
    (or has another number of values of) and a comparison of no value fail
    the agreement, which names the columns in `missing`.

    Args:
        reference: the columns of the reference, e.g. of the engine core.
        observed: the columns of the other result.
        absolute: the absolute tolerance the simulations were integrated with,
            the absolute term of the bound of every column.
        relative: the relative term of the bound.

    Returns:
        The agreement.
    """
    d = scaled_differences(reference, observed, absolute, relative)
    passed = not d.missing and d.compared > 0 and mixed_passed(d.ratio)
    return {
        "max_abs": _number(d.max_abs),
        "max_rel": _number(d.max_rel),
        "ratio": _number(d.ratio),
        "worst": d.worst_ratio or (d.missing[0] if d.missing else None),
        "compared": d.compared,
        "missing": list(d.missing),
        "criterion": {"kind": MIXED, "absolute": absolute, "relative": relative},
        "passed": bool(passed),
    }


def error_multiple(
    reference: Mapping[str, np.ndarray],
    baseline: Mapping[str, np.ndarray],
    observed: Mapping[str, np.ndarray],
    absolute: float,
    relative: float = AGREEMENT_RTOL,
) -> float | None:
    """Get the largest difference of a result beyond its bound in units of the error of a baseline.

    The reference is a result of higher accuracy than the baseline, e.g. the
    engine core at tighter tolerances and the engine core at the tolerances
    of the simulation, so the difference of the baseline from it in a column
    is the integration error of that column at the tolerances of the
    simulation. The difference of a column of the other result which is
    beyond its bound (`mixed_bound`) over that error says whether the
    integration error explains it: a result of the accuracy of the baseline
    is within a small multiple of its error, a result of another system is
    not, and neither is a result beyond the bound in a column the baseline
    integrates far within it.

    Args:
        reference: the columns of the reference.
        baseline: the columns of the baseline, whose error is the unit.
        observed: the columns of the other result.
        absolute: the absolute term of the bound of every column.
        relative: the relative term of the bound.

    Returns:
        The largest difference of a column beyond its bound over the error
        of the baseline in that column, infinite for a column the baseline
        has no error in (or lacks), `None` when no column is beyond its
        bound. The columns `scaled_differences` leaves out or lists as
        missing are left out.
    """

    def largest(name: str, other: Mapping[str, np.ndarray]) -> float | None:
        a = np.asarray(reference[name], dtype=float).ravel()
        if name not in other:
            return None
        b = np.asarray(other[name], dtype=float).ravel()
        if a.size != b.size:
            return None
        finite = np.isfinite(a) & np.isfinite(b)
        return float(np.max(np.abs(a[finite] - b[finite]))) if finite.any() else None

    multiple: float | None = None
    for name, ref in reference.items():
        difference = largest(name, observed)
        if difference is None:
            continue
        a = np.asarray(ref, dtype=float).ravel()
        scale = float(np.max(np.abs(a[np.isfinite(a)])))
        if not difference > mixed_bound(scale, absolute, relative):
            continue
        error = largest(name, baseline)
        column = difference / error if error else math.inf
        if multiple is None or column > multiple:
            multiple = column
    return multiple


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
        message: the reason of a status which is not `ok`, a remark on one which is.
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
    outputs: Mapping[str, Mapping[str, Any]] | None = None,
    size: Mapping[str, int] | None = None,
    sbml_hashes: Sequence[str] = (),
    native_models: Mapping[str, Mapping[str, Any]] | None = None,
    model_backend: str | None = None,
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
            default (Python path) with the commit it was built from where
            it was installed from a repository (`exact_version`).
        path: the path the engine was driven through.
        status: the status, see `status`.
        timings: the phases by name, see `timing`.
        agreement_core: the agreement with the engine core.
        agreement_reference: the agreement with the reference of the corpus.
        values: further numbers of the corpus.
        tags: tags of the model in the corpus.
        outputs: the outputs of the simulations by their names, each the
            `columns` and the `values` of `native.outputs.encode`, e.g. the
            time course of a corpus run with `timecourses`.
        size: the size of the SBML model, `model_size` of its file.
        native_models: verified native C model builds, keyed by model ID,
            of a measurement of the native C model.
        model_backend: the model backend of the engine core which was
            verified to run the model (`MODEL_BACKENDS`), `native-c` with
            `native_models`; `native-jit` for a model the JIT compiled.
        sbml_hashes: hashes of the SBML inputs when the source is a problem file.

    Returns:
        The measurement, valid against the schema.
    """
    if engine not in ENGINE_NAMES:
        raise ValueError(f"Unknown engine '{engine}', the engines are {ENGINE_NAMES}.")
    if engine_version is None and path == "python":
        engine_version = exact_version(ENGINE_DISTRIBUTIONS[engine])
    model: dict[str, Any] = {"id": model_id, "source": source, "sha256": sha256}
    if sbml_hashes:
        model["sbml_hashes"] = sorted(set(sbml_hashes))
    tagged = sorted(tags)
    if tagged:
        model["tags"] = tagged
    if size is not None:
        model["size"] = {name: int(size[name]) for name in SIZE_FIELDS}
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
    if native_models and model_backend not in (None, NATIVE_C):
        raise ValueError(
            f"A native C build is no model of the backend {model_backend}."
        )
    if model_backend is not None and model_backend not in (NATIVE_C, NATIVE_JIT):
        raise ValueError(
            f"Unknown model backend '{model_backend}', the backends are {(NATIVE_C, NATIVE_JIT)}."
        )
    if model_backend == NATIVE_JIT:
        document["engine"].update(integrator_backend="native", model_backend=NATIVE_JIT)
    if native_models:
        document["engine"].update(integrator_backend="native", model_backend=NATIVE_C)
        if len(native_models) == 1:
            document["environment"]["native_model"] = dict(
                next(iter(native_models.values()))
            )
        else:
            document["environment"]["native_models"] = {
                key: dict(build) for key, build in native_models.items()
            }
    if values:
        document["values"] = {k: _number(v) for k, v in values.items()}
    if outputs:
        document["outputs"] = {name: dict(o) for name, o in outputs.items()}
    return document


def row_path(document: Mapping[str, Any]) -> str:
    """Get the path of a measurement as its row: the path, of the JIT of the core followed by `-jit`.

    The engine core is measured on its native C model and on its JIT on the
    same path, which are two rows of every table, two lines of every figure
    and two files: `python` and `python-jit`, `rust` and `rust-jit`. A
    measurement of another engine, of the native C model or of a historical
    backend is the row of its path, so the history of a row goes on.
    """
    path = str(document["path"])
    return path + ROW_SUFFIXES.get(str(document["engine"].get("model_backend")), "")


def base_path(path: str) -> str:
    """Get the path a row of `row_path` was driven through, `python` of `python-jit`."""
    for suffix in ROW_SUFFIXES.values():
        path = path.removesuffix(suffix)
    return path


def path_order(path: str) -> tuple[int, int]:
    """Get the order of a row of `row_path` in every table: by its path, the native C model first.

    A path which is not in `PATHS` comes after the known ones.
    """
    base = base_path(path)
    suffix = path[len(base) :]
    suffixes = ["", *ROW_SUFFIXES.values()]
    return (
        PATHS.index(base) if base in PATHS else len(PATHS),
        suffixes.index(suffix) if suffix in suffixes else len(suffixes),
    )


def file_of(document: Mapping[str, Any], out: Path) -> Path:
    """Get the file of a measurement in a directory.

    It is `<corpus>/<engine>/<path>/<model id>.json`, the path of its row
    (`row_path`), a `/` of the model id a directory.
    """
    model_id = str(document["model"]["id"])
    parts = [part for part in model_id.split("/") if part not in ("", ".", "..")]
    return (
        Path(out)
        / document["corpus"]["name"]
        / document["engine"]["name"]
        / row_path(document)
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


def load_measurement(path: Path) -> dict[str, Any] | None:
    """Read the measurement of a file, `None` for a JSON file which is no measurement."""
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(document, dict) and document.get("schema") == SCHEMA_VERSION:
        return document
    return None


def read(out: Path) -> Iterator[dict[str, Any]]:
    """Read every measurement of a directory, in the order of their files."""
    for path in sorted(Path(out).rglob("*.json")):
        document = load_measurement(path)
        if document is not None:
            yield document


def read_by_model(out: Path) -> Iterator[list[dict[str, Any]]]:
    """Read the measurements of a directory model by model, the ones of one model at a time.

    The measurements of a model are the files of one name below the folders
    of its corpus, `<corpus>/<engine>/<path>/<model id>.json` (`file_of`),
    so a model of every engine and path is read together and the next one
    only when it is asked for: the native benchmark of BioModels writes
    gigabytes of measurements, more than the memory of a runner holds at
    once. A file outside of that layout is a group of its own.

    Yields:
        The measurements of a model, in the order of their files, models in
        the order of their corpus and file name.
    """
    root = Path(out)
    groups: dict[tuple[str, ...], list[Path]] = {}
    for path in sorted(root.rglob("*.json")):
        parts = path.relative_to(root).parts
        key = (parts[0], *parts[3:]) if len(parts) >= 4 else ("", *parts)
        groups.setdefault(key, []).append(path)
    for key in sorted(groups):
        documents = [load_measurement(path) for path in groups[key]]
        found = [d for d in documents if d is not None]
        if found:
            yield found

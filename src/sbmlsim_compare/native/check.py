"""The equivalence check of the native benchmark: did the paths measure the same simulation?

The measurements of a model are grouped by their corpus and model id. Every
native path is compared with the Python path of its own engine on the same
task, by the native rule:

- the Rust path of the engine core (`core`, `rust`) with the Python path of
  the engine core (`core`, `python`), on every simulation of the task;
- the JIT of the engine core (`engine.model_backend` `native-jit`, the rows
  `python-jit` and `rust-jit` of `measurement.row_path`): its Python path
  with the Python path of the native C model (`core`, `python`) and its Rust
  path with its Python path, on every simulation of the task. The JIT
  compiles the functions of the C model in the process and must give its
  bits and its solver counters; a model the JIT refuses (one which reads its
  history), which sbmlsim-core runs on the C model, is `not_compared`;
- the C++ path of libroadrunner (`roadrunner`, `cpp`) with the Python path of
  roadrunner in sbmlsim-compare (`roadrunner`, `python`), on every simulation
  of the task. The harness executes the segment plan of the task as the
  executor of roadrunner of the Python path does and loads the SBML that path
  compiles, with its settings of CVODE, so the two run the same simulation on
  the same build of libroadrunner (the run builds the commit of the
  wheel it installed, `native roadrunner-commit`).
- the C++ path of AMICI (`amici`, `cpp`) with the Python path of AMICI in
  sbmlsim-compare (`amici`, `python`), on its output `timed`, every call the
  Python path made into AMICI in the timed simulation (`amici_path`): the
  harness links the library of the model the extension of the Python path
  links, whose sha256 both record as `engine.options`, and replays the calls.
  AMICI is an extra, so its paths are checked when `engines` names it.

The native rule: every value bit for bit equal where both ran on glibc, and
within a relative 1e-7 of the reference elsewhere (`NATIVE_RTOL`, the rule of
the tests of sbmlsim-core, whose native engine takes the `pow` of the C
library). A Rust path of another build of the engine than the bindings of
the Python path differs: the pin of the crates is the locked release of the
bindings (`tests/native/test_pin.py`); only `allow_other_build` (a Rust
path built on another revision by hand, `native/rust/pin.sh develop`)
compares it by the mixed criterion, and its row says so. A native path must have compiled the model
with the options of its Python path (`engine.options`, the optimization level
of the JIT of roadrunner, which is also the level of the task).

For every model and native path the measurement must exist (`missing`), record
the task of the reference, the sha256 of the task file when the directory of
the tasks is given (`differs`), have the columns and the output times of the
reference and agree with it (`differs`). A native path must have the status of
its Python path; a task the C++ harness does not execute (the reason is in the
task, `roadrunner.unsupported`) is `not_compared`, and the table counts them
per corpus.

The agreement of a native path with the engine core is no equivalence of two
paths but one of two engines, and every native path of an engine other than
the core has one: it is the mixed criterion of the Python
benchmark (`measurement.scaled_agreement`, the largest difference of every
column at most 2.7e-7 of its magnitude plus the absolute tolerance 1e-12) on
the simulation `agreement`, whose outcome (`pass`, `differs`,
`not_compared`) is recorded per model with its largest differences in a
baseline per engine and path (`baselines/native/<corpus>/roadrunner-cpp.json`,
`write_baselines`), so a known difference, e.g. the large model of the
benchmark, is a recorded `differs`, and an outcome other than the baseline's
or a difference grown beyond `GROWTH` times its record is a finding
(`changed`). A baseline is never written from a check with a difference of
two paths, and a run is merged into the baseline of its corpus.

A comparison of the C++ path with the Python path of roadrunner which is known
to differ for a reason outside this package, e.g. two builds of one commit of
libroadrunner linked against different builds of OpenBLAS, is listed by hand
in `native_unstable` of the baseline of its corpus, by model with its reason
(and the issue which tracks it). Such a difference is `unstable` and no
finding: the row, the measurement (`agreement.python.unstable`) and the
published result carry the reason, so it is shown and not hidden.

A finding fails the check (`CheckResult.passed`), and so does a run in which
nothing was compared. The agreements are written into the measurements
(`record_agreements`): `agreement.python` with the Python path of the same
engine, `agreement.core` with the engine core.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare import benchmark
from sbmlsim_compare import measurement as m
from sbmlsim_compare.native import outputs, tasks
from sbmlsim_compare.palette import engine_name, engine_path_name

#: the relative difference of two native builds of one engine which do not
#: run on glibc (macOS, windows), the rule of the tests of sbmlsim-core
NATIVE_RTOL: Final = 1e-7

#: the paths a run can measure, by name: the engine of the native path, the
#: first of the engines of a path which has several (`NATIVE_PAIRS`)
PATH_ENGINES: Final[dict[str, str]] = {
    "python": "core",
    "rust": "core",
    "cpp": "roadrunner",
    "wasm-chromium": "core",
    "wasm-node": "core",
}

#: the WebAssembly paths of the engine core (`native.wasm_path`)
WASM_PATHS: Final = ("wasm-chromium", "wasm-node")

#: the paths a check requires without a choice: the WebAssembly paths need a
#: browser and an npm release of the bindings, which a run of the head of a
#: branch of sbmlsim-core has not, so a run names them when it measured them
DEFAULT_PATHS: Final = ("python", "rust", "cpp")

#: the pairs of a native path of an engine and the Python path of the engine,
#: by the rows of `measurement.row_path`: the JIT of the core on the Python
#: path against the native C model, and on the Rust path against its Python path
NATIVE_PAIRS: Final[dict[tuple[str, str], tuple[str, str]]] = {
    ("core", "rust"): ("core", "python"),
    ("core", "python-jit"): ("core", "python"),
    ("core", "rust-jit"): ("core", "python-jit"),
    ("core", "wasm-chromium"): ("core", "python"),
    ("core", "wasm-node"): ("core", "python"),
    ("roadrunner", "cpp"): ("roadrunner", "python"),
    ("amici", "cpp"): ("amici", "python"),
    ("opencor", "cpp"): ("opencor", "python"),
    ("copasi", "cpp"): ("copasi", "python"),
}

#: the engines whose native paths a check reads without a choice: AMICI is
#: an extra, which a run measures when it is asked to (`engines`)
DEFAULT_ENGINES: Final = ("core", "roadrunner")

#: the engines which have a native path
NATIVE_ENGINES: Final = tuple(dict.fromkeys(engine for engine, _ in NATIVE_PAIRS))

#: the engines which are measured on the Python path alone: every engine of
#: the comparison has a native path now, so a check compares a native path
#: with the Python path of its engine for all of them
PYTHON_ENGINES: Final[tuple[str, ...]] = ()

#: the engines a check takes, the ones of a native path and the ones of the
#: Python path alone
CHECK_ENGINES: Final = (*NATIVE_ENGINES, *PYTHON_ENGINES)

#: the outcomes which fail the check
FAILING: Final = ("missing", "differs", "changed")

#: the phases of the table of the check
PHASES: Final = ("compile", "instantiate", "load", "simulate")

#: the directory of the baselines of the agreement of the native paths with
#: the engine core, relative to the working directory
BASELINES: Final = Path("baselines") / "native"

#: the native path whose agreement with the engine core has a baseline
BASELINE_PATH: Final = ("roadrunner", "cpp")

#: the version of a baseline of the native benchmark
BASELINE_SCHEMA: Final = "nativebaseline/1"

#: the factor a recorded difference of the C++ path to the core may grow by
#: before it is a finding, from at least the criterion: an order of magnitude,
#: well above the noise of a run of the same build, which is none on glibc
GROWTH: Final = 10.0


@dataclass
class Row:
    """The check of one path of one model against its reference.

    Attributes:
        corpus: the corpus.
        model: the id of the model.
        path: the path.
        engine: the engine of the path.
        against: the reference, `core python`, `roadrunner python`,
            `amici python`, or `-` for a reference itself.
        outcome: `pass`, `differs`, `missing`, `not_compared`, `changed`
            (another agreement with the core than the baseline's), `new`
            (an agreement with the core of a model without a baseline) or
            `unstable` (a difference of two paths which the baseline lists
            in `native_unstable`, with its reason).
        message: what differs, or why it was not compared.
        agreement: the agreement with the reference, `None` without one.
        timings: the medians of the phases in seconds.
        core_outcome: the agreement with the engine core of a row against
            it, `pass`, `differs` or `not_compared`.
        baseline: the outcome of the baseline of that agreement.
        other_build: whether the native path ran another build of the engine
            than the Python path (a Rust path built on another revision), whose
            timings say nothing of the Python layer.
        other_backend: whether Core used different model implementations in
            Rust and Python, requiring numerical agreement rather than bit parity.
    """

    corpus: str
    model: str
    path: str
    engine: str
    against: str
    outcome: str
    message: str | None = None
    agreement: dict[str, Any] | None = None
    timings: dict[str, float] = field(default_factory=dict)
    core_outcome: str | None = None
    baseline: str | None = None
    other_build: bool = False
    other_backend: bool = False


@dataclass
class CheckResult:
    """The equivalence check of a directory of measurements.

    Attributes:
        rows: the rows of every model, in the order of the models.
        compared: the comparisons of outputs which were made.
        versions: the version of every corpus of the check.
        complete: the corpora whose tasks are every model of their set (the
            index of the tasks says `complete`), whose baseline a run replaces.
    """

    rows: list[Row]
    compared: int
    versions: dict[str, str] = field(default_factory=dict)
    complete: set[str] = field(default_factory=set)

    @property
    def passed(self) -> bool:
        """Whether every path of every model agrees and something was compared."""
        return self.compared > 0 and not any(r.outcome in FAILING for r in self.rows)


def native_agreement(
    reference: Mapping[str, np.ndarray],
    observed: Mapping[str, np.ndarray],
    bitwise: bool,
) -> dict[str, Any]:
    """Get the agreement of two native builds of one engine, see the module.

    Args:
        reference: the columns of the reference.
        observed: the columns of the other build.
        bitwise: whether every value must be equal bit for bit (both on
            glibc), else within `NATIVE_RTOL` of the reference.

    Returns:
        The agreement, with the criterion `native`; a column of the reference
        the other lacks, or of another number of values, fails it.
    """
    relative = 0.0 if bitwise else NATIVE_RTOL
    max_abs: float | None = None
    max_rel: float | None = None
    worst: str | None = None
    compared = 0
    missing: list[str] = []
    passed = True
    for name, ref in reference.items():
        a = np.ascontiguousarray(ref, dtype=np.float64).ravel()
        if name not in observed:
            missing.append(name)
            continue
        b = np.ascontiguousarray(observed[name], dtype=np.float64).ravel()
        if a.size != b.size:
            missing.append(name)
            continue
        compared += int(a.size)
        both_nan = np.isnan(a) & np.isnan(b)
        if bitwise:
            same = (a.view(np.uint64) == b.view(np.uint64)) | both_nan
        else:
            with np.errstate(invalid="ignore"):
                same = (np.abs(a - b) <= relative * np.abs(a)) | both_nan | (a == b)
        if not same.all():
            passed = False
            worst = worst or name
        finite = np.isfinite(a) & np.isfinite(b)
        if finite.any():
            difference = np.abs(a[finite] - b[finite])
            largest = float(np.max(difference))
            if max_abs is None or largest > max_abs:
                max_abs = largest
            nonzero = a[finite] != 0
            if nonzero.any():
                rel = float(np.max(difference[nonzero] / np.abs(a[finite][nonzero])))
                if max_rel is None or rel > max_rel:
                    max_rel = rel
                    if not same.all():
                        worst = name
    return {
        "max_abs": max_abs,
        "max_rel": max_rel,
        "worst": worst or (missing[0] if missing else None),
        "compared": compared,
        "missing": missing,
        "criterion": {"kind": "native", "absolute": 0.0, "relative": relative},
        "passed": bool(passed and not missing and compared > 0),
    }


def _columns(output: Mapping[str, Any]) -> dict[str, np.ndarray]:
    """Get the columns of an output of a measurement by name."""
    names, values = outputs.decode(output)
    return {name: values[:, k] for k, name in enumerate(names)}


def _same_engine(reference: Mapping[str, Any], native: Mapping[str, Any]) -> bool:
    """Get whether the Rust path ran the build of the engine of the Python bindings.

    The same version of sbmlsim-core: bindings of a package index and the
    Rust crates of the tag of that release, or bindings built from a commit
    of the repository (the benchmark on the heads of the engines) and the
    Rust crates of the same commit.
    """
    environment = reference["environment"]
    version = environment["packages"].get("sbmlsim-core")
    bindings = (environment.get("sources") or {}).get("sbmlsim-core") or {}
    native_env = native["environment"]
    source = (native_env.get("sources") or {}).get("sbmlsim-core") or {}
    if version is None or native_env["packages"].get("sbmlsim-core") != version:
        return False
    if bindings.get("commit"):
        return source.get("commit") == bindings["commit"]
    return source.get("requested_revision") == f"v{version}"


def _same_release(reference: Mapping[str, Any], wasm: Mapping[str, Any]) -> bool:
    """Get whether a WebAssembly path ran the npm release of the Python bindings.

    sbmlsim-core publishes its bindings and its npm package from one tag, so
    the release is the same one when the version of the package is the one
    of the bindings, which were installed from a package index and not built
    from a commit of the repository.
    """
    environment = reference["environment"]
    version = environment["packages"].get("sbmlsim-core")
    bindings = (environment.get("sources") or {}).get("sbmlsim-core") or {}
    package = (wasm["environment"].get("wasm") or {}).get("package") or {}
    return (
        version is not None
        and not bindings.get("commit")
        and package.get("version") == version
        and str(wasm["engine"].get("version")) == version
    )


def _one_build(reference: Mapping[str, Any], document: Mapping[str, Any]) -> bool:
    """Get whether two measurements of the core ran one build of sbmlsim-core.

    Two measurements of the Python path (the native C model and the JIT) ran
    the bindings of one environment when they record the same version; a
    native path ran the build of the bindings by `_same_engine`.
    """
    if reference["environment"].get("python") and document["environment"].get("python"):
        version = reference["environment"]["packages"].get("sbmlsim-core")
        return (
            version is not None
            and document["environment"]["packages"].get("sbmlsim-core") == version
        )
    return _same_engine(reference, document)


def _on_glibc(*documents: Mapping[str, Any]) -> bool:
    """Get whether every measurement ran on glibc."""
    return all(d["environment"]["machine"].get("libc") == "glibc" for d in documents)


#: the model backends of the engine core which compute the same bits: the JIT
#: compiles the functions of the native C model, in the same operations
NATIVE_BACKENDS: Final = frozenset({m.NATIVE_C, m.NATIVE_JIT})


def _other_backend(reference: Mapping[str, Any], document: Mapping[str, Any]) -> bool:
    """Explicitly different model backends are separate numerical implementations.

    The native C model and the JIT are one implementation: the JIT compiles
    the functions of the C model, so a measurement of one is held to the bits
    of the other.
    """
    if document["engine"]["name"] != "core":
        return False
    # Historical Core measurements used Wasmtime model kernels. Keep their
    # comparison rule, without claiming their metadata verified a backend.
    left = reference["engine"].get("model_backend", "wasmtime-jit")
    right = document["engine"].get("model_backend", "wasmtime-jit")
    return left != right and not {left, right} <= NATIVE_BACKENDS


def _geometry_problem(
    reference: Mapping[str, Any], document: Mapping[str, Any]
) -> str | None:
    """Different model implementations must still materialize the identical workload."""
    for name in reference.get("outputs", {}):
        expected = reference["outputs"][name]
        observed = document.get("outputs", {}).get(name)
        if observed is None:
            return f"no output of the simulation '{name}'"
        if expected["columns"] != observed["columns"]:
            return f"the selections of '{name}' differ"
        left, right = _columns(expected), _columns(observed)
        if (
            "time" not in left
            or "time" not in right
            or not np.array_equal(left["time"], right["time"])
        ):
            return f"the output times of '{name}' differ"
    return None


def _medians(document: Mapping[str, Any]) -> dict[str, float]:
    """Get the medians of the phases of a measurement."""
    return {
        phase: float(document["timings"][phase]["median"])
        for phase in PHASES
        if phase in document.get("timings", {})
    }


def _compare_outputs(
    reference: Mapping[str, Any],
    document: Mapping[str, Any],
    names: Sequence[str],
    native: bool,
) -> tuple[dict[str, Any] | None, str | None]:
    """Compare the outputs of a measurement with the ones of the reference.

    Args:
        reference: the measurement of the Python path.
        document: the measurement of another path.
        names: the simulations whose outputs are compared.
        native: whether the native rule applies, else the scaled criterion.

    Returns:
        The agreement, the one of the first simulation which differs, else the
        one of the simulation `agreement` (else of the first), and what
        differs, `None` when everything agrees.
    """
    agreements: dict[str, dict[str, Any]] = {}
    problems: list[str] = []
    for name in names:
        ref_output = reference.get("outputs", {}).get(name)
        output = document.get("outputs", {}).get(name)
        if ref_output is None or output is None:
            problems.append(f"no output of the simulation '{name}'")
            continue
        if list(output["columns"]) != list(ref_output["columns"]):
            problems.append(f"the selections of '{name}' differ")
        ref_columns, columns = _columns(ref_output), _columns(output)
        ref_time, time = ref_columns.get("time"), columns.get("time")
        if (
            ref_time is None
            or time is None
            or ref_time.shape != time.shape
            or not np.array_equal(ref_time, time)
        ):
            problems.append(f"the output times of '{name}' differ")
        if native:
            agreement = native_agreement(
                ref_columns, columns, bitwise=_on_glibc(reference, document)
            )
        else:
            agreement = m.scaled_agreement(
                ref_columns, columns, absolute=benchmark.TIGHT_ABSOLUTE_TOLERANCE
            )
        if not agreement["passed"]:
            problems.append(
                f"the output of '{name}' differs (max rel. "
                f"{agreement['max_rel']}, max abs. {agreement['max_abs']}, "
                f"over its bound {agreement.get('ratio')}, "
                f"column {agreement['worst']})"
            )
        agreements[name] = agreement
    failing = [a for a in agreements.values() if not a["passed"]]
    chosen = (
        failing[0]
        if failing
        else agreements.get(tasks.AGREEMENT, next(iter(agreements.values()), None))
    )
    return chosen, "; ".join(problems) or None


def _task_sha(
    document: Mapping[str, Any],
    reference: Mapping[str, Any] | None,
    task_sha: str | None,
) -> str | None:
    """Get what differs of the task a measurement records, `None` when it is the task."""
    recorded = (document.get("task") or {}).get("sha256")
    expected = task_sha or ((reference or {}).get("task") or {}).get("sha256")
    if recorded is None or recorded != expected:
        return f"the measurement records the task {recorded}, not {expected}"
    return None


def _reference_row(
    document: Mapping[str, Any] | None,
    engine: str,
    corpus: str,
    model: str,
    task_sha: str | None,
) -> Row:
    """Check the Python path of an engine, the reference of a native path."""
    if document is None:
        return Row(corpus, model, "python", engine, "-", "missing", "no measurement")
    row = Row(corpus, model, "python", engine, "-", "pass", timings=_medians(document))
    problem = _task_sha(document, None, task_sha)
    if problem:
        row.outcome, row.message = "differs", problem
    elif document["status"]["code"] != m.OK:
        row.outcome, row.message = "not_compared", document["status"].get("message")
    return row


def _native_row(
    reference: Mapping[str, Any] | None,
    document: Mapping[str, Any] | None,
    engine: str,
    path: str,
    corpus: str,
    model: str,
    task: Mapping[str, Any] | None,
    allow_other_build: bool = False,
    unstable: str | None = None,
) -> tuple[Row, bool]:
    """Check a native path against the Python path of its engine; the row and whether outputs were compared.

    A Rust path of another build of the engine than the bindings of the
    Python path differs, unless `allow_other_build` compares it as another
    engine by the scaled criterion (a Rust path built on another revision).
    A difference of the outputs of a model the baseline lists as unstable
    (`unstable`, its reason) is `unstable`.
    """
    against = " ".join(NATIVE_PAIRS[engine, path])
    if document is None:
        return Row(
            corpus, model, path, engine, against, "missing", "no measurement"
        ), False
    row = Row(corpus, model, path, engine, against, "pass", timings=_medians(document))
    problem = _task_sha(document, reference, (task or {}).get("sha256"))
    if problem:
        row.outcome, row.message = "differs", problem
        return row, False
    if reference is None:
        row.outcome, row.message = "not_compared", "no measurement of the Python path"
        return row, False
    code, ref_code = document["status"]["code"], reference["status"]["code"]
    if (
        engine == "core"
        and document["engine"].get("model_backend") == m.NATIVE_JIT
        and code == m.UNSUPPORTED
    ):
        # a model the JIT refuses runs on the native C model: no row of the JIT
        row.outcome, row.message = "not_compared", document["status"].get("message")
        return row, False
    if (
        engine == "core"
        and path == "rust"
        and document["engine"].get("model_backend") == "native-c"
        and reference["engine"].get("model_backend") != "native-c"
        and code == m.UNSUPPORTED
    ):
        row.outcome, row.message = "not_compared", document["status"].get("message")
        return row, False
    if (
        path == "cpp"
        and code == m.UNSUPPORTED
        and _harness_refused(document, task, engine)
    ):
        row.outcome, row.message = "not_compared", document["status"].get("message")
        return row, False
    if code != ref_code:
        row.outcome = "differs"
        row.message = (
            f"the status is '{code}', the Python path's '{ref_code}': "
            f"{document['status'].get('message') or reference['status'].get('message')}"
        )
        return row, False
    if code != m.OK:
        row.outcome = "not_compared"
        row.message = document["status"].get("message")
        return row, False
    options = _options_problem(reference, document, task)
    if options:
        row.outcome, row.message = "differs", options
        return row, False
    if path in WASM_PATHS:
        native = _same_release(reference, document)
    else:
        native = m.base_path(path) != "rust" or _same_engine(reference, document)
    other_build = (
        "another build of the engine than the Python bindings "
        f"({document['engine']['version']} against {reference['engine']['version']})"
    )
    row.other_build = not native
    if not native and not allow_other_build:
        # the bitwise equivalence of the two paths needs one build of the engine
        row.outcome = "differs"
        row.message = (
            f"{other_build}: the native rule needs the build of the bindings, "
            "--allow-other-build compares it as another engine"
        )
        return row, False
    row.other_backend = _other_backend(reference, document)
    if row.other_backend and (geometry := _geometry_problem(reference, document)):
        row.outcome, row.message = "differs", geometry
        return row, False
    exact = native and not row.other_backend
    names = sorted(reference.get("outputs", {})) if exact else [tasks.AGREEMENT]
    if engine == "opencor":
        names = [tasks.TIMED, tasks.AGREEMENT]
    agreement, problem = _compare_outputs(reference, document, names, exact)
    if engine == "opencor" and problem and agreement:
        agreement["passed"] = False
    row.agreement = agreement
    if problem and unstable is not None:
        row.outcome = "unstable"
        row.message = f"{problem}; unstable in the baseline: {unstable}"
    elif problem:
        row.outcome, row.message = "differs", problem
    elif not native:
        row.message = f"{other_build}, compared as another engine"
    elif row.other_backend:
        row.message = "different model backends, compared by strict numerical agreement"
    return row, True


def _wasm_row(
    chromium: Mapping[str, Any] | None,
    node: Mapping[str, Any] | None,
    corpus: str,
    model: str,
) -> tuple[Row | None, bool]:
    """Check the WebAssembly path in Node against the one in Chromium bit for bit; the row and whether outputs were compared.

    Both run the same `engine.wasm`, `mathlib.wasm` and `model.wasm` of one
    release on V8, and WebAssembly computes the same bits on every host, so
    the outputs of every simulation of the task are equal bit for bit, and
    the modules and the compiled model are the same files. No row without
    both measurements: a missing one is the row of its own path.
    """
    if chromium is None or node is None:
        return None, False
    against = f"core {WASM_PATHS[0]}"
    row = Row(corpus, model, WASM_PATHS[1], "core", against, "pass")
    if chromium["status"]["code"] != m.OK or node["status"]["code"] != m.OK:
        row.outcome = (
            "not_compared"
            if chromium["status"]["code"] == node["status"]["code"]
            else "differs"
        )
        row.message = node["status"].get("message") or chromium["status"].get("message")
        return row, False
    left, right = chromium["environment"]["wasm"], node["environment"]["wasm"]
    for name, key in (
        ("modules", "modules"),
        ("model", "model"),
        ("package", "package"),
    ):
        if left.get(key) != right.get(key):
            row.outcome = "differs"
            row.message = f"the {name} of the two WebAssembly paths differ"
            return row, False
    agreements: list[dict[str, Any]] = []
    problems: list[str] = []
    for name in sorted(chromium.get("outputs", {})):
        expected, observed = (
            chromium["outputs"][name],
            node.get("outputs", {}).get(name),
        )
        if observed is None:
            problems.append(f"no output of the simulation '{name}'")
            continue
        if list(observed["columns"]) != list(expected["columns"]):
            problems.append(f"the selections of '{name}' differ")
        # WebAssembly is one machine wherever it runs: bit for bit off glibc as well
        found = native_agreement(_columns(expected), _columns(observed), bitwise=True)
        if not found["passed"]:
            problems.append(
                f"the output of '{name}' differs (max rel. {found['max_rel']}, "
                f"column {found['worst']})"
            )
        agreements.append(found)
    failing = [a for a in agreements if not a["passed"]]
    agreement = failing[0] if failing else (agreements[-1] if agreements else None)
    problem = "; ".join(problems) or None
    row.agreement = agreement
    if problem:
        row.outcome, row.message = "differs", problem
    else:
        row.message = "the same modules, bit for bit on every simulation"
    return row, True


#: the start of the message of a C++ measurement whose model roadrunner cannot
#: load (`native/cpp/src/main.cpp`), an `unsupported` which is no refusal of
#: the harness
CPP_LOAD_FAILURE: Final = "roadrunner cannot load the model: "


def _harness_refused(
    document: Mapping[str, Any], task: Mapping[str, Any] | None, engine: str
) -> bool:
    """Get whether a C++ harness refused a task: the reason of the task, else of the measurement.

    The harness of roadrunner answers a task it does not execute
    (`roadrunner.unsupported` of the task) with the status `unsupported` and
    that reason; without the task (a check without `--tasks`) the reason of
    the measurement tells it, every `unsupported` but a model roadrunner
    cannot load. The C++ path of AMICI refuses a task the Python path of
    AMICI did not simulate, which has no replay (`amici_path.NO_REPLAY`).
    """
    if engine == "amici":
        from sbmlsim_compare.native.amici_path import NO_REPLAY

        return document["status"].get("message") == NO_REPLAY
    if engine == "opencor":
        from sbmlsim_compare.engine import OPENCOR_EVENTS
        from sbmlsim_compare.native.opencor_path import NO_REPLAY as NO_OPENCOR_REPLAY

        return document["status"].get("message") in (NO_OPENCOR_REPLAY, OPENCOR_EVENTS)
    if task is not None and task.get("roadrunner") is not None:
        return bool(task["roadrunner"].get("unsupported"))
    message = str(document["status"].get("message") or "")
    return bool(message) and not message.startswith(CPP_LOAD_FAILURE)


def _options_problem(
    reference: Mapping[str, Any],
    document: Mapping[str, Any],
    task: Mapping[str, Any] | None,
) -> str | None:
    """Get how the options a native path compiled the model with differ, `None` if not.

    The options of the engine (`engine.options`, e.g. the optimization level
    of the JIT of roadrunner) must be the ones of the Python path of the
    engine and, for the C++ path, the level the task names: the outputs of
    two levels can agree bit for bit while the timings measure other code.
    """
    backends = {
        document["engine"].get("model_backend"),
        reference["engine"].get("model_backend"),
    }
    if (
        document["engine"]["name"] == "core"
        and _one_build(reference, document)
        and backends <= NATIVE_BACKENDS
    ):
        if backends == {m.NATIVE_C}:
            build = document["environment"].get("native_model") or {}
            expected = reference["environment"].get("native_model") or {}
            for key in (
                "source_sha256",
                "library_sha256",
                "compiler",
                "compiler_flags",
            ):
                if not build.get(key) or build[key] != expected.get(key):
                    return f"native C build differs from the Python path in {key}"
        counters = document["simulation"].get("core_stats") or {}
        reference_counters = reference["simulation"].get("core_stats") or {}
        if (
            set(counters) != {tasks.TIMED, tasks.AGREEMENT}
            or counters != reference_counters
        ):
            return (
                "the solver counters differ from the reference "
                f"({' and '.join(sorted(backends))})"
            )
    if document["engine"]["name"] == "opencor" and document["simulation"].get(
        "absolute_tolerances"
    ) != reference["simulation"].get("absolute_tolerances"):
        return "the OpenCOR paths recorded different applied absolute tolerances"
    ours = document["engine"].get("options") or {}
    theirs = reference["engine"].get("options") or {}
    if ours != theirs:
        return (
            f"the engine compiled the model with {ours or 'no options'}, the Python "
            f"path with {theirs or 'no options'}"
        )
    level = ((task or {}).get("roadrunner") or {}).get("jit_optimization")
    if (
        document["engine"]["name"] == "roadrunner"
        and level is not None
        and ours.get("jit_optimization") != level
    ):
        return (
            f"the engine compiled the model at {ours.get('jit_optimization')}, the "
            f"task at {level}"
        )
    return None


def _no_common_columns(core: Mapping[str, Any], document: Mapping[str, Any]) -> bool:
    """Whether the agreement of a native path shares no column with the core's.

    A path whose output is the values of its own engine, e.g. the states and
    the expressions of AMICI of the C++ path of AMICI, has no column of the
    model in common with the core and no agreement with it, which is not a
    difference of the two engines. The time is not such a column: every
    output has it, and it alone compares nothing.
    """
    names = (core.get("outputs") or {}).get(tasks.AGREEMENT) or {}
    theirs = (document.get("outputs") or {}).get(tasks.AGREEMENT) or {}
    columns = set(names.get("columns") or ()) - {"time"}
    shared = columns & (set(theirs.get("columns") or ()) - {"time"})
    return bool(columns) and not shared


def _core_row(
    core: Mapping[str, Any] | None,
    document: Mapping[str, Any] | None,
    corpus: str,
    model: str,
    baselines: Mapping[str, Mapping[str, Any]],
    engine_path: tuple[str, str] = BASELINE_PATH,
) -> Row:
    """Check the agreement of the C++ path with the engine core against its baseline.

    The outcome must be the one of the baseline (`changed` otherwise), and a
    recorded difference must not grow beyond `GROWTH` times its recorded size
    (`changed` as well); a model of the unstable list of the baseline is no
    finding whatever its outcome.
    """
    engine, path = engine_path
    row = Row(corpus, model, path, engine, "core python", "pass")
    if (
        core is None
        or document is None
        or core["status"]["code"] != m.OK
        or document["status"]["code"] != m.OK
    ):
        row.core_outcome = "not_compared"
    elif problem := _task_sha(document, core, None):
        row.outcome, row.message = "differs", problem
        return row
    elif _no_common_columns(core, document):
        # the native path of AMICI measures the states and the expressions of
        # AMICI and not the selections of the model, so it shares no column
        # with the core and there is nothing to compare; reporting every
        # column as a difference would read as a disagreement of the engines
        row.core_outcome = "not_compared"
        row.message = (
            "no column of the core: the path measures the values of its engine "
            "and not the selections of the model"
        )
    else:
        agreement, problem = _compare_outputs(core, document, [tasks.AGREEMENT], False)
        row.agreement = agreement
        row.core_outcome = "differs" if problem else "pass"
        row.message = problem
        if problem and row.agreement:
            row.agreement["passed"] = False
    if engine_path != BASELINE_PATH:
        if row.core_outcome == "not_compared":
            row.outcome = "not_compared"
        elif row.agreement is None:
            row.outcome = "missing"
        else:
            row.outcome = "new"
            row.message = f"{row.core_outcome}, no baseline" + (
                f": {row.message}" if row.message else ""
            )
        return row
    detail = f": {row.message}" if row.message else ""
    baseline = baselines.get(corpus)
    row.baseline = None if baseline is None else baseline["outcomes"].get(model)
    if baseline is None or row.baseline is None:
        row.outcome = "new"
        row.message = f"{row.core_outcome}, no baseline{detail}"
        return row
    if model in baseline.get("unstable", []):
        row.message = f"{row.core_outcome}, unstable in the baseline{detail}"
        return row
    if row.baseline != row.core_outcome:
        row.outcome = "changed"
        row.message = (
            f"the agreement with the core is '{row.core_outcome}', the baseline "
            f"'{row.baseline}'{detail}"
        )
        return row
    grown = _growth(row.agreement, baseline.get("differences", {}).get(model))
    if grown:
        row.outcome = "changed"
        row.message = grown
    elif row.core_outcome != "pass":
        row.message = f"{row.core_outcome}, as in the baseline{detail}"
    return row


def _growth(
    agreement: Mapping[str, Any] | None, recorded: Mapping[str, Any] | None
) -> str | None:
    """Get how a difference grew beyond `GROWTH` times its recorded size, `None` if not.

    Under the mixed criterion the largest difference of a column over its
    bound is compared with the one the baseline recorded for the model, and
    grows from the criterion, 1, when the baseline recorded it as 0: a column
    at the absolute tolerance moves with the accuracy of the integration and
    is no finding while it is within its bound. A baseline recorded before
    the mixed criterion has no ratio, and its largest relative and absolute
    differences are compared one by one, each growing from the criterion
    before it (2.7e-7 relative, the absolute tolerance 1e-12), so a model
    which agrees bit for bit is no finding for a difference well inside the
    criterion.
    """
    if not agreement or not recorded:
        return None
    floors = (
        {"ratio": 1.0}
        if agreement.get("ratio") is not None and "ratio" in recorded
        else {
            "max_rel": m.AGREEMENT_RTOL,
            "max_abs": benchmark.TIGHT_ABSOLUTE_TOLERANCE,
        }
    )
    for key, floor in floors.items():
        now, before = agreement.get(key), recorded.get(key)
        if now is None:
            continue
        limit = GROWTH * max(float(before or 0.0), floor)
        if float(now) > limit:
            what = (
                "difference over its bound"
                if key == "ratio"
                else f"{key.replace('_', ' ')}. difference"
            )
            return (
                f"the {what} to the core grew to {now:.3g} "
                f"(column {agreement.get('worst')}), beyond {GROWTH:g} times the "
                f"baseline's {before if before is not None else 0:.3g}"
            )
    return None


def baseline_file(directory: Path, corpus: str) -> Path:
    """Get the baseline of the agreement of the C++ path with the core of a corpus."""
    engine, path = BASELINE_PATH
    return Path(directory) / corpus / f"{engine}-{path}.json"


def read_baselines(
    directory: Path, corpora: Iterable[str]
) -> dict[str, dict[str, Any]]:
    """Get the baselines of the corpora which have one, by corpus."""
    found = {}
    for corpus in corpora:
        file = baseline_file(directory, corpus)
        if file.is_file():
            found[corpus] = json.loads(file.read_text(encoding="utf-8"))
    return found


class BaselineRefused(ValueError):
    """A check whose agreements must not become a baseline."""


def write_baselines(result: CheckResult, directory: Path) -> list[Path]:
    """Write the agreement of the C++ path with the core of every corpus as its baseline.

    A difference of two paths is a finding and never a baseline: a check with
    a native path which is `missing` or `differs` is refused. The outcomes of
    a run are merged into the baseline of its corpus at the same version, so a
    run of some models (`native tasks --models`) keeps the others and the
    unstable list; a baseline of another version of the corpus is replaced,
    and so are the models of a run of every model of its set (`complete` of
    the result), which drops a model which left the set at the same version
    (the benchmark and the dosed simulations, whose versions are fixed).
    Every model records its outcome and its largest differences with their
    column (`differences`), from which a later run may not grow beyond
    `GROWTH` times.

    Args:
        result: the check.
        directory: the directory of the baselines.

    Returns:
        The baselines written.

    Raises:
        BaselineRefused: for a check with a difference of two paths, or one
            which compared nothing.
    """
    findings = [r for r in result.rows if r.against != "core python" or r.path != "cpp"]
    findings = [r for r in findings if r.outcome in ("missing", "differs")]
    if result.compared == 0:
        raise BaselineRefused("The check compared nothing, which is no baseline.")
    if findings:
        named = ", ".join(f"{r.model} ({r.path}: {r.outcome})" for r in findings[:5])
        raise BaselineRefused(
            f"The check has {len(findings)} differences of two paths, which are "
            f"findings and no baseline: {named}."
        )
    engine, path = BASELINE_PATH
    by_corpus: dict[str, dict[str, Row]] = defaultdict(dict)
    for row in result.rows:
        if (
            (row.engine, row.path) == BASELINE_PATH
            and row.against == "core python"
            and row.core_outcome
        ):
            by_corpus[row.corpus][row.model] = row
    written = []
    for corpus, rows in sorted(by_corpus.items()):
        file = baseline_file(directory, corpus)
        version = result.versions.get(corpus)
        previous = (
            json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
        )
        if previous.get("version") != version:
            previous = {}
        if corpus in result.complete:
            # every model of the set ran: a model of the baseline which did not
            # left the set
            kept = set(rows)
            previous = {
                **previous,
                "outcomes": {
                    k: v for k, v in previous.get("outcomes", {}).items() if k in kept
                },
                "differences": {
                    k: v
                    for k, v in previous.get("differences", {}).items()
                    if k in kept
                },
                "unstable": [k for k in previous.get("unstable", []) if k in kept],
            }
        outcomes = dict(previous.get("outcomes", {}))
        differences = dict(previous.get("differences", {}))
        for model, row in rows.items():
            outcomes[model] = str(row.core_outcome)
            agreement = row.agreement or {}
            differences[model] = {
                "max_rel": agreement.get("max_rel"),
                "max_abs": agreement.get("max_abs"),
                "ratio": agreement.get("ratio"),
                "worst": agreement.get("worst"),
            }
        ordered = dict(sorted(outcomes.items()))
        content = {
            "schema": BASELINE_SCHEMA,
            "corpus": corpus,
            "version": version,
            "engine": engine,
            "path": path,
            "against": {
                "engine": "core",
                "path": "python",
                "simulation": tasks.AGREEMENT,
            },
            "criterion": {
                "kind": m.MIXED,
                "absolute": benchmark.TIGHT_ABSOLUTE_TOLERANCE,
                "relative": m.AGREEMENT_RTOL,
            },
            "growth": GROWTH,
            "n_models": len(ordered),
            "n_passed": sum(1 for v in ordered.values() if v == "pass"),
            "outcomes": ordered,
            "differences": dict(sorted(differences.items())),
            "unstable": sorted(previous.get("unstable", [])),
        }
        if previous.get("native_unstable"):
            content["native_unstable"] = previous["native_unstable"]
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(content, indent=1) + "\n", encoding="utf-8")
        written.append(file)
    return written


def check(
    documents: Iterable[Mapping[str, Any]],
    paths: Sequence[str] = DEFAULT_PATHS,
    tasks_directory: Path | None = None,
    baselines: Path = BASELINES,
    allow_other_build: bool = False,
    engines: Sequence[str] = DEFAULT_ENGINES,
) -> CheckResult:
    """Check that the paths of every model measured the same simulation, see the module.

    Args:
        documents: the measurements; the ones of the native benchmark are read.
        paths: the native paths which must have measured every task; the
            Python path of an engine is checked when one of its native paths is.
        tasks_directory: the directory of the tasks: every task must be
            measured, and every measurement must record its sha256.
        baselines: the directory of the baselines of the agreement of the C++
            path with the engine core.
        allow_other_build: compare a Rust path of another build of the engine
            than the bindings by the scaled criterion, saying so, instead of
            reporting it as a difference (the run on the head of
            develop of sbmlsim-core).
        engines: the engines whose native paths of `paths` are checked.

    Returns:
        The check.
    """
    by_model: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for document in documents:
        if "task" in document:
            key = (document["corpus"]["name"], str(document["model"]["id"]))
            by_model[key].append(document)
    return _check_models(
        (by_model[key] for key in sorted(by_model)),
        paths,
        tasks_directory,
        baselines,
        allow_other_build,
        engines,
    )


def check_directory(
    out: Path,
    paths: Sequence[str] = DEFAULT_PATHS,
    tasks_directory: Path | None = None,
    baselines: Path = BASELINES,
    allow_other_build: bool = False,
    engines: Sequence[str] = DEFAULT_ENGINES,
) -> CheckResult:
    """Check the measurements of a directory model by model, see `check`.

    The measurements of one model are held at a time (`measurement.read_by_model`)
    and of the tasks their sha256 and what the C++ harness reads of them: the
    native benchmark of BioModels writes gigabytes of measurements and tasks,
    more than the memory of a runner holds at once, whose check ended the
    runner. The result is the one of `check` of all of them.
    """
    return _check_models(
        m.read_by_model(out),
        paths,
        tasks_directory,
        baselines,
        allow_other_build,
        engines,
    )


def _task_summary(task: Mapping[str, Any]) -> dict[str, Any]:
    """Get what the check reads of a task: its sha256 and the block of roadrunner."""
    return {"sha256": task.get("sha256"), "roadrunner": task.get("roadrunner")}


def _check_models(
    models: Iterable[Sequence[Mapping[str, Any]]],
    paths: Sequence[str],
    tasks_directory: Path | None,
    baselines: Path,
    allow_other_build: bool,
    engines: Sequence[str] = DEFAULT_ENGINES,
) -> CheckResult:
    """Check the measurements of models, given the ones of a model at a time, see `check`."""
    versions: dict[str, str] = {}
    found_tasks: dict[tuple[str, str], dict[str, Any]] = {}
    complete: set[str] = set()
    if tasks_directory is not None:
        for index in sorted(Path(tasks_directory).glob(f"*/{tasks.INDEX_FILE}")):
            content = json.loads(index.read_text(encoding="utf-8"))
            if content.get("complete"):
                complete.add(str(content["corpus"]["name"]))
        for file in tasks.task_files(tasks_directory):
            task = tasks.read_task(file)
            key = (task["corpus"]["name"], str(task["model"]["id"]))
            found_tasks[key] = _task_summary(task)
            versions.setdefault(key[0], task["corpus"]["version"])
    natives = [
        (engine, path)
        for engine, path in NATIVE_PAIRS
        if m.base_path(path) in paths and engine in engines
    ]
    known: dict[str, dict[str, Any]] = {}
    looked: set[str] = set()
    rows: list[Row] = []
    compared = 0
    seen: set[tuple[str, str]] = set()

    def model_rows(
        corpus: str, model: str, found: Mapping[tuple[str, str], Mapping[str, Any]]
    ) -> None:
        nonlocal compared
        if corpus not in looked:
            looked.add(corpus)
            known.update(read_baselines(baselines, {corpus}))
        task = found_tasks.get((corpus, model))
        task_sha = None if task is None else task["sha256"]
        # the Python path of every engine of a native path checked, the one
        # of the core, the reference of every engine, when it is checked, and
        # the one of every engine without a native path (`PYTHON_ENGINES`,
        # empty since COPASI has a C++ path)
        for engine in dict.fromkeys(
            [
                *(["core"] if "core" in engines else []),
                *(e for e, _ in natives),
                *(e for e in PYTHON_ENGINES if e in engines and "python" in paths),
            ]
        ):
            rows.append(
                _reference_row(
                    found.get((engine, "python")), engine, corpus, model, task_sha
                )
            )
        for engine, path in natives:
            reference = found.get(NATIVE_PAIRS[engine, path])
            row, was_compared = _native_row(
                reference,
                found.get((engine, path)),
                engine,
                path,
                corpus,
                model,
                task if task is not None else {"sha256": None},
                allow_other_build,
                _native_unstable(known.get(corpus), engine, path, model),
            )
            rows.append(row)
            compared += int(was_compared)
        # the two WebAssembly paths run the same modules: bit for bit on every
        # simulation of the task
        if all(("core", path) in natives for path in WASM_PATHS):
            row, was_compared = _wasm_row(
                found.get(("core", WASM_PATHS[0])),
                found.get(("core", WASM_PATHS[1])),
                corpus,
                model,
            )
            if row is not None:
                rows.append(row)
                compared += int(was_compared)
        # every native path of an engine other than the core is compared with
        # the core on the simulation of the agreement; the Rust path of the
        # core is compared with its own Python path and not with itself
        for engine_path in natives:
            if engine_path[0] == "core":
                continue
            rows.append(
                _core_row(
                    found.get(("core", "python")),
                    found.get(engine_path),
                    corpus,
                    model,
                    known,
                    engine_path,
                )
            )

    for documents in models:
        by_key: dict[tuple[str, str], dict[tuple[str, str], Mapping[str, Any]]] = (
            defaultdict(dict)
        )
        for document in documents:
            if "task" not in document:
                continue  # a measurement of the Python benchmark or of a corpus
            m.validate(document)
            key = (document["corpus"]["name"], str(document["model"]["id"]))
            by_key[key][document["engine"]["name"], m.row_path(document)] = document
            versions[key[0]] = document["corpus"]["version"]
        for (corpus, model), found in by_key.items():
            seen.add((corpus, model))
            model_rows(corpus, model, found)
    for corpus, model in sorted(set(found_tasks) - seen):
        model_rows(corpus, model, {})
    # the rows in the order of the models, the rows of a model in their order
    order = {
        key: k for k, key in enumerate(sorted({(r.corpus, r.model) for r in rows}))
    }
    rows.sort(key=lambda r: order[r.corpus, r.model])
    return CheckResult(
        rows=rows, compared=compared, versions=versions, complete=complete
    )


def _native_unstable(
    baseline: Mapping[str, Any] | None, engine: str, path: str, model: str
) -> str | None:
    """Get the reason a baseline lists the comparison of a native path of a model as unstable, `None` without one."""
    if baseline is None or (engine, path) != BASELINE_PATH:
        return None
    entry = baseline.get("native_unstable", {}).get(model)
    if entry is None:
        return None
    reason = str(entry.get("reason") or "no reason given")
    return f"{reason} ({entry['issue']})" if entry.get("issue") else reason


def record_agreements(result: CheckResult, out: Path) -> list[Path]:
    """Write the agreements of the check into the measurements of a directory.

    A native path gets `agreement.python`, its agreement with the Python path
    of its engine; the Rust path gets the same as `agreement.core`, and the
    C++ path its agreement with the engine core as `agreement.core`.

    Args:
        result: the check.
        out: the directory of the measurements.

    Returns:
        The measurements written.
    """
    by_key: dict[tuple[str, str, str, str, str], Row] = {
        (r.corpus, r.model, r.engine, r.path, r.against): r
        for r in result.rows
        if r.agreement
        or (r.engine, r.path, r.against) == ("opencor", "cpp", "core python")
    }
    written = []
    # one measurement at a time: the files are listed first, since every one
    # written replaces its file
    for file in sorted(Path(out).rglob("*.json")):
        document = m.load_measurement(file)
        if document is None or "task" not in document:
            continue
        engine_path = (document["engine"]["name"], m.row_path(document))
        if engine_path[1] == "python":
            continue
        key = (document["corpus"]["name"], str(document["model"]["id"]), *engine_path)
        native = by_key.get((*key, " ".join(NATIVE_PAIRS.get(engine_path, ("", "")))))
        core = by_key.get((*key, "core python"))
        if native is None and core is None:
            continue
        if native is not None:
            document["agreement"]["python"] = dict(native.agreement or {})
            if native.outcome == "unstable":
                reason = str(native.message).partition("unstable in the baseline: ")[2]
                document["agreement"]["python"]["unstable"] = reason
            if engine_path[0] == "core":
                # a row of the core: its reference is the core itself
                document["agreement"]["core"] = dict(native.agreement or {})
        if core is not None:
            document["agreement"]["core"] = (
                dict(core.agreement) if core.agreement else None
            )
        written.append(m.write(document, out))
    return written


def _seconds(value: float | None) -> str:
    """Get seconds in a table, `-` without."""
    return "-" if value is None else f"{value:.3g}"


def markdown(result: CheckResult) -> str:
    """Get the check as a markdown table, the tasks not simulated and a summary.

    The table has a row per model, path and reference: the outcome, the
    agreement and the medians of the phases, so the difference of two paths
    of a model is read across its rows. Below it, the tasks every native path
    did not simulate, counted per corpus with their reasons, the verdict and
    the overhead of the Python layer of both engines.
    """
    lines = [
        "| corpus | model | engine | path | against | outcome | criterion | max rel. diff. | max abs. diff. | "
        + " | ".join(f"{phase} s" for phase in PHASES)
        + " | message |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | "
        + " | ".join("---" for _ in PHASES)
        + " | --- |",
    ]
    for row in result.rows:
        agreement = row.agreement or {}
        criterion = (agreement.get("criterion") or {}).get("kind", "-")
        cells = [
            row.corpus,
            row.model,
            engine_name(row.engine),
            row.path,
            engine_path_name(row.against),
            row.outcome,
            criterion,
            _seconds(agreement.get("max_rel")) if agreement else "-",
            _seconds(agreement.get("max_abs")) if agreement else "-",
            *(_seconds(row.timings.get(phase)) for phase in PHASES),
            (row.message or "").replace("|", "/"),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    lines += [""]
    lines += not_simulated(result)
    outcomes: Counter[str] = Counter(row.outcome for row in result.rows)
    summary = ", ".join(f"{k} {v}" for k, v in sorted(outcomes.items()))
    verdict = "passed" if result.passed else "FAILED"
    if result.compared == 0:
        verdict += " (nothing was compared)"
    lines += [f"{verdict}: {result.compared} comparisons, {summary}."]
    for engine, native in NATIVE_PAIRS:
        if m.base_path(native) == "python":
            continue  # the JIT against the native C model: no Python layer
        if native in WASM_PATHS:
            lines += ["", _wasm_ratio(result, native)]
            continue
        overhead = _overhead(result, engine, native)
        if overhead:
            lines += ["", overhead]
    return "\n".join(lines) + "\n"


def _wasm_ratio(result: CheckResult, path: str) -> str:
    """Get the median ratio of the timed simulation of a WebAssembly path over the Python path of the core.

    Only the models whose WebAssembly path agreed with the Python path enter it.
    """
    by_model: dict[tuple[str, str], dict[str, float]] = defaultdict(dict)
    passed = set()
    for row in result.rows:
        if row.engine != "core" or "simulate" not in row.timings:
            continue
        if row.path == "python" and row.against == "-":
            by_model[row.corpus, row.model]["python"] = row.timings["simulate"]
        elif row.path == path and row.against == "core python":
            by_model[row.corpus, row.model][path] = row.timings["simulate"]
            if row.outcome == "pass":
                passed.add((row.corpus, row.model))
    ratios = [
        paths[path] / paths["python"]
        for key, paths in by_model.items()
        if key in passed and paths.get("python") and path in paths
    ]
    if not ratios:
        return ""
    return (
        f"The {path} path takes {statistics.median(ratios):.3g} times the time of the Python "
        f"path of {engine_name('core')} on a timed simulation (the median over "
        f"{len(ratios)} models which agreed)."
    )


def not_simulated(result: CheckResult) -> list[str]:
    """Get the tasks a native path did not simulate, counted per corpus with the reasons."""
    counts: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    totals: Counter[tuple[str, str]] = Counter()
    for row in result.rows:
        if (
            row.against == "-"
            or (row.path, row.against) == ("cpp", "core python")
            or row.against == f"core {WASM_PATHS[0]}"
        ):
            continue  # a reference, or a row of a path against another engine or runtime
        totals[row.corpus, f"{row.engine} {row.path}"] += 1
        if row.outcome == "not_compared":
            reason = (row.message or "").split(":")[0]
            counts[row.corpus, f"{row.engine} {row.path}"][reason] += 1
    lines = []
    for (corpus, path), total in sorted(totals.items()):
        found = counts.get((corpus, path))
        if not found:
            continue
        reasons = "; ".join(f"{n} {reason}" for reason, n in found.most_common())
        lines.append(
            f"The {engine_path_name(path)} path did not simulate {sum(found.values())} of the "
            f"{total} tasks of {corpus}: {reasons}."
        )
    return [*lines, ""] if lines else []


def _overhead(result: CheckResult, engine: str, native: str) -> str:
    """Get the median ratio of the timed simulation of the Python path over a native path.

    A model whose native path ran another build of the engine is left out:
    the ratio is the cost of the Python layer on one build only.
    """
    reference = NATIVE_PAIRS[engine, native][1]
    by_model: dict[tuple[str, str], dict[str, float]] = defaultdict(dict)
    other = set()
    other_backend = False
    for row in result.rows:
        if (
            row.engine != engine
            or row.path not in (reference, native)
            or row.against
            not in (
                "-",
                " ".join(NATIVE_PAIRS[engine, native]),
                " ".join(NATIVE_PAIRS.get((engine, reference), ())),
            )
        ):
            continue
        if row.path == native and (row.other_build or row.other_backend):
            other.add((row.corpus, row.model))
            other_backend |= row.other_backend
        if "simulate" in row.timings:
            by_model[row.corpus, row.model][row.path] = row.timings["simulate"]
    ratios = [
        paths[reference] / paths[native]
        for key, paths in by_model.items()
        if key not in other and reference in paths and paths.get(native)
    ]
    difference = "another build or model backend" if other_backend else "another build"
    left_out = (
        f"; {len(other)} models of {difference} of the engine left out" if other else ""
    )
    if not ratios:
        return (
            f"The {native} path ran {difference} of {engine_name(engine)} than the Python path "
            "on every model, so their timings are no cost of the Python layer."
            if other
            else ""
        )
    return (
        f"The timed simulation of the {'Python' if reference == 'python' else reference} "
        f"path of {engine_name(engine)} takes "
        f"{statistics.median(ratios):.3g} times the one of the {native} path "
        f"(median over {len(ratios)} models{left_out})."
    )


def to_json(result: CheckResult) -> str:
    """Get the check as JSON."""
    return json.dumps(
        {
            "passed": result.passed,
            "compared": result.compared,
            "rows": [asdict(row) for row in result.rows],
        },
        indent=1,
    )

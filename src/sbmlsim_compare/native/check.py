"""The equivalence check of the native benchmark: did the three paths measure the same simulation?

The measurements of a model are grouped by their corpus and model id: the
Python path of the engine core (`core`, `python`) is the reference, the Rust
path of the same engine (`core`, `rust`) and the C++ path of libroadrunner
(`roadrunner`, `cpp`) are compared with it. For every model and path:

- the measurement must exist (`missing` otherwise) and record the task of the
  reference, the same sha256 (`differs`), and, when the directory of the tasks
  is given, the sha256 of the task file, whose content and SBML are checked
  (`tasks.read_task`);
- its output must have the columns of the reference, i.e. the same
  selections, and the same output times;
- its output must agree with the one of the reference:

  - Rust against Python, the same engine: by the native rule, every value
    bit for bit equal where both ran on glibc and within a relative 1e-7
    elsewhere (`NATIVE_RTOL`, the rule of the tests of sbmlsim-core, whose
    native engine takes the `pow` of the C library), on every simulation of
    the task. When the Rust path ran another build of the engine than the
    bindings of the Python path (the weekly run on the head of develop of
    sbmlsim-core), it is compared as another engine is, below, and says so.
  - C++ against Python, another engine: by the scaled criterion of the
    Python benchmark (`measurement.scaled_agreement`: the largest difference
    of a column over its largest magnitude in the core at most 2.7e-7, a
    column which is zero in the core within the absolute tolerance 1e-12),
    on the simulation `agreement`, integrated at atol 1e-12 and rtol 1e-10.

A measurement whose status is not `ok` is compared by its status: the Rust
path must have the status of the Python path; the C++ path of a model the
reference did not simulate, or which the harness does not simulate, is not
compared (`not_compared`). A mismatch is a finding, never a new baseline: the
check fails (`CheckResult.passed`), and it fails as well when nothing was
compared at all. The agreements are written into the measurements of the
native paths (`agreement.core`), which the reports read.
"""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare import benchmark
from sbmlsim_compare import measurement as m
from sbmlsim_compare.native import outputs, tasks

#: the relative difference of two native builds of one engine which do not
#: run on glibc (macOS, windows), the rule of the tests of sbmlsim-core
NATIVE_RTOL: Final = 1e-7

#: the paths of the check by name: the engine of the path
PATH_ENGINES: Final[dict[str, str]] = {
    "python": "core",
    "rust": "core",
    "cpp": "roadrunner",
}

#: the outcomes which fail the check
FAILING: Final = ("missing", "differs")

#: the phases of the table of the check
PHASES: Final = ("compile", "instantiate", "load", "simulate")


@dataclass
class Row:
    """The check of one path of one model.

    Attributes:
        corpus: the corpus.
        model: the id of the model.
        path: the path.
        engine: the engine of the path.
        outcome: `pass`, `differs`, `missing` or `not_compared`.
        message: what differs, or why it was not compared.
        agreement: the agreement with the reference, `None` without one.
        timings: the medians of the phases in seconds.
    """

    corpus: str
    model: str
    path: str
    engine: str
    outcome: str
    message: str | None = None
    agreement: dict[str, Any] | None = None
    timings: dict[str, float] = field(default_factory=dict)


@dataclass
class CheckResult:
    """The equivalence check of a directory of measurements.

    Attributes:
        rows: a row per model and path, in the order of the models.
        compared: the comparisons of outputs which were made.
    """

    rows: list[Row]
    compared: int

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

    The same version of sbmlsim-core, built from the tag of that release.
    """
    version = reference["environment"]["packages"].get("sbmlsim-core")
    native_env = native["environment"]
    source = (native_env.get("sources") or {}).get("sbmlsim-core") or {}
    return (
        version is not None
        and native_env["packages"].get("sbmlsim-core") == version
        and source.get("requested_revision") == f"v{version}"
    )


def _on_glibc(*documents: Mapping[str, Any]) -> bool:
    """Get whether every measurement ran on glibc."""
    return all(d["environment"]["machine"].get("libc") == "glibc" for d in documents)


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


def _check_path(
    reference: Mapping[str, Any] | None,
    document: Mapping[str, Any] | None,
    path: str,
    corpus: str,
    model: str,
    task_sha: str | None,
) -> tuple[Row, bool]:
    """Check one path of one model; the row and whether outputs were compared."""
    engine = PATH_ENGINES[path]
    if document is None:
        return Row(corpus, model, path, engine, "missing", "no measurement"), False
    row = Row(corpus, model, path, engine, "pass", timings=_medians(document))
    recorded = (document.get("task") or {}).get("sha256")
    expected = task_sha or ((reference or {}).get("task") or {}).get("sha256")
    if recorded is None or recorded != expected:
        row.outcome = "differs"
        row.message = f"the measurement records the task {recorded}, not {expected}"
        return row, False
    if path == "python":
        if document["status"]["code"] != m.OK:
            row.outcome = "not_compared"
            row.message = document["status"].get("message")
        return row, False
    if reference is None:
        row.outcome = "not_compared"
        row.message = "no measurement of the Python path"
        return row, False
    code, ref_code = document["status"]["code"], reference["status"]["code"]
    if path == "rust" and code != ref_code:
        row.outcome = "differs"
        row.message = (
            f"the status is '{code}', the Python path's '{ref_code}': "
            f"{document['status'].get('message') or reference['status'].get('message')}"
        )
        return row, False
    if code != m.OK or ref_code != m.OK:
        row.outcome = "not_compared"
        row.message = document["status"].get("message") or (
            f"the Python path did not simulate the model: "
            f"{reference['status'].get('message')}"
        )
        return row, False
    native = path == "rust" and _same_engine(reference, document)
    names = sorted(reference.get("outputs", {})) if native else [tasks.AGREEMENT]
    agreement, problem = _compare_outputs(reference, document, names, native)
    row.agreement = agreement
    if problem:
        row.outcome = "differs"
        row.message = problem
    elif path == "rust" and not native:
        row.message = (
            "another build of the engine than the Python bindings "
            f"({document['engine']['version']} against "
            f"{reference['engine']['version']}), compared as another engine"
        )
    return row, True


def check(
    documents: Iterable[Mapping[str, Any]],
    paths: Sequence[str] = tuple(PATH_ENGINES),
    tasks_directory: Path | None = None,
) -> CheckResult:
    """Check that the paths of every model measured the same simulation, see the module.

    Args:
        documents: the measurements; the ones of other engines and paths are
            left out.
        paths: the paths to check, the Python path is always the reference.
        tasks_directory: the directory of the tasks: every task must be
            measured, and every measurement must record its sha256.

    Returns:
        The check.
    """
    by_model: dict[tuple[str, str], dict[str, Mapping[str, Any]]] = defaultdict(dict)
    for document in documents:
        path = document["path"]
        if PATH_ENGINES.get(path) != document["engine"]["name"]:
            continue
        if "task" not in document and path == "python":
            continue  # a measurement of the Python benchmark, not of a task
        m.validate(document)
        key = (document["corpus"]["name"], str(document["model"]["id"]))
        by_model[key][path] = document
    task_shas: dict[tuple[str, str], str] = {}
    if tasks_directory is not None:
        for file in tasks.task_files(tasks_directory):
            task = tasks.read_task(file)
            key = (task["corpus"]["name"], str(task["model"]["id"]))
            task_shas[key] = task["sha256"]
            by_model.setdefault(key, {})
    chosen = ["python", *(p for p in paths if p != "python")]
    rows: list[Row] = []
    compared = 0
    for corpus, model in sorted(by_model):
        found = by_model[corpus, model]
        reference = found.get("python")
        for path in chosen:
            row, was_compared = _check_path(
                reference,
                found.get(path),
                path,
                corpus,
                model,
                task_shas.get((corpus, model)),
            )
            rows.append(row)
            compared += int(was_compared)
    return CheckResult(rows=rows, compared=compared)


def record_agreements(result: CheckResult, out: Path) -> list[Path]:
    """Write the agreement of every native path with the reference into its measurement.

    Args:
        result: the check.
        out: the directory of the measurements.

    Returns:
        The measurements written.
    """
    written = []
    by_key = {(r.corpus, r.model, r.path): r for r in result.rows}
    for document in list(m.read(out)):
        path = document["path"]
        if path == "python" or PATH_ENGINES.get(path) != document["engine"]["name"]:
            continue
        row = by_key.get(
            (document["corpus"]["name"], str(document["model"]["id"]), path)
        )
        if row is None or row.agreement is None:
            continue
        document["agreement"]["core"] = dict(row.agreement)
        written.append(m.write(document, out))
    return written


def _seconds(value: float | None) -> str:
    """Get seconds in a table, `-` without."""
    return "-" if value is None else f"{value:.3g}"


def markdown(result: CheckResult) -> str:
    """Get the check as a markdown table and a summary line.

    The table has a row per model and path: the outcome, the agreement with
    the Python path of the engine core and the medians of the phases, so the
    difference of two paths of a model is read across its rows.
    """
    lines = [
        "| corpus | model | engine | path | outcome | criterion | max rel. diff. | max abs. diff. | "
        + " | ".join(f"{phase} s" for phase in PHASES)
        + " | message |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | "
        + " | ".join("---" for _ in PHASES)
        + " | --- |",
    ]
    for row in result.rows:
        agreement = row.agreement or {}
        criterion = (agreement.get("criterion") or {}).get("kind", "-")
        cells = [
            row.corpus,
            row.model,
            row.engine,
            row.path,
            row.outcome,
            criterion,
            _seconds(agreement.get("max_rel")) if agreement else "-",
            _seconds(agreement.get("max_abs")) if agreement else "-",
            *(_seconds(row.timings.get(phase)) for phase in PHASES),
            (row.message or "").replace("|", "/"),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    outcomes: dict[str, int] = defaultdict(int)
    for row in result.rows:
        outcomes[row.outcome] += 1
    summary = ", ".join(f"{k} {v}" for k, v in sorted(outcomes.items()))
    verdict = "passed" if result.passed else "FAILED"
    if result.compared == 0:
        verdict += " (nothing was compared)"
    lines += ["", f"{verdict}: {result.compared} comparisons, {summary}."]
    overhead = _overhead(result)
    if overhead:
        lines += ["", overhead]
    return "\n".join(lines) + "\n"


def _overhead(result: CheckResult) -> str:
    """Get the median of python over rust of the timed simulation, the Python overhead."""
    by_model: dict[tuple[str, str], dict[str, float]] = defaultdict(dict)
    for row in result.rows:
        if "simulate" in row.timings and row.engine == "core":
            by_model[row.corpus, row.model][row.path] = row.timings["simulate"]
    ratios = [
        paths["python"] / paths["rust"]
        for paths in by_model.values()
        if "python" in paths and paths.get("rust")
    ]
    if not ratios:
        return ""
    return (
        f"The timed simulation of the Python path takes {statistics.median(ratios):.3g} "
        f"times the one of the Rust path (median over {len(ratios)} models)."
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

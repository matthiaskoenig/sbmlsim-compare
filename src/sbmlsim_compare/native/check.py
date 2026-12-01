"""The equivalence check of the native benchmark: did the paths measure the same simulation?

The measurements of a model are grouped by their corpus and model id. Every
native path is compared with the Python path of its own engine on the same
task, by the native rule:

- the Rust path of the engine core (`core`, `rust`) with the Python path of
  the engine core (`core`, `python`), on every simulation of the task;
- the C++ path of libroadrunner (`roadrunner`, `cpp`) with the Python path of
  roadrunner in sbmlsim-compare (`roadrunner`, `python`), on every simulation
  of the task. The harness executes the segment plan of the task as the
  executor of roadrunner of the Python path does and loads the SBML that path
  compiles, with its settings of CVODE, so the two run the same simulation on
  the same build of libroadrunner (the weekly run builds the commit of the
  wheel it installed, `native roadrunner-commit`).

The native rule: every value bit for bit equal where both ran on glibc, and
within a relative 1e-7 of the reference elsewhere (`NATIVE_RTOL`, the rule of
the tests of sbmlsim-core, whose native engine takes the `pow` of the C
library). When the Rust path ran another build of the engine than the
bindings of the Python path (the weekly run on the head of develop of
sbmlsim-core), it is compared by the scaled criterion and its row says so.

For every model and native path the measurement must exist (`missing`), record
the task of the reference, the sha256 of the task file when the directory of
the tasks is given (`differs`), have the columns and the output times of the
reference and agree with it (`differs`). A native path must have the status of
its Python path; a task the C++ harness does not execute (the reason is in the
task, `roadrunner.unsupported`) is `not_compared`, and the table counts them
per corpus.

The agreement of the C++ path with the engine core is no equivalence of two
paths but one of two engines: it is the scaled criterion of the Python
benchmark (`measurement.scaled_agreement`, 2.7e-7 with the absolute tolerance
1e-12) on the simulation `agreement`, whose outcome (`pass`, `differs`,
`not_compared`) is recorded per model in a baseline per engine and path
(`baselines/native/<corpus>/roadrunner-cpp.json`, `write_baselines`), so a
known difference, e.g. the large model of the benchmark, is a recorded
`differs` and an outcome other than the baseline's is a finding (`changed`).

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

#: the relative difference of two native builds of one engine which do not
#: run on glibc (macOS, windows), the rule of the tests of sbmlsim-core
NATIVE_RTOL: Final = 1e-7

#: the paths a run can measure, by name: the engine of the native path
PATH_ENGINES: Final[dict[str, str]] = {
    "python": "core",
    "rust": "core",
    "cpp": "roadrunner",
}

#: the pairs of a native path and the Python path of its engine
NATIVE_PAIRS: Final[dict[str, tuple[str, str]]] = {
    "rust": ("core", "python"),
    "cpp": ("roadrunner", "python"),
}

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


@dataclass
class Row:
    """The check of one path of one model against its reference.

    Attributes:
        corpus: the corpus.
        model: the id of the model.
        path: the path.
        engine: the engine of the path.
        against: the reference, `core python`, `roadrunner python`, or `-`
            for a reference itself.
        outcome: `pass`, `differs`, `missing`, `not_compared`, `changed`
            (another agreement with the core than the baseline's) or `new`
            (an agreement with the core of a model without a baseline).
        message: what differs, or why it was not compared.
        agreement: the agreement with the reference, `None` without one.
        timings: the medians of the phases in seconds.
        core_outcome: the agreement with the engine core of a row against
            it, `pass`, `differs` or `not_compared`.
        baseline: the outcome of the baseline of that agreement.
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


@dataclass
class CheckResult:
    """The equivalence check of a directory of measurements.

    Attributes:
        rows: the rows of every model, in the order of the models.
        compared: the comparisons of outputs which were made.
        versions: the version of every corpus of the check.
    """

    rows: list[Row]
    compared: int
    versions: dict[str, str] = field(default_factory=dict)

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
    path: str,
    corpus: str,
    model: str,
    task: Mapping[str, Any] | None,
) -> tuple[Row, bool]:
    """Check a native path against the Python path of its engine; the row and whether outputs were compared."""
    engine = PATH_ENGINES[path]
    against = " ".join(NATIVE_PAIRS[path])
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
    harness = ((task or {}).get("roadrunner") or {}).get("unsupported")
    if path == "cpp" and code == m.UNSUPPORTED and harness:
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
    native = path != "rust" or _same_engine(reference, document)
    names = sorted(reference.get("outputs", {})) if native else [tasks.AGREEMENT]
    agreement, problem = _compare_outputs(reference, document, names, native)
    row.agreement = agreement
    if problem:
        row.outcome, row.message = "differs", problem
    elif not native:
        row.message = (
            "another build of the engine than the Python bindings "
            f"({document['engine']['version']} against "
            f"{reference['engine']['version']}), compared as another engine"
        )
    return row, True


def _core_row(
    core: Mapping[str, Any] | None,
    document: Mapping[str, Any] | None,
    corpus: str,
    model: str,
    baselines: Mapping[str, Mapping[str, str]],
) -> Row:
    """Check the agreement of the C++ path with the engine core against its baseline."""
    engine, path = BASELINE_PATH
    row = Row(corpus, model, path, engine, "core python", "pass")
    if (
        core is None
        or document is None
        or core["status"]["code"] != m.OK
        or document["status"]["code"] != m.OK
    ):
        row.core_outcome = "not_compared"
    else:
        agreement, problem = _compare_outputs(core, document, [tasks.AGREEMENT], False)
        row.agreement = agreement
        row.core_outcome = "differs" if problem else "pass"
        row.message = problem
    outcomes = baselines.get(corpus)
    row.baseline = None if outcomes is None else outcomes.get(model)
    if row.baseline is None:
        row.outcome = "new"
        row.message = f"{row.core_outcome}, no baseline" + (
            f": {row.message}" if row.message else ""
        )
    elif row.baseline != row.core_outcome:
        row.outcome = "changed"
        row.message = (
            f"the agreement with the core is '{row.core_outcome}', the baseline "
            f"'{row.baseline}'" + (f": {row.message}" if row.message else "")
        )
    elif row.core_outcome != "pass":
        row.message = f"{row.core_outcome}, as in the baseline" + (
            f": {row.message}" if row.message else ""
        )
    return row


def baseline_file(directory: Path, corpus: str) -> Path:
    """Get the baseline of the agreement of the C++ path with the core of a corpus."""
    engine, path = BASELINE_PATH
    return Path(directory) / corpus / f"{engine}-{path}.json"


def read_baselines(
    directory: Path, corpora: Iterable[str]
) -> dict[str, dict[str, str]]:
    """Get the outcomes of the baselines of the corpora which have one, by corpus."""
    found = {}
    for corpus in corpora:
        file = baseline_file(directory, corpus)
        if file.is_file():
            found[corpus] = dict(
                json.loads(file.read_text(encoding="utf-8"))["outcomes"]
            )
    return found


def write_baselines(result: CheckResult, directory: Path) -> list[Path]:
    """Write the agreement of the C++ path with the core of every corpus as its baseline.

    Args:
        result: the check, of every model of the corpora.
        directory: the directory of the baselines.

    Returns:
        The baselines written.
    """
    engine, path = BASELINE_PATH
    by_corpus: dict[str, dict[str, str]] = defaultdict(dict)
    for row in result.rows:
        if row.against == "core python" and row.core_outcome is not None:
            by_corpus[row.corpus][row.model] = row.core_outcome
    written = []
    for corpus, outcomes in sorted(by_corpus.items()):
        ordered = dict(sorted(outcomes.items()))
        content = {
            "schema": BASELINE_SCHEMA,
            "corpus": corpus,
            "version": result.versions.get(corpus),
            "engine": engine,
            "path": path,
            "against": {
                "engine": "core",
                "path": "python",
                "simulation": tasks.AGREEMENT,
            },
            "criterion": {
                "kind": "scaled",
                "absolute": benchmark.TIGHT_ABSOLUTE_TOLERANCE,
                "relative": m.AGREEMENT_RTOL,
            },
            "n_models": len(ordered),
            "n_passed": sum(1 for v in ordered.values() if v == "pass"),
            "outcomes": ordered,
        }
        file = baseline_file(directory, corpus)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(content, indent=1) + "\n", encoding="utf-8")
        written.append(file)
    return written


def check(
    documents: Iterable[Mapping[str, Any]],
    paths: Sequence[str] = tuple(PATH_ENGINES),
    tasks_directory: Path | None = None,
    baselines: Path = BASELINES,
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

    Returns:
        The check.
    """
    by_model: dict[tuple[str, str], dict[tuple[str, str], Mapping[str, Any]]] = (
        defaultdict(dict)
    )
    versions: dict[str, str] = {}
    for document in documents:
        if "task" not in document:
            continue  # a measurement of the Python benchmark or of a corpus
        m.validate(document)
        key = (document["corpus"]["name"], str(document["model"]["id"]))
        by_model[key][document["engine"]["name"], document["path"]] = document
        versions[key[0]] = document["corpus"]["version"]
    found_tasks: dict[tuple[str, str], dict[str, Any]] = {}
    if tasks_directory is not None:
        for file in tasks.task_files(tasks_directory):
            task = tasks.read_task(file)
            key = (task["corpus"]["name"], str(task["model"]["id"]))
            found_tasks[key] = task
            versions.setdefault(key[0], task["corpus"]["version"])
            by_model.setdefault(key, {})
    natives = [p for p in NATIVE_PAIRS if p in paths]
    known = read_baselines(baselines, {corpus for corpus, _ in by_model})
    rows: list[Row] = []
    compared = 0
    for corpus, model in sorted(by_model):
        found = by_model[corpus, model]
        task = found_tasks.get((corpus, model))
        task_sha = None if task is None else task["sha256"]
        for engine in dict.fromkeys(NATIVE_PAIRS[p][0] for p in ["rust", *natives]):
            rows.append(
                _reference_row(
                    found.get((engine, "python")), engine, corpus, model, task_sha
                )
            )
        for path in natives:
            reference = found.get(NATIVE_PAIRS[path])
            row, was_compared = _native_row(
                reference,
                found.get((PATH_ENGINES[path], path)),
                path,
                corpus,
                model,
                task if task is not None else {"sha256": None},
            )
            rows.append(row)
            compared += int(was_compared)
        if "cpp" in natives:
            rows.append(
                _core_row(
                    found.get(("core", "python")),
                    found.get(BASELINE_PATH),
                    corpus,
                    model,
                    known,
                )
            )
    return CheckResult(rows=rows, compared=compared, versions=versions)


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
    by_key: dict[tuple[str, str, str, str], Row] = {
        (r.corpus, r.model, r.path, r.against): r for r in result.rows if r.agreement
    }
    written = []
    for document in list(m.read(out)):
        if "task" not in document or document["path"] == "python":
            continue
        key = (
            document["corpus"]["name"],
            str(document["model"]["id"]),
            document["path"],
        )
        native = by_key.get(
            (*key, " ".join(NATIVE_PAIRS.get(document["path"], ("", ""))))
        )
        core = by_key.get((*key, "core python"))
        if native is None and core is None:
            continue
        if native is not None:
            document["agreement"]["python"] = dict(native.agreement or {})
            if document["path"] == "rust":
                document["agreement"]["core"] = dict(native.agreement or {})
        if core is not None:
            document["agreement"]["core"] = dict(core.agreement or {})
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
            row.engine,
            row.path,
            row.against,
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
    for engine, native in (("core", "rust"), ("roadrunner", "cpp")):
        overhead = _overhead(result, engine, native)
        if overhead:
            lines += ["", overhead]
    return "\n".join(lines) + "\n"


def not_simulated(result: CheckResult) -> list[str]:
    """Get the tasks a native path did not simulate, counted per corpus with the reasons."""
    counts: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    totals: Counter[tuple[str, str]] = Counter()
    for row in result.rows:
        if row.against == "-" or (row.path, row.against) == ("cpp", "core python"):
            continue
        totals[row.corpus, row.path] += 1
        if row.outcome == "not_compared":
            reason = (row.message or "").split(":")[0]
            counts[row.corpus, row.path][reason] += 1
    lines = []
    for (corpus, path), total in sorted(totals.items()):
        found = counts.get((corpus, path))
        if not found:
            continue
        reasons = "; ".join(f"{n} {reason}" for reason, n in found.most_common())
        lines.append(
            f"The {path} path did not simulate {sum(found.values())} of the "
            f"{total} tasks of {corpus}: {reasons}."
        )
    return [*lines, ""] if lines else []


def _overhead(result: CheckResult, engine: str, native: str) -> str:
    """Get the median ratio of the timed simulation of the Python path over a native path."""
    by_model: dict[tuple[str, str], dict[str, float]] = defaultdict(dict)
    for row in result.rows:
        if (
            "simulate" in row.timings
            and row.engine == engine
            and row.against in ("-", " ".join(NATIVE_PAIRS[native]))
        ):
            by_model[row.corpus, row.model][row.path] = row.timings["simulate"]
    ratios = [
        paths["python"] / paths[native]
        for paths in by_model.values()
        if "python" in paths and paths.get(native)
    ]
    if not ratios:
        return ""
    return (
        f"The timed simulation of the Python path of {engine} takes "
        f"{statistics.median(ratios):.3g} times the one of the {native} path "
        f"(median over {len(ratios)} models)."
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

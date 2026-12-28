"""The equivalence check of the native benchmark, on the measurements of the four paths."""

import copy
import json
import shutil
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from sbmlsim_compare import measurement as m
from sbmlsim_compare.cli import main
from sbmlsim_compare.native import check, outputs, tasks

#: the tasks of the repressilator (benchmark) and of a repeated oral dose of
#: midazolam (dosing) and their measurements on the four paths, written by
#: `native tasks`, `native python` and the two native binaries
DATA = Path(__file__).resolve().parents[1] / "data" / "native"
TASKS = DATA / "tasks"
MEASUREMENTS = DATA / "measurements"

#: the committed baselines of the agreement of the C++ path with the core
BASELINES = Path(__file__).resolve().parents[2] / "baselines" / "native"

#: the keys of the measurements of a model: engine and row (`measurement.row_path`)
KEYS = (
    ("core", "python"),
    ("core", "python-jit"),
    ("core", "rust"),
    ("core", "rust-jit"),
    ("roadrunner", "python"),
    ("roadrunner", "cpp"),
)

Documents = dict[tuple[str, str], dict[str, Any]]


def _documents(corpus: str) -> Documents:
    return {
        (d["engine"]["name"], m.row_path(d)): d
        for d in m.read(MEASUREMENTS)
        if d["corpus"]["name"] == corpus
    }


@pytest.fixture
def documents() -> Documents:
    return _documents("benchmark")


@pytest.fixture
def dosed() -> Documents:
    return _documents("dosing")


def _check(documents: Documents, **arguments: Any) -> check.CheckResult:
    arguments.setdefault("baselines", BASELINES)
    return check.check(
        documents.values(), tasks_directory=TASKS / "benchmark", **arguments
    )


def _row(result: check.CheckResult, path: str, against: str | None = None) -> check.Row:
    engine = check.PATH_ENGINES[m.base_path(path)]
    wanted = against or " ".join(check.NATIVE_PAIRS[engine, path])
    return next(
        row
        for row in result.rows
        if row.path == path and row.against == wanted and row.corpus == "benchmark"
    )


def _agreement(row: check.Row) -> dict[str, Any]:
    assert row.agreement is not None
    return row.agreement


def _message(row: check.Row) -> str:
    assert row.message is not None
    return row.message


def _shift(document: dict[str, Any], name: str, factor: float) -> None:
    """Scale one value of the second column of an output by a factor."""
    row = document["outputs"][name]["values"][50]
    row[1] = float(row[1]) * factor


def test_every_native_measurement_validates_against_the_schema() -> None:
    found = list(m.read(MEASUREMENTS))
    assert {
        (d["corpus"]["name"], d["engine"]["name"], m.row_path(d)) for d in found
    } == {(corpus, *key) for corpus in ("benchmark", "dosing") for key in KEYS}
    for document in found:
        m.validate(document)
        task = tasks.read_task(TASKS / document["task"]["file"])
        assert document["task"]["sha256"] == task["sha256"]
        if document["path"] != "python":
            assert document["environment"]["python"] is None
    rust = next(d for d in found if m.row_path(d) == "rust")
    cpp = next(d for d in found if d["path"] == "cpp")
    assert rust["environment"]["sources"]["sbmlsim-core"]["commit"]
    assert cpp["environment"]["sources"]["libroadrunner"]["commit"]


def test_the_paths_of_the_committed_measurements_agree() -> None:
    result = check.check(
        list(m.read(MEASUREMENTS)), tasks_directory=TASKS, baselines=BASELINES
    )
    assert result.passed, check.markdown(result)
    # the Rust and the C++ path of two models, and the JIT of the core on the
    # Python path (against the native C model) and on the Rust path
    assert result.compared == 8
    rust, cpp = _row(result, "rust"), _row(result, "cpp")
    jit, rust_jit = _row(result, "python-jit"), _row(result, "rust-jit")
    assert (jit.against, rust_jit.against) == ("core python", "core python-jit")
    for row in (rust, cpp, jit, rust_jit):
        assert _agreement(row)["criterion"] == {
            "kind": "native",
            "absolute": 0.0,
            "relative": 0.0,
        }
        assert _agreement(row)["max_rel"] == 0.0
    core = _row(result, "cpp", "core python")
    assert (core.core_outcome, core.baseline, core.outcome) == ("pass", "pass", "pass")
    assert _agreement(core)["criterion"]["kind"] == "mixed"
    text = check.markdown(result)
    assert "of sbmlsim-core takes" in text
    assert "of roadrunner takes" in text


def test_the_harness_simulates_a_dosed_model_as_the_python_path_of_roadrunner(
    dosed: Documents,
) -> None:
    output = dosed["roadrunner", "cpp"]["outputs"][tasks.TIMED]
    columns, values = outputs.decode(output)
    # the two rows at every dose which is an output time: before and after it
    times = list(values[:, 0])
    for dose in (360.0, 720.0, 1080.0):
        assert times.count(dose) == 2
    dose = columns.index("PODOSE_mid")
    before, after = (values[k, dose] for k, t in enumerate(times) if t == 720.0)
    assert after > before
    result = check.check(
        dosed.values(), tasks_directory=TASKS / "dosing", baselines=BASELINES
    )
    cpp = next(
        r for r in result.rows if r.path == "cpp" and r.against == "roadrunner python"
    )
    assert cpp.outcome == "pass", check.markdown(result)
    assert _agreement(cpp)["criterion"]["kind"] == "native"
    assert _agreement(cpp)["max_abs"] == 0.0


def test_one_bit_of_a_native_path_is_a_finding(documents: Documents) -> None:
    for key in (("core", "rust"), ("roadrunner", "cpp")):
        other = copy.deepcopy(documents)
        columns, values = outputs.decode(other[key]["outputs"][tasks.TIMED])
        values[50, 1] = float(np.nextafter(values[50, 1], 2 * values[50, 1]))
        other[key]["outputs"][tasks.TIMED] = outputs.encode(columns, values)
        result = _check(other)
        assert not result.passed
        row = _row(result, key[1])
        assert row.outcome == "differs"
        assert "'timed' differs" in _message(row)


def test_off_glibc_the_native_rule_is_relative(documents: Documents) -> None:
    for document in documents.values():
        document["environment"]["machine"]["libc"] = None
    _shift(documents["core", "rust"], tasks.AGREEMENT, 1 + 5e-8)
    result = _check(documents)
    assert result.passed, check.markdown(result)
    relative = _agreement(_row(result, "rust"))["criterion"]["relative"]
    assert relative == check.NATIVE_RTOL
    _shift(documents["core", "rust"], tasks.AGREEMENT, 1 + 5e-7)
    assert _row(_check(documents), "rust").outcome == "differs"


def test_an_agreement_with_the_core_other_than_the_baseline_is_a_finding(
    documents: Documents, tmp_path: Path
) -> None:
    # the C++ path moved away from the core, and its Python path with it
    for key in (("roadrunner", "python"), ("roadrunner", "cpp")):
        _shift(documents[key], tasks.AGREEMENT, 1 + 1e-3)
    result = _check(documents)
    assert not result.passed
    core = _row(result, "cpp", "core python")
    assert (core.core_outcome, core.baseline) == ("differs", "pass")
    assert core.outcome == "changed"
    assert _row(result, "cpp").outcome == "pass"
    # a recorded difference is no finding
    check.write_baselines(result, tmp_path)
    file = tmp_path / "benchmark" / "roadrunner-cpp.json"
    recorded = json.loads(file.read_text(encoding="utf-8"))
    assert recorded["outcomes"] == {"repressilator": "differs"}
    assert recorded["against"] == {
        "engine": "core",
        "path": "python",
        "simulation": tasks.AGREEMENT,
    }
    again = _check(documents, baselines=tmp_path)
    assert again.passed, check.markdown(again)
    assert "as in the baseline" in _message(_row(again, "cpp", "core python"))
    # a model without a baseline is new, not a finding
    fresh = _check(documents, baselines=tmp_path / "none")
    assert fresh.passed
    assert _row(fresh, "cpp", "core python").outcome == "new"


def test_another_task_selections_or_times_are_findings(documents: Documents) -> None:
    other = copy.deepcopy(documents)
    other["roadrunner", "cpp"]["task"]["sha256"] = "0" * 64
    row = _row(_check(other), "cpp")
    assert row.outcome == "differs"
    assert _message(row).startswith("the measurement records the task")
    other = copy.deepcopy(documents)
    other["core", "rust"]["outputs"][tasks.AGREEMENT]["columns"][1] = "other"
    assert "selections" in _message(_row(_check(other), "rust"))
    other = copy.deepcopy(documents)
    other["roadrunner", "cpp"]["outputs"][tasks.AGREEMENT]["values"][3][0] = 3.5
    assert "output times" in _message(_row(_check(other), "cpp"))


def test_a_missing_path_fails_and_a_path_not_asked_for_does_not(
    documents: Documents,
) -> None:
    without = {k: d for k, d in documents.items() if k != ("roadrunner", "cpp")}
    result = _check(without)
    assert not result.passed
    assert _row(result, "cpp").outcome == "missing"
    assert _check(without, paths=["python", "rust"]).passed


def test_copasi_is_checked_as_a_pair_of_paths_when_it_is_asked_for(
    documents: Documents,
) -> None:
    """COPASI has a C++ path now, which the check compares with its Python path."""
    for path in ("python", "cpp"):
        copasi = copy.deepcopy(documents["roadrunner", path])
        copasi["engine"] = {"name": "copasi", "version": "4.49.313"}
        copasi["path"] = path
        documents["copasi", path] = copasi
    # every engine of the comparison has a native path now
    assert check.PYTHON_ENGINES == ()
    assert check.NATIVE_PAIRS["copasi", "cpp"] == ("copasi", "python")
    # an engine is read when it is named and not else
    assert not [row for row in _check(documents).rows if row.engine == "copasi"]
    engines = [*check.DEFAULT_ENGINES, "copasi"]
    result = _check(documents, engines=engines)
    assert result.passed, check.markdown(result)
    row = next(
        r for r in result.rows if r.engine == "copasi" and r.against == "copasi python"
    )
    assert (row.path, row.outcome) == ("cpp", "pass")
    # and its native measurement must be there when it is named
    without = {k: d for k, d in documents.items() if k != ("copasi", "cpp")}
    missing = _check(without, engines=engines)
    assert not missing.passed
    assert (
        next(
            r for r in missing.rows if r.engine == "copasi" and r.path == "cpp"
        ).outcome
        == "missing"
    )


def test_a_status_of_a_native_path_other_than_its_python_path_is_a_finding(
    documents: Documents,
) -> None:
    documents["core", "rust"]["status"] = m.status(m.FAILED, "it failed", "error")
    row = _row(_check(documents), "rust")
    assert row.outcome == "differs"
    assert "it failed" in _message(row)


def test_a_task_the_harness_does_not_execute_is_not_compared_and_counted(
    documents: Documents, tmp_path: Path
) -> None:
    source = TASKS / "benchmark"
    target = tmp_path / "tasks" / "benchmark"
    for path in source.rglob("*"):
        if path.is_file():
            copied = target / path.relative_to(source)
            copied.parent.mkdir(parents=True, exist_ok=True)
            copied.write_bytes(path.read_bytes())
    file = target / "repressilator" / tasks.TASK_FILE
    task = json.loads(file.read_text(encoding="utf-8"))
    reason = "the model has 2 events, which the C++ harness does not fire"
    task["roadrunner"]["unsupported"] = reason
    task["sha256"] = tasks.task_sha256(task)
    file.write_text(json.dumps(task), encoding="utf-8")
    for document in documents.values():
        document["task"]["sha256"] = task["sha256"]
    cpp = documents["roadrunner", "cpp"]
    cpp["status"] = m.status(m.UNSUPPORTED, reason, "unsupported")
    cpp["outputs"] = {}
    # a model the harness newly refuses is a change against a baseline of
    # `pass`; without a baseline it is no finding
    result = check.check(
        documents.values(),
        tasks_directory=tmp_path / "tasks",
        baselines=tmp_path / "none",
    )
    assert result.passed, check.markdown(result)
    assert _row(result, "cpp").outcome == "not_compared"
    assert "The roadrunner cpp path did not simulate 1 of the 1 tasks of benchmark" in (
        check.markdown(result)
    )


def test_without_the_tasks_a_refusal_of_the_harness_is_read_from_its_measurement(
    documents: Documents, tmp_path: Path
) -> None:
    cpp = documents["roadrunner", "cpp"]
    cpp["status"] = m.status(
        m.UNSUPPORTED, "the model has 2 events, which the C++ harness does not fire"
    )
    cpp["outputs"] = {}
    result = check.check(documents.values(), baselines=tmp_path / "none")
    assert _row(result, "cpp").outcome == "not_compared"
    # a model roadrunner cannot load in C++ but in Python is a difference
    cpp["status"] = m.status(m.UNSUPPORTED, f"{check.CPP_LOAD_FAILURE}no file")
    result = check.check(documents.values(), baselines=tmp_path / "none")
    assert _row(result, "cpp").outcome == "differs"


def test_nothing_compared_fails_the_check(documents: Documents) -> None:
    result = check.check([documents["core", "python"]], paths=["python"])
    assert result.compared == 0
    assert not result.passed
    assert "nothing was compared" in check.markdown(result)


def test_another_build_of_the_engine_differs_unless_allowed(
    documents: Documents,
) -> None:
    source = documents["core", "rust"]["environment"]["sources"]["sbmlsim-core"]
    source["requested_revision"] = "develop"
    _shift(documents["core", "rust"], tasks.AGREEMENT, 1 + 1e-9)
    # without the opt-in a build of the head of develop is a difference
    result = _check(documents)
    assert not result.passed
    row = _row(result, "rust")
    assert row.outcome == "differs"
    assert "--allow-other-build" in _message(row)
    # the run compares it as another engine and says so
    allowed = _check(documents, allow_other_build=True)
    assert allowed.passed, check.markdown(allowed)
    row = _row(allowed, "rust")
    assert _agreement(row)["criterion"]["kind"] == "mixed"
    assert "another build of the engine" in _message(row)
    # the ratio of the timings is no cost of the Python layer then
    page = check.markdown(allowed)
    assert "times the one of the rust path" not in page
    assert "another build of sbmlsim-core than the Python path on every model" in page
    assert "times the one of the rust path" in check.markdown(
        _check(_documents("benchmark"))
    )


def test_matching_native_c_paths_require_identical_code_and_solver_work(
    documents: Documents,
) -> None:
    for path in ("python", "rust"):
        doc = documents["core", path]
        doc["engine"]["model_backend"] = "native-c"
        doc["environment"]["native_model"] = {
            "source_sha256": "a" * 64,
            "library_sha256": "b" * 64,
            "compiler": "cc",
            "compiler_flags": ["-O3"],
            "library_path": f"/{path}/model.so",
        }
        doc["simulation"]["core_stats"] = {
            phase: {"steps": 4} for phase in (tasks.TIMED, tasks.AGREEMENT)
        }
    assert _row(_check(documents), "rust").outcome == "pass"
    rust = documents["core", "rust"]
    rust["simulation"]["core_stats"][tasks.TIMED]["steps"] += 1
    assert "solver counters" in _message(_row(_check(documents), "rust"))
    rust["environment"]["native_model"]["library_sha256"] = "c" * 64
    assert "library_sha256" in _message(_row(_check(documents), "rust"))


def test_native_c_and_jit_require_strict_agreement_without_claiming_python_cost(
    documents: Documents,
) -> None:
    rust = documents["core", "rust"]
    rust["engine"].update(integrator_backend="native", model_backend="native-c")
    documents["core", "python"]["engine"].update(
        integrator_backend="native", model_backend="wasmtime-jit"
    )
    _shift(rust, tasks.AGREEMENT, 1 + 1e-9)
    # Different libm implementations may differ in their last bits. The strict
    # accuracy phase must pass, while both phases retain the requested geometry.
    result = _check(documents)
    assert result.passed, check.markdown(result)
    row = _row(result, "rust")
    assert row.other_backend and not row.other_build
    assert _agreement(row)["criterion"]["kind"] == "mixed"
    assert "times the one of the rust path" not in check.markdown(result)
    _shift(rust, tasks.AGREEMENT, 1.01)
    assert _row(_check(documents), "rust").outcome == "differs"


@pytest.mark.parametrize("phase", [tasks.TIMED, tasks.AGREEMENT])
def test_different_backends_still_require_the_same_output_grid(
    documents: Documents, phase: str
) -> None:
    rust = documents["core", "rust"]
    rust["engine"]["model_backend"] = "native-c"
    documents["core", "python"]["engine"]["model_backend"] = "wasmtime-jit"
    rust["outputs"][phase]["values"][50][0] += 0.1
    row = _row(_check(documents), "rust")
    assert row.outcome == "differs" and "output times" in _message(row)


def test_native_c_refusal_is_explicit_and_never_uses_jit_timing(
    documents: Documents,
) -> None:
    rust = documents["core", "rust"]
    rust["engine"]["model_backend"] = "native-c"
    documents["core", "python"]["engine"]["model_backend"] = "wasmtime-jit"
    rust["status"] = m.status(m.UNSUPPORTED, "native C does not support delay history")
    rust["outputs"] = {}
    rust["timings"] = {}
    row = _row(_check(documents), "rust")
    assert row.outcome == "not_compared" and not row.timings
    assert "delay history" in _message(row)


def test_a_native_c_refusal_is_a_difference_when_the_other_native_c_path_succeeded(
    documents: Documents,
) -> None:
    for path in ("rust", "python"):
        documents["core", path]["engine"]["model_backend"] = "native-c"
    rust = documents["core", "rust"]
    rust["status"] = m.status(m.UNSUPPORTED, "native C model refused")
    rust["outputs"] = {}
    rust["timings"] = {}
    assert _row(_check(documents), "rust").outcome == "differs"


def test_bindings_built_from_a_commit_are_the_build_of_the_rust_path_of_that_commit(
    documents: Documents,
) -> None:
    # the benchmark on the heads of the engines builds the bindings and the
    # Rust crates of sbmlsim-core from one commit of its branch
    rust = documents["core", "rust"]["environment"]["sources"]["sbmlsim-core"]
    commit = "1" * 40
    rust.update(requested_revision=commit, commit=commit)
    documents["core", "python"]["environment"].setdefault("sources", {})[
        "sbmlsim-core"
    ] = {
        "kind": "vcs",
        "url": "https://github.com/matthiaskoenig/sbmlsim-core",
        "vcs": "git",
        "commit": commit,
        "requested_revision": None,
    }
    result = _check(documents)
    assert result.passed, check.markdown(result)
    assert _agreement(_row(result, "rust"))["criterion"]["kind"] == "native"
    # crates of another commit are another build, a tag of the version included
    rust.update(
        requested_revision=f"v{documents['core', 'python']['environment']['packages']['sbmlsim-core']}",
        commit="2" * 40,
    )
    _shift(documents["core", "rust"], tasks.AGREEMENT, 1 + 1e-9)
    assert _row(_check(documents), "rust").outcome == "differs"


def test_the_optimization_level_of_the_jit_is_part_of_the_task(
    documents: Documents,
) -> None:
    task = tasks.read_task(TASKS / "benchmark" / "repressilator" / tasks.TASK_FILE)
    level = task["roadrunner"]["jit_optimization"]
    assert level == "O2"
    for key in (("roadrunner", "python"), ("roadrunner", "cpp")):
        assert documents[key]["engine"]["options"] == {"jit_optimization": level}
    # a C++ path which compiled at another level than the Python path differs,
    # also when its outputs are equal bit for bit
    other = copy.deepcopy(documents)
    other["roadrunner", "cpp"]["engine"]["options"]["jit_optimization"] = "O0"
    row = _row(_check(other), "cpp")
    assert row.outcome == "differs"
    assert "O0" in _message(row)
    # and so does one at another level than the task, with its Python path
    other = copy.deepcopy(documents)
    for key in (("roadrunner", "python"), ("roadrunner", "cpp")):
        other[key]["engine"]["options"]["jit_optimization"] = "O3"
    row = _row(_check(other), "cpp")
    assert row.outcome == "differs"
    assert "the task at O2" in _message(row)


def test_a_recorded_difference_which_grows_is_a_finding(
    documents: Documents, tmp_path: Path
) -> None:
    for key in (("roadrunner", "python"), ("roadrunner", "cpp")):
        _shift(documents[key], tasks.AGREEMENT, 1 + 1e-6)
    check.write_baselines(_check(documents), tmp_path)
    recorded = json.loads(
        (tmp_path / "benchmark" / "roadrunner-cpp.json").read_text(encoding="utf-8")
    )
    difference = recorded["differences"]["repressilator"]
    assert recorded["outcomes"]["repressilator"] == "differs"
    assert difference["worst"] == "PX"
    assert recorded["growth"] == check.GROWTH
    assert recorded["unstable"] == []
    # within the growth factor it is the recorded difference
    for key in (("roadrunner", "python"), ("roadrunner", "cpp")):
        _shift(documents[key], tasks.AGREEMENT, 1 + 2e-6)
    assert _check(documents, baselines=tmp_path).passed
    # beyond it, a finding
    for key in (("roadrunner", "python"), ("roadrunner", "cpp")):
        _shift(documents[key], tasks.AGREEMENT, 1 + 1e-4)
    result = _check(documents, baselines=tmp_path)
    assert not result.passed
    core = _row(result, "cpp", "core python")
    assert core.outcome == "changed"
    assert "grew to" in _message(core)
    # a model of the unstable list is no finding
    recorded["unstable"] = ["repressilator"]
    (tmp_path / "benchmark" / "roadrunner-cpp.json").write_text(
        json.dumps(recorded), encoding="utf-8"
    )
    assert _check(documents, baselines=tmp_path).passed


def test_a_difference_of_two_paths_never_becomes_a_baseline(
    documents: Documents, tmp_path: Path
) -> None:
    _shift(documents["roadrunner", "cpp"], tasks.AGREEMENT, 1 + 1e-3)
    result = _check(documents)
    assert _row(result, "cpp").outcome == "differs"
    with pytest.raises(check.BaselineRefused, match="differences of two paths"):
        check.write_baselines(result, tmp_path)
    assert not (tmp_path / "benchmark").exists()
    with pytest.raises(check.BaselineRefused, match="compared nothing"):
        check.write_baselines(check.check([], paths=["python"]), tmp_path)


def test_a_partial_run_is_merged_into_the_baseline(
    documents: Documents, tmp_path: Path
) -> None:
    file = tmp_path / "benchmark" / "roadrunner-cpp.json"
    file.parent.mkdir(parents=True)
    other = {
        "corpus": "benchmark",
        "version": "1",
        "outcomes": {"perfusion": "differs"},
        "differences": {"perfusion": {"max_rel": 7.5e-6, "max_abs": 0.0, "worst": "B"}},
        "unstable": ["perfusion"],
    }
    file.write_text(json.dumps(other), encoding="utf-8")
    check.write_baselines(_check(documents), tmp_path)
    merged = json.loads(file.read_text(encoding="utf-8"))
    assert merged["outcomes"] == {"perfusion": "differs", "repressilator": "pass"}
    assert set(merged["differences"]) == {"perfusion", "repressilator"}
    assert merged["unstable"] == ["perfusion"]

    assert (merged["n_models"], merged["n_passed"]) == (2, 1)
    # a baseline of another version of the corpus is replaced
    file.write_text(json.dumps({**other, "version": "0"}), encoding="utf-8")
    check.write_baselines(_check(documents), tmp_path)
    replaced = json.loads(file.read_text(encoding="utf-8"))
    assert replaced["outcomes"] == {"repressilator": "pass"}
    assert replaced["unstable"] == []


def test_a_run_of_every_model_drops_a_model_which_left_the_set(
    documents: Documents, tmp_path: Path
) -> None:
    file = tmp_path / "baselines" / "benchmark" / "roadrunner-cpp.json"
    file.parent.mkdir(parents=True)
    other = {
        "corpus": "benchmark",
        "version": "1",
        "outcomes": {"gone": "differs"},
        "differences": {"gone": {"max_rel": 7.5e-6, "max_abs": 0.0, "worst": "B"}},
        "unstable": ["gone"],
    }
    file.write_text(json.dumps(other), encoding="utf-8")
    directory = tmp_path / "tasks"
    shutil.copytree(TASKS / "benchmark", directory / "benchmark")
    index = directory / "benchmark" / tasks.INDEX_FILE
    content = json.loads(index.read_text(encoding="utf-8"))
    index.write_text(json.dumps({**content, "complete": True}), encoding="utf-8")
    result = check.check(
        documents.values(), tasks_directory=directory, baselines=tmp_path / "none"
    )
    assert result.complete == {"benchmark"}
    check.write_baselines(result, tmp_path / "baselines")
    written = json.loads(file.read_text(encoding="utf-8"))
    assert written["outcomes"] == {"repressilator": "pass"}
    assert set(written["differences"]) == {"repressilator"}
    assert written["unstable"] == []


def test_the_command_line_records_the_agreements(
    documents: Documents, tmp_path: Path
) -> None:
    for document in documents.values():
        document["agreement"] = {"core": None, "reference": None}
        m.write(document, tmp_path / "results")
    table = tmp_path / "check.md"
    found = tmp_path / "check.json"
    arguments = [
        "native",
        "check",
        str(tmp_path / "results"),
        "--tasks",
        str(TASKS / "benchmark"),
    ]
    files = ["--out", str(table), "--json", str(found)]
    assert main([*arguments, "--baselines", str(BASELINES), *files]) == 0
    assert json.loads(found.read_text(encoding="utf-8"))["passed"] is True
    line = "| benchmark | repressilator | sbmlsim-core | rust | sbmlsim-core python | pass | native |"
    assert line in table.read_text(encoding="utf-8")
    recorded = {
        (d["engine"]["name"], m.row_path(d)): d for d in m.read(tmp_path / "results")
    }
    assert recorded["core", "python"]["agreement"]["core"] is None
    # the JIT agrees with the native C model bit for bit, on both paths
    for row in ("python-jit", "rust-jit"):
        jit = recorded["core", row]["agreement"]
        assert jit["python"]["passed"] is True
        assert jit["python"]["criterion"]["kind"] == "native"
        assert jit["core"] == jit["python"]
    rust = recorded["core", "rust"]["agreement"]
    assert rust["python"]["passed"] is True
    assert rust["core"]["criterion"]["kind"] == "native"
    cpp = recorded["roadrunner", "cpp"]["agreement"]
    assert cpp["python"]["criterion"]["kind"] == "native"
    assert cpp["core"]["criterion"]["kind"] == "mixed"
    baselines = tmp_path / "baselines"
    assert main([*arguments, "--baselines", str(baselines), "--write-baselines"]) == 0
    assert (baselines / "benchmark" / "roadrunner-cpp.json").is_file()
    _shift(documents["roadrunner", "cpp"], tasks.AGREEMENT, 2.0)
    m.write(documents["roadrunner", "cpp"], tmp_path / "results")
    assert main(["native", "check", str(tmp_path / "results"), "--no-record"]) == 1


def test_a_value_of_an_output_which_is_no_number_is_refused() -> None:
    columns = ("time", "x")
    assert outputs.decode({"columns": columns, "values": [[0.0, "NaN"]]})[1].shape == (
        1,
        2,
    )
    for wrong in ("nan", None, True):
        with pytest.raises(ValueError, match="no number"):
            outputs.decode({"columns": columns, "values": [[0.0, wrong]]})
    with pytest.raises(ValueError, match="1 values for 2 columns"):
        outputs.decode({"columns": columns, "values": [[0.0]]})


def test_a_unit_of_a_kind_sbml_does_not_have_is_none() -> None:
    from sbmlsim_compare.native import outputs

    # a unit of a kind which SBML does not have, which is no unit of a column
    sbml = """<?xml version="1.0" encoding="UTF-8"?>
<sbml xmlns="http://www.sbml.org/sbml/level2" level="2" version="1">
  <model id="m">
    <listOfUnitDefinitions>
      <unitDefinition id="temperature">
        <listOfUnits>
          <unit kind="furlong"/>
        </listOfUnits>
      </unitDefinition>
    </listOfUnitDefinitions>
    <listOfParameters>
      <parameter id="T" value="37" units="temperature"/>
    </listOfParameters>
  </model>
</sbml>"""
    assert outputs.units_of(sbml, ["time", "T"]) == {"time": "second"}


def test_the_units_of_a_model_the_core_cannot_read_are_none_and_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from sbmlsim_compare.native import outputs

    with caplog.at_level("WARNING", logger="sbmlsim_compare.native.outputs"):
        assert outputs.units_of("<sbml/>", ["time", "T"]) == {}
    assert "sbmlsim-core cannot read them" in caplog.text


def test_a_check_of_no_results_reports_nothing_compared(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from sbmlsim_compare.native import cli

    # every path failed before it wrote a measurement: the directory of the
    # results does not exist, and the JSON of the check goes into it
    results = tmp_path / "results"
    arguments = ["check", str(results), "--json", str(results / "native.json")]
    assert cli.main([*arguments, "--out", str(results / "native.md")]) == 1
    assert "nothing was compared" in capsys.readouterr().out
    assert json.loads((results / "native.json").read_text(encoding="utf-8"))
    assert "nothing was compared" in (results / "native.md").read_text(encoding="utf-8")


def test_a_comparison_of_two_paths_listed_unstable_is_no_finding(
    documents: Documents, tmp_path: Path
) -> None:
    # the C++ path of roadrunner moved one bit away from its Python path, as on
    # perfusion since libroadrunner 2.12.0.dev757
    columns, values = outputs.decode(
        documents["roadrunner", "cpp"]["outputs"][tasks.TIMED]
    )
    values[50, 1] = float(np.nextafter(values[50, 1], 2 * values[50, 1]))
    documents["roadrunner", "cpp"]["outputs"][tasks.TIMED] = outputs.encode(
        columns, values
    )
    shutil.copytree(BASELINES, tmp_path / "baselines")
    file = tmp_path / "baselines" / "benchmark" / "roadrunner-cpp.json"
    assert not _check(documents, baselines=tmp_path / "baselines").passed
    content = json.loads(file.read_text(encoding="utf-8"))
    reason = "the C++ path links another OpenBLAS than the wheel, see #20"
    content["native_unstable"] = {"repressilator": {"reason": reason}}
    file.write_text(json.dumps(content), encoding="utf-8")
    result = _check(documents, baselines=tmp_path / "baselines")
    assert result.passed, check.markdown(result)
    row = _row(result, "cpp")
    assert row.outcome == "unstable"
    assert "'timed' differs" in _message(row) and reason in _message(row)
    assert "unstable 1" in check.markdown(result)
    # the measurement says so, and the published result is `unstable`
    for document in documents.values():
        m.write(document, tmp_path / "results")
    check.record_agreements(result, tmp_path / "results")
    [cpp] = [
        d
        for d in m.read(tmp_path / "results")
        if (d["engine"]["name"], d["path"]) == ("roadrunner", "cpp")
    ]
    assert cpp["agreement"]["python"]["passed"] is False
    assert cpp["agreement"]["python"]["unstable"] == reason
    from sbmlsim_compare import publish

    assert publish.result_of(cpp) == "unstable"
    # the list is kept when the baseline is written again
    check.write_baselines(result, tmp_path / "baselines")
    written = json.loads(file.read_text(encoding="utf-8"))
    assert written["native_unstable"] == {"repressilator": {"reason": reason}}
    # the Rust path is not listed: one bit of it is still a finding
    other = copy.deepcopy(documents)
    columns, values = outputs.decode(other["core", "rust"]["outputs"][tasks.TIMED])
    values[50, 1] = float(np.nextafter(values[50, 1], 2 * values[50, 1]))
    other["core", "rust"]["outputs"][tasks.TIMED] = outputs.encode(columns, values)
    assert _row(_check(other, baselines=tmp_path / "baselines"), "rust").outcome == (
        "differs"
    )


def test_a_directory_is_checked_one_model_at_a_time(
    documents: Documents,
    dosed: Documents,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # the native benchmark of BioModels writes gigabytes of measurements, more
    # than the memory of a runner: the check holds the measurements of one
    # model at a time and gives the result of a check of all of them at once
    out = tmp_path / "results"
    for document in [*documents.values(), *dosed.values()]:
        m.write(document, out)
    at_once = check.check(m.read(out), tasks_directory=TASKS, baselines=BASELINES)
    loaded: list[str] = []
    load = m.load_measurement

    def counted(path: Path) -> Any:
        loaded.append(str(path))
        return load(path)

    monkeypatch.setattr(m, "load_measurement", counted)
    groups = m.read_by_model(out)
    first = next(groups)
    # the first group is one model, and nothing of another model was read
    assert {d["model"]["id"] for d in first} == {"repressilator"}
    assert len(loaded) == len(first) == len(KEYS)
    streamed = check.check_directory(out, tasks_directory=TASKS, baselines=BASELINES)
    assert [asdict(r) for r in streamed.rows] == [asdict(r) for r in at_once.rows]
    assert streamed.compared == at_once.compared
    assert streamed.versions == at_once.versions
    assert streamed.passed == at_once.passed


def test_every_native_path_is_compared_with_the_engine_core(
    documents: Documents,
) -> None:
    """A native path with an agreement output gets its row against the core.

    The comparison with the core was the C++ path of roadrunner and of
    OpenCOR by name, so COPASI and AMICI had no row however much they
    measured, and the dashboard drew none for them.
    """
    for engine in ("copasi", "amici"):
        for path in ("python", "cpp"):
            document = copy.deepcopy(documents["roadrunner", path])
            document["engine"] = {"name": engine, "version": "1.0"}
            document["path"] = path
            documents[engine, path] = document
    engines = [*check.DEFAULT_ENGINES, "copasi", "amici"]
    result = _check(documents, engines=engines)
    for engine in ("copasi", "amici"):
        row = next(
            r
            for r in result.rows
            if r.engine == engine and r.path == "cpp" and r.against == "core python"
        )
        assert row.core_outcome == "pass", (engine, row.message)
        assert row.agreement is not None


def test_a_native_path_in_another_column_space_is_not_compared_with_the_core(
    documents: Documents,
) -> None:
    """AMICI measures the states and expressions of AMICI, not the selections of the model.

    Its columns share none with the core's, so there is nothing to compare:
    the row says so instead of reporting every column as a difference, which
    would read as a disagreement of the engines where there is no comparison
    at all.
    """
    for path in ("python", "cpp"):
        document = copy.deepcopy(documents["roadrunner", path])
        document["engine"] = {"name": "amici", "version": "1.2.0"}
        document["path"] = path
        output = document["outputs"][tasks.AGREEMENT]
        # the time is the one column AMICI shares with the core, which is no
        # comparison of the engines by itself
        output["columns"] = [
            name if name == "time" else f"x:{name}" for name in output["columns"]
        ]
        documents["amici", path] = document
    result = _check(documents, engines=[*check.DEFAULT_ENGINES, "amici"])
    row = next(
        r
        for r in result.rows
        if r.engine == "amici" and r.path == "cpp" and r.against == "core python"
    )
    assert row.core_outcome == "not_compared"
    assert "column" in (row.message or "")
    assert row.agreement is None


def test_a_difference_under_the_mixed_criterion_grows_by_its_ratio_to_the_bound() -> (
    None
):
    """A column at the absolute tolerance moves with the integration and is no finding within its bound.

    Its relative difference may grow tenfold between two runs, e.g. the flux
    of the buffer of the perfusion at 1e-9; its ratio to the bound is what
    the criterion reads, and it grows from 1 where the baseline recorded 0.
    """
    recorded = {"max_rel": 1e-7, "max_abs": None, "ratio": 0.05, "worst": "BUF_res"}
    noisy = {"max_rel": 1e-5, "max_abs": None, "ratio": 0.4, "worst": "BUF_res"}
    assert check._growth(noisy, recorded) is None
    grown = {"max_rel": 1e-3, "max_abs": None, "ratio": 12.0, "worst": "BUF_res"}
    message = check._growth(grown, recorded)
    assert message is not None and "over its bound" in message
    # a baseline of the criterion before it has no ratio and is read as it was
    assert check._growth(noisy, {"max_rel": 1e-7, "max_abs": None}) is not None


def test_the_jit_must_give_the_bits_and_the_counters_of_the_native_c_model(
    documents: Documents,
) -> None:
    """The JIT compiles the functions of the C model: one bit or one counter apart is a finding."""
    assert _check(documents).passed
    changed = copy.deepcopy(documents)
    _shift(changed["core", "python-jit"], tasks.TIMED, 1.0 + 2**-52)
    row = _row(_check(changed), "python-jit")
    assert row.outcome == "differs" and "differs" in _message(row)
    changed = copy.deepcopy(documents)
    stats = changed["core", "python-jit"]["simulation"]["core_stats"][tasks.TIMED]
    key = next(iter(stats))
    stats[key] = stats[key] + 1 if isinstance(stats[key], int) else stats[key]
    row = _row(_check(changed), "python-jit")
    assert row.outcome == "differs" and "solver counters" in _message(row)


def test_a_model_the_jit_refuses_is_not_compared(documents: Documents) -> None:
    """A model which reads its history runs on the C model: no row of the JIT, no finding."""
    refused = copy.deepcopy(documents)
    for row in ("python-jit", "rust-jit"):
        refused["core", row]["status"] = m.status(
            m.UNSUPPORTED,
            "The JIT of sbmlsim-core does not run the model: a delay",
            m.UNSUPPORTED,
        )
    result = _check(refused)
    assert result.passed, check.markdown(result)
    assert _row(result, "python-jit").outcome == "not_compared"

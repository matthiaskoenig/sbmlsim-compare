"""The equivalence check of the native benchmark, on the measurements of the three paths."""

import copy
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from sbmlsim_compare import measurement as m
from sbmlsim_compare.cli import main
from sbmlsim_compare.native import check, outputs, tasks

#: the task of the repressilator and its measurements on the three paths,
#: written by `native tasks`, `native python` and the two native binaries
DATA = Path(__file__).resolve().parents[1] / "data" / "native"
TASKS = DATA / "tasks"
MEASUREMENTS = DATA / "measurements"


@pytest.fixture
def documents() -> dict[str, dict[str, Any]]:
    return {document["path"]: document for document in m.read(MEASUREMENTS)}


def _check(documents: dict[str, dict[str, Any]], **arguments: Any) -> check.CheckResult:
    return check.check(documents.values(), tasks_directory=TASKS, **arguments)


def _row(result: check.CheckResult, path: str) -> check.Row:
    return next(row for row in result.rows if row.path == path)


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


def test_every_native_measurement_validates_against_the_schema(
    documents: dict[str, dict[str, Any]],
) -> None:
    assert set(documents) == {"python", "rust", "cpp"}
    for document in documents.values():
        m.validate(document)
        assert (
            document["task"]["sha256"]
            == tasks.read_task(TASKS / document["task"]["file"])["sha256"]
        )
    assert documents["rust"]["environment"]["python"] is None
    assert documents["rust"]["environment"]["sources"]["sbmlsim-core"]["commit"]
    assert documents["cpp"]["environment"]["sources"]["libroadrunner"]["commit"]


def test_the_three_paths_of_the_committed_measurements_agree(
    documents: dict[str, dict[str, Any]],
) -> None:
    result = _check(documents)
    assert result.passed, check.markdown(result)
    assert result.compared == 2
    rust, cpp = _row(result, "rust"), _row(result, "cpp")
    assert _agreement(rust)["criterion"]["kind"] == "native"
    assert _agreement(rust)["criterion"]["relative"] == 0.0
    assert _agreement(rust)["max_rel"] == 0.0
    assert _agreement(cpp)["criterion"] == {
        "kind": "scaled",
        "absolute": 1e-12,
        "relative": m.AGREEMENT_RTOL,
    }
    assert "times the one of the Rust path" in check.markdown(result)


def test_one_bit_of_the_rust_path_is_a_finding(
    documents: dict[str, dict[str, Any]],
) -> None:
    rust = documents["rust"]
    columns, values = outputs.decode(rust["outputs"][tasks.TIMED])
    values[50, 1] = float(np.nextafter(values[50, 1], 2 * values[50, 1]))
    rust["outputs"][tasks.TIMED] = outputs.encode(columns, values)
    result = _check(documents)
    assert not result.passed
    row = _row(result, "rust")
    assert row.outcome == "differs"
    assert "'timed' differs" in _message(row)


def test_off_glibc_the_native_rule_is_relative(
    documents: dict[str, dict[str, Any]],
) -> None:
    for document in documents.values():
        document["environment"]["machine"]["libc"] = None
    _shift(documents["rust"], tasks.AGREEMENT, 1 + 5e-8)
    result = _check(documents)
    assert result.passed, check.markdown(result)
    assert (
        _agreement(_row(result, "rust"))["criterion"]["relative"] == check.NATIVE_RTOL
    )
    _shift(documents["rust"], tasks.AGREEMENT, 1 + 5e-7)
    assert _row(_check(documents), "rust").outcome == "differs"


def test_the_cpp_path_beyond_the_scaled_criterion_is_a_finding(
    documents: dict[str, dict[str, Any]],
) -> None:
    _shift(documents["cpp"], tasks.AGREEMENT, 1 + 1e-3)
    result = _check(documents)
    assert not result.passed
    assert _row(result, "cpp").outcome == "differs"
    assert _row(result, "rust").outcome == "pass"


def test_another_task_selections_or_times_are_findings(
    documents: dict[str, dict[str, Any]],
) -> None:
    other = copy.deepcopy(documents)
    other["cpp"]["task"]["sha256"] = "0" * 64
    row = _row(_check(other), "cpp")
    assert (
        row.outcome,
        _message(row).startswith("the measurement records the task"),
    ) == (
        "differs",
        True,
    )
    other = copy.deepcopy(documents)
    other["rust"]["outputs"][tasks.AGREEMENT]["columns"][1] = "other"
    assert "selections" in _message(_row(_check(other), "rust"))
    other = copy.deepcopy(documents)
    other["cpp"]["outputs"][tasks.AGREEMENT]["values"][3][0] = 3.5
    assert "output times" in _message(_row(_check(other), "cpp"))


def test_a_missing_path_fails_and_a_skipped_one_does_not(
    documents: dict[str, dict[str, Any]],
) -> None:
    without = {path: d for path, d in documents.items() if path != "cpp"}
    result = _check(without)
    assert not result.passed
    assert _row(result, "cpp").outcome == "missing"
    assert _check(without, paths=["python", "rust"]).passed


def test_a_status_of_the_rust_path_other_than_the_python_path_is_a_finding(
    documents: dict[str, dict[str, Any]],
) -> None:
    documents["rust"]["status"] = m.status(m.FAILED, "it failed", "error")
    row = _row(_check(documents), "rust")
    assert row.outcome == "differs"
    assert "it failed" in _message(row)


def test_a_model_the_harness_does_not_simulate_is_not_compared(
    documents: dict[str, dict[str, Any]],
) -> None:
    documents["cpp"]["status"] = m.status(
        m.UNSUPPORTED,
        "the C++ harness simulates time courses without changes",
        "unsupported",
    )
    documents["cpp"]["outputs"] = {}
    result = _check(documents)
    assert result.passed
    assert _row(result, "cpp").outcome == "not_compared"


def test_nothing_compared_fails_the_check(
    documents: dict[str, dict[str, Any]],
) -> None:
    result = check.check([documents["python"]], paths=["python"])
    assert result.compared == 0
    assert not result.passed
    assert "nothing was compared" in check.markdown(result)


def test_another_build_of_the_engine_is_compared_as_another_engine(
    documents: dict[str, dict[str, Any]],
) -> None:
    source = documents["rust"]["environment"]["sources"]["sbmlsim-core"]
    source["requested_revision"] = "develop"
    _shift(documents["rust"], tasks.AGREEMENT, 1 + 1e-9)
    result = _check(documents)
    assert result.passed, check.markdown(result)
    row = _row(result, "rust")
    assert _agreement(row)["criterion"]["kind"] == "scaled"
    assert "another build of the engine" in _message(row)


def test_the_command_line_records_the_agreements(
    documents: dict[str, dict[str, Any]], tmp_path: Path
) -> None:
    for document in documents.values():
        document["agreement"]["core"] = None
        m.write(document, tmp_path / "results")
    table = tmp_path / "check.md"
    found = tmp_path / "check.json"
    code = main(
        [
            "native",
            "check",
            str(tmp_path / "results"),
            "--tasks",
            str(TASKS),
            "--out",
            str(table),
            "--json",
            str(found),
        ]
    )
    assert code == 0
    assert json.loads(found.read_text(encoding="utf-8"))["passed"] is True
    assert (
        "| benchmark | repressilator | core | rust | pass | native |"
        in table.read_text(encoding="utf-8")
    )
    recorded = {d["path"]: d for d in m.read(tmp_path / "results")}
    assert recorded["python"]["agreement"]["core"] is None
    assert recorded["rust"]["agreement"]["core"]["passed"] is True
    assert recorded["cpp"]["agreement"]["core"]["criterion"]["kind"] == "scaled"
    _shift(documents["cpp"], tasks.AGREEMENT, 2.0)
    m.write(documents["cpp"], tmp_path / "results")
    assert main(["native", "check", str(tmp_path / "results"), "--no-record"]) == 1

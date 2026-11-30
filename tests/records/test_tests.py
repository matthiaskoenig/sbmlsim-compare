"""The rule of the records of the tests, on synthetic current results."""

import copy
from typing import Any

import pytest

from sbmlsim_compare import records
from sbmlsim_compare.records import rules as r
from sbmlsim_compare.records import tests as T


def _record(kind: str, actual: Any, expected: Any, **options: Any) -> dict[str, Any]:
    return {
        "kind": kind,
        "file": "tests/test_x.py",
        "line": 10,
        "actual": actual,
        "expected": expected,
        "options": options,
        "positional": [],
        "passed": True,
    }


def _tests(*comparisons: dict[str, Any], tolerance: float | None = None) -> dict:
    entry: dict[str, Any] = {"outcome": "passed", "records": list(comparisons)}
    if tolerance is not None:
        entry["absolute_tolerance"] = tolerance
    return {"tests": {"tests/test_x.py::test_a": entry}}


def _evaluate(recorded: dict, current: dict) -> list[r.Finding]:
    return T.evaluate("pkg", "tests/x.json.gz", recorded, current)


@pytest.mark.parametrize(
    ("kind", "options", "inside", "outside"),
    [
        ("approx", {"rel": 1e-3, "abs": None}, 1.0009, 1.0011),
        ("approx", {"rel": None, "abs": None}, 1.0 + 9e-7, 1.0 + 2e-6),
        ("approx", {"rel": None, "abs": 1e-4}, 1.00009, 1.0002),
        ("math.isclose", {"rel_tol": 1e-6}, 1.0 + 9e-7, 1.0 + 2e-6),
        ("numpy.testing.assert_allclose", {"rtol": 1e-6}, 1.0 + 9e-7, 1.0 + 2e-6),
        ("numpy.allclose", {}, 1.0 + 1e-5, 1.0 + 1e-4),
        ("numpy.isclose", {"rtol": 1e-8, "atol": 0.0}, 1.0 + 1e-10, 1.0 + 1e-6),
    ],
)
def test_the_actual_value_lies_within_the_captured_tolerance(
    kind: str, options: dict, inside: float, outside: float
) -> None:
    recorded = _tests(_record(kind, 1.0, 1.0, **options))
    assert _evaluate(recorded, _tests(_record(kind, inside, 1.0, **options))) == []
    findings = _evaluate(recorded, _tests(_record(kind, outside, 1.0, **options)))
    assert [f.term for f in findings] == [r.TOLERANCE]
    assert findings[0].path == "tests/test_x.py::test_a tests/test_x.py:10#1"


def test_the_tolerances_by_position_are_read() -> None:
    record = _record("numpy.testing.assert_allclose", 1.0, 1.0)
    record["positional"] = [1e-2]
    current = copy.deepcopy(record)
    current["actual"] = 1.005
    assert _evaluate(_tests(record), _tests(current)) == []


def test_the_absolute_tolerance_of_the_simulator_is_the_floor() -> None:
    recorded = _tests(_record("approx", 0.0, 0.0, rel=1e-6, abs=1e-14))
    assert (
        _evaluate(recorded, _tests(_record("approx", 5e-11, 0.0, rel=1e-6, abs=1e-14)))
        == []
    )
    findings = _evaluate(
        recorded,
        _tests(_record("approx", 5e-11, 0.0, rel=1e-6, abs=1e-14), tolerance=1e-12),
    )
    assert [f.term for f in findings] == [r.FLOOR]


def test_a_rebaselined_expectation_keeps_roadrunner_as_its_reference() -> None:
    recorded = _tests(_record("approx", 2.0001, 2.0, rel=1e-3, abs=None))
    # the test expects the value of the core now; the reference stays the
    # recorded actual value of roadrunner
    assert (
        _evaluate(
            recorded, _tests(_record("approx", 2.0002, 2.0002, rel=1e-4, abs=None))
        )
        == []
    )
    findings = _evaluate(
        recorded, _tests(_record("approx", 2.1, 2.1, rel=1e-4, abs=None))
    )
    assert findings and findings[0].reference == 2.0001


def test_an_exact_comparison_holds_exactly() -> None:
    kind = "numpy.testing.assert_array_equal"
    recorded = _tests(_record(kind, [1.0, 2.0], [1.0, 2.0]))
    assert _evaluate(recorded, _tests(_record(kind, [1.0, 2.0], [1.0, 2.0]))) == []
    findings = _evaluate(recorded, _tests(_record(kind, [1.0, 2.000001], [1.0, 2.0])))
    assert [f.term for f in findings] == [r.EXACT]


def test_a_missing_test_a_missing_comparison_and_a_failure_are_findings() -> None:
    recorded = _tests(_record("approx", 1.0, 1.0), _record("approx", 1.0, 1.0))
    assert [f.term for f in _evaluate(recorded, {"tests": {}})] == [r.MISSING]
    current = _tests(_record("approx", 1.0, 1.0))
    current["tests"]["tests/test_x.py::test_a"]["outcome"] = "failed"
    terms = sorted(f.term for f in _evaluate(recorded, current))
    assert terms == sorted(["outcome", r.MISSING])


def test_a_record_of_the_tests_holds_against_itself() -> None:
    manifest = records.Manifest.read("pkpdsim")
    data = manifest.record("tests/root.json.gz")["data"]
    findings = T.evaluate("pkpdsim", "tests/root.json.gz", data, data)
    # a comparison which failed on roadrunner fails on itself, nothing else
    failed = sum(
        1
        for entry in data["tests"].values()
        for record in entry.get("records", [])
        if record.get("passed") is False
    )
    assert len(findings) <= failed

r"""The rule of a record of the tests of a package (`texts.TEST_RULE`).

A record of the tests holds, per test, every comparison its code made with
`pytest.approx`, the assertions of numpy and `math.isclose`: the file, the
line, the actual and the expected value, the tolerances by keyword
(`options`) and by position (`positional`). After the switch the same tests
run on the engine core; their comparisons, captured the same way, are the
current result (`current`, see `CURRENT_FORMAT`), and every actual value of
the core lies within the tolerance its comparison states, as captured:

| comparison | tolerance |
| --- | --- |
| `approx` | max(`rel` x \\|expected\\|, `abs`); `rel` 1e-6 and `abs` 1e-12 without either, `rel` 0 with `abs` alone |
| `math.isclose` | max(`rel_tol` x max(\\|a\\|, \\|b\\|), `abs_tol`), 1e-9 and 0 by default |
| `numpy.testing.assert_allclose` | `atol` + `rtol` x \\|expected\\|, 0 and 1e-7 by default |
| `numpy.allclose`, `numpy.isclose` | `atol` + `rtol` x \\|expected\\|, 1e-8 and 1e-5 by default |
| `assert_almost_equal`, `assert_array_almost_equal` | 1.5 x 10^-`decimal`, `decimal` 7 by default |
| `assert_array_equal`, `array_equal`, `assert_equal` | exact |

with the absolute tolerance of the simulator of the test as its floor
(`absolute_tolerance` of the test in the current result, else the default of
sbmlsim, `DEFAULT_ABSOLUTE_TOLERANCE`). The reference is the expected value
of the record; a re-baselined expectation (the current expected value is not
the recorded one) keeps the recorded actual value of roadrunner as its
reference. An exact comparison holds the actual value of the core to the
expected value of its comparison now, which is the recorded one unless the
test computes it.

A comparison is matched by its test, its file, its line and its occurrence at
that line in the test. A test or a comparison of the record which the
current result lacks, and a test which failed now, are findings as well.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from typing import Any, Final

import numpy as np

from sbmlsim_compare.records import rules as r

#: the absolute tolerance of a simulator of sbmlsim by default, the floor of
#: a test which gives its simulator none
DEFAULT_ABSOLUTE_TOLERANCE: Final = 1e-10

#: the comparisons which are exact
EXACT_KINDS: Final = frozenset(
    {
        "numpy.testing.assert_array_equal",
        "numpy.array_equal",
        "numpy.testing.assert_equal",
    }
)

#: the format of the current result of a record of the tests
CURRENT_FORMAT: Final = """\
{"provenance": {"versions": {"sbmlsim-core": "<the installed version>", ...}, ...},
 "data": {"tests": {"<test id>": {
     "outcome": "passed" | "failed" | "skipped",
     "absolute_tolerance": <the absolute tolerance of the simulator of the test> | null,
     "records": [{"kind": "approx", "file": "tests/...", "line": 12,
                  "actual": ..., "expected": ..., "options": {...},
                  "positional": [...], "passed": true}, ...]}}}}
"""


def _key(test: str, record: Mapping[str, Any], seen: dict[tuple, int]) -> tuple:
    """Get the key of a comparison: its test, file, line and occurrence."""
    where = (test, str(record.get("file")), int(record.get("line") or 0))
    seen[where] += 1
    return (*where, seen[where])


def comparisons(tests: Mapping[str, Any]) -> dict[tuple, Mapping[str, Any]]:
    """Get the comparisons of the tests of a record by their keys."""
    found: dict[tuple, Mapping[str, Any]] = {}
    for test, entry in tests.items():
        seen: dict[tuple, int] = defaultdict(int)
        for record in entry.get("records", []):
            found[_key(test, record, seen)] = record
    return found


def _flat(value: Any) -> np.ndarray | None:
    """Get a compared value as an array of floats, `None` for one which is no number."""
    value = r.decode(value)
    if isinstance(value, Mapping):
        if "magnitude" in value:
            return _flat(value["magnitude"])
        parts = [_flat(value[k]) for k in sorted(value)]
        arrays = [np.ravel(p) for p in parts if p is not None]
        if len(arrays) != len(parts):
            return None
        return np.concatenate(arrays) if arrays else np.zeros(0)
    if isinstance(value, list):
        try:
            return np.asarray(value, dtype=float)
        except TypeError, ValueError:
            return None
    return r.numeric(value)


def _option(record: Mapping[str, Any], name: str, position: int) -> Any:
    """Get a tolerance of a comparison, by keyword or by position."""
    options = record.get("options") or {}
    if options.get(name) is not None:
        return options[name]
    positional = record.get("positional") or []
    if position < len(positional):
        return positional[position]
    return None


def tolerance(
    record: Mapping[str, Any], actual: np.ndarray, expected: np.ndarray
) -> np.ndarray | None:
    """Get the tolerance a comparison states, `None` for an exact one."""
    kind = str(record.get("kind"))
    if kind in EXACT_KINDS:
        return None
    if kind == "approx":
        rel = _option(record, "rel", 99)
        tol = _option(record, "abs", 99)
        if rel is None:
            rel = 1e-6 if tol is None else 0.0
        if tol is None:
            tol = 1e-12
        return np.maximum(float(rel) * np.abs(expected), float(tol))
    if kind == "math.isclose":
        rel = _option(record, "rel_tol", 99)
        tol = _option(record, "abs_tol", 99)
        rel = 1e-9 if rel is None else float(rel)
        return np.maximum(
            rel * np.maximum(np.abs(actual), np.abs(expected)),
            0.0 if tol is None else float(tol),
        )
    if kind.endswith("almost_equal"):
        decimal = _option(record, "decimal", 0)
        return np.asarray(1.5 * 10.0 ** -(7 if decimal is None else int(decimal)))
    if kind == "numpy.testing.assert_allclose":
        rtol, atol = _option(record, "rtol", 0), _option(record, "atol", 1)
        rtol = 1e-7 if rtol is None else float(rtol)
        atol = 0.0 if atol is None else float(atol)
    else:
        rtol, atol = _option(record, "rtol", 0), _option(record, "atol", 1)
        rtol = 1e-5 if rtol is None else float(rtol)
        atol = 1e-8 if atol is None else float(atol)
    return atol + rtol * np.abs(expected)


def _same(a: Any, b: Any) -> bool:
    """Whether two compared values are the same."""
    fa, fb = _flat(a), _flat(b)
    if fa is not None and fb is not None:
        return fa.shape == fb.shape and bool(
            np.all((fa == fb) | (np.isnan(fa) & np.isnan(fb)))
        )
    return r.decode(a) == r.decode(b)


def evaluate(
    package: str, record: str, data: Mapping[str, Any], current: Mapping[str, Any]
) -> list[r.Finding]:
    """Hold the current tests to the rule of the tests, see the module.

    Args:
        package: the package of the record.
        record: the name of the record.
        data: the data of the record, `{"tests": ...}`.
        current: the data of the tests on the core now, see `CURRENT_FORMAT`.

    Returns:
        The findings, one per comparison beyond its tolerance.
    """
    tests = data.get("tests", {})
    now_tests = current.get("tests", {})
    now = comparisons(now_tests)
    findings: list[r.Finding] = []

    def finding(path: str, term: str, **fields: Any) -> None:
        findings.append(
            r.Finding(
                package=package,
                record=record,
                path=path,
                value=fields.get("value"),
                reference=fields.get("reference"),
                bound=fields.get("bound"),
                term=term,
                count=fields.get("count", 1),
                message=fields.get("message", ""),
            )
        )

    for test, entry in tests.items():
        if not entry.get("records"):
            continue
        if test not in now_tests:
            finding(test, r.MISSING, message="the test did not run on the core")
            continue
        outcome = now_tests[test].get("outcome")
        if outcome == "failed":
            finding(test, "outcome", message="the test failed on the core")
    floors = {
        test: float(entry.get("absolute_tolerance") or DEFAULT_ABSOLUTE_TOLERANCE)
        for test, entry in now_tests.items()
    }
    for key, recorded in comparisons(tests).items():
        test = key[0]
        if test not in now_tests:
            continue
        path = f"{test} {key[1]}:{key[2]}#{key[3]}"
        compared = now.get(key)
        if compared is None:
            finding(path, r.MISSING, message="the comparison was not made on the core")
            continue
        reference_value = recorded.get("expected")
        if compared.get("expected") is not None and not _same(
            compared.get("expected"), recorded.get("expected")
        ):
            # a re-baselined expectation: the recorded value of roadrunner
            reference_value = recorded.get("actual")
        actual = _flat(compared.get("actual"))
        reference = _flat(reference_value)
        if str(recorded.get("kind")) in EXACT_KINDS:
            expected = (
                compared.get("expected")
                if compared.get("expected") is not None
                else recorded.get("expected")
            )
            if not _same(compared.get("actual"), expected):
                finding(path, r.EXACT, message="the exact comparison does not hold")
            continue
        if actual is None or reference is None:
            if not _same(compared.get("actual"), reference_value):
                finding(path, r.EXACT, message="the value which is no number differs")
            continue
        if actual.shape != reference.shape:
            finding(
                path,
                r.MISSING,
                message=f"the shape {actual.shape} is not {reference.shape}",
            )
            continue
        allowed = tolerance(recorded, actual, reference)
        found = r.bounded(
            actual,
            reference,
            {
                r.TOLERANCE: allowed,
                r.FLOOR: floors.get(test, DEFAULT_ABSOLUTE_TOLERANCE),
            },
        )
        if found is not None:
            count, value, ref, bound, term = found
            finding(path, term, value=value, reference=ref, bound=bound, count=count)
    return findings

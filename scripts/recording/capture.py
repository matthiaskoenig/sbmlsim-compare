"""A pytest plugin which records the values the tests of a package compare.

Loaded with `-p recording.capture` and the directory `scripts` of
sbmlsim-compare on `PYTHONPATH`, it records in every test the comparisons the
code of the tests makes with tolerances or exactly: `pytest.approx` (its
`__eq__`, the outermost one, not the elements it compares in turn),
`numpy.testing.assert_allclose`, `assert_array_almost_equal`,
`assert_almost_equal`, `assert_array_equal`, `assert_equal`,
`numpy.allclose`, `numpy.isclose`, `numpy.array_equal` and `math.isclose`,
each only when it is called from a file below the directory of the tests
(`RECORDING_TESTS`), so the library code which uses them is not recorded. A
record is the kind of the comparison, the file, line and source text of the
test which made it, the actual value
(the left one of a numpy comparison, the one compared with the approximation),
the expected value, the tolerances and whether it held.

It counts per test the calls of libroadrunner (`RoadRunner.__init__`,
`simulate`, `oneStep`, `steadyState`, `getValue` and `__getitem__`). The count
says which tests called roadrunner themselves; a test can still compare a
result of roadrunner which another test of the same process computed and a
cache kept (e.g. the growing states of an equilibration), so the values of
every test are kept, whether it called roadrunner or not. Every worker of
pytest-xdist writes `capture-<worker>.json` into `RECORDING_OUT`: the tests
which compared a value or called roadrunner, with their outcome, their calls
and their values, and the ids of the other tests.
"""

from __future__ import annotations

import functools
import json
import linecache
import math
import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

#: the directory of the files of the tests whose comparisons are recorded
TESTS_VARIABLE = "RECORDING_TESTS"

#: the directory the captures are written to
OUT_VARIABLE = "RECORDING_OUT"

#: the methods of roadrunner which are counted
ROADRUNNER_METHODS = (
    "__init__",
    "simulate",
    "oneStep",
    "steadyState",
    "getValue",
    "__getitem__",
)

#: the comparisons of numpy which are recorded, by their module
NUMPY_TESTING = (
    "assert_allclose",
    "assert_array_almost_equal",
    "assert_almost_equal",
    "assert_array_equal",
    "assert_equal",
)
NUMPY_FUNCTIONS = ("allclose", "isclose", "array_equal")


class _State(threading.local):
    """The test which runs and whether a comparison is recorded right now."""

    def __init__(self) -> None:
        self.depth = 0


_STATE = _State()
_TESTS = Path(os.environ.get(TESTS_VARIABLE, "tests")).resolve()
_current: dict[str, Any] | None = None
_kept: dict[str, dict[str, Any]] = {}
_without: list[str] = []


def _encode(value: Any) -> Any:
    """Encode a value, see `recording.common.encode`."""
    from recording.common import encode

    return encode(value)


def _caller_line() -> tuple[str, int, str] | None:
    """Get where in the tests a comparison was made, `None` outside of them.

    Returns:
        The file relative to the directory of the tests, the line and the
        stripped source text of the line.
    """
    frame = sys._getframe(2)
    while frame is not None:
        path = frame.f_code.co_filename
        if path.startswith(str(_TESTS)):
            line = frame.f_lineno
            relative = str(Path(path).relative_to(_TESTS.parent))
            return relative, line, linecache.getline(path, line).strip()[:200]
        if "/numpy/" in path or "/_pytest/" in path or path.endswith("capture.py"):
            frame = frame.f_back
            continue
        return None
    return None


def _record(kind: str, where: tuple[str, int, str], entry: dict[str, Any]) -> None:
    """Add a comparison to the test which runs, with its file, line and source."""
    if _current is None:
        return
    try:
        encoded = {key: _encode(value) for key, value in entry.items()}
    except Exception as err:
        encoded = {"error": repr(err)[:200]}
    file, line, source = where
    _current["records"].append(
        {"kind": kind, "file": file, "line": line, "source": source, **encoded}
    )


def _all(result: Any) -> bool | None:
    """Whether every element of the result of a comparison is true."""
    try:
        import numpy

        return bool(numpy.all(result))
    except TypeError, ValueError:
        return None


def _recorded(kind: str, function: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap a comparison of numpy or math so its calls from the tests are recorded."""

    @functools.wraps(function)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if _STATE.depth:
            return function(*args, **kwargs)
        line = _caller_line()
        _STATE.depth += 1
        passed: Any = None
        try:
            result = function(*args, **kwargs)
        except AssertionError:
            passed = False
            raise
        else:
            passed = True if kind.startswith("numpy.testing") else _all(result)
            return result
        finally:
            _STATE.depth -= 1
            if line is not None:
                _record(
                    kind,
                    line,
                    {
                        "actual": args[0] if args else None,
                        "expected": args[1] if len(args) > 1 else None,
                        "options": {
                            k: v
                            for k, v in kwargs.items()
                            if isinstance(v, int | float | bool)
                        },
                        # the tolerances passed by position, e.g. the rtol of
                        # `assert_allclose(a, b, 1e-6)`
                        "positional": [
                            v for v in args[2:] if isinstance(v, int | float | bool)
                        ],
                        "passed": passed,
                    },
                )

    return wrapper


def _approx_classes() -> list[type]:
    """Get the classes of `pytest.approx` which define their own `__eq__`."""
    module = sys.modules[type(pytest.approx(1.0)).__module__]
    base = getattr(module, "ApproxBase", None) or module.Approx
    found: list[type] = []
    pending = [base]
    while pending:
        cls = pending.pop()
        if "__eq__" in cls.__dict__:
            found.append(cls)
        pending.extend(cls.__subclasses__())
    return found


def _approx_eq(eq: Callable[[Any, Any], bool]) -> Callable[[Any, Any], bool]:
    """Wrap the `__eq__` of an approximation so its outermost calls are recorded."""

    @functools.wraps(eq)
    def wrapper(self: Any, actual: Any) -> bool:
        if _STATE.depth:
            return eq(self, actual)
        line = _caller_line()
        _STATE.depth += 1
        try:
            result = eq(self, actual)
        finally:
            _STATE.depth -= 1
        if line is not None:
            _record(
                "approx",
                line,
                {
                    "actual": actual,
                    "expected": self.expected,
                    "options": {
                        "rel": getattr(self, "rel", None),
                        "abs": getattr(self, "abs", None),
                    },
                    "passed": bool(result),
                },
            )
        return result

    return wrapper


def _counted(name: str, method: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap a method of roadrunner so its calls are counted for the test which runs."""

    @functools.wraps(method)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if _current is not None:
            calls = _current["roadrunner"]
            calls[name] = calls.get(name, 0) + 1
        return method(*args, **kwargs)

    return wrapper


def pytest_configure(config: pytest.Config) -> None:
    """Install the wrappers before the modules of the tests are imported."""
    import numpy
    import numpy.testing

    for name in NUMPY_TESTING:
        setattr(
            numpy.testing,
            name,
            _recorded(f"numpy.testing.{name}", getattr(numpy.testing, name)),
        )
    for name in NUMPY_FUNCTIONS:
        setattr(numpy, name, _recorded(f"numpy.{name}", getattr(numpy, name)))
    setattr(math, "isclose", _recorded("math.isclose", math.isclose))  # noqa: B010
    for cls in _approx_classes():
        setattr(cls, "__eq__", _approx_eq(cls.__dict__["__eq__"]))  # noqa: B010
    try:
        import roadrunner
    except ImportError:
        return
    for name in ROADRUNNER_METHODS:
        method = roadrunner.RoadRunner.__dict__.get(name)
        if method is not None:
            setattr(roadrunner.RoadRunner, name, _counted(name, method))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None) -> Any:
    """Collect the records and calls of roadrunner of a test."""
    global _current
    _current = {"outcome": "passed", "records": [], "roadrunner": {}}
    try:
        return (yield)
    finally:
        test, _current = _current, None
        _keep(item.nodeid, test)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    """Note the outcome of the test which runs, a failure before a skip."""
    if _current is None:
        return
    if report.failed:
        _current["outcome"] = "failed"
    elif report.skipped and _current["outcome"] != "failed":
        _current["outcome"] = "skipped"


def _keep(nodeid: str, test: dict[str, Any]) -> None:
    """Keep a test which compared values or called roadrunner, the id of any other."""
    if test["roadrunner"] or test["records"]:
        _kept[nodeid] = test
    else:
        _without.append(nodeid)


def pytest_sessionfinish(session: pytest.Session) -> None:
    """Write the capture of this process."""
    out = os.environ.get(OUT_VARIABLE)
    if not out:
        return
    worker = os.environ.get("PYTEST_XDIST_WORKER", "main")
    path = Path(out) / f"capture-{worker}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"tests": _kept, "without": _without}, indent=None),
        encoding="utf-8",
    )

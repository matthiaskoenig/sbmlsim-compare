"""The rule of the traces of the tissue models, on the records and on synthetic current calls."""

import copy
from typing import Any

import numpy as np
import pytest

from sbmlsim_compare import records
from sbmlsim_compare.records import rules as r
from sbmlsim_compare.records import traces as T

MANIFEST = records.Manifest.read("pkdb_models")

#: the traces of the record
TRACES = [name for name in MANIFEST.names() if name.startswith("tpm/")]


def _current(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Get the calls of the core of a trace as a current result."""
    keys = ("call", "core", "core_error", "core_settings", "core_volumes")
    return [{k: copy.deepcopy(v) for k, v in c.items() if k in keys} for c in calls]


@pytest.mark.parametrize("trace", TRACES)
def test_a_trace_holds_against_its_own_calls_of_the_core(trace: str) -> None:
    calls = MANIFEST.record(trace)["data"]
    current = _current(calls)
    for same_core in (True, False):
        assert (
            T.evaluate(
                "pkdb_models", trace, calls, current, same_core=same_core, glibc=True
            )
            == []
        )


def _simulate(**fields: Any) -> dict[str, Any]:
    call = {
        "call": "simulate",
        "columns": ["time", "S", "[S]", "v"],
        "rows": [0, 1],
        "values": {
            "__ndarray__": [[0.0, 1.0, 2.0, 0.1], [1.0, 0.5, 1.0, 0.05]],
            "dtype": "float64",
        },
        "core": {
            "__ndarray__": [[0.0, 1.0, 2.0, 0.1], [1.0, 0.50001, 1.00002, 0.05]],
            "dtype": "float64",
        },
        "tight": {
            "__ndarray__": [[0.0, 1.0, 2.0, 0.1], [1.0, 0.5, 1.0, 0.05]],
            "dtype": "float64",
        },
        "tight_volumes": {"V": [0.5, 0.5]},
        "integrator": {"relative_tolerance": 1e-6, "absolute_tolerance": 1e-12},
    }
    call.update(fields)
    return call


SETTINGS = {
    "absolute_tolerance": {"per_state": [1e-12]},
    "state_ids": ["S"],
    "species_compartments": {"S": "V"},
}


def _now(value: list[list[float]] | None, **fields: Any) -> dict[str, Any]:
    call: dict[str, Any] = {"call": "simulate", **fields}
    call["core"] = None if value is None else {"__ndarray__": value, "dtype": "float64"}
    return call


def test_a_value_is_held_to_the_tight_reference() -> None:
    calls = [{"call": "resetToOrigin", "core_settings": SETTINGS}, _simulate()]
    reset = {"call": "resetToOrigin", "core_settings": SETTINGS}
    within = [[0.0, 1.0, 2.0, 0.1], [1.0, 0.500015, 1.00003, 0.05]]
    assert (
        T.evaluate(
            "p", "tpm/x", calls, [reset, _now(within)], same_core=False, glibc=True
        )
        == []
    )
    beyond = [[0.0, 1.0, 2.0, 0.1], [1.0, 0.5001, 1.0, 0.05]]
    findings = T.evaluate(
        "p", "tpm/x", calls, [reset, _now(beyond)], same_core=False, glibc=True
    )
    assert [(f.path, f.term) for f in findings] == [("1 simulate", r.RECORDED)]
    # the native rule while the core and its settings are the recorded ones
    native = T.evaluate(
        "p", "tpm/x", calls, [reset, _now(within)], same_core=True, glibc=True
    )
    assert [f.term for f in native] == [r.NATIVE]
    other = {
        "call": "resetToOrigin",
        "core_settings": {**SETTINGS, "relative_tolerance": 1e-8},
    }
    assert (
        T.evaluate(
            "p", "tpm/x", calls, [other, _now(within)], same_core=True, glibc=True
        )
        == []
    )


def test_the_floor_of_a_concentration_is_the_one_of_its_species_over_the_volume() -> (
    None
):
    floors = T._floors(["time", "S", "[S]", "v"], 2, SETTINGS, {"V": [0.5, 0.25]}, None)
    assert floors[:, 1].tolist() == [1e-12, 1e-12]
    assert floors[:, 2].tolist() == [2e-12, 4e-12]
    assert floors[:, 3].tolist() == [1e-12, 1e-12]
    scalar = T._floors(["time", "S"], 1, None, None, {"absolute_tolerance": 1e-9})
    assert scalar.tolist() == [[1e-9, 1e-9]]


def test_a_known_failure_of_the_core_is_no_finding_while_it_fails() -> None:
    failed = _simulate(core=None, core_error="CV_CONV_FAILURE")
    calls = [{"call": "resetToOrigin", "core_settings": SETTINGS}, failed]
    reset = {"call": "resetToOrigin", "core_settings": SETTINGS}
    assert (
        T.evaluate(
            "p",
            "tpm/x",
            calls,
            [reset, _now(None, core_error="x")],
            same_core=False,
            glibc=True,
        )
        == []
    )
    computed = [[0.0, 1.0, 2.0, 0.1], [1.0, 0.501, 1.0, 0.05]]
    findings = T.evaluate(
        "p", "tpm/x", calls, [reset, _now(computed)], same_core=False, glibc=True
    )
    assert [f.term for f in findings] == [r.MAGNITUDE]


def test_a_call_without_a_reference_of_the_core_is_held_to_roadrunner() -> None:
    spt = _simulate(
        core=None, core_error="CompileError", tight=None, tight_error="CompileError"
    )
    calls = [spt]
    # 10 x rtol 1e-6 x the magnitude of the column in roadrunner
    near = [[0.0, 1.0, 2.0, 0.1], [1.0, 0.500005, 1.0, 0.05]]
    assert (
        T.evaluate("p", "tpm/x", calls, [_now(near)], same_core=False, glibc=True) == []
    )
    far = [[0.0, 1.0, 2.0, 0.1], [1.0, 0.6, 1.0, 0.05]]
    findings = T.evaluate("p", "tpm/x", calls, [_now(far)], same_core=False, glibc=True)
    assert [f.term for f in findings] == [r.SPT]


def _array(value: list[list[float]]) -> dict[str, Any]:
    return {"__ndarray__": value, "dtype": "float64"}


def test_a_call_with_only_the_value_of_roadrunner_is_recorded_for_information() -> None:
    # a call without core, tight and an error has no reference the rule names
    jacobian = {
        "call": "getReducedJacobian",
        "columns": ["S", "v"],
        "value": _array([[-1.0, 0.0], [0.5, -2.0]]),
        "integrator": {"relative_tolerance": 1e-6, "absolute_tolerance": 1e-12},
    }
    far = {"call": "getReducedJacobian", "core": _array([[-9.0, 0.0], [0.5, -2.0]])}
    calls = [_simulate(), jacobian]
    current = [_now(_simulate()["core"]["__ndarray__"]), far]
    assert T.evaluate("p", "tpm/x", calls, current, same_core=False, glibc=True) == []


def test_the_magnitude_of_a_jacobian_entry_is_the_entry_and_no_state() -> None:
    # the spt rule on a Jacobian: 10 x rtol x |entry|, not the largest of the state S
    jacobian = {
        "call": "getReducedJacobian",
        "columns": ["S", "v"],
        "core_error": "CompileError",
        "tight_error": "CompileError",
        "value": _array([[-1e-3, 0.0], [0.5, -2.0]]),
        "integrator": {"relative_tolerance": 1e-6, "absolute_tolerance": 1e-12},
    }
    row = [[0.0, 1e6, 2.0, 0.1]]
    big = _simulate(values=_array(row), rows=[0], core=_array(row), tight=_array(row))
    off = _array([[-1.1e-3, 0.0], [0.5, -2.0]])
    current = [_now(row), {"call": "getReducedJacobian", "core": off}]
    findings = T.evaluate(
        "p", "tpm/x", [big, jacobian], current, same_core=False, glibc=True
    )
    assert [f.term for f in findings] == [r.SPT]


def test_a_core_which_fails_now_and_a_trace_which_differs_are_findings() -> None:
    calls = [{"call": "resetToOrigin", "core_settings": SETTINGS}, _simulate()]
    reset = {"call": "resetToOrigin", "core_settings": SETTINGS}
    findings = T.evaluate(
        "p",
        "tpm/x",
        calls,
        [reset, _now(None, core_error="boom")],
        same_core=False,
        glibc=True,
    )
    assert [f.term for f in findings] == [r.MISSING]
    other = T.evaluate(
        "p", "tpm/x", calls, [reset, {"call": "oneStep"}], same_core=False, glibc=True
    )
    assert "the call is oneStep" in other[-1].message


def test_the_magnitude_of_a_quantity_is_over_the_whole_trace() -> None:
    second = _simulate(columns=None)
    second["tight"] = {
        "__ndarray__": [[2.0, 9.0, 1.0, 0.1], [3.0, 0.1, 1.0, 0.05]],
        "dtype": "float64",
    }
    maxima = T.magnitudes([_simulate(), second], "tight")
    assert maxima["S"] == 9.0 and maxima["time"] == 3.0
    assert np.isclose(maxima["v"], 0.1)

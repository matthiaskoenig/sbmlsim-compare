"""The rule of the records of results, on the records and on current results made up from them."""

import copy
from typing import Any

import numpy as np
import pytest

from sbmlsim_compare import records
from sbmlsim_compare.records import results as R
from sbmlsim_compare.records import rules as r

#: the records of results of every package
RESULT_RECORDS = [
    (package, name)
    for package in ("sbmlsim", "pkpdsim", "pkdb_models")
    for name in records.Manifest.read(package).entries
    if records.Manifest.read(package).rule(name) == "result"
]


def _core_now(data: Any) -> Any:
    """Get a current result which is the record: the reference of the core as the core now."""
    return copy.deepcopy(data)


@pytest.mark.parametrize(("package", "name"), RESULT_RECORDS)
def test_a_record_holds_against_its_own_reference_of_the_core(
    package: str, name: str
) -> None:
    data = records.Manifest.read(package).record(name)["data"]
    leaves = list(R.leaves(data))
    assert any(leaf.role in ("core", "core-only") for leaf in leaves)
    for same_core in (True, False):
        assert (
            R.evaluate(package, name, data, data, same_core=same_core, glibc=True) == []
        )


def _battery() -> dict[str, Any]:
    return records.Manifest.read("sbmlsim").record("battery.json")["data"]


def test_a_simulation_beyond_the_bound_around_roadrunner_is_a_finding() -> None:
    data = _battery()
    current = _core_now(data)
    simulation = current["credibility_toy"]["runs"]["default"]["simulations"]["dose"]
    values = np.asarray(simulation["values"]["__ndarray__"], dtype=float)
    core = np.asarray(simulation["core"]["__ndarray__"], dtype=float)
    # within max(2 |rr - core|, 2.7e-7 x magnitude, atol) of roadrunner
    inside = values + 0.5 * r.AGREEMENT_RTOL * np.abs(values).max(axis=0)
    simulation["core"]["__ndarray__"] = inside.tolist()
    assert (
        R.evaluate(
            "sbmlsim", "battery.json", data, current, same_core=False, glibc=True
        )
        == []
    )
    # the native rule holds while the core is the recorded one
    native = R.evaluate(
        "sbmlsim", "battery.json", data, current, same_core=True, glibc=True
    )
    assert native and native[0].term == r.NATIVE
    outside = values + 10 * r.AGREEMENT_RTOL * np.abs(values).max(axis=0) + 1e-12
    simulation["core"]["__ndarray__"] = outside.tolist()
    findings = R.evaluate(
        "sbmlsim", "battery.json", data, current, same_core=False, glibc=True
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.path == "credibility_toy/runs/default/simulations/dose/core"
    assert finding.term == r.MAGNITUDE
    assert finding.count == int(np.sum(np.abs(outside - values) > 0))
    assert not np.allclose(core, outside)


def test_a_status_which_changes_and_a_missing_value_are_findings() -> None:
    data = _battery()
    current = _core_now(data)
    results = current["credibility_toy"]["battery"]["results"]
    results[0]["status"] = "failed"
    del current["project_toy"]["runs"]["default"]["simulations"]["without a change"][
        "core"
    ]
    findings = R.evaluate(
        "sbmlsim", "battery.json", data, current, same_core=False, glibc=True
    )
    terms = {(f.path, f.term) for f in findings}
    assert ("credibility_toy/battery/results/check=decay/status", r.EXACT) in terms
    assert (
        "project_toy/runs/default/simulations/without a change/core",
        r.MISSING,
    ) in terms


def test_the_retired_cross_simulator_check_is_not_compared() -> None:
    data = _battery()
    current = _core_now(data)
    for name in ("credibility_toy", "project_toy"):
        battery = current[name]["battery"]
        battery["results"] = [
            c for c in battery["results"] if c["check"] != "cross_simulator"
        ]
    assert (
        R.evaluate(
            "sbmlsim", "battery.json", data, current, same_core=False, glibc=True
        )
        == []
    )


def test_the_order_of_the_parameters_is_compared() -> None:
    data = records.Manifest.read("sbmlsim").record("parameters.json")["data"]
    current = _core_now(data)
    table = current["repressilator"]["default"]
    table[0], table[1] = table[1], table[0]
    findings = R.evaluate(
        "sbmlsim", "parameters.json", data, current, same_core=False, glibc=True
    )
    assert [f.path for f in findings] == [f"repressilator/default/{R.ORDER}"]


def test_a_known_failure_of_the_core_is_no_finding_until_it_computes() -> None:
    data = {
        "settings": {"absolute_tolerance": 1e-10},
        "case": {
            "rows": [0, 1],
            "values": {"__ndarray__": [[1.0], [2.0]], "dtype": "float64"},
            "core": None,
            "core_error": "CVODE failed",
        },
    }
    assert (
        R.evaluate(
            "x", "y", data, {"case": {"core": None}}, same_core=False, glibc=True
        )
        == []
    )
    computed = {"case": {"core": {"__ndarray__": [[1.0], [2.1]], "dtype": "float64"}}}
    findings = R.evaluate("x", "y", data, computed, same_core=False, glibc=True)
    assert [f.term for f in findings] == [r.MAGNITUDE]


def test_the_floor_is_the_smallest_absolute_tolerance_of_the_settings() -> None:
    assert R.tolerance_floor({"absolute_tolerance": 1e-16}) == 1e-16
    assert (
        R.tolerance_floor(
            {
                "absolute_tolerance": {
                    "__repr__": "AbsoluteTolerance(amount=1e-10, concentration=1e-12)"
                }
            }
        )
        == 1e-12
    )
    assert (
        R.tolerance_floor(
            {
                "steady_state": {"absolute_tolerance": 1e-12},
                "simulators": {"core": {"absolute_tolerance": 1e-10}},
            }
        )
        == 1e-12
    )
    assert R.tolerance_floor({"relative_tolerance": 1e-10}) is None

"""Check the qualification of paired HU client observations without measuring timings."""

import copy
import runpy
from pathlib import Path

import pytest

PROFILE = runpy.run_path(
    str(Path(__file__).parents[1] / "scripts/benchmark/petab-client-profile.py")
)


def observations():
    rows = []
    for block in range(12):
        for index, model in enumerate(PROFILE["MODELS"]):
            arms = PROFILE["ARMS"][::-1] if (index + block) % 2 else PROFILE["ARMS"]
            row = {"block": block, "model": model, "samples": {}}
            for arm in arms:
                sample = {"request": {"sha": "fixed"}}
                for phase in PROFILE["PHASES"]:
                    sample[phase] = {
                        "elapsed_ns": 10 if arm == "table" else 5,
                        "output": {"sha": "same"},
                    }
                row["samples"][arm] = sample
            rows.append(row)
    return rows


def test_both_phases_use_balanced_qualified_pairs():
    data = observations()
    results = PROFILE["analyze"](data)
    assert len(results) == 18
    assert all(
        r["median"] == 2 and r["ci"] == [2, 2] and r["pairs"] == 12
        for r in results.values()
    )
    assert all(r["holm_p"] == pytest.approx(18 * 2 / 4096) for r in results.values())
    for key in ("request", "first", "warm"):
        broken = copy.deepcopy(data)
        item = broken[0]["samples"]["numeric"]
        if key == "request":
            item[key] = {"sha": "changed"}
        else:
            item[key]["output"] = {"sha": "changed"}
        with pytest.raises(ValueError, match="Different request or result"):
            PROFILE["analyze"](broken)
    with pytest.raises(ValueError, match="Incomplete panel"):
        PROFILE["analyze"](data[:-1])
    data[0]["samples"] = dict(reversed(data[0]["samples"].items()))
    with pytest.raises(ValueError, match="Unbalanced"):
        PROFILE["analyze"](data)


def test_timing_entry_point_requires_hu(monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(RuntimeError, match="trusted HU corpus"):
        PROFILE["guard"]()


def test_table_projection_and_fingerprinting_are_outside_the_eb5_timer(monkeypatch):
    import hashlib
    import inspect
    from types import SimpleNamespace

    import pandas as pd

    clock = [0.0]
    table = pd.DataFrame(
        {"simulation": [1.0], "experimentId": ["0"], "observableId": ["01"]}
    )

    def evaluate(read):
        clock[0] += 3
        return SimpleNamespace(simulations=table, failures=[], llh=2.0, chi2=4.0)

    def ids(frame, column):
        clock[0] += 100
        return frame[column].tolist()

    base = PROFILE["baseline_nominal"]
    source = inspect.getsource(base)
    frozen = source[source.index("    started = time.perf_counter()") :].rstrip("\n")
    assert hashlib.sha256(frozen.encode()).hexdigest() == PROFILE["BASE_NOMINAL_SHA256"]
    monkeypatch.setitem(
        base.__globals__, "time", SimpleNamespace(perf_counter=lambda: clock[0])
    )
    monkeypatch.setitem(base.__globals__, "_ids", ids)
    monkeypatch.setattr(PROFILE["core"], "evaluate", evaluate)
    row = PROFILE["observed"](object(), "table", [])
    assert row["elapsed_ns"] == 3_000_000_000
    assert clock[0] == 203
    assert row["output"]["rows"] == 1


def test_actual_worker_payload_matches_preflight_for_both_clients(corpora, monkeypatch):
    import json
    from types import SimpleNamespace

    clock = SimpleNamespace(perf_counter=lambda: 0.0, perf_counter_ns=lambda: 0)
    worker = PROFILE["sample"]
    monkeypatch.setitem(worker.__globals__, "time", clock)
    monkeypatch.setitem(worker.__globals__, "MODELS", ("sbml/0001",))
    monkeypatch.setitem(PROFILE["petab"]._nominal_numeric.__globals__, "time", clock)
    preflight = json.loads(PROFILE["preflight"]())
    samples = [
        json.loads(json.dumps(worker("sbml/0001", arm), allow_nan=False))
        for arm in PROFILE["ARMS"]
    ]
    request = preflight["sbml/0001"]
    assert request["solver_tolerances"] == [
        {"relative": 1e-12, "absolute": {"scalar": 1e-12}}
    ]
    assert all(s["request"] == request for s in samples)
    assert all(
        s[phase]["output"] == samples[0]["first"]["output"]
        for s in samples
        for phase in PROFILE["PHASES"]
    )

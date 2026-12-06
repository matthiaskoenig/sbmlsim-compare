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

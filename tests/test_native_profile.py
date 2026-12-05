"""Non-timing checks for the fixed, counterbalanced HU-GPU profiling scope."""

import copy
import itertools
import json
import runpy
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROFILE = runpy.run_path(str(ROOT / "scripts/benchmark/native-profile.py"))


def test_panel_and_block_order():
    panel = json.loads(PROFILE["SELECTION"].read_text())
    assert len(panel) == 15
    assert all(len(value) == 64 for value in panel.values())
    for i in range(len(panel)):
        orders = [PROFILE["order"](block, i) for block in range(PROFILE["BLOCKS"])]
        assert all(set(pair) == {"core", "opencor"} for pair in orders)
        assert all(a == b[::-1] for a, b in itertools.pairwise(orders))
        assert abs(sum(pair[0] == "core" for pair in orders) - 4.5) == 0.5


def test_both_integrated_phases_must_have_equivalent_weights():
    weights = {"weights": {"equivalent": True}}
    phases = {"timed": [weights], "agreement": [weights]}
    doc = {"simulation": {"absolute_tolerances": phases}}
    assert PROFILE["equivalent"](doc)
    phases["agreement"] = [{"weights": {"equivalent": True, "initial_sample": True}}]
    assert not PROFILE["equivalent"](doc)
    phases["agreement"] = [{"weights": {"equivalent": False}}]
    assert not PROFILE["equivalent"](doc)


def test_process_sample_preserves_grids_calls_bits_and_counters():
    output = {"columns": ["time", "x"], "values": [[0.0, -0.0], [1.0, 3.0]]}
    doc = {
        "status": {"code": "ok"},
        "task": {"sha256": "abc"},
        "outputs": {"timed": output, "agreement": output},
        "timings": {
            "simulate": {
                "median": 0.1,
                "calls": 5,
                "warmups": 1,
                "rounds": [0.09, 0.1, 0.13],
            }
        },
    }
    task = {
        "sha256": "abc",
        "model": {"id": "test"},
        "measure": {"repetitions": 5, "warmups": 1, "rounds": 3},
    }
    sample = PROFILE["checked_sample"](doc, task, None, None, {"steps": 2})
    with pytest.raises(ValueError, match="counters"):
        PROFILE["checked_sample"](
            doc, task, sample["outputs"], {"steps": 2}, {"steps": 3}
        )
    output["values"][0][1] = 0.0
    with pytest.raises(ValueError, match="outputs"):
        PROFILE["checked_sample"](doc, task, sample["outputs"], None, None)
    doc["timings"]["simulate"]["warmups"] = 0
    with pytest.raises(ValueError, match="timing settings"):
        PROFILE["checked_sample"](doc, task, None, None, None)


def test_jacobian_controls_change_only_solver_choices_and_balance_positions():
    original = {
        "compile": {"jacobian": "auto", "optimize": True},
        "simulations": {
            phase: {
                "settings": {"relative_tolerance": tol},
                "request": {
                    "settings": {"relative_tolerance": tol},
                    "times": [0.0, 0.5],
                },
            }
            for phase, tol in (("timed", 1e-6), ("agreement", 1e-10))
        },
    }
    analytic, runtime_fd, compiled_fd = [
        PROFILE["variant"](original, k) for k in PROFILE["MODES"]
    ]
    assert analytic["compile"] == runtime_fd["compile"]
    assert runtime_fd["simulations"] == compiled_fd["simulations"]
    for phase in original["simulations"]:
        settings = runtime_fd["simulations"][phase]["request"]["settings"]
        assert (
            settings["relative_tolerance"]
            == original["simulations"][phase]["settings"]["relative_tolerance"]
        )
        assert settings["linear_solver"] == "dense"
        assert settings["jacobian"] == "difference_quotient"
        assert analytic["simulations"][phase]["request"]["times"] == [0.0, 0.5]
    assert len({v["sha256"] for v in (analytic, runtime_fd, compiled_fd)}) == 3
    assert original["compile"]["jacobian"] == "auto"
    for index in range(3):
        orders = [PROFILE["mode_order"](block, index) for block in range(9)]
        for position in range(3):
            assert all(
                sum(order[position] == mode for order in orders) == 3
                for mode in PROFILE["MODES"]
            )


def test_jacobian_variant_round_trips_every_named_model_input(tmp_path):
    path = ROOT / "tests/data/native/tasks/benchmark/repressilator/task.json"
    tasks = PROFILE["tasks"]
    original = tasks.read_task(path)
    for mode in PROFILE["MODES"]:
        target = PROFILE["write_variant"](path, original, mode, tmp_path / mode)
        assert tasks.read_task(target) == PROFILE["variant"](original, mode)
        for record in (original["sbml"], original["roadrunner"]["sbml"]):
            assert (target.parent / record["file"]).read_bytes() == (
                path.parent / record["file"]
            ).read_bytes()


def test_released_panel_reports_paired_ratios_and_balanced_orders():
    paths = ["first", "second"]
    records = [
        {
            "model": model,
            "block": i + 1,
            "order": PROFILE["order"](i, j),
            "opencor_over_core": 2 if model == "first" else 1,
        }
        for i in range(12)
        for j, model in enumerate(paths)
    ]
    summarize = PROFILE["released_summary"]
    result = summarize(records, paths)
    assert result["first"]["median"] == 2
    assert result["first"]["ci"] == [2, 2]
    assert result["first"]["holm_p"] == 4 / 4096
    assert result["second"]["holm_p"] == 1
    with pytest.raises(ValueError, match="Incomplete"):
        summarize(records[:-1], paths)
    records[-1]["order"] = PROFILE["order"](10, 1)
    with pytest.raises(ValueError, match="unbalanced"):
        summarize(records, paths)


def test_released_panel_requires_every_strict_cross_engine_agreement():
    row = SimpleNamespace(
        model="model",
        engine="opencor",
        path="cpp",
        against="core python",
        core_outcome="pass",
    )
    checks = SimpleNamespace(rows=[row])
    PROFILE["strict_panel"](checks, ["model"])
    with pytest.raises(ValueError, match="strict"):
        PROFILE["strict_panel"](checks, ["other"])
    row.core_outcome = "differs"
    with pytest.raises(ValueError, match="strict"):
        PROFILE["strict_panel"](checks, ["model"])


def test_released_comparison_requires_native_model_proof():
    model = {
        "source_sha256": "a" * 64,
        "library_sha256": "b" * 64,
        "compiler": "cc",
        "compiler_flags": ["-O3"],
        "library_path": "/tmp/first.so",
    }
    engine = {"integrator_backend": "native", "model_backend": "native-c"}
    doc = {"engine": engine, "environment": {"native_model": model}}
    identity = PROFILE["native_model_identity"](doc)
    model["library_path"] = "/tmp/second.so"
    assert PROFILE["native_model_identity"](doc) == identity
    engine["model_backend"] = "wasmtime-jit"
    with pytest.raises(ValueError, match="native C"):
        PROFILE["native_model_identity"](doc)


def test_native_pair_compares_the_two_measured_trajectories():
    output = {"columns": ["time", "x"], "values": [[0.0, 1.0], [1.0, 2.0]]}
    core: dict[str, Any] = {
        "outputs": {"timed": copy.deepcopy(output), "agreement": copy.deepcopy(output)}
    }
    oc = copy.deepcopy(core)
    assert PROFILE["native_pair_agreement"](core, oc)["passed"]
    oc["outputs"]["agreement"]["values"][1][1] = 3.0
    with pytest.raises(ValueError, match="agreement failed"):
        PROFILE["native_pair_agreement"](core, oc)
    oc["outputs"]["timed"]["values"][1][0] = 1.1
    with pytest.raises(ValueError, match="times"):
        PROFILE["native_pair_agreement"](core, oc)

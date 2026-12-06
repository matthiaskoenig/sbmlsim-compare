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
        assert sum(pair[0] == "core" for pair in orders) == PROFILE["BLOCKS"] // 2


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
        orders = [
            PROFILE["mode_order"](block, index) for block in range(PROFILE["BLOCKS"])
        ]
        for position in range(3):
            assert all(
                sum(order[position] == mode for order in orders)
                == PROFILE["BLOCKS"] // 3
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
    records: list[dict[str, Any]] = [
        {
            "model": model,
            "block": i + 1,
            "order": PROFILE["order"](i, j),
            "opencor_over_core": 2 if model == "first" else 1,
            "strict_native_agreement": {"passed": True},
        }
        for i in range(12)
        for j, model in enumerate(paths)
    ]
    summarize = PROFILE["released_summary"]
    result = summarize(records, paths)["models"]
    assert result["first"]["median"] == 2
    assert result["first"]["ci"] == [2, 2]
    assert result["first"]["holm_p"] == 4 / 4096
    assert result["second"]["holm_p"] == 1
    records[-1]["strict_native_agreement"] = {
        "passed": False,
        "reason": "strict trajectory differs",
    }
    filtered = summarize(records, paths)
    assert set(filtered["models"]) == {"first"}
    assert filtered["excluded"]["second"]["failed_blocks"] == [12]
    with pytest.raises(ValueError, match="Incomplete"):
        summarize(records[:-1], paths)
    records[-1]["order"] = PROFILE["order"](10, 1)
    with pytest.raises(ValueError, match="unbalanced"):
        summarize(records, paths)


def test_native_jacobian_summary_excludes_incomplete_accuracy_pairs():
    paths = ["first", "second"]
    records: list[dict[str, Any]] = [
        {
            "model": model,
            "block": block + 1,
            "order": PROFILE["mode_order"](block, index),
            "ratios": {
                "solve_analytic_over_fd": 2.0,
                "compile_analytic_over_fd": 1.0,
            },
        }
        for block in range(PROFILE["BLOCKS"])
        for index, model in enumerate(paths)
    ]
    summarize = PROFILE["jacobian_summary"]
    result = summarize(records, paths)
    assert result["solve_analytic_over_fd"]["models"]["first"]["ci"] == [2.0, 2.0]
    assert result["solve_analytic_over_fd"]["models"]["first"]["holm_p"] < 0.05
    del records[-1]["ratios"]["solve_analytic_over_fd"]
    result = summarize(records, paths)
    assert "second" not in result["solve_analytic_over_fd"]["models"]
    assert result["solve_analytic_over_fd"]["excluded"]["second"]["valid_pairs"] == 11
    assert "second" in result["compile_analytic_over_fd"]["models"]
    with pytest.raises(ValueError, match="Incomplete"):
        summarize(records[:-1], paths)


def test_released_panel_requires_every_strict_cross_engine_agreement():
    row = SimpleNamespace(
        model="model",
        engine="opencor",
        path="cpp",
        against="core python",
        core_outcome="pass",
    )
    row.agreement = {"passed": True, "worst": "v1", "max_rel": 0.0}
    checks = SimpleNamespace(rows=[row], compared=1)
    measured = {"model": dict(row.agreement)}
    PROFILE["strict_panel"](checks, measured)
    with pytest.raises(ValueError, match="strict"):
        PROFILE["strict_panel"](checks, {"other": row.agreement})
    row.core_outcome = "differs"
    with pytest.raises(ValueError, match="strict"):
        PROFILE["strict_panel"](checks, measured)
    measured["model"]["passed"] = False
    PROFILE["strict_panel"](checks, measured)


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
    failure = PROFILE["native_pair_agreement"](core, oc)
    assert not failure["passed"] and failure["worst"] == "x"
    assert "differs" in failure["reason"]
    oc["outputs"]["timed"]["values"][1][0] = 1.1
    with pytest.raises(ValueError, match="times"):
        PROFILE["native_pair_agreement"](core, oc)


def test_candidate_rejects_different_geometry_counters_and_compiler_settings():
    sample: dict[str, Any] = {
        "outputs": {"timed": "same", "agreement": "same"},
        "stats": {"timed": {"steps": 4}, "agreement": {"steps": 5}},
        "jacobian": {"states": 3},
        "native_model": {
            "compiler": "cc",
            "compiler_flags": ["-O3"],
            "source_sha256": "old",
        },
        "timing": {"median": 2.0},
    }
    candidate = copy.deepcopy(sample)
    candidate["native_model"]["source_sha256"] = "new"
    candidate["timing"]["median"] = 1.0
    assert PROFILE["candidate_ratio"](sample, candidate) == 2.0
    for field in ("outputs", "stats", "jacobian"):
        with pytest.raises(ValueError, match=field):
            PROFILE["candidate_ratio"](sample, {**candidate, field: {}})
    candidate["native_model"]["compiler_flags"] = ["-Ofast"]
    with pytest.raises(ValueError, match="compiler_flags"):
        PROFILE["candidate_ratio"](sample, candidate)


def test_candidate_may_change_only_the_source_revision_in_the_entire_lock():
    base = PROFILE["BASELINE_COMMIT"]
    candidate = PROFILE["CANDIDATE_COMMIT"]
    source = "git+https://github.com/matthiaskoenig/sbmlsim-core?"
    release = f'[[package]]\nname="sbmlsim-engine"\nversion="0.70.1"\nsource="{source}tag=v0.70.1#{base}"\n'
    pinned = release.replace(f"tag=v0.70.1#{base}", f"rev={candidate}#{candidate}")
    PROFILE["candidate_locks"](release, pinned)
    with pytest.raises(ValueError, match="graph"):
        PROFILE["candidate_locks"](
            release, pinned + '[[package]]\nname="extra"\nversion="1"\n'
        )


def test_released_panel_checkpoints_the_first_arm_before_an_interruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    run = PROFILE["released_profile"]
    env = run.__globals__
    task = {
        "sha256": "abc",
        "model": {"id": "m"},
        "measure": {"repetitions": 1, "warmups": 0, "rounds": 1},
    }
    output = {"columns": ["time", "x"], "values": [[0.0, 1.0]]}
    doc = {
        "task": {"sha256": "abc"},
        "status": {"code": "ok"},
        "timings": {
            "simulate": {"rounds": [0.1], "calls": 1, "warmups": 0, "median": 0.1}
        },
        "outputs": {"timed": output, "agreement": output},
    }
    monkeypatch.setattr(env["tasks"], "read_task", lambda _: task)
    monkeypatch.setitem(env, "core_measure", lambda *_: (doc, {"steps": 2}, {}))
    monkeypatch.setitem(
        env, "native_model_identity", lambda _: {"library_sha256": "library"}
    )
    monkeypatch.setattr(env["measurement"], "write", lambda *_: None)

    def interrupted(*args):
        raise RuntimeError("interrupted during second process")

    monkeypatch.setattr(env["opencor_path"], "measure_cpp", interrupted)
    with pytest.raises(RuntimeError, match="second process"):
        run(tmp_path, {"m": tmp_path}, tmp_path, tmp_path, tmp_path, tmp_path)
    row = json.loads((tmp_path / "pairs/01-m.json").read_text())
    assert list(row["paths"]) == ["core"]
    assert row["paths"]["core"]["timings"] == doc["timings"]
    assert row["paths"]["core"]["stats"] == {"steps": 2}
    assert row["paths"]["core"]["outputs"] == json.loads(
        json.dumps(PROFILE["fingerprints"](doc))
    )

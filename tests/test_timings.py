"""The phases of the comparison of the engines, their relative times and trends."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from sbmlsim_compare import timings as tp

ROOT = Path(__file__).parents[1]
VECTORS = json.loads(
    (ROOT / "tests" / "data" / "timing_vectors.json").read_text(encoding="utf-8")
)
TIMINGS_JS = ROOT / "docs" / "dashboard" / "timings.js"


def _close(actual: object, expected: object) -> bool:
    if expected is None or actual is None:
        return actual is expected
    assert isinstance(actual, float | int) and isinstance(expected, float | int)
    return math.isclose(actual, expected, rel_tol=1e-12, abs_tol=0)


@pytest.mark.parametrize("vector", VECTORS["phases"], ids=lambda v: v["case"])
def test_the_phases_are_the_sums_of_the_measured_phases(vector: dict) -> None:
    """Every phase is separate, a sum of measured parts or not available."""
    entry = tp.entry_of(vector["table"], vector["engine"], vector["path"])
    times = tp.phase_times(vector["timings"], entry)
    assert list(times) == list(tp.PHASES)
    for phase, expected in vector["expected"].items():
        assert _close(times[phase], expected), (phase, times[phase], expected)


def test_the_relative_times_are_taken_on_the_models_of_both() -> None:
    """A model without a time of the series or of the reference has no ratio."""
    vector = VECTORS["relative"]
    ratios = tp.relative_times(vector["times"], vector["reference"])
    assert ratios == pytest.approx(vector["ratios"], rel=1e-15)
    stats = tp.relative_stats(ratios.values())
    assert stats["models"] == vector["stats"]["models"]
    assert stats["geometric_mean"] == pytest.approx(
        vector["stats"]["geometric_mean"], rel=1e-14
    )
    assert stats["median"] == vector["stats"]["median"]
    assert tp.relative_stats([]) == {
        "models": 0,
        "geometric_mean": None,
        "median": None,
    }


@pytest.mark.parametrize("vector", VECTORS["trends"], ids=lambda v: v["case"])
def test_the_trend_is_the_least_squares_line_in_log_log_space(vector: dict) -> None:
    """The slope is the exponent the time scales with the size."""
    fit = tp.trend([tuple(p) for p in vector["points"]])
    expected = vector["expected"]
    if expected is None:
        assert fit is None
        return
    assert fit is not None
    for key, value in expected.items():
        assert fit[key] == pytest.approx(value, rel=1e-12, abs=1e-15), key


def test_a_benchmark_is_warm_and_a_corpus_cold() -> None:
    """The benchmarks measure in rounds after warm ups, a corpus one load."""
    assert tp.table_of("benchmark", "corpus") == "warm"
    assert tp.table_of("biomodels", "native") == "warm"
    assert tp.table_of("biomodels", "corpus") == "cold"
    assert tp.table_of("sbml-testsuite", "corpus") == "cold"


def test_a_phase_is_not_available_when_no_measurement_records_it() -> None:
    """roadrunner through Python in the native benchmark measures no first load."""
    definitions = tp.phase_definitions(
        "warm",
        {
            ("roadrunner", "python"): [{"load": 0.02, "simulate": 0.001}],
            ("core", "python"): [
                {
                    "load": 0.002,
                    "compile": 0.008,
                    "instantiate": 0.0005,
                    "simulate": 0.001,
                },
                {"load": None, "compile": None, "simulate": None},
            ],
        },
    )
    roadrunner = definitions["roadrunner/python"]
    assert roadrunner["simulate"] == {"sum": ["simulate"]}
    assert roadrunner["load_simulate"] == {"sum": ["load", "simulate"]}
    assert roadrunner["compile"]["not"] == tp.NOT_SEPARABLE
    assert roadrunner["compile_load_simulate"] == {
        "not": tp.NOT_MEASURED,
        "why": "no measurement records first_compile",
    }
    core = definitions["core/python"]
    # the load finds the module compiled and instantiated, which a model seen for
    # the first time pays as well
    assert core["compile_load_simulate"] == {
        "sum": ["compile", "instantiate", "load", "simulate"]
    }
    assert core["compile"] == {"sum": ["compile"]}


def test_every_entry_defines_every_part() -> None:
    """A part is a sum of measured phases or a reason, with what it measures."""
    for table in tp.PHASE_TABLE.values():
        assert "*" in table
        for entry in table.values():
            assert set(entry) == set(tp.PARTS)
            for spec in entry.values():
                assert spec["what"]
                assert ("sum" in spec) != ("not" in spec)
                if "not" in spec:
                    assert spec["not"] in (tp.NOT_SEPARABLE, tp.NOT_MEASURED)


def dashboard_table() -> dict:
    """The `PHASE_TABLE` of the dashboard, read from its source."""
    source = TIMINGS_JS.read_text(encoding="utf-8")
    start = source.index("export const PHASE_TABLE = ") + len(
        "export const PHASE_TABLE = "
    )
    end = source.index(";\n// end of PHASE_TABLE", start)
    return json.loads(source[start:end])


def test_the_dashboard_carries_the_table_of_the_phases() -> None:
    """The runs published before the phases are shown with the same definitions."""
    assert dashboard_table() == json.loads(json.dumps(tp.PHASE_TABLE))


def test_the_corpora_pooled_take_a_ratio_on_the_same_task() -> None:
    """A model of two corpora is a task of each, the trend is fitted to all of them."""
    from sbmlsim_compare import publish

    vector = VECTORS["pooled"]
    phase = vector["phase"]
    timings: dict[str, dict] = {}
    sizes: dict[tuple[str, str], dict[str, int]] = {}
    for row in vector["rows"]:
        timing = timings.setdefault(
            row["dataset"], {"times": {}, "phases": {"table": "cold"}}
        )
        timing["times"][(row["model"], row["engine"], row["path"])] = {
            f"p:{p}": row["seconds"] if p == phase else None for p in tp.PHASES
        }
        sizes[(row["dataset"], row["model"])] = {
            "species": row["size"],
            "parameters": 0,
        }
    # a native benchmark is measured apart, warm, and is not pooled
    timings["native-biomodels"] = {"times": {}, "phases": {"table": "warm"}}
    pooled = publish.pooled_phases(timings, sizes)
    assert pooled is not None
    assert pooled["datasets"] == ["biomodels", "sbml-testsuite"]
    assert pooled["reference"] == tp.REFERENCE
    for series, expected in vector["relative"].items():
        got = pooled["relative"][phase][series]
        assert got["models"] == expected["models"]
        assert _close(got["geometric_mean"], expected["geometric_mean"])
        assert _close(got["median"], expected["median"])
    assert pooled["counts"][phase] == vector["counts"]
    for series, expected in vector["trends"].items():
        got = pooled["trends"][phase][series]
        for key, value in expected.items():
            assert _close(got[key], value), (series, key, got[key], value)
    # one corpus is no pool
    assert publish.pooled_phases({"biomodels": timings["biomodels"]}, sizes) is None

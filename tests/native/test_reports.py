"""The reports of the package read the measurements of the native paths by engine and path."""

from pathlib import Path
from typing import Any

import pytest

from sbmlsim_compare import agreement, baselines, benchmark, report
from sbmlsim_compare import measurement as m
from sbmlsim_compare.native import check

MEASUREMENTS = Path(__file__).resolve().parents[1] / "data" / "native" / "measurements"


@pytest.fixture
def documents() -> list[dict[str, Any]]:
    found = [d for d in m.read(MEASUREMENTS) if d["corpus"]["name"] == "benchmark"]
    for document in found:
        document["model"]["tags"] = ["package:sbmlsim", "project:repressilator"]
    return found


def test_the_agreement_report_groups_the_engines_by_path(
    documents: list[dict[str, Any]], tmp_path: Path
) -> None:
    data = agreement.report(documents, "sbmlsim", tmp_path / "no-baseline.json")
    assert list(data["engines"]) == [
        "core",
        "core (python-jit)",
        "core (rust)",
        "core (rust-jit)",
        "roadrunner",
        "roadrunner (cpp)",
    ]
    assert data["engines"]["core (rust)"] == {
        "engine": "core",
        "path": "rust",
        "simulations": 1,
        "outcomes": {"ok": 1},
    }
    [run] = data["simulations"]
    assert run["engines"]["core (rust)"]["passed"] is True
    assert run["engines"]["roadrunner (cpp)"]["max_rel"] < m.AGREEMENT_RTOL
    page = agreement.markdown(data)
    assert "| engine | path | version | simulations | outcomes |" in page
    # the crates of the Rust path are the locked release of sbmlsim-core
    assert f"| sbmlsim-core | rust | {m.version_of('sbmlsim-core')} (git " in page
    assert "| roadrunner | cpp | 2.12.0 (git " in page
    assert agreement.figure(data) is not None


def test_the_summary_has_a_row_per_engine_and_path(
    documents: list[dict[str, Any]],
) -> None:
    text = report.summary(documents)
    for path in check.DEFAULT_PATHS:
        engine = check.PATH_ENGINES[path]
        label = "sbmlsim-core" if engine == "core" else engine
        assert any(
            line.startswith(f"| {label} | ") and f" | {path} | " in line
            for line in text.splitlines()
        ), path


def test_native_measurements_enter_no_baseline_and_no_benchmark_page(
    documents: list[dict[str, Any]],
) -> None:
    assert baselines.group(documents) == {}
    with pytest.raises(ValueError, match="no measurement of the benchmark"):
        benchmark.result_from_measurements(documents)

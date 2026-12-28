"""The reports of the package read the measurements of the native paths by engine and path."""

from pathlib import Path
from typing import Any

import pytest

from sbmlsim_compare import baselines, benchmark, report
from sbmlsim_compare import measurement as m
from sbmlsim_compare.native import check

MEASUREMENTS = Path(__file__).resolve().parents[1] / "data" / "native" / "measurements"


@pytest.fixture
def documents() -> list[dict[str, Any]]:
    return [d for d in m.read(MEASUREMENTS) if d["corpus"]["name"] == "benchmark"]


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

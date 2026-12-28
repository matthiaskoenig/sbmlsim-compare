"""The times of the benchmark relative to sbmlsim-core, their geometric mean and their figures."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from sbmlsim_compare.benchmark import (
    REFERENCE_LABEL,
    RELATIVE_LABEL,
    BenchmarkResult,
    BenchmarkRow,
    Engine,
    Measurement,
    ModelConfiguration,
    figure,
    figure_label,
    figure_paths,
    geometric_mean,
    markdown,
    mean_figure_path,
    relative,
    relative_means,
    version_number,
)


def _m(median: float) -> Measurement:
    return Measurement(median=median, rounds=1, values=(median,))


def _result(rows: dict[tuple[str, Engine], BenchmarkRow]) -> BenchmarkResult:
    models = dict.fromkeys(name for name, _engine in rows)
    return BenchmarkResult(
        rows=rows,
        repetitions=1,
        rounds=1,
        warmups=0,
        configurations={
            name: ModelConfiguration(
                output_times=101, repetitions=1, warmups=0, rounds=1
            )
            for name in models
        },
    )


def _three_models() -> BenchmarkResult:
    """Two models measured in sbmlsim-core and roadrunner, one in roadrunner alone."""
    return _result(
        {
            ("a", Engine.CORE): BenchmarkRow(simulate_s=_m(0.003)),
            ("a", Engine.ROADRUNNER): BenchmarkRow(
                max_relative_difference=0.0, simulate_s=_m(0.006)
            ),
            ("b", Engine.CORE): BenchmarkRow(simulate_s=_m(0.7)),
            ("b", Engine.ROADRUNNER): BenchmarkRow(
                max_relative_difference=0.0, simulate_s=_m(0.35)
            ),
            # no time of the core: left out of every relative value and mean
            ("c", Engine.ROADRUNNER): BenchmarkRow(
                max_relative_difference=0.0, simulate_s=_m(9.0)
            ),
        }
    )


def test_the_core_is_exactly_one() -> None:
    """A time relative to sbmlsim-core is the core's own time divided by itself for the core."""
    for median in (0.1, 0.3, 1e-7, 123.456, 2.0 / 3.0):
        assert relative(_m(median), _m(median)) == 1.0
    assert relative(_m(0.006), _m(0.003)) == 2.0


def test_a_missing_time_of_the_core_has_no_relative_value() -> None:
    assert relative(_m(0.006), None) is None
    assert relative(None, _m(0.003)) is None
    assert relative(_m(0.006), _m(0.0)) is None


def test_the_geometric_mean_is_the_mean_of_ratios() -> None:
    """Half the time on one model and twice it on another is 1, not the arithmetic 1.25."""
    assert geometric_mean([2.0, 0.5]) == 1.0
    assert geometric_mean([1.0, 1.0, 1.0]) == 1.0
    assert geometric_mean([2.0, 8.0]) == pytest.approx(4.0, rel=1e-15)
    assert geometric_mean([3.0]) == pytest.approx(3.0, rel=1e-15)
    with pytest.raises(ValueError, match="at least one"):
        geometric_mean([])
    for bad in ([1.0, 0.0], [1.0, -2.0], [math.inf], [math.nan]):
        with pytest.raises(ValueError, match="positive"):
            geometric_mean(bad)


def test_the_means_leave_out_a_model_without_a_time_of_the_core() -> None:
    means = relative_means(_three_models(), "simulate_s")
    assert means[Engine.CORE].value == 1.0
    assert means[Engine.CORE].models == ("a", "b")
    # twice the core on a and half of it on b
    assert means[Engine.ROADRUNNER].value == 1.0
    assert means[Engine.ROADRUNNER].models == ("a", "b")
    # a measure nobody was measured in has no mean
    assert relative_means(_three_models(), "load_s") == {}


def test_the_table_relative_to_the_core_ends_with_the_geometric_means() -> None:
    text = markdown(_three_models())
    table = text[text.index("### Relative to sbmlsim-core") :]
    table = table[: table.index("\n\n", table.index("|"))]
    rows = [line.split(" | ") for line in table.splitlines() if line.startswith("| ")]
    cells = {(r[0].removeprefix("| "), r[1]): r[3].removesuffix(" |") for r in rows[1:]}
    assert cells[("a", "sbmlsim-core")] == "1"
    assert cells[("a", "roadrunner")] == "2"
    assert cells[("b", "roadrunner")] == "0.5"
    # the model without a time of the core has no row of ratios
    assert not any(model == "c" for model, _engine in cells)
    assert cells[("**geometric mean of 2**", "sbmlsim-core")] == "1"
    assert cells[("**geometric mean of 2**", "roadrunner")] == "1"
    assert "geometric mean of those ratios" in text


def test_a_mean_over_fewer_models_names_them() -> None:
    result = _three_models()
    rows = dict(result.rows)
    rows[("b", Engine.ROADRUNNER)] = BenchmarkRow()
    text = markdown(_result(rows))
    assert "| **geometric mean of 2** | roadrunner |  | 2 (1) |" in text


def test_a_figure_draws_the_relative_times_and_the_geometric_means(
    tmp_path: Path,
) -> None:
    path = tmp_path / "engines.svg"
    figure(_three_models(), path)
    written = sorted(p.name for p in tmp_path.iterdir())
    assert written == [
        "engines-a.svg",
        "engines-b.svg",
        "engines-c.svg",
        "engines-geomean.svg",
    ]
    assert mean_figure_path(path).name == "engines-geomean.svg"
    a, _b, c = figure_paths(path, ["a", "b", "c"])
    # a model with a time of the core has the relative row and its line at 1
    for drawn in (a, mean_figure_path(path)):
        svg = drawn.read_text(encoding="utf-8")
        assert RELATIVE_LABEL in svg
        assert REFERENCE_LABEL in svg
    # a model without one keeps its times alone
    svg = c.read_text(encoding="utf-8")
    assert RELATIVE_LABEL not in svg
    assert REFERENCE_LABEL not in svg


def test_a_figure_names_an_engine_with_the_version_it_was_measured_at(
    tmp_path: Path,
) -> None:
    """The row of an engine carries its version, so a figure needs no page beside it."""
    versions = {
        "sbmlsim-core": "0.73.0",
        "libroadrunner": "2.12.0",
        # a distribution installed from a repository records its commit, which the
        # tables of the page keep and a figure leaves out
        "amici": "1.2.0 (git abc1234)",
    }
    assert figure_label(Engine.CORE, versions) == "sbmlsim-core 0.73.0"
    assert figure_label(Engine.ROADRUNNER, versions) == "roadrunner 2.12.0"
    assert figure_label(Engine.AMICI, versions) == "AMICI 1.2.0"
    # an engine of a measurement without a version is named alone
    assert figure_label(Engine.COPASI, versions) == "COPASI"
    assert version_number(None) is None
    result = _three_models()
    result.versions.update(versions)
    path = tmp_path / "engines.svg"
    figure(result, path)
    for drawn in (figure_paths(path, ["a"])[0], mean_figure_path(path)):
        svg = drawn.read_text(encoding="utf-8")
        assert ">sbmlsim-core 0.73.0<" in svg
        assert ">roadrunner 2.12.0<" in svg


def test_one_model_with_the_core_has_no_figure_of_means(tmp_path: Path) -> None:
    result = _result(
        {
            ("a", Engine.CORE): BenchmarkRow(simulate_s=_m(0.003)),
            ("a", Engine.ROADRUNNER): BenchmarkRow(
                max_relative_difference=0.0, simulate_s=_m(0.006)
            ),
        }
    )
    figure(result, tmp_path / "engines.svg")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["engines-a.svg"]


@pytest.mark.parametrize(
    "difference,note",
    [(3.5061298246343095e-7, None), (None, None), (0.0, "unsupported")],
)
def test_failed_unknown_and_refused_rows_retain_times_but_no_ratio(
    difference: float | None, note: str | None
) -> None:
    result = _result(
        {
            ("0925", Engine.CORE): BenchmarkRow(simulate_s=_m(0.003)),
            ("0925", Engine.AMICI): BenchmarkRow(
                simulate_s=_m(0.018), max_relative_difference=difference, note=note
            ),
        }
    )
    text = markdown(result)
    assert "| 0925 | AMICI | 18 |" in text
    assert "| 0925 | AMICI |  |  |  |  |" in text
    assert Engine.AMICI not in relative_means(result, "simulate_s")


def test_only_the_raw_panel_draws_a_failed_peer(tmp_path: Path) -> None:
    result = _result(
        {
            ("0925", Engine.CORE): BenchmarkRow(simulate_s=_m(0.003)),
            ("0925", Engine.AMICI): BenchmarkRow(
                simulate_s=_m(0.018), max_relative_difference=3.5061298246343095e-7
            ),
        }
    )
    path = tmp_path / "engine.svg"
    figure(result, path)
    svg = figure_paths(path, ["0925"])[0].read_text()
    assert svg.count("<circle ") == 3  # Two raw timings and the Core self-ratio.


@pytest.mark.parametrize(
    "equivalent,qualified", [(True, True), (False, False), (None, False)]
)
def test_opencor_needs_equivalent_timed_weights(
    equivalent: bool | None, qualified: bool
) -> None:
    result = _result(
        {
            ("a", Engine.CORE): BenchmarkRow(simulate_s=_m(0.003)),
            ("a", Engine.OPENCOR): BenchmarkRow(
                simulate_s=_m(0.002),
                max_absolute_difference=0.0,
                absolute_tolerances={
                    "timed": [{"weights": {"equivalent": equivalent}}]
                },
            ),
        }
    )
    assert (Engine.OPENCOR in relative_means(result, "simulate_s")) is qualified


def test_timed_settings_are_the_defaults_of_a_simulator() -> None:
    """`TIMED` is what a simulator of the benchmark integrates at, not a copy which drifts."""
    from sbmlsim_compare.benchmark import TIMED, Engine, simulator
    from sbmlsim_compare.model.tolerances import AbsoluteTolerance

    settings = simulator(Engine.CORE).integrator_settings
    absolute = settings["absolute_tolerance"]
    assert isinstance(absolute, AbsoluteTolerance)
    kinds = {absolute.amount, absolute.concentration, absolute.other}
    assert kinds == {TIMED["absolute_tolerance"]}
    assert settings["relative_tolerance"] == TIMED["relative_tolerance"]

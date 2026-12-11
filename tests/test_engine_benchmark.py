"""The cross-engine benchmark, `sbmlsim_compare.benchmark`.

These tests prove the shape of the measurement and of its tables, not the
speed of the engines: they measure the smallest benchmark there is (two
repetitions, one round, a scan of four points) and assert what the tables
say of it, and that the measurement JSON it writes reads back into the same
tables. The numbers of the documentation are measured by hand with the
command line, see the module docstring.
"""

import dataclasses
import json
import math
import statistics
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from sbmlsim.result import TimecourseResult

import sbmlsim_compare.benchmark as engine_benchmark
from sbmlsim_compare.benchmark import (
    MIN_ROUNDS,
    MODELS,
    BenchmarkResult,
    BenchmarkRow,
    Engine,
    Measurement,
    Model,
    ModelConfiguration,
    agreement,
    engine_label,
    main,
    markdown,
    measure,
    result_from_measurements,
)
from sbmlsim_compare.engine import UnsupportedModelError
from sbmlsim_compare.measurement import read as read_measurements


@pytest.fixture(scope="module")
def measured() -> BenchmarkResult:
    """Measure the repressilator with every engine which is installed."""
    return measure(
        ["repressilator"],
        list(Engine),
        repetitions=2,
        rounds=1,
        warmups=1,
        points=4,
        workers=1,
    )


def _tables(text: str) -> dict[str, list[dict[str, str]]]:
    """Read every markdown table of a text by the heading which introduces it.

    Args:
        text: the rendered tables and their legend.

    Returns:
        The rows of every table as the cells of their columns, by the text of
        the `###` heading above it.
    """
    tables: dict[str, list[dict[str, str]]] = {}
    heading, header = "", []
    for line in text.splitlines():
        if line.startswith("### "):
            heading, header = line[4:], []
        elif line.startswith("|") and not header:
            header = [cell.strip() for cell in line.split("|")[1:-1]]
            tables[heading] = []
        elif line.startswith("|") and not line.startswith("|---"):
            cells = [cell.strip() for cell in line.split("|")[1:-1]]
            tables[heading].append(dict(zip(header, cells, strict=True)))
        elif not line.strip():
            header = []
    return tables


def _table(text: str, heading: str) -> list[dict[str, str]]:
    """Read the rows of one table of a markdown.

    Args:
        text: the rendered tables and their legend.
        heading: the text of the `###` heading above the table.

    Returns:
        The rows as the cells of their columns.
    """
    return _tables(text)[heading]


def _cells(text: str) -> list[dict[str, str]]:
    """Read the tables of a markdown as one row per model and engine.

    The tables are narrow and share their rows, so a test reads a cell of
    any of them by its column, see `markdown`.

    Args:
        text: the rendered tables and their legend.

    Returns:
        One mapping per model and engine, the columns of every table it has
        a row in, in the order of the rows.
    """
    merged: dict[tuple[str, str], dict[str, str]] = {}
    for heading, rows in _tables(text).items():
        if heading == "What every model was measured with":
            continue
        for cells in rows:
            key = (cells["model"], cells["engine"])
            merged.setdefault(key, {}).update(cells)
    return list(merged.values())


def _measurement(median: float, rounds: int = 1) -> Measurement:
    """Get a measurement of a handmade result.

    Args:
        median: the median of its rounds.
        rounds: the rounds it was taken over.

    Returns:
        The measurement.
    """
    return Measurement(median=median, rounds=rounds)


def _handmade() -> BenchmarkResult:
    """Get a result of a parallel run of two engines, measured by nothing."""
    return BenchmarkResult(
        rows={
            ("hctz", Engine.CORE): BenchmarkRow(
                load_s=_measurement(0.0122),
                compile_s=_measurement(0.003),
                instantiate_s=_measurement(0.004),
                first_compile_s=0.122,
                simulate_s=_measurement(0.00289),
                scan_serial_s=_measurement(1.137),
                scan_parallel_s=_measurement(0.258, MIN_ROUNDS),
                max_relative_difference=2.4e-11,
            ),
            ("hctz", Engine.ROADRUNNER): BenchmarkRow(
                load_s=_measurement(0.215),
                first_compile_s=0.264,
                simulate_s=_measurement(0.00357),
                scan_serial_s=_measurement(1.643),
                scan_parallel_s=_measurement(1.583),
                max_relative_difference=0.0,
                max_absolute_difference=0.0,
            ),
        },
        repetitions=20,
        rounds=3,
        warmups=3,
        points=1000,
        workers=8,
        configurations={
            "hctz": ModelConfiguration(
                output_times=101, points=1000, repetitions=20, warmups=3, rounds=3
            )
        },
        skipped={Engine.AMICI: "The engine 'amici' needs AMICI"},
        versions={"python": "3.14.1", "sbmlsim": "0.14.0"},
    )


def test_the_benchmark_measures_every_engine_it_finds() -> None:
    """Every phase of a measured cell has its number: the load, a simulation and a scan."""
    result = measure(
        ["repressilator"],
        [Engine.ROADRUNNER],
        repetitions=2,
        rounds=1,
        warmups=1,
        points=4,
        workers=1,
    )
    row = result.rows[("repressilator", Engine.ROADRUNNER)]
    assert row.load_s is not None and row.load_s.median > 0
    assert row.simulate_s is not None and row.simulate_s.median > 0
    assert row.scan_serial_s is not None and row.scan_serial_s.median > 0
    assert row.first_compile_s is not None and row.first_compile_s > 0
    assert row.note is None


def test_every_table_has_a_row_per_model_and_engine(measured: BenchmarkResult) -> None:
    """Every table of the markdown has the same rows in the same order.

    The tables are narrow so that a page can display them, see `markdown`,
    and a reader follows a row down the tables, so they share their rows.
    """
    tables = _tables(markdown(measured))
    expected = [(name, engine_label(engine)) for name, engine in measured.rows]
    assert [row["model"] for row in tables["What every model was measured with"]] == [
        "repressilator"
    ]
    for heading in ("Loading a model", "One simulation and a scan"):
        assert [(row["model"], row["engine"]) for row in tables[heading]] == expected
    assert [(row["model"], row["engine"]) for row in _cells(markdown(measured))] == (
        expected
    )


def test_an_engine_which_is_not_installed_is_skipped() -> None:
    """An engine which is not installed has no row, its reason is recorded instead.

    AMICI is built from source and is not installed in most environments;
    where it is installed it is measured.
    """
    result = measure(
        ["repressilator"],
        [Engine.ROADRUNNER, Engine.AMICI],
        repetitions=1,
        rounds=1,
        warmups=0,
        points=2,
        workers=1,
    )
    assert ("repressilator", Engine.ROADRUNNER) in result.rows
    if Engine.AMICI in result.skipped:
        assert ("repressilator", Engine.AMICI) not in result.rows
        assert "sbmlsim-compare[amici]" in result.skipped[Engine.AMICI]
        return
    pytest.importorskip("amici")
    assert ("repressilator", Engine.AMICI) in result.rows


def test_the_agreement_with_the_core_is_reported() -> None:
    """roadrunner agrees with sbmlsim-core on the model it is measured on."""
    result = measure(
        ["repressilator"],
        [Engine.ROADRUNNER],
        repetitions=1,
        rounds=1,
        warmups=0,
        points=2,
        workers=1,
    )
    row = result.rows[("repressilator", Engine.ROADRUNNER)]
    assert row.max_relative_difference is not None
    assert row.max_relative_difference < 1e-6
    # the reference of the agreement was simulated, so its version is named
    # although the core was not one of the measured engines
    assert "sbmlsim-core" in result.versions
    assert "sbmlsim-core" in markdown(result)


def test_a_column_which_is_zero_in_roadrunner_is_compared_absolutely() -> None:
    """A column which is zero in roadrunner is compared absolutely, never relatively.

    A relative difference of such a column is undefined, so a naive
    `|c-u|/|c|` is infinite or not a number there; the rule of the benchmark
    reports it in the absolute column instead.
    """
    columns = ("time", "x", "zero")
    reference = TimecourseResult(
        columns=columns, values=np.array([[0.0, 1.0, 0.0], [1.0, 2.0, 0.0]])
    )
    other = TimecourseResult(
        columns=columns, values=np.array([[0.0, 1.0, 1e-18], [1.0, 2.0000002, 0.0]])
    )
    relative, absolute, _ratio = agreement(other, reference)
    assert relative is not None and absolute is not None
    # the largest difference of a column relative to the largest magnitude of
    # that column, i.e. 2e-7 of the 2.0 of the column `x`
    assert relative == pytest.approx(1e-7, rel=1e-9)
    assert absolute == 1e-18
    # the naive relative difference per value, which the rule replaces
    with np.errstate(divide="ignore", invalid="ignore"):
        naive = np.abs(other.values - reference.values) / np.abs(reference.values)
    assert not np.isfinite(np.nanmax(naive))


def test_a_column_which_is_zero_in_both_is_no_difference() -> None:
    """A column which is zero in both engines is a zero absolute difference."""
    columns = ("time", "zero")
    values = np.array([[0.0, 0.0], [1.0, 0.0]])
    relative, absolute, ratio = agreement(
        TimecourseResult(columns=columns, values=values.copy()),
        TimecourseResult(columns=columns, values=values),
    )
    assert relative == 0.0
    assert absolute == 0.0
    assert ratio == 0.0


def test_the_agreement_of_a_measured_engine_is_a_number(
    measured: BenchmarkResult,
) -> None:
    """No cell of the agreement is infinite or not a number, in the table either."""
    for key, row in measured.rows.items():
        for difference in (row.max_relative_difference, row.max_absolute_difference):
            assert difference is None or math.isfinite(difference), key
    for row_cells in _cells(markdown(measured)):
        for column in ("max rel. diff.", "max abs. diff."):
            cell = row_cells[column]
            assert cell == "" or math.isfinite(float(cell)), (row_cells, column)


def test_a_parallel_scan_is_measured_on_the_workers_of_the_run() -> None:
    """Two workers add the parallel scan to the table, which runs it in a pool."""
    result = measure(
        ["repressilator"],
        [Engine.ROADRUNNER],
        repetitions=1,
        rounds=1,
        warmups=0,
        points=2,
        workers=2,
    )
    row = result.rows[("repressilator", Engine.ROADRUNNER)]
    assert row.scan_parallel_s is not None and row.scan_parallel_s.median > 0
    assert "2 python processes" in markdown(result)


def test_the_legend_says_whether_a_parallel_scan_ran_on_processes_or_threads() -> None:
    """A parallel scan of sbmlsim-core runs on threads, every other one on processes.

    It is the same for every row of a run, so it is one line of the legend
    and not a column which repeats it; the tables are narrow.
    """
    text = markdown(_handmade())
    rows = {cells["engine"]: cells for cells in _cells(text)}
    assert rows["roadrunner"]["scan parallel s"] == "1.58"
    assert "parallel on" not in rows["roadrunner"]
    assert "8 python processes for roadrunner" in text
    assert "threads of the engine" in text
    assert "do not scale alike" in text


def test_a_measurement_which_was_not_made_is_an_empty_cell() -> None:
    """A column an engine has no measurement of is an empty cell of its row."""
    rows = {cells["engine"]: cells for cells in _cells(markdown(_handmade()))}
    # the compilation of the model is part of the load of roadrunner
    assert rows["roadrunner"]["compile s"] == ""
    assert rows["roadrunner"]["instantiate s"] == ""
    assert rows["roadrunner"]["load s"] != ""
    # the row of sbmlsim-core has no absolute difference, i.e. roadrunner
    # had no column which is identically zero
    assert rows["sbmlsim-core"]["max abs. diff."] == ""
    assert rows["sbmlsim-core"]["compile s"] != ""


def test_the_simulation_of_a_row_is_rendered_in_milliseconds() -> None:
    """`simulate ms` is the seconds of the row in milliseconds, the one column which converts."""
    rows = {cells["engine"]: cells for cells in _cells(markdown(_handmade()))}
    # the rows of `_handmade`, 0.00357 s and 0.00289 s
    assert rows["roadrunner"]["simulate ms"] == "3.57"
    assert rows["sbmlsim-core"]["simulate ms"] == "2.89"
    # the columns of seconds are seconds
    assert rows["roadrunner"]["load s"] == "0.215"
    assert rows["sbmlsim-core"]["instantiate s"] == "0.004"


def test_a_model_an_engine_refuses_keeps_its_row_with_the_refusal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A model an engine refuses is a row of its refusal and not a row which is missing."""

    def refuse(*args: object, **kwargs: object) -> Model:
        raise UnsupportedModelError("The engine 'core' cannot compile the model 'demo'")

    monkeypatch.setattr(engine_benchmark, "load_model", refuse)
    result = measure(
        ["demo"],
        [Engine.ROADRUNNER],
        repetitions=1,
        rounds=1,
        warmups=0,
        points=2,
        workers=1,
    )
    row = result.rows[("demo", Engine.ROADRUNNER)]
    assert row.note is not None and "cannot compile" in row.note
    assert row.load_s is None
    assert row.simulate_s is None
    assert row.scan_serial_s is None
    cells = _cells(markdown(result))[0]
    assert "cannot compile" in cells["why"]
    assert cells["load s"] == ""
    assert cells["simulate ms"] == ""
    assert cells["max rel. diff."] == ""


@pytest.mark.parametrize(
    ("function", "error"),
    [
        ("_tight", UnsupportedModelError("The engine 'core' refuses the plan")),
        ("agreement", ValueError("The column 'S1' has 3 rows and 4 rows")),
    ],
)
def test_a_comparison_which_fails_keeps_its_row_with_the_problem(
    function: str, error: Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A plan an engine refuses and an output of other rows are noted, not raised.

    Both are the measurement of one cell: its row keeps what its load
    measured and the problem as its note, and the cell is not timed, so one
    awkward engine does not end the run of every model.
    """

    def refuse(*args: object, **kwargs: object) -> object:
        raise error

    monkeypatch.setattr(engine_benchmark, function, refuse)
    result = measure(
        ["demo"],
        [Engine.ROADRUNNER],
        repetitions=1,
        rounds=1,
        warmups=0,
        points=2,
        workers=1,
    )
    row = result.rows[("demo", Engine.ROADRUNNER)]
    assert row.note == str(error)
    # the load is measured before the comparison and is kept
    assert row.load_s is not None
    assert row.simulate_s is None
    assert row.scan_serial_s is None
    assert row.max_relative_difference is None
    cells = _cells(markdown(result))[0]
    assert cells["why"] == str(error)
    assert cells["load s"] != ""
    assert cells["simulate ms"] == ""


def test_an_engine_which_fails_to_simulate_is_a_failed_row_and_the_others_are_measured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An engine which raises in the agreement simulation fails its cell, not the run.

    AMICI gave up the perfusion (`AMICI_TOO_MUCH_WORK`), a `RuntimeError`
    and no refusal: the row notes it as a failure, its measurement is
    `failed` with the outcome of a run of the corpora which fails, and the
    engines beside it are measured as before.
    """
    tight = engine_benchmark._tight

    def fail_in_roadrunner(cell: object) -> object:
        if cell.engine is Engine.ROADRUNNER:  # type: ignore[attr-defined]
            raise RuntimeError("roadrunner failed to integrate the model 'demo'\nmore")
        return tight(cell)  # type: ignore[arg-type]

    monkeypatch.setattr(engine_benchmark, "_tight", fail_in_roadrunner)
    result = measure(
        ["demo"],
        [Engine.CORE, Engine.ROADRUNNER],
        repetitions=1,
        rounds=1,
        warmups=0,
        points=2,
        workers=1,
    )
    failed = result.rows[("demo", Engine.ROADRUNNER)]
    assert failed.failed
    assert failed.note == "roadrunner failed to integrate the model 'demo'"
    assert failed.load_s is not None
    assert failed.simulate_s is None
    core = result.rows[("demo", Engine.CORE)]
    assert not core.failed and core.note is None
    assert core.simulate_s is not None and core.scan_serial_s is not None
    documents = {d["engine"]["name"]: d for d in engine_benchmark.measurements(result)}
    assert documents["roadrunner"]["status"] == {
        "code": "failed",
        "message": "roadrunner failed to integrate the model 'demo'",
        "outcome": "simulation_error",
    }
    assert documents["core"]["status"]["code"] == "ok"


def test_a_timed_function_which_raises_is_dropped_and_the_others_keep_their_turns() -> (
    None
):
    """A failure in a timed phase is the failure of its cell and ends no round."""
    calls = {"fails": 0, "works": 0}

    def fails() -> None:
        calls["fails"] += 1
        raise RuntimeError("CVODE gave up")

    def works() -> None:
        calls["works"] += 1

    failures: dict[str, str] = {}
    measured = engine_benchmark._rounds(
        {"fails": fails, "works": works},
        repetitions=2,
        warmups=1,
        rounds=3,
        failures=failures,
    )
    assert failures == {"fails": "CVODE gave up"}
    assert set(measured) == {"works"}
    assert measured["works"].rounds == 3
    # called once, then never again
    assert calls == {"fails": 1, "works": 9}
    with pytest.raises(RuntimeError, match="CVODE gave up"):
        engine_benchmark._rounds({"fails": fails}, repetitions=1, warmups=0, rounds=1)


def test_a_failed_measurement_reads_back_as_a_failed_row(tmp_path: Path) -> None:
    """The table of a run read from its measurements keeps a failure a failure."""
    result = BenchmarkResult(
        rows={
            ("demo", Engine.CORE): BenchmarkRow(),
            ("demo", Engine.AMICI): BenchmarkRow(
                note="AMICI_TOO_MUCH_WORK", failed=True
            ),
        },
        repetitions=1,
        rounds=1,
        warmups=0,
        points=2,
        workers=1,
        configurations={
            "demo": ModelConfiguration(
                output_times=101, points=2, repetitions=1, warmups=0, rounds=1
            )
        },
        versions={},
    )
    for document in engine_benchmark.measurements(result):
        engine_benchmark.m.write(document, tmp_path)
    again = result_from_measurements(list(engine_benchmark.m.read(tmp_path)))
    row = again.rows[("demo", Engine.AMICI)]
    assert row.failed and row.note == "AMICI_TOO_MUCH_WORK"


def test_an_engine_which_is_not_installed_is_named_below_the_table() -> None:
    """The table says which engines were not measured, so no row is read as a failure."""
    text = markdown(_handmade())
    assert "amici" in text
    assert "needs AMICI" in text


def test_the_command_line_writes_the_table_and_the_json(tmp_path: Path) -> None:
    """`--out` writes the table and `--measurements` the measurement JSON it was rendered from."""
    table, payload = tmp_path / "table.md", tmp_path / "measurements"
    code = main(
        [
            "--models",
            "repressilator",
            "--engines",
            "roadrunner",
            "--repetitions",
            "1",
            "--rounds",
            "1",
            "--points",
            "2",
            "--workers",
            "1",
            "--out",
            str(table),
            "--measurements",
            str(payload),
        ]
    )
    assert code == 0
    text = table.read_text(encoding="utf-8")
    assert text.startswith("### What every model was measured with")
    assert "| model | engine | load s |" in text
    [written] = list(read_measurements(payload))
    assert written["simulation"]["points"] == 2
    assert (written["model"]["id"], written["engine"]["name"]) == (
        "repressilator",
        "roadrunner",
    )
    assert written["timings"]["load"]["median"] > 0
    assert written["values"]["points"] == 2
    # the tables of the measurement JSON are the tables of the run
    assert markdown(result_from_measurements([written])) == text


def test_every_model_of_the_benchmark_is_a_file_which_is_scanned() -> None:
    """The models are the four packaged ones and the large model of `benchmarks/`."""
    assert list(MODELS) == [
        "repressilator",
        "demo",
        "midazolam",
        "hctz",
        "perfusion",
    ]
    for name, benchmark in MODELS.items():
        assert benchmark.source.exists(), name
        # the scanned target is an entity of the model
        sbml = benchmark.source.read_text(encoding="utf-8")
        assert f'id="{benchmark.target}"' in sbml, name
        assert benchmark.low < benchmark.high, name


def test_a_model_which_is_no_model_of_the_benchmark_names_the_models() -> None:
    """A name which is no model of the benchmark is refused with the known names."""
    with pytest.raises(ValueError, match="repressilator"):
        measure(
            ["no_such_model"],
            [Engine.ROADRUNNER],
            repetitions=1,
            rounds=1,
            warmups=0,
            points=2,
            workers=1,
        )


def test_cold_reports_the_first_run_of_every_scan() -> None:
    """`--cold` times the run before the timed ones and gives it columns of its own."""
    result = measure(
        ["repressilator"],
        [Engine.ROADRUNNER],
        repetitions=1,
        rounds=1,
        warmups=0,
        points=2,
        workers=2,
        cold=True,
    )
    row = result.rows[("repressilator", Engine.ROADRUNNER)]
    assert row.scan_serial_cold_s is not None and row.scan_serial_cold_s > 0
    assert row.scan_parallel_cold_s is not None and row.scan_parallel_cold_s > 0
    # the cold run of a parallel scan starts the pool and loads the model in
    # every worker, which the warm median does not pay
    assert row.scan_parallel_s is not None
    assert row.scan_parallel_cold_s > row.scan_parallel_s.median
    text = markdown(result)
    cells = _cells(text)[0]
    assert cells["scan serial cold s"] != ""
    assert cells["scan parallel cold s"] != ""
    # the legend says that only the first cell of a run is a cold measurement
    assert "a run of its own" in text


def test_without_cold_the_table_has_no_cold_columns(measured: BenchmarkResult) -> None:
    """The cold columns are rendered for `--cold` only, the default table is unchanged."""
    header = list(_table(markdown(measured), "One simulation and a scan")[0])
    assert "scan serial cold s" not in header
    assert "scan parallel cold s" not in header
    assert all(
        row.scan_serial_cold_s is None and row.scan_parallel_cold_s is None
        for row in measured.rows.values()
    )


def test_steps_scans_every_model_on_that_output_grid() -> None:
    """`--steps` replaces the output of every model, which the legend names."""
    result = measure(
        ["repressilator"],
        [Engine.ROADRUNNER],
        repetitions=1,
        rounds=1,
        warmups=0,
        points=2,
        workers=1,
        steps=5,
    )
    assert result.steps == 5
    assert "`repressilator` to 100 in 6 output times" in markdown(result)
    # the model of the benchmark is unchanged, `with_steps` gives a copy
    assert MODELS["repressilator"].output_times == 101


def test_an_output_grid_keeps_the_rest_of_the_simulation_of_a_model() -> None:
    """`with_steps` is the output grid alone: the horizon and the dose are kept."""
    hctz = MODELS["hctz"]
    narrow = hctz.with_steps(9)
    assert narrow.output_times == 10
    assert narrow.simulation.end == hctz.simulation.end
    assert narrow.simulation.preinit_changes == hctz.simulation.preinit_changes
    assert (narrow.target, narrow.low, narrow.high) == (
        hctz.target,
        hctz.low,
        hctz.high,
    )


def test_an_output_grid_keeps_an_uncertain_pre_initialization() -> None:
    """`with_steps` rebuilds the simulation and must not drop its uncertain values.

    No packaged model of the benchmark has one, so nothing else would notice
    that the copy lost it.
    """
    from dataclasses import replace

    from sbmlsim.simulation import Simulation
    from sbmlsim.uncertainty import Uncertain

    hctz = MODELS["hctz"]
    dose = Uncertain(25.0, cv=0.2)
    model = replace(
        hctz,
        simulation=Simulation(
            end=hctz.simulation.end,
            steps=hctz.simulation.steps,
            preinit_changes={"PODOSE_hctz": dose},
        ),
    )
    assert model.simulation.uncertain_preinit == {"PODOSE_hctz": dose}
    narrow = model.with_steps(9)
    assert narrow.output_times == 10
    assert narrow.simulation.uncertain_preinit == {"PODOSE_hctz": dose}
    # the nominal value is the one a simulation simulates, in both
    assert narrow.simulation.preinit_changes == model.simulation.preinit_changes


def test_an_output_grid_which_is_not_positive_is_refused() -> None:
    """A grid of no steps is refused, as every other setting of the measurement is."""
    with pytest.raises(ValueError, match="steps"):
        measure(
            ["repressilator"],
            [Engine.ROADRUNNER],
            repetitions=1,
            rounds=1,
            warmups=0,
            points=2,
            workers=1,
            steps=0,
        )


def test_the_command_line_takes_the_cold_runs_and_the_output_grid(
    tmp_path: Path,
) -> None:
    """`--cold` and `--steps` reach the measurement and its JSON."""
    payload = tmp_path / "measurements"
    code = main(
        [
            "--models",
            "repressilator",
            "--engines",
            "roadrunner",
            "--repetitions",
            "1",
            "--rounds",
            "1",
            "--points",
            "2",
            "--workers",
            "1",
            "--cold",
            "--steps",
            "5",
            "--measurements",
            str(payload),
        ]
    )
    assert code == 0
    [written] = list(read_measurements(payload))
    assert written["values"]["cold"] == 1
    assert written["values"]["steps"] == 5
    assert written["timings"]["scan_serial_cold"]["median"] > 0


def test_a_measurement_is_the_median_of_its_rounds() -> None:
    """A cell is the median of its rounds, which one slow round does not move."""
    measurement = Measurement.of([1.0, 2.0, 3.0])
    assert measurement.median == 2.0
    assert measurement.rounds == 3
    # the unit of a cell is the renderer's
    scaled = measurement.scaled(1e3)
    assert (scaled.median, scaled.rounds) == (2000.0, 3)


def test_a_slow_round_does_not_move_the_median() -> None:
    """The reason the cells are medians: a disturbed round moves a mean, not a median."""
    quiet = [1.0, 1.0, 1.05, 1.1, 1.15]
    disturbed = [*quiet[:-1], 10.0]
    assert Measurement.of(disturbed).median == Measurement.of(quiet).median
    assert statistics.fmean(disturbed) > 2 * statistics.fmean(quiet)
    with pytest.raises(ValueError, match="at least one round"):
        Measurement.of([])


def test_a_cell_is_rendered_as_its_median() -> None:
    """A cell is the median of its rounds with three significant digits and no deviation."""
    rows = {cells["engine"]: cells for cells in _cells(markdown(_handmade()))}
    assert rows["sbmlsim-core"]["scan parallel s"] == "0.258"
    assert rows["sbmlsim-core"]["scan serial s"] == "1.14"
    assert rows["roadrunner"]["load s"] == "0.215"
    assert "±" not in markdown(_handmade())


def test_the_ratios_are_taken_against_sbmlsim_core() -> None:
    """Every speed of an engine is also given as its ratio to sbmlsim-core."""
    rows = {
        cells["engine"]: cells
        for cells in _table(markdown(_handmade()), "Relative to sbmlsim-core")
    }
    assert rows["sbmlsim-core"]["one simulation"] == "1"
    # roadrunner simulates in 0.00357 s against sbmlsim-core's 0.00289 s
    assert rows["roadrunner"]["one simulation"] == "1.24"


def test_the_tables_say_what_every_model_was_measured_with() -> None:
    """The first table is the configuration of every model, which its cells are read with."""
    rows = _table(markdown(_handmade()), "What every model was measured with")
    assert rows == [
        {
            "model": "hctz",
            "output times": "101",
            "scan points": "1000",
            "simulations": "20",
            "warm ups": "3",
            "rounds": "3",
        }
    ]


def test_a_model_carries_its_own_points_and_rounds() -> None:
    """A large model is scanned over fewer points and measured in shorter rounds.

    One simulation of the perfusion model is tens of seconds in some
    engines, so the defaults of a run would measure it for hours.
    """
    perfusion = MODELS["perfusion"]
    assert perfusion.points == 8
    assert perfusion.rounds == MIN_ROUNDS
    assert perfusion.repetitions == 3
    assert perfusion.warmups == 1
    # a packaged model takes the configuration of the run
    for name in ("repressilator", "demo", "midazolam", "hctz"):
        model = MODELS[name]
        assert (model.points, model.repetitions, model.warmups, model.rounds) == (
            None,
            None,
            None,
            None,
        )


def test_the_configuration_of_a_model_wins_over_the_one_of_the_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A model with its own points and rounds is measured with them, not with the run's."""
    from dataclasses import replace

    monkeypatch.setitem(
        MODELS, "demo", replace(MODELS["demo"], points=3, repetitions=1, rounds=1)
    )
    result = measure(
        ["demo"],
        [Engine.ROADRUNNER],
        repetitions=7,
        rounds=5,
        warmups=0,
        points=99,
        workers=1,
    )
    configuration = result.configurations["demo"]
    assert (configuration.points, configuration.repetitions, configuration.rounds) == (
        3,
        1,
        1,
    )
    # the run keeps its own settings, which every other model is measured with
    assert (result.points, result.repetitions, result.rounds) == (99, 7, 5)
    row = result.rows[("demo", Engine.ROADRUNNER)]
    assert row.load_s is not None and row.load_s.rounds == 1
    rows = _table(markdown(result), "What every model was measured with")
    assert rows[0]["scan points"] == "3"


def test_the_engines_of_the_table_begin_with_the_engine_core() -> None:
    """The order of the tables and of the figure is the order of the documentation."""
    assert engine_benchmark.ENGINES == (
        Engine.CORE,
        Engine.ROADRUNNER,
        Engine.COPASI,
        Engine.AMICI,
        Engine.OPENCOR,
    )
    # every engine is measured, each of them once
    assert sorted(engine_benchmark.ENGINES, key=list(Engine).index) == list(Engine)


def test_the_command_line_draws_the_figure(tmp_path: Path) -> None:
    """`--figure` writes an SVG per model."""
    drawn = tmp_path / "figures" / "engines.svg"
    code = main(
        [
            "--models",
            "repressilator",
            "--engines",
            "roadrunner",
            "--repetitions",
            "1",
            "--rounds",
            "1",
            "--points",
            "2",
            "--workers",
            "1",
            "--figure",
            str(drawn),
        ]
    )
    assert code == 0
    # the directory of the figure is created and every file is an SVG; the
    # models have a figure each and the file `--figure` names is itself never
    # written, see `figure_paths`
    written = sorted(path.name for path in drawn.parent.iterdir())
    assert written == ["engines-repressilator.svg"]
    for path in drawn.parent.iterdir():
        assert "<svg" in path.read_text(encoding="utf-8")
    assert not drawn.exists()


def test_a_figure_of_nothing_which_was_measured_is_refused(tmp_path: Path) -> None:
    """A measurement without a measured cell has nothing to draw and says so."""
    from sbmlsim_compare.benchmark import figure

    empty = BenchmarkResult(
        rows={("hctz", Engine.CORE): BenchmarkRow(note="refused")},
        repetitions=1,
        rounds=1,
        warmups=0,
        points=2,
        workers=1,
    )
    with pytest.raises(ValueError, match="no cell to draw"):
        figure(empty, tmp_path / "engines.svg")


def test_the_script_names_its_options() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "sbmlsim_compare.benchmark", "--help"],
        capture_output=True,
        text=True,
        check=True,
        timeout=300,
    )
    assert "--engines" in result.stdout
    assert "--models" in result.stdout


@pytest.mark.slow
def test_the_script_measures_a_quick_model(tmp_path: Path) -> None:
    """The script measures one small model on two engines, as a user runs it."""
    out = tmp_path / "measurements"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "sbmlsim_compare.benchmark",
            "--models",
            "repressilator",
            "--engines",
            "roadrunner",
            "core",
            "--points",
            "4",
            "--repetitions",
            "1",
            "--rounds",
            "1",
            "--workers",
            "1",
            "--measurements",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=600,
    )
    engines = {
        d["engine"]["name"]
        for d in read_measurements(out)
        if d["model"]["id"] == "repressilator"
    }
    assert engines == {"roadrunner", "core"}


def test_the_page_gets_the_tables_of_the_measurements_between_its_markers(
    measured: BenchmarkResult, tmp_path: Path
) -> None:
    """The prose of the page stays, the tables are the ones of the measurement JSON."""
    documents = engine_benchmark.measurements(measured)
    for document in documents:
        engine_benchmark.m.validate(document)
    result = result_from_measurements(documents)
    page = tmp_path / "benchmarks.md"
    page.write_text(
        f"# Benchmarks\n\nprose\n\n{engine_benchmark.TABLES_START}\nstale tables\n"
        f"{engine_benchmark.TABLES_END}\n\nmore prose\n",
        encoding="utf-8",
    )
    engine_benchmark.write_page(result, page)
    text = page.read_text(encoding="utf-8")
    assert text.startswith("# Benchmarks\n\nprose\n\n")
    assert text.endswith(f"{engine_benchmark.TABLES_END}\n\nmore prose\n")
    assert "stale tables" not in text and markdown(result) in text
    # the measurement JSON keeps the engines in the order of the tables
    order = list(engine_benchmark.ENGINES)
    ordered = dict(
        sorted(measured.rows.items(), key=lambda item: order.index(item[0][1]))
    )
    assert markdown(result) == markdown(dataclasses.replace(measured, rows=ordered))
    page.write_text("no markers", encoding="utf-8")
    with pytest.raises(ValueError, match="no markers"):
        engine_benchmark.write_page(result, page)


def test_archived_failed_agreement_excludes_even_small_recorded_errors(
    measured: BenchmarkResult,
) -> None:
    documents = engine_benchmark.measurements(measured)
    peer = next(
        d
        for d in documents
        if d["engine"]["name"] == "roadrunner" and d["agreement"]["core"]
    )
    check = peer["agreement"]["core"]
    check.update(passed=False, max_rel=0.0, max_abs=0.0, missing=["unavailable output"])
    result = result_from_measurements(documents)
    model = peer["model"]["id"]
    row = result.rows[model, Engine.ROADRUNNER]
    assert row.simulate_s is not None
    assert row.max_relative_difference == 0.0
    mean = engine_benchmark.relative_means(result, "simulate_s").get(Engine.ROADRUNNER)
    assert mean is None or model not in mean.models


@pytest.mark.parametrize("engine", [Engine.CORE, Engine.ROADRUNNER])
@pytest.mark.parametrize("check", ["reference", "python"])
def test_failed_external_check_excludes_cross_engine_ratios_but_keeps_times(
    measured: BenchmarkResult, engine: Engine, check: str
) -> None:
    docs = engine_benchmark.measurements(measured)
    doc = next(d for d in docs if d["engine"]["name"] == engine)
    doc["agreement"][check] = {"passed": False}
    result = result_from_measurements(docs)
    assert result.rows[doc["model"]["id"], engine].simulate_s is not None
    rebuilt = engine_benchmark.measurements(result)
    assert next(d for d in rebuilt if d["engine"]["name"] == engine)["agreement"][
        check
    ] == {"passed": False}
    ratios = engine_benchmark.relative_means(result, "simulate_s")
    assert Engine.ROADRUNNER not in ratios
    assert (Engine.CORE in ratios) == (engine != Engine.CORE)


def test_any_model_of_a_corpus_is_measured_by_the_method_of_the_benchmark() -> None:
    """A model which is no model of `MODELS` is measured and written as a model of its corpus."""
    from sbmlsim.resources import DEMO_SBML
    from sbmlsim.simulation import Simulation

    catalogue = {
        "demo-km": engine_benchmark.ModelBenchmark(
            source=DEMO_SBML,
            simulation=Simulation(end=10, steps=10),
            target="Km_A",
            low=0.5,
            high=2.0,
        )
    }
    result = measure(
        ["demo-km"],
        [Engine.CORE, Engine.ROADRUNNER],
        repetitions=1,
        rounds=1,
        warmups=0,
        points=2,
        workers=1,
        catalogue=catalogue,
    )
    documents = engine_benchmark.measurements(
        result, catalogue, corpus="mine", corpus_version="7", root=DEMO_SBML.parent
    )
    for document in documents:
        engine_benchmark.m.validate(document)
    assert {
        (d["corpus"]["name"], d["model"]["id"], d["model"]["source"]) for d in documents
    } == {("mine", "demo-km", DEMO_SBML.name)}
    assert markdown(result_from_measurements(documents, corpus="mine")) == markdown(
        result
    )


def test_the_run_waits_for_a_quiet_machine_before_every_model(tmp_path: Path) -> None:
    calls: list[tuple[list[int], float, float]] = []
    now = [0.0]
    answers = iter([True, True, False])

    def wait(cpus: list[int], *, max_load: float, timeout: float) -> dict:
        calls.append((cpus, max_load, timeout))
        now[0] += 100.0
        return {"load": [1.0, 1.0, 1.0], "quiet": next(answers)}

    file = tmp_path / "conditions" / "models.json"
    waits = engine_benchmark._Waits("120-121", 32.0, 1000.0, file, lambda: now[0], wait)
    assert waits.before("repressilator")
    assert waits.before("demo")
    # the waits share one budget of seconds
    assert [c[2] for c in calls] == [1000.0, 900.0]
    assert calls[0][:2] == ([120, 121], 32.0)
    assert not waits.before("hctz")
    assert waits.timed_out == "hctz"
    written = json.loads(file.read_text(encoding="utf-8"))
    assert list(written) == ["repressilator", "demo", "hctz"]
    assert written["hctz"]["quiet"] is False
    # without --quiet a run does not wait
    idle = engine_benchmark._Waits(None, 32.0, 0.0, None, wait=wait)
    assert idle.before("demo") and len(calls) == 3


def test_opencor_skips_event_benchmarks_before_loading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = Path(__file__).parent / "data" / "copasi_landing" / "reset.xml"
    catalogue = {"events": dataclasses.replace(MODELS["demo"], source=source)}
    monkeypatch.setattr(engine_benchmark, "simulator", lambda *args: None)
    monkeypatch.setattr(
        engine_benchmark,
        "load_model",
        lambda *args: pytest.fail("loaded an event model"),
    )
    result = measure(
        ["events"],
        [Engine.OPENCOR],
        catalogue=catalogue,
        repetitions=1,
        rounds=1,
        warmups=0,
        points=2,
        workers=1,
    )
    row = result.rows["events", Engine.OPENCOR]
    assert row.note and "events" in row.note
    assert row.load_s is None and row.simulate_s is None


def test_benchmark_publishes_actual_opencor_weights_for_each_phase() -> None:
    from sbmlsim_compare import backends, benchmark

    if backends.missing("opencor"):
        pytest.skip("OpenCOR is not installed")
    run = benchmark.measure(
        ["demo"],
        [benchmark.Engine.OPENCOR],
        repetitions=1,
        rounds=1,
        warmups=0,
        points=1,
        workers=1,
    )
    [document] = benchmark.measurements(run)
    weights = document["simulation"]["absolute_tolerances"]
    assert weights["agreement"][0]["weights"]["scalar"] == 1e-12
    assert weights["timed"][0]["weights"]["scalar"] == 1e-10
    assert all(entries[0]["weights"]["equivalent"] for entries in weights.values())


@pytest.mark.parametrize(("minimum", "expected"), [(1, MIN_ROUNDS), (8, 8)])
def test_round_floor_applies_after_perfusion_override(
    minimum: int, expected: int
) -> None:
    result = measure(
        ["perfusion"],
        [],
        repetitions=1,
        rounds=5,
        min_rounds=minimum,
        warmups=0,
        points=2,
        workers=1,
    )
    assert result.configurations["perfusion"].rounds == expected


def test_the_measurement_records_the_tolerances_of_the_timed_and_the_agreement_run(
    measured: BenchmarkResult,
) -> None:
    """The speed is measured at `TIMED` and the agreement at `TIGHT`: a reader sees both."""
    from sbmlsim_compare.benchmark import TIGHT, TIMED

    for document in engine_benchmark.measurements(measured):
        simulation = document["simulation"]
        assert simulation["tolerances"] == {
            "absolute": TIMED["absolute_tolerance"],
            "relative": TIMED["relative_tolerance"],
        }
        assert simulation["agreement_tolerances"] == {
            "absolute": TIGHT["absolute_tolerance"],
            "relative": TIGHT["relative_tolerance"],
        }
        engine_benchmark.m.validate(document)


def test_a_packaged_model_is_named_by_its_place_in_the_package(tmp_path: Path) -> None:
    # the measurements of hu-hpc named the models of sbmlsim by the virtual
    # environment of the repository, '.venv/lib/python3.14/site-packages/...'
    assert (
        engine_benchmark.packaged_source(
            engine_benchmark.MODELS["repressilator"].source
        )
        == "sbmlsim/resources/models/repressilator.xml"
    )
    assert engine_benchmark._source(engine_benchmark.MODELS["demo"]) == (
        "sbmlsim/resources/models/Koenig_demo_14.xml"
    )
    assert engine_benchmark._source(engine_benchmark.MODELS["perfusion"]) == (
        "benchmarks/models/machine_perfusion_liver_flat.xml"
    )
    other = tmp_path / "repressilator.xml"
    other.write_text("<sbml/>")
    assert engine_benchmark.packaged_source(other) is None

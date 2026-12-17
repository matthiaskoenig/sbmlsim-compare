"""The sweep over the output times: a corpus per count, `simulate` alone."""

from pathlib import Path

import pytest
from sbmlsim.result import TimecourseResult

from sbmlsim_compare import benchmark, publish, timings
from sbmlsim_compare import measurement as m
from sbmlsim_compare.benchmark import Engine


def test_the_counts_of_the_sweep_are_powers_of_two_from_eight() -> None:
    """The sweep reports how `simulate` scales with the number of output times."""
    assert benchmark.SWEEP_POINTS == (
        8,
        16,
        32,
        64,
        128,
        256,
        512,
        1024,
        2048,
        4096,
        8192,
    )
    assert benchmark.sweep_corpus(8) == "sweep-8"
    assert benchmark.is_sweep("sweep-1024")
    assert not benchmark.is_sweep("benchmark")
    assert not benchmark.is_sweep("biomodels")


def test_a_corpus_of_the_sweep_is_warm() -> None:
    """A sweep measures warm simulations, as the benchmark does, not a cold corpus run."""
    for points in benchmark.SWEEP_POINTS:
        assert timings.table_of(benchmark.sweep_corpus(points), "corpus") == "warm"


def test_the_sweep_measures_simulate_and_no_other_phase() -> None:
    """`simulate` alone: a scan also depends on the grid and is out of scope."""
    result = benchmark.measure(
        ["repressilator"],
        [Engine.CORE],
        repetitions=1,
        rounds=1,
        warmups=0,
        points=2,
        workers=1,
        steps=7,
        phases=benchmark.SWEEP_PHASES,
    )
    row = result.rows["repressilator", Engine.CORE]
    assert row.simulate_s is not None
    assert row.load_s is None
    assert row.scan_serial_s is None
    assert row.scan_parallel_s is None
    # the output grid of the count: 8 output times for `steps=7`
    assert result.configurations["repressilator"].output_times == 8


def test_every_count_of_the_sweep_is_published_as_its_own_corpus(
    tmp_path: Path,
) -> None:
    """A count is a corpus of its own, so no measurement of one count drops another.

    `publish` keys an entry by its dataset, model, engine and path and drops a
    repeat without a word, so one model measured at eight counts needs eight
    datasets.
    """
    out = tmp_path / "measurements"
    for points in (8, 16):
        result = benchmark.measure(
            ["repressilator"],
            [Engine.CORE],
            repetitions=1,
            rounds=1,
            warmups=0,
            points=2,
            workers=1,
            steps=points - 1,
            phases=benchmark.SWEEP_PHASES,
        )
        for document in benchmark.measurements(
            result,
            corpus=benchmark.sweep_corpus(points),
            corpus_version=benchmark.SWEEP_VERSION,
        ):
            m.write(document, out)
    documents = list(m.read(out))
    assert len(documents) == 2
    keys = {
        (
            publish.dataset_of(d),
            str(d["model"]["id"]),
            d["engine"]["name"],
            d["path"],
        )
        for d in documents
    }
    assert keys == {
        ("sweep-8", "repressilator", "core", "python"),
        ("sweep-16", "repressilator", "core", "python"),
    }


def test_a_failed_count_is_missing_and_never_carried_over(tmp_path: Path) -> None:
    """A count whose measurement failed is absent from its corpus, not the value of another.

    Every count is written under its own corpus, so a count which was not
    measured has no entry at all and the figure of the sweep shows a gap.
    """
    out = tmp_path / "measurements"
    result = benchmark.measure(
        ["repressilator"],
        [Engine.CORE],
        repetitions=1,
        rounds=1,
        warmups=0,
        points=2,
        workers=1,
        steps=7,
        phases=benchmark.SWEEP_PHASES,
    )
    for document in benchmark.measurements(
        result, corpus=benchmark.sweep_corpus(8), corpus_version=benchmark.SWEEP_VERSION
    ):
        m.write(document, out)
    corpora = {str(d["corpus"]["name"]) for d in m.read(out)}
    assert corpora == {"sweep-8"}


def test_a_corpus_of_the_sweep_is_not_pooled_with_the_corpus_runs() -> None:
    """A model measured at eight counts must not weigh eight models of a corpus.

    The comparison over all corpora pools the cold runs; the counts of the
    sweep are warm, as the benchmark is, so they stay out of it.
    """
    phases = {
        dataset: {"phases": {"table": timings.table_of(dataset, "corpus")}}
        for dataset in (
            "biomodels",
            "sbml-testsuite",
            "benchmark",
            "sweep-8",
            "sweep-1024",
        )
    }
    assert publish.pooled_datasets(phases) == ["biomodels", "sbml-testsuite"]


def test_a_corpus_of_the_sweep_carries_a_note_which_names_its_count() -> None:
    """The page says what a count is, so a reader does not read it as another run of the benchmark."""
    note = publish.SWEEP_NOTE.format(points=128)
    assert "128 output times" in note
    assert "timed simulation alone" in note


def _point(model: str, engine: str, points: int, seconds: float) -> dict:
    return {
        "schema": m.SCHEMA_VERSION,
        "corpus": {"name": benchmark.sweep_corpus(points), "version": "1"},
        "model": {"id": model},
        "engine": {"name": engine},
        "path": "python",
        "timings": {"simulate": {"median": seconds}},
    }


def test_the_sweep_reads_back_every_count_in_order() -> None:
    from sbmlsim_compare import sweep

    documents = [
        _point("demo", "core", 1024, 0.4),
        _point("repressilator", "roadrunner", 8, 0.2),
        _point("repressilator", "core", 8, 0.1),
        {
            "schema": m.SCHEMA_VERSION,
            "corpus": {"name": "benchmark"},
            "model": {"id": "demo"},
            "engine": {"name": "core"},
            "path": "python",
            "timings": {"simulate": {"median": 1.0}},
        },
    ]
    found = sweep.points_of(documents)
    # the benchmark itself is no part of the sweep
    assert [(p.model, p.engine, p.points) for p in found] == [
        ("repressilator", "core", 8),
        ("repressilator", "roadrunner", 8),
        ("demo", "core", 1024),
    ]


def test_a_count_without_a_measurement_is_a_gap_and_not_a_value() -> None:
    """A failed count must be missing, never zero and never carried over."""
    from sbmlsim_compare import sweep

    failed = _point("demo", "core", 16, 0.0)
    failed["timings"] = {"simulate": {"median": None}}
    found = sweep.points_of(
        [_point("demo", "core", 8, 0.1), failed, _point("demo", "core", 32, 0.3)]
    )
    assert [p.points for p in found] == [8, 32]


def test_the_factor_of_a_line_is_its_largest_count_over_its_smallest() -> None:
    from sbmlsim_compare import sweep

    found = sweep.points_of(
        [_point("demo", "core", 8, 0.1), _point("demo", "core", 1024, 0.4)]
    )
    assert sweep.scaling(found) == {("demo", "core"): pytest.approx(4.0)}


def test_the_section_names_the_counts_and_the_factors() -> None:
    from sbmlsim_compare import sweep

    found = sweep.points_of(
        [_point("demo", "core", 8, 0.1), _point("demo", "core", 1024, 0.4)]
    )
    text = sweep.markdown(found, "images/benchmarks/sweep.svg")
    assert "8 and 1024 output times" in text
    assert "128 times the output" in text
    assert "| demo | 4.00 |" in text


def test_the_section_says_so_when_no_run_measured_a_sweep() -> None:
    from sbmlsim_compare import sweep

    assert "no figure" in sweep.markdown([], "x.svg")


def test_the_figure_of_a_sweep_is_drawn(tmp_path: Path) -> None:
    from sbmlsim_compare import sweep

    found = sweep.points_of(
        [
            _point(model, engine, points, 0.1 * points)
            for model in ("repressilator", "demo")
            for engine in ("core", "roadrunner")
            for points in (8, 64, 1024)
        ]
    )
    written = sweep.figure(found, tmp_path / "sweep.svg")
    assert [p.name for p in written] == ["sweep.svg", "sweep.png"]
    assert all(p.is_file() and p.stat().st_size > 0 for p in written)
    assert "output times" in (tmp_path / "sweep.svg").read_text(encoding="utf-8")


def test_an_engine_which_fails_at_a_count_does_not_end_the_sweep(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An engine which fails at one count is a failed measurement of that count.

    AMICI gave up the agreement simulation of the perfusion at 8192 output
    times (`AMICI_TOO_MUCH_WORK`) on hu-hpc, which ended the sweep of both
    channels at its last model and skipped the equivalence check after it.
    The failure is the measurement of that count and engine: the other
    engines and counts are measured and the sweep ends as it does without it.
    """
    tight = benchmark._tight

    def fail_at_the_last_count(cell: benchmark._Cell) -> TimecourseResult:
        if cell.engine is Engine.ROADRUNNER and cell.benchmark.output_times == 8192:
            raise RuntimeError(
                "failed to integrate the model 'repressilator' from the time 0.0 "
                "to 60.0: TOO_MUCH_WORK"
            )
        return tight(cell)

    monkeypatch.setattr(benchmark, "_tight", fail_at_the_last_count)
    out = tmp_path / "measurements"
    code = benchmark.main(
        [
            "--sweep",
            "--models",
            "repressilator",
            "--engines",
            "core",
            "roadrunner",
            "--repetitions",
            "1",
            "--rounds",
            "1",
            "--workers",
            "1",
            "--measurements",
            str(out),
            "--out",
            str(tmp_path / "sweep.md"),
        ]
    )
    assert code == 0
    documents = {
        (str(d["corpus"]["name"]), str(d["engine"]["name"])): d for d in m.read(out)
    }
    assert len(documents) == 2 * len(benchmark.SWEEP_POINTS)
    failed = documents["sweep-8192", "roadrunner"]
    assert failed["status"]["code"] == m.FAILED
    assert failed["status"]["outcome"] == "simulation_error"
    assert "TOO_MUCH_WORK" in failed["status"]["message"]
    assert "simulate" not in failed.get("timings", {})
    for (corpus, engine), document in documents.items():
        if (corpus, engine) != ("sweep-8192", "roadrunner"):
            assert document["status"]["code"] == m.OK, (corpus, engine)
            assert "simulate" in document["timings"]


def test_the_jit_of_the_core_is_a_line_of_its_own() -> None:
    """The JIT of the core, the row `python-jit`, is not mixed into the line of its C model."""
    from sbmlsim_compare import sweep

    def jit(points: int, seconds: float) -> dict:
        document = _point("demo", "core", points, seconds)
        document["engine"]["model_backend"] = m.NATIVE_JIT
        return document

    found = sweep.points_of(
        [
            _point("demo", "core", 8, 0.1),
            _point("demo", "core", 1024, 0.4),
            jit(8, 0.1),
            jit(1024, 0.2),
        ]
    )
    assert [p.series for p in found] == [
        "core",
        "core",
        "core/python-jit",
        "core/python-jit",
    ]
    assert sweep.scaling(found) == {
        ("demo", "core"): pytest.approx(4.0),
        ("demo", "core/python-jit"): pytest.approx(2.0),
    }
    assert sweep.series_name("core/python-jit") == "sbmlsim-core (python-jit)"

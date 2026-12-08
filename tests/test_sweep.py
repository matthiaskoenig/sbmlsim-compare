"""The sweep over the output times: a corpus per count, `simulate` alone."""

import json
from pathlib import Path

import pytest

from sbmlsim_compare import benchmark, publish, timings
from sbmlsim_compare import measurement as m
from sbmlsim_compare.benchmark import Engine


def test_the_counts_of_the_sweep_are_powers_of_two_from_eight() -> None:
    """The sweep reports how `simulate` scales with the number of output times."""
    assert benchmark.SWEEP_POINTS == (8, 16, 32, 64, 128, 256, 512, 1024)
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

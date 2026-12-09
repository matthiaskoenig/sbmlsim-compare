"""The tables of the page of the benchmark are the ones of its committed measurement JSON."""

from pathlib import Path

from sbmlsim_compare import benchmark, heads, overhead, palette
from sbmlsim_compare import measurement as m
from sbmlsim_compare import timings as tp

#: the root of the repository
ROOT = Path(__file__).resolve().parents[1]

#: the page of the benchmark
PAGE = ROOT / "docs" / "benchmarks.md"


def test_the_measurements_of_the_page_are_valid_and_its_tables() -> None:
    documents = list(m.read(ROOT / "docs" / "data" / "benchmarks"))
    # the benchmark, five models on five engines, and the sweep over the
    # output times beside it, a corpus of the same five models per count
    measured = [d for d in documents if d["corpus"]["name"] == benchmark.CORPUS]
    swept = [d for d in documents if benchmark.is_sweep(d["corpus"]["name"])]
    assert len(measured) == 25
    # the page carries the counts of the run which wrote it: a count added to
    # `SWEEP_POINTS` is measured by the next run, so the data is a subset of the
    # counts and never a count the constant does not name
    counts = sorted(
        {int(d["corpus"]["name"][len(benchmark.SWEEP_PREFIX) :]) for d in swept}
    )
    assert counts, "the page carries no sweep"
    assert set(counts) <= set(benchmark.SWEEP_POINTS)
    assert len(swept) == 25 * len(counts)
    assert len(documents) == len(measured) + len(swept)
    for document in documents:
        m.validate(document)
        assert document["environment"]["sources"]["sbmlsim"]["commit"]
        # measured on the benchmark machine, pinned
        assert document["environment"]["machine"]["affinity"]
    tables = benchmark.markdown(benchmark.result_from_measurements(measured))
    page = PAGE.read_text(encoding="utf-8")
    start = page.index(benchmark.TABLES_START) + len(benchmark.TABLES_START)
    assert (
        page[start : page.index(benchmark.TABLES_END)].strip()
        == benchmark.wrapped(tables).strip()
    )


def test_the_native_paths_of_the_page_are_the_ones_of_its_committed_measurements() -> (
    None
):
    documents = list(m.read(ROOT / "docs" / "data" / "native"))
    engines = {(d["engine"]["name"], d["path"]) for d in documents}
    assert engines >= {
        ("core", "python"),
        ("core", "rust"),
        ("roadrunner", "python"),
        ("roadrunner", "cpp"),
        ("amici", "python"),
        ("amici", "cpp"),
    }
    for document in documents:
        m.validate(document)
    found = overhead.pairs(documents)
    # every pair of the page was proven to measure the same work
    assert found and all(pair.proven for pair in found)
    page = PAGE.read_text(encoding="utf-8")
    start = page.index(overhead.START) + len(overhead.START)
    assert (
        page[start : page.index(overhead.END)].strip()
        == benchmark.wrapped(overhead.markdown(found)).strip()
    )
    for figure in overhead.figure_paths(
        ROOT / "docs" / "images" / "benchmarks" / "native.svg"
    ):
        assert figure.is_file()


#: the figures of the page
FIGURES = ROOT / "docs" / "images" / "benchmarks"


def test_every_engine_of_the_data_is_on_the_page_and_in_its_figures() -> None:
    """An engine which was measured is named, as the dashboard names it, in every table and figure.

    A figure names it with the version it was measured at (`benchmark.figure_label`),
    so the figure says on its own which versions it compares.
    """
    engine = list(m.read(ROOT / "docs" / "data" / "benchmarks"))
    native = list(m.read(ROOT / "docs" / "data" / "native"))
    page = PAGE.read_text(encoding="utf-8")
    tables = page[page.index(benchmark.TABLES_START) : page.index(benchmark.TABLES_END)]
    result = benchmark.result_from_measurements(engine)
    for name in {d["engine"]["name"] for d in engine}:
        label = palette.engine_name(name)
        assert f"| {label} |" in tables, label
        row = benchmark.figure_label(benchmark.Engine(name), result.versions)
        assert row.startswith(f"{label} ") and row != label, row
        for figure in FIGURES.glob("engines-*.svg"):
            assert f">{row}<" in figure.read_text(encoding="utf-8"), (row, figure)
    paths = page[page.index(overhead.START) : page.index(overhead.END)]
    versions = {pair.engine: pair.version for pair in overhead.pairs(native)}
    drawn = [
        f.read_text(encoding="utf-8")
        for f in overhead.figure_paths(FIGURES / "native.svg")
    ]
    measured = {pair.engine for pair in overhead.pairs(native)}
    for name in {d["engine"]["name"] for d in native}:
        label = palette.engine_name(name)
        if name not in measured:
            # an engine of the native corpus whose two paths this data has no
            # pair of, e.g. COPASI before the run which measures its C++ path:
            # it has no overhead of its own to report yet
            assert f"| {label} |" not in paths, label
            assert all(f">{label}" not in figure for figure in drawn), label
            continue
        assert f"| {label} |" in paths, label
        row = overhead.figure_label(name, versions)
        assert row.startswith(f"{label} ") and row != label, row
        for figure in drawn:
            assert f">{row}<" in figure, (row, figure)
    # the models of the native tables are in the order of the engine benchmark
    rows = [
        line.split("|")[1].strip()
        for line in paths.split("#### Simulate: Python ÷ native", 1)[1].splitlines()
        if line.startswith("| ") and not line.startswith("| model")
    ]
    models = list(dict.fromkeys(r for r in rows if not r.startswith("**")))
    assert models == [name for name in benchmark.MODELS if name in models]


def test_the_page_says_what_the_phases_measure_as_the_dashboard() -> None:
    documents = [
        *m.read(ROOT / "docs" / "data" / "benchmarks"),
        *m.read(ROOT / "docs" / "data" / "native"),
    ]
    table = tp.definitions_markdown(
        tp.phase_definitions("warm", tp.measured_timings(documents))
    )
    page = PAGE.read_text(encoding="utf-8")
    start = page.index(tp.DEFINITIONS_START) + len(tp.DEFINITIONS_START)
    assert (
        page[start : page.index(tp.DEFINITIONS_END)].strip()
        == benchmark.wrapped(table).strip()
    )
    assert "| sbmlsim-core (Python) | simulate | load + simulate |" in table
    assert "- Compile of roadrunner (Python, C++) is not separable: the LLJIT" in table
    assert "| OpenCOR (C++) |" in table


def test_the_figures_label_their_log_axes_in_multiples_and_units() -> None:
    """The ratios are read as multiples, as on the dashboard, and the times with their unit."""
    assert benchmark.log_ticks(0.67, 1.5) == [0.7, 1.0, 1.5]
    assert benchmark.log_ticks(0.05, 8000) == [0.1, 1.0, 10.0, 100.0, 1000.0]
    assert benchmark.log_ticks(0.05, 4.4) == [0.1, 0.3, 1.0, 3.0]
    # with their labels the ticks are the ones which do not overlap in a plot
    assert benchmark.log_ticks(1.1e-5, 4.6e-3, benchmark.seconds_tick) == [1e-4, 1e-3]
    assert benchmark.log_ticks(0.67, 9, benchmark.ratio_tick) == [1.0, 2.0, 5.0]
    # thinned decades keep 1, the reference of an axis of ratios
    assert 1.0 in benchmark.log_ticks(0.05, 8000, benchmark.ratio_tick)
    assert [benchmark.ratio_tick(v) for v in (0.5, 1, 1000)] == ["0.5×", "1×", "1,000×"]
    assert [benchmark.seconds_tick(v) for v in (2e-4, 0.001, 0.5, 60, 1e4)] == [
        "200 µs",
        "1 ms",
        "500 ms",
        "60 s",
        "10,000 s",
    ]
    figure = (FIGURES / "engines-geomean.svg").read_text(encoding="utf-8")
    assert ">1×<" in figure and benchmark.RELATIVE_LABEL in figure


def test_the_development_heads_section_is_never_empty() -> None:
    page = PAGE.read_text(encoding="utf-8")
    start = page.index(heads.START) + len(heads.START)
    assert page[start : page.index(heads.END)].strip()

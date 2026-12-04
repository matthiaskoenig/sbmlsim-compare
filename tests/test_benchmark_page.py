"""The tables of the page of the benchmark are the ones of its committed measurement JSON."""

from pathlib import Path

from sbmlsim_compare import benchmark, overhead
from sbmlsim_compare import measurement as m

#: the root of the repository
ROOT = Path(__file__).resolve().parents[1]

#: the page of the benchmark
PAGE = ROOT / "docs" / "benchmarks.md"


def test_the_measurements_of_the_page_are_valid_and_its_tables() -> None:
    documents = list(m.read(ROOT / "docs" / "data" / "benchmarks"))
    # five models on five engines
    assert len(documents) == 25
    for document in documents:
        m.validate(document)
        assert document["environment"]["sources"]["sbmlsim"]["commit"]
        # measured on the benchmark machine, pinned
        assert document["environment"]["machine"]["affinity"]
    tables = benchmark.markdown(benchmark.result_from_measurements(documents))
    page = PAGE.read_text(encoding="utf-8")
    start = page.index(benchmark.TABLES_START) + len(benchmark.TABLES_START)
    assert page[start : page.index(benchmark.TABLES_END)].strip() == tables.strip()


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
        == overhead.markdown(found).strip()
    )
    for figure in overhead.figure_paths(
        ROOT / "docs" / "images" / "benchmarks" / "native.svg"
    ):
        assert figure.is_file()

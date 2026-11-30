"""The tables of the page of the benchmark are the ones of its committed measurement JSON."""

from pathlib import Path

from sbmlsim_compare import benchmark
from sbmlsim_compare import measurement as m

#: the root of the repository
ROOT = Path(__file__).resolve().parents[1]


def test_the_measurements_of_the_page_are_valid_and_its_tables() -> None:
    documents = list(m.read(ROOT / "docs" / "data" / "benchmarks"))
    assert len(documents) == 20
    for document in documents:
        m.validate(document)
        assert document["environment"]["sources"]["sbmlsim"]["commit"]
    tables = benchmark.markdown(benchmark.result_from_measurements(documents))
    page = (ROOT / "docs" / "benchmarks.md").read_text(encoding="utf-8")
    start = page.index(benchmark.TABLES_START) + len(benchmark.TABLES_START)
    assert page[start : page.index(benchmark.TABLES_END)].strip() == tables.strip()
    assert "sbmlsim 0.59.1 (git b31b9a00)" in tables

"""The releases of the engines and their development heads, side by side on the page of the benchmark."""

import copy
import json
from pathlib import Path

import pytest

from sbmlsim_compare import benchmark, heads
from sbmlsim_compare import measurement as m

#: the root of the repository
ROOT = Path(__file__).resolve().parents[1]

#: the committed data of the releases and of the development heads
DATA = ROOT / "docs" / "data"
DEVELOP = DATA / "develop"

#: the page of the benchmark
PAGE = ROOT / "docs" / "benchmarks.md"


def _run(data: Path) -> heads.Run:
    return heads.Run(
        engine=list(m.read(data / "benchmarks")), native=list(m.read(data / "native"))
    )


def _heads_of(release: heads.Run, factor: float) -> heads.Run:
    """The run of the releases as a run of the heads: commits, and every simulation of roadrunner slower."""
    engine, native = (
        copy.deepcopy(list(release.engine)),
        copy.deepcopy(list(release.native)),
    )
    for document in (*engine, *native):
        if document["engine"]["name"] == "roadrunner":
            document["engine"]["version"] = "2.12.0 (git 5665dc66)"
            if document["path"] == "python":
                timing = document["timings"].get("simulate")
                if timing is not None:
                    timing["median"] *= factor
    return heads.Run(engine=engine, native=native)


def _table(text: str, heading: str) -> list[list[str]]:
    """The rows of the table under a heading, as cells."""
    lines = text.split(f"### {heading}\n\n", 1)[1].split("\n\n", 1)[0].splitlines()
    return [[c.strip() for c in line.strip()[1:-1].split("|")] for line in lines[2:]]


def _row(text: str, heading: str, *first: str) -> list[str]:
    return next(r for r in _table(text, heading) if r[: len(first)] == list(first))


def test_the_tables_put_the_two_runs_side_by_side() -> None:
    release = _run(DATA)
    develop = _heads_of(release, 2.0)
    text = heads.markdown(release, develop)
    assert (
        "### The engines" in text
        and "### The engine benchmark relative to sbmlsim-core" in text
    )
    # the version of an engine with the commit of a build from source
    assert _row(text, "The engines", "roadrunner", "Python")[2:] == [
        json.loads((DATA / "engines.json").read_text())["versions"]["libroadrunner"][
            "version"
        ],
        "2.12.0 (git 5665dc66)",
    ]
    # sbmlsim-core native is 1 in both columns
    assert (
        _row(text, "Relative to sbmlsim-core native", "sbmlsim-core", "Rust")[2:]
        == ["1"] * 4
    )
    # the overhead of the bindings of roadrunner doubles with its Python simulation
    overhead = _row(text, "The overhead of the Python bindings", "roadrunner", "C++")
    assert float(overhead[3]) == pytest.approx(2 * float(overhead[2]), rel=1e-2)
    # the same run in both columns gives the same numbers
    same = heads.markdown(release, release)
    for row in _table(same, "The engine benchmark relative to sbmlsim-core"):
        assert row[2] == row[3]


def test_a_head_which_was_not_measured_has_no_number() -> None:
    release = _run(DATA)
    develop = heads.Run(
        engine=[d for d in release.engine if d["engine"]["name"] != "amici"],
        native=[d for d in release.native if d["engine"]["name"] != "amici"],
    )
    text = heads.markdown(release, develop)
    assert _row(text, "The engines", "AMICI", "C++")[2:] == ["1.2.0", ""]
    assert _row(text, "The overhead of the Python bindings", "AMICI", "C++")[3] == ""
    assert (
        _row(
            text,
            "The engine benchmark relative to sbmlsim-core",
            "one simulation",
            "AMICI",
        )[3]
        == ""
    )


def test_the_page_has_the_tables_of_the_committed_development_heads() -> None:
    page = PAGE.read_text(encoding="utf-8")
    start = page.index(heads.START) + len(heads.START)
    written = page[start : page.index(heads.END)].strip()
    if not (DEVELOP / "native").is_dir():
        # the section says that it has no tables yet, not nothing
        assert written == heads.absent_markdown().strip()
        return
    for document in (*m.read(DEVELOP / "benchmarks"), *m.read(DEVELOP / "native")):
        m.validate(document)
    assert (
        written == benchmark.wrapped(heads.markdown(_run(DATA), _run(DEVELOP))).strip()
    )


def test_the_engines_of_both_runs_include_opencor() -> None:
    release = _run(DATA)
    text = heads.markdown(release, release)
    engines = json.loads((DATA / "engines.json").read_text(encoding="utf-8"))
    version = engines["versions"]["libopencor"]["version"]
    assert _row(text, "The engines", "OpenCOR", "Python")[2] == version
    assert _row(text, "The engines", "OpenCOR", "C++")[2] == version


def test_the_page_names_the_run_it_was_written_from() -> None:
    """The page names the run of its data as the dashboard does, its versions and its machine."""
    release = _run(DATA)
    conditions = json.loads((DATA / "conditions.json").read_text(encoding="utf-8"))
    engines = json.loads((DATA / "engines.json").read_text(encoding="utf-8"))
    text = heads.run_markdown(release, conditions, engines)
    page = PAGE.read_text(encoding="utf-8")
    start = page.index(heads.RUN_START) + len(heads.RUN_START)
    assert page[start : page.index(heads.RUN_END)].strip() == text.strip()
    first, last = release.window() or ("", "")
    # the times of the first and the last measurement, as `measured` of
    # run.json; a run which crosses midnight names the day of its end as well
    end = last[11:16] if last[:10] == first[:10] else f"{last[:10]} {last[11:16]}"
    assert f"{first[:10]} {first[11:16]} to {end} UTC" in text
    assert f"the CPUs {conditions['cpus']}" in text
    assert "after its wait for a quiet machine" in text
    unverified = heads.run_markdown(release, {"cpus": conditions["cpus"]}, engines)
    assert f"the CPUs {conditions['cpus']}" in unverified
    assert "quiet machine" not in unverified
    for name, entry in engines["versions"].items():
        assert f"{name} {entry['version']}" in text
    # a run which records the id of its workflow run is named by it
    named = heads.run_markdown(release, conditions, {**engines, "run": "47303396226"})
    assert "run 47303396226 of the workflow `benchmark`" in named
    assert heads.run_markdown(heads.Run(engine=[], native=[])) == ""


def test_the_page_needs_its_markers(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    page.write_text("no markers\n", encoding="utf-8")
    run = heads.Run(engine=[], native=[])
    with pytest.raises(ValueError, match="markers of the development heads"):
        heads.write_page(run, run, page)

"""The overhead of the Python bindings: the native paths against the Python paths of the engines."""

import math
from pathlib import Path
from typing import Any

import pytest

from sbmlsim_compare import overhead

#: the medians of the phases of the paths of two models, in seconds
TIMES: dict[tuple[str, str, str], dict[str, float]] = {
    ("demo", "core", "python"): {"load": 0.02, "simulate": 4e-4},
    ("demo", "core", "rust"): {"instantiate": 1e-4, "simulate": 1e-4},
    ("demo", "roadrunner", "python"): {"load": 0.03, "simulate": 8e-4},
    ("demo", "roadrunner", "cpp"): {"load": 0.003, "simulate": 2e-4},
    ("demo", "amici", "python"): {"load": 0.05, "simulate": 5e-3},
    ("demo", "amici", "cpp"): {"load": 2e-5, "simulate": 2.5e-3},
    ("hctz", "core", "python"): {"load": 0.01, "simulate": 1e-3},
    ("hctz", "core", "rust"): {"instantiate": 2e-4, "simulate": 8e-4},
    ("hctz", "roadrunner", "python"): {"load": 0.04, "simulate": 2e-3},
    ("hctz", "roadrunner", "cpp"): {"load": 0.01, "simulate": 1e-3},
}


def _document(
    model: str, engine: str, path: str, proven: bool = True
) -> dict[str, Any]:
    agreement = None
    if path != "python":
        agreement = {"passed": proven, "criterion": {"kind": "native"}}
    return {
        "corpus": {"name": "benchmark"},
        "model": {"id": model},
        "engine": {"name": engine},
        "path": path,
        "status": {"code": "ok"},
        "task": {"file": f"benchmark/{model}/task.json", "sha256": "0"},
        "timings": {
            phase: {"median": value}
            for phase, value in TIMES[model, engine, path].items()
        },
        "agreement": {
            "core": {
                "passed": True,
                "criterion": {"kind": "scaled", "relative": 2.7e-7, "absolute": 1e-12},
                "max_rel": 0.0,
            }
            if path != "python" and engine != "core"
            else None,
            "python": agreement,
        },
    }


def _documents(**unproven: str) -> list[dict[str, Any]]:
    return [
        _document(model, engine, path, proven=unproven.get(model) != engine)
        for model, engine, path in TIMES
    ]


def test_the_overhead_of_a_pair_is_its_python_over_its_native_time() -> None:
    found = overhead.pairs(_documents())
    assert [(p.model, p.engine, p.native_path) for p in found] == [
        ("demo", "core", "rust"),
        ("demo", "roadrunner", "cpp"),
        ("demo", "amici", "cpp"),
        ("hctz", "core", "rust"),
        ("hctz", "roadrunner", "cpp"),
    ]
    core = found[0]
    # the load of the core is `load_model` against the instantiation of the module
    assert core.times("load") == (1e-4, 0.02)
    assert core.ratio("load") == pytest.approx(200.0)
    assert core.ratio("simulate") == pytest.approx(4.0)
    assert core.difference("simulate") == pytest.approx(3e-4)


def test_the_means_are_geometric_over_the_ratios_and_medians_of_the_differences() -> (
    None
):
    averaged = overhead.means(overhead.pairs(_documents()))
    core = averaged["core", "simulate"]
    assert core.ratio == pytest.approx(math.sqrt(4.0 * 1.25))
    assert core.difference == pytest.approx((3e-4 + 2e-4) / 2)
    assert core.models == 2
    assert averaged["amici", "simulate"].models == 1


def test_a_pair_which_is_not_proven_is_left_out() -> None:
    found = overhead.pairs(_documents(hctz="roadrunner"))
    assert not next(
        p for p in found if (p.model, p.engine) == ("hctz", "roadrunner")
    ).proven
    averaged = overhead.means(found)
    assert averaged["roadrunner", "simulate"].models == 1
    assert averaged["roadrunner", "simulate"].ratio == pytest.approx(4.0)
    assert (
        "not proven, and left out of the means: hctz (roadrunner)"
        in overhead.markdown(found)
    )


def test_every_path_is_relative_to_sbmlsim_core_native() -> None:
    found = overhead.pairs(_documents())
    relative = overhead.relative_to_core(found, "simulate")
    assert relative["demo", "core", "rust"] == 1.0
    assert relative["demo", "core", "python"] == pytest.approx(4.0)
    assert relative["demo", "amici", "cpp"] == pytest.approx(25.0)
    assert relative["hctz", "roadrunner", "python"] == pytest.approx(2.5)
    means = overhead.relative_means(found, "simulate")
    assert means["core", "rust"].ratio == 1.0
    assert means["roadrunner", "cpp"].ratio == pytest.approx(math.sqrt(2.0 * 1.25))
    # a model without a proven native time of the core has no ratio
    without = overhead.pairs(_documents(hctz="core"))
    assert not any(
        key[0] == "hctz" for key in overhead.relative_to_core(without, "simulate")
    )


def test_the_page_gets_the_tables_between_its_markers(tmp_path: Path) -> None:
    page = tmp_path / "benchmarks.md"
    page.write_text(f"# Benchmarks\n\n{overhead.START}\nold\n{overhead.END}\n\nafter\n")
    overhead.write_page(overhead.pairs(_documents()), page)
    text = page.read_text()
    assert "old" not in text
    assert text.endswith(f"{overhead.END}\n\nafter\n")
    # a table per phase, one simulation first, as the dashboard orders them
    simulate, load = (
        text.index("#### Simulate: Python ÷ native"),
        text.index("#### Load: Python ÷ native"),
    )
    assert simulate < load
    assert "| demo | sbmlsim-core | Rust | 0.1 | 0.4 | 4 | 0.3 |" in text[simulate:load]
    assert "| demo | sbmlsim-core | Rust | 0.1 | 20 | 200 | 19.9 |" in text[load:]
    assert "| **over 2 models** | sbmlsim-core | Rust |  |  | 2.24 | 0.25 |" in text
    assert "| **over 1 model** | AMICI | C++ |  |  | 2 | 2.5 |" in text
    assert "| **geometric mean of 2** | sbmlsim-core | Rust | 1 | 1 |" in text
    with pytest.raises(ValueError, match="no markers"):
        overhead.write_page([], tmp_path / "other.md") if (
            tmp_path / "other.md"
        ).write_text("x") else None


def test_what_the_tables_say_is_written_from_the_pairs() -> None:
    """Every number of the sentences is one of the tables, so it cannot go stale."""
    said = "\n".join(overhead.summary(overhead.pairs(_documents())))
    # the median of Python − native over the models, per engine
    assert (
        "adds 0.25 ms to sbmlsim-core, 0.8 ms to roadrunner and 2.5 ms to AMICI" in said
    )
    # the smallest and the largest model by the native time of sbmlsim-core
    assert "`demo`, sbmlsim-core simulates in 0.1 ms in Rust and 0.4 ms" in said
    assert "on the largest, `hctz`, Python ÷ native is 1.25 for sbmlsim-core" in said
    assert "roadrunner's C++ takes 1.25 to 2 times its time" in said
    assert "2,500 for AMICI" in said
    # an engine without a pair is not explained
    assert "OpenCOR" not in said
    assert overhead.summary([]) == []


def test_the_pairs_are_in_the_order_of_the_models_of_the_engine_benchmark() -> None:
    models = list(dict.fromkeys(p.model for p in overhead.pairs(_documents())))
    assert models == ["demo", "hctz"]
    documents = list(reversed(_documents()))
    assert list(dict.fromkeys(p.model for p in overhead.pairs(documents))) == models


def test_the_figures_are_drawn_from_the_pairs(tmp_path: Path) -> None:
    written = overhead.figures(overhead.pairs(_documents()), tmp_path / "native.svg")
    assert written == [tmp_path / "native.svg", tmp_path / "native-means.svg"]
    for path in written:
        assert path.read_text(encoding="utf-8").lstrip().startswith("<svg")
    with pytest.raises(ValueError, match="No pair"):
        overhead.figures(overhead.pairs([]), tmp_path / "none.svg")


def test_the_page_of_the_benchmark_has_the_markers_of_the_native_paths() -> None:
    page = Path(__file__).resolve().parents[1] / "docs" / "benchmarks.md"
    text = page.read_text(encoding="utf-8")
    assert text.index(overhead.START) < text.index(overhead.END)


@pytest.mark.parametrize(
    "cross",
    [
        None,
        {"passed": False, "max_rel": 3.5061298246343095e-7},
        {"passed": True, "criterion": {"kind": "native"}, "max_rel": 0.0},
    ],
)
def test_own_path_overhead_remains_available_when_core_agreement_is_unproven(
    cross: dict[str, Any] | None,
) -> None:
    docs = _documents()
    for doc in docs:
        if doc["engine"]["name"] == "amici" and doc["path"] == "cpp":
            doc["agreement"]["core"] = cross
    found = overhead.pairs(docs)
    assert overhead.means(found)["amici", "simulate"].ratio == 2.0
    ratios = overhead.relative_to_core(found, "simulate")
    assert ("demo", "amici", "cpp") not in ratios
    assert ("demo", "amici", "python") not in ratios


@pytest.mark.parametrize(
    "engine,path",
    [
        ("core", "rust"),
        ("core", "python"),
        ("roadrunner", "cpp"),
        ("roadrunner", "python"),
    ],
)
def test_failed_reference_excludes_comparisons_but_keeps_own_proven_overhead(
    engine: str, path: str
) -> None:
    docs = _documents()
    doc = next(
        d
        for d in docs
        if d["model"]["id"] == "demo"
        and d["engine"]["name"] == engine
        and d["path"] == path
    )
    doc["agreement"]["reference"] = {"passed": False}
    found = overhead.pairs(docs)
    assert overhead.means(found)[engine, "simulate"].models == 2
    ratios = overhead.relative_to_core(found, "simulate")
    assert ("demo", "roadrunner", "cpp") not in ratios
    assert ("demo", "roadrunner", "python") not in ratios
    assert (("demo", "core", "rust") in ratios) == (engine != "core")
    assert ("hctz", "roadrunner", "cpp") in ratios


def test_the_jit_is_compared_with_the_native_c_model_of_its_path() -> None:
    """A pair of the JIT and the C model of a path; a ratio only where the JIT was proven."""

    def jit_document(path: str, row: str, times: dict[str, float], proven: bool):
        document = _document("demo", "core", "python" if path == "python" else "rust")
        document["engine"]["model_backend"] = "native-c"
        document["timings"] = {k: {"median": v} for k, v in times.items()}
        if row != path:
            document["engine"]["model_backend"] = "native-jit"
            document["agreement"]["python"] = {
                "passed": proven,
                "criterion": {"kind": "native"},
            }
        return document

    documents = [
        jit_document("python", "python", {"compile": 0.2, "simulate": 1e-3}, True),
        jit_document("python", "python-jit", {"compile": 4e-3, "simulate": 1e-3}, True),
        jit_document("rust", "rust", {"compile": 0.3, "simulate": 8e-4}, True),
        jit_document("rust", "rust-jit", {"compile": 3e-3, "simulate": 8e-4}, False),
    ]
    found = overhead.jit_pairs(documents)
    assert [(p.model, p.path, p.proven) for p in found] == [
        ("demo", "python", True),
        ("demo", "rust", False),
    ]
    assert found[0].ratio("compile") == pytest.approx(0.02)
    assert found[0].ratio("simulate") == pytest.approx(1.0)
    # the overhead of the bindings stays the one of the native C model
    assert [(p.engine, p.native_path) for p in overhead.pairs(documents)] == [
        ("core", "rust")
    ]
    table = "\n".join(overhead.jit_markdown(found))
    assert "### The JIT of sbmlsim-core against its native C model" in table
    assert "| demo | Python | 200 | 4 | 0.02 |" in table
    assert "not proven: demo (Rust)" in table
    assert overhead.jit_markdown([]) == []

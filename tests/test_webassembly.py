"""sbmlsim-core in WebAssembly against its Python path: the tables of the page."""

from pathlib import Path
from typing import Any

import pytest

from sbmlsim_compare import webassembly


def _document(
    path: str, model: str, simulate: float, agreement: dict[str, Any] | None = None
) -> dict[str, Any]:
    timings = {
        "compile": {"median": 10 * simulate},
        "instantiate": {"median": simulate / 10},
        "simulate": {"median": simulate},
    }
    return {
        "task": {"sha256": "0" * 64},
        "corpus": {"name": "benchmark"},
        "model": {"id": model},
        "engine": {"name": "core"},
        "path": path,
        "status": {"code": "ok"},
        "timings": timings,
        "agreement": {"python": agreement},
    }


BITWISE = {"passed": True, "max_rel": 0.0, "max_abs": None}


def _documents() -> list[dict[str, Any]]:
    return [
        _document("python", "demo", 2e-3),
        _document("rust", "demo", 1e-3),
        _document("wasm-chromium", "demo", 4e-3, BITWISE),
        _document("wasm-node", "demo", 5e-3, BITWISE),
        _document("python", "repressilator", 1e-3),
        _document("rust", "repressilator", 5e-4),
        _document(
            "wasm-chromium",
            "repressilator",
            1e-3,
            {"passed": True, "max_rel": 3e-9, "max_abs": None},
        ),
        _document(
            "wasm-node",
            "repressilator",
            9e-4,
            {"passed": False, "max_rel": 1e-3, "max_abs": None},
        ),
        _document("python", "hctz", 1e-3),
    ]


def test_the_models_are_the_ones_with_a_webassembly_row_in_the_order_of_the_benchmark() -> (
    None
):
    found = webassembly.models(_documents())
    assert [m.model for m in found] == ["repressilator", "demo"]
    demo = found[1]
    assert demo.ratio("wasm-chromium", "python", "simulate") == pytest.approx(2.0)
    assert demo.ratio("wasm-chromium", "rust", "simulate") == pytest.approx(4.0)
    assert demo.bitwise("wasm-node")
    repressilator = found[0]
    assert repressilator.proven("wasm-chromium") and not repressilator.bitwise(
        "wasm-chromium"
    )
    # a row which differs from the Python path enters no ratio
    assert repressilator.ratio("wasm-node", "python", "simulate") is None
    assert webassembly.mean(found, "wasm-node", "python", "simulate") == (
        pytest.approx(2.5),
        1,
    )


def test_the_tables_put_every_phase_of_webassembly_against_python_and_rust() -> None:
    text = webassembly.markdown(webassembly.models(_documents()))
    assert "#### One simulation: WebAssembly ÷ Python" in text
    assert "#### Compiling a model, cold: WebAssembly ÷ Python" in text
    assert (
        "| model | Python | Rust | Chromium | Node | Chromium ÷ Python | Chromium ÷ Rust | Node ÷ Python | Node ÷ Rust | Chromium agrees | Node agrees |"
        in text
    )
    assert (
        "| demo | 2 | 1 | 4 | 5 | 2 | 4 | 2.5 | 5 | bit for bit | bit for bit |" in text
    )
    assert (
        "| repressilator | 1 | 0.5 | 1 | 0.9 | 1 | 2 |  |  | 3e-09 relative | differs, 0.001 relative |"
        in text
    )
    assert "**geometric mean of 2**" in text
    assert (
        "In headless Chromium a simulation takes 1.41 times the time of the Python path"
        in text
    )
    assert webassembly.markdown([]) == "No measurement of a WebAssembly path.\n"


def test_the_tables_are_written_between_their_markers(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    page.write_text(
        f"a\n{webassembly.START}\nSTALE-CONTENT\n{webassembly.END}\nb\n",
        encoding="utf-8",
    )
    webassembly.write_page(webassembly.models(_documents()), page)
    text = page.read_text(encoding="utf-8")
    assert (
        "STALE-CONTENT" not in text
        and "| demo |" in text
        and text.endswith(f"{webassembly.END}\nb\n")
    )
    page.write_text("none\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no markers"):
        webassembly.write_page([], page)

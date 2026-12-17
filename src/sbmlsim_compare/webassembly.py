"""sbmlsim-core in WebAssembly against its Python path: the tables of the page of the benchmark.

The native benchmark measures the tasks of its models on the WebAssembly paths
of sbmlsim-core (`sbmlsim_compare.native.wasm_path`): the npm release of the
Python bindings in headless Chromium (`wasm-chromium`) and in Node
(`wasm-node`), the engine and the model compiled to WebAssembly and run by V8.
They measure what the Rust path measures, so every phase of them stands beside
the same phase of the Python path and of the Rust path on the same task
(`PHASES`):

- `compile`: the SBML of the model into a runnable model, once and cold: on the
  Python and the Rust path the generated C compiled by the C compiler of the
  machine and loaded, on a WebAssembly path the SBML compiled into `model.wasm`
  by `compiler.wasm` and the module compiled by V8;
- `instantiate`: a new instance of the compiled model with its engine;
- `simulate`: the timed simulation of the task.

A ratio `WebAssembly ÷ Python` is how many times the time of the Python path
a WebAssembly path takes (below 1 it is faster), `WebAssembly ÷ Rust` the cost
of WebAssembly against the native engine. A WebAssembly row enters a ratio only
when its output agreed with the Python path by the check of the native paths
(`agreement.python` of its measurement, the scaled criterion of two model
backends on the simulation `agreement`); the table says whether the values
were equal bit for bit. The ratios are averaged over the models with the
geometric mean.

`write_page` writes the tables between the markers `START` and `END` of the
page of the benchmark (`report --wasm-page`, `scripts/benchmark/page.py`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from sbmlsim_compare import measurement as m
from sbmlsim_compare.benchmark import MODELS, geometric_mean, wrapped

#: the start of the tables on the page of the benchmark
START: Final = "<!-- sbmlsim-core in WebAssembly, written by `report --wasm-page` -->"

#: the end of the tables on the page of the benchmark
END: Final = "<!-- the end of sbmlsim-core in WebAssembly -->"

#: the corpus of the native benchmark the page reports
CORPUS: Final = "benchmark"

#: the WebAssembly rows and their names
WASM_ROWS: Final[dict[str, str]] = {"wasm-chromium": "Chromium", "wasm-node": "Node"}

#: the rows they are put against and their names
REFERENCES: Final[dict[str, str]] = {"python": "Python", "rust": "Rust"}

#: the phases of the tables and their titles
PHASES: Final[dict[str, str]] = {
    "simulate": "One simulation",
    "compile": "Compiling a model, cold",
    "instantiate": "A new instance of a compiled model",
}


@dataclass(frozen=True)
class Model:
    """The rows of sbmlsim-core on one model.

    Attributes:
        model: the id of the model.
        medians: the medians of the phases in seconds by row (`python`,
            `rust`, `wasm-chromium`, `wasm-node`).
        agreement: the agreement of every WebAssembly row with the Python
            path (`agreement.python` of its measurement), `None` without one.
    """

    model: str
    medians: dict[str, dict[str, float]] = field(default_factory=dict)
    agreement: dict[str, Mapping[str, Any] | None] = field(default_factory=dict)

    def proven(self, row: str) -> bool:
        """Get whether a WebAssembly row agreed with the Python path."""
        return bool((self.agreement.get(row) or {}).get("passed"))

    def bitwise(self, row: str) -> bool:
        """Get whether a WebAssembly row gave the values of the Python path bit for bit."""
        agreement = self.agreement.get(row) or {}
        return (
            self.proven(row)
            and agreement.get("max_rel") in (0, 0.0, None)
            and agreement.get("max_abs") in (0, 0.0, None)
        )

    def ratio(self, row: str, reference: str, phase: str) -> float | None:
        """Get the time of a WebAssembly row over the one of a reference, `None` unless it agreed."""
        if not self.proven(row):
            return None
        mine = self.medians.get(row, {}).get(phase)
        theirs = self.medians.get(reference, {}).get(phase)
        if mine is None or theirs is None or theirs <= 0:
            return None
        return mine / theirs


def models(documents: Iterable[Mapping[str, Any]], corpus: str = CORPUS) -> list[Model]:
    """Get the rows of sbmlsim-core on every model of a corpus with a WebAssembly row.

    Returns:
        A model per model with a WebAssembly measurement, in the order of the
        models of the engine benchmark (another model after them by its name).
    """
    found: dict[str, Model] = {}
    for document in documents:
        if (
            "task" not in document
            or document["corpus"]["name"] != corpus
            or document["engine"]["name"] != "core"
        ):
            continue
        row = m.row_path(document)
        if row not in WASM_ROWS and row not in REFERENCES:
            continue
        entry = found.setdefault(
            str(document["model"]["id"]), Model(str(document["model"]["id"]))
        )
        if document["status"]["code"] == "ok":
            entry.medians[row] = {
                phase: float(timing["median"])
                for phase, timing in document.get("timings", {}).items()
                if timing.get("median") is not None
            }
        if row in WASM_ROWS:
            entry.agreement[row] = (document.get("agreement") or {}).get("python")
    order = list(MODELS)
    return [
        found[name]
        for name in sorted(
            found, key=lambda m: (order.index(m) if m in order else len(order), m)
        )
        if any(row in found[name].agreement for row in WASM_ROWS)
    ]


def _ms(seconds: float | None) -> str:
    """Get seconds as milliseconds in a table, empty without."""
    return "" if seconds is None else f"{seconds * 1e3:.3g}"


def _ratio(value: float | None) -> str:
    """Get a ratio in a table, empty without."""
    return "" if value is None else f"{value:.3g}"


def _row(cells: Sequence[str]) -> str:
    """Get a row of a markdown table."""
    return "| " + " | ".join(cells) + " |"


def _agreement(model: Model, row: str) -> str:
    """Get the agreement of a WebAssembly row with the Python path as a cell."""
    agreement = model.agreement.get(row)
    if agreement is None:
        return "not compared"
    if model.bitwise(row):
        return "bit for bit"
    relative = agreement.get("max_rel")
    text = f"{relative:.2g} relative" if relative is not None else "agrees"
    return text if model.proven(row) else f"differs, {text}"


def _rows(found: Sequence[Model]) -> list[str]:
    """Get the WebAssembly rows measured on any model, in the order of `WASM_ROWS`."""
    return [row for row in WASM_ROWS if any(row in m.agreement for m in found)]


def mean(
    found: Sequence[Model], row: str, reference: str, phase: str
) -> tuple[float, int] | None:
    """Get the geometric mean of a ratio over the models where it is proven, with their number."""
    ratios = [r for m in found if (r := m.ratio(row, reference, phase)) is not None]
    return (geometric_mean(ratios), len(ratios)) if ratios else None


def _table(found: Sequence[Model], phase: str) -> list[str]:
    """Get the table of a phase."""
    rows = _rows(found)
    header = ["model", *REFERENCES.values(), *(WASM_ROWS[r] for r in rows)]
    ratios = [(row, reference) for row in rows for reference in REFERENCES]
    header += [
        f"{WASM_ROWS[row]} ÷ {REFERENCES[reference]}" for row, reference in ratios
    ]
    if phase == "simulate":
        header += [f"{WASM_ROWS[row]} agrees" for row in rows]
    lines = [
        f"#### {PHASES[phase]}: WebAssembly ÷ Python",
        "",
        _row(header),
        "|---|" + "---:|" * (len(header) - 1),
    ]
    for model in found:
        cells = [model.model]
        cells += [
            _ms(model.medians.get(r, {}).get(phase)) for r in (*REFERENCES, *rows)
        ]
        cells += [
            _ratio(model.ratio(row, reference, phase)) for row, reference in ratios
        ]
        if phase == "simulate":
            cells += [_agreement(model, row) for row in rows]
        lines.append(_row(cells))
    means = [mean(found, row, reference, phase) for row, reference in ratios]
    if any(means):
        count = max(n for found_mean in means if found_mean for _, n in [found_mean])
        cells = [
            f"**geometric mean of {count}**",
            *[""] * (len(REFERENCES) + len(rows)),
        ]
        cells += [_ratio(found_mean[0]) if found_mean else "" for found_mean in means]
        if phase == "simulate":
            cells += [""] * len(rows)
        lines.append(_row(cells))
    return [*lines, ""]


def summary(found: Sequence[Model]) -> list[str]:
    """Get what the tables say, a sentence per phase from the geometric means."""
    said = []
    simulate = mean(found, "wasm-chromium", "python", "simulate")
    rust = mean(found, "wasm-chromium", "rust", "simulate")
    if simulate:
        ratios = [
            r for m in found if (r := m.ratio("wasm-chromium", "python", "simulate"))
        ]
        low, high = min(ratios), max(ratios)
        text = (
            f"- **One simulation.** In headless Chromium a simulation takes {simulate[0]:.3g} times "
            f"the time of the Python path (the geometric mean over {simulate[1]} models, "
            f"{low:.3g} to {high:.3g})"
        )
        if rust:
            text += f" and {rust[0]:.3g} times the time of the native Rust engine"
        node = mean(found, "wasm-node", "python", "simulate")
        if node:
            text += f"; in Node {node[0]:.3g} times the time of the Python path"
        said.append(text + ".")
    compile_ = mean(found, "wasm-chromium", "python", "compile")
    if compile_:
        said.append(
            f"- **Compiling a model.** The compilation of the SBML into WebAssembly and its "
            f"compilation by V8 takes {compile_[0]:.3g} times the time of the C compiler of the "
            "Python path (the geometric mean of a cold compilation over "
            f"{compile_[1]} models)."
        )
    bitwise = [
        f"{m.model} ({WASM_ROWS[row]})"
        for m in found
        for row in _rows(found)
        if row in m.agreement and m.bitwise(row)
    ]
    compared = [
        f"{m.model} ({WASM_ROWS[row]})"
        for m in found
        for row in _rows(found)
        if row in m.agreement
    ]
    if compared:
        said.append(
            f"- **The values.** {len(bitwise)} of {len(compared)} WebAssembly measurements gave "
            "the values of the Python path bit for bit on both simulations of the task."
            if len(bitwise) == len(compared)
            else f"- **The values.** {len(bitwise)} of {len(compared)} WebAssembly measurements gave "
            "the values of the Python path bit for bit; the others agree within the criterion."
        )
    return said


def markdown(found: Sequence[Model]) -> str:
    """Get the tables of sbmlsim-core in WebAssembly, see the module."""
    if not found:
        return "No measurement of a WebAssembly path.\n"
    lines = [*summary(found), ""]
    for phase in PHASES:
        lines += _table(found, phase)
    lines += [
        "- `Python` is sbmlsim-core through sbmlsim and its Python bindings, `Rust` the native "
        "Rust engine without Python, both with the native C model; `Chromium` and `Node` the npm "
        "release of the same version of sbmlsim-core, its engine and the model compiled to "
        "WebAssembly, in headless Chromium (in a dedicated worker of a page isolated from other "
        "origins) and in Node, both on V8. The stack of every row is in [The stack](#the-stack).",
        "- `compile` is a cold compilation of the model from its SBML: the C compiler of the "
        "machine on the Python and the Rust path, `compiler.wasm` and the compilation of "
        "`model.wasm` by V8 on a WebAssembly path. `instantiate` is a new instance of the "
        "compiled model with its engine, `simulate` the timed simulation of the task.",
        "- A ratio is shown only where the WebAssembly row agreed with the Python path "
        "(`agreement.python` of its measurement, written by `native check`: the scaled "
        "criterion of two model backends on the simulation `agreement`, and Chromium and Node "
        "bit for bit with each other); `agrees` says whether the values were equal bit for bit.",
        "",
    ]
    return "\n".join(lines)


def write_page(found: Sequence[Model], page: Path) -> None:
    """Write the tables between the markers `START` and `END` of a page.

    Raises:
        ValueError: for a page without the markers.
    """
    text = page.read_text(encoding="utf-8")
    if START not in text or END not in text:
        raise ValueError(
            f"{page} has no markers of the WebAssembly paths ({START!r}, {END!r})."
        )
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    page.write_text(
        f"{head}{START}\n\n{wrapped(markdown(found))}\n{END}{tail}", encoding="utf-8"
    )

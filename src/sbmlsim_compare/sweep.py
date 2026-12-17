"""The sweep over the output times: how `simulate` scales with the output grid.

Every table of the benchmark measures one output grid, 101 output times,
which says nothing about how an engine scales with the output. The sweep
(`benchmark.SWEEP_POINTS`, `python -m sbmlsim_compare.benchmark --sweep`)
measures the timed simulation of every model of the benchmark at 8, 16, 32,
64, 128, 256, 512, 1024, 2048, 4096 and 8192 output times and writes every
count under a corpus of its own, `sweep-8` to `sweep-8192`: the published data
keys an entry by its dataset, model, engine and path and drops a repeat
without a word, so one model measured at every count under one dataset would
be one entry and ten silently dropped repeats.

This module reads those measurements back (`points_of`), draws them
(`figure`, a panel per model, the seconds of the timed simulation over the
output times, both logarithmic, a line per engine) and writes the section of
the page (`markdown`). A count whose measurement failed is absent from its
corpus, so its line has a gap there and no value of another count is ever
drawn in its place.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from sbmlsim_compare import benchmark
from sbmlsim_compare import measurement as m
from sbmlsim_compare.palette import engine_colour, engine_name

#: the marker of the start of the section in the page of the benchmark
START: Final = (
    "<!-- the sweep over the output times, written by `report --sweep-page` -->"
)

#: the marker of its end
END: Final = "<!-- the end of the sweep over the output times -->"

#: the width of the figure and its fonts, the ones of the other figures of
#: the page
FIGURE_WIDTH: Final = benchmark.FIGURE_WIDTH


@dataclass(frozen=True)
class Point:
    """One measurement of the sweep: a model, an engine and a count.

    Attributes:
        model: the id of the model.
        engine: the engine.
        path: the row of the measurement (`measurement.row_path`), `python`
            for the sweep, `python-jit` for the JIT of the engine core.
        points: the output times of the simulation.
        seconds: the median of the timed simulation.
    """

    model: str
    engine: str
    path: str
    points: int
    seconds: float

    @property
    def series(self) -> str:
        """Get the line of the point: its engine, followed by its row for another one than `python` (`core/python-jit`)."""
        return self.engine if self.path == "python" else f"{self.engine}/{self.path}"


def series_name(series: str) -> str:
    """Get the name of a line of the sweep, e.g. `sbmlsim-core (python-jit)`."""
    engine, _, path = series.partition("/")
    return f"{engine_name(engine)} ({path})" if path else engine_name(engine)


def points_of(documents: Iterable[Mapping[str, Any]]) -> list[Point]:
    """Get the measurements of the sweep of a run.

    A measurement without a median of `simulate`, e.g. an engine which is not
    installed or a model it refuses, is left out: its count has a gap in the
    figure rather than a value which was never measured.

    Args:
        documents: the measurements of a run.

    Returns:
        The points, in the order of the models of the benchmark, of the
        engines and of the counts.
    """
    found: list[Point] = []
    for document in documents:
        corpus = str(document["corpus"]["name"])
        if not benchmark.is_sweep(corpus):
            continue
        timing = (document.get("timings") or {}).get("simulate") or {}
        median = timing.get("median")
        if median is None or not math.isfinite(float(median)):
            continue
        found.append(
            Point(
                model=str(document["model"]["id"]),
                engine=str(document["engine"]["name"]),
                path=m.row_path(document),
                points=int(corpus[len(benchmark.SWEEP_PREFIX) :]),
                seconds=float(median),
            )
        )
    order = list(benchmark.MODELS)
    engines = [engine.value for engine in benchmark.ENGINES]
    return sorted(
        found,
        key=lambda p: (
            order.index(p.model) if p.model in order else len(order),
            p.model,
            engines.index(p.engine) if p.engine in engines else len(engines),
            m.path_order(p.path),
            p.points,
        ),
    )


def scaling(found: Sequence[Point]) -> dict[tuple[str, str], float]:
    """Get the factor the timed simulation grows by over the counts of a model and line (`Point.series`).

    The largest count of a line divided by its smallest, the plain statement
    of the figure: 1 is an engine whose simulation does not depend on the
    output at all, and the factor of the counts (128 for 8 to 1024) is one
    whose cost is the output.

    Args:
        found: the points.

    Returns:
        The factor by model and line, for a line of at least two counts.
    """
    lines: dict[tuple[str, str], list[Point]] = {}
    for point in found:
        lines.setdefault((point.model, point.series), []).append(point)
    grown: dict[tuple[str, str], float] = {}
    for key, points in lines.items():
        ordered = sorted(points, key=lambda p: p.points)
        if len(ordered) < 2 or ordered[0].seconds <= 0.0:
            continue
        grown[key] = ordered[-1].seconds / ordered[0].seconds
    return grown


def figure(found: Sequence[Point], path: Path, dpi: float = 200) -> list[Path]:
    """Draw the sweep: a panel per model, the simulation over the output times.

    Both axes are logarithmic, so a line whose cost is the output is a
    straight line of slope one and an engine which does not depend on the
    output is flat. Every engine keeps its colour of the page.

    Args:
        found: the points.
        path: the SVG to write; the PNG is written beside it.
        dpi: the resolution of the PNG.

    Returns:
        The files written.

    Raises:
        ValueError: if the sweep has no point.
    """
    from sbmlsim.plot.chart import Chart, ChartAxis

    if not found:
        raise ValueError("The sweep measured nothing.")
    models = list(dict.fromkeys(p.model for p in found))
    engines = list(dict.fromkeys(p.series for p in found))
    columns = min(len(models), 3)
    rows = -(-len(models) // columns)
    chart = Chart(
        width=FIGURE_WIDTH,
        height=90 + 260 * rows,
        title="The timed simulation over the output times",
        rows=rows,
        columns=columns,
        wspace=0.22,
        hspace=0.45,
        fonts=benchmark.FIGURE_FONTS,
        legends=[{"groups": engines, "position": "bottom", "frame": False}],
    )
    counts = sorted({p.points for p in found})
    for k, model in enumerate(models):
        values = [p.seconds for p in found if p.model == model]
        plot = chart.plot(
            k // columns,
            k % columns,
            title=model,
            x=ChartAxis(
                label="output times",
                scale="log",
                grid=True,
                min=counts[0] / 1.5,
                max=counts[-1] * 1.5,
                ticks=list(counts),
                # every other count is labelled: eight labels of up to four
                # digits run into one another in a panel of a third of the
                # width, and the grid lines carry the ones between
                tick_labels=[
                    str(c) if j % 2 == 0 else "" for j, c in enumerate(counts)
                ],
            ),
            # every panel has the times of its own model, which are orders
            # apart between the models, so every panel labels its own axis:
            # a panel which showed the ticks of its neighbour would be read
            # off by a factor of a thousand
            y=benchmark.log_axis(values, "simulate", benchmark.seconds_tick),
            legend=k == 0,
        )
        for series in engines:
            line = sorted(
                (p for p in found if p.model == model and p.series == series),
                key=lambda p: p.points,
            )
            if not line:
                continue
            plot.curve(
                [float(p.points) for p in line],
                [p.seconds for p in line],
                label=series_name(series) if k == 0 else None,
                legend=series,
                # another row of an engine, e.g. its JIT, in its colour, dashed
                line="dashed" if "/" in series else "solid",
                width=1.8,
                marker="circle",
                color=engine_colour(line[0].engine),
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    chart.save(path)
    png = path.with_suffix(".png")
    chart.save(png, dpi=dpi)
    return [path, png]


def markdown(found: Sequence[Point], figure_path: str) -> str:
    """Get the section of the page: what the sweep measures and the factor of every line.

    Args:
        found: the points.
        figure_path: the path of the figure as the page links it.

    Returns:
        The markdown between `START` and `END`, without them.
    """
    if not found:
        return (
            "No run with a sweep over the output times is published yet, so this "
            "section has no figure."
        )
    counts = sorted({p.points for p in found})
    models = list(dict.fromkeys(p.model for p in found))
    engines = list(dict.fromkeys(p.series for p in found))
    grown = scaling(found)
    lines = [
        f"The timed simulation of every model at {', '.join(str(c) for c in counts[:-1])} "
        f"and {counts[-1]} output times, the measurement of the sweep "
        f"(`benchmark --sweep`). Both axes are logarithmic, so an engine whose cost "
        f"is the output is a straight line of slope one and one which does not "
        f"depend on the output is flat.",
        "",
        f"![The timed simulation over the output times]({figure_path})",
        "",
        f"The factor from {counts[0]} to {counts[-1]} output times, "
        f"{counts[-1] // counts[0]} times the output:",
        "",
        "| model | " + " | ".join(series_name(e) for e in engines) + " |",
        "| --- | " + " | ".join("---:" for _ in engines) + " |",
    ]
    for model in models:
        cells = []
        for engine in engines:
            factor = grown.get((model, engine))
            cells.append("-" if factor is None else f"{factor:.2f}")
        lines.append(f"| {model} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def write_page(found: Sequence[Point], page: Path, figure_path: str) -> None:
    """Write the section of the sweep into the page of the benchmark, between `START` and `END`.

    Args:
        found: the points.
        page: the page.
        figure_path: the path of the figure as the page links it.

    Raises:
        ValueError: for a page without the markers.
    """
    text = page.read_text(encoding="utf-8")
    if START not in text or END not in text:
        raise ValueError(f"{page} has no markers of the sweep ({START!r}, {END!r}).")
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    page.write_text(
        f"{head}{START}\n\n{markdown(found, figure_path)}\n\n{END}{tail}",
        encoding="utf-8",
    )

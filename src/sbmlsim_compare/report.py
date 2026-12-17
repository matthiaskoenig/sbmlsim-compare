"""The report of a directory of measurements: a summary per corpus and engine, in markdown.

For every corpus a table of the engines: the models measured, their outcomes,
how many agree with the reference of the corpus and with the engine core, the
largest relative difference to the core and the median times of the phases;
then the versions of the engines and of the corpus the measurements name.
"""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from typing import Any

from sbmlsim_compare import measurement as m
from sbmlsim_compare.backends import ENGINES
from sbmlsim_compare.baselines import outcome
from sbmlsim_compare.palette import engine_name


def _number(value: float | None) -> str:
    """Get a number of a table, `-` without one."""
    return "-" if value is None else f"{value:.3g}"


def _count(agreements: list[Mapping[str, Any]]) -> str:
    """Get how many agreements passed, `-` without one."""
    if not agreements:
        return "-"
    return f"{sum(a['passed'] for a in agreements)} of {len(agreements)}"


def summary(documents: Iterable[Mapping[str, Any]]) -> str:
    """Get the summary of measurements in markdown.

    Args:
        documents: the measurements.

    Returns:
        A section per corpus, in the order of their names.
    """
    by_corpus: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for document in documents:
        by_corpus[document["corpus"]["name"]].append(document)
    sections = []
    for corpus in sorted(by_corpus):
        group = by_corpus[corpus]
        versions = sorted({d["corpus"]["version"] for d in group})
        engines = [e for e in ENGINES if any(d["engine"]["name"] == e for d in group)]
        lines = [
            f"## {corpus}",
            "",
            f"Version {', '.join(versions)}.",
            "",
            "| engine | version | path | models | outcomes | reference passed | sbmlsim-core passed | max rel. diff. to sbmlsim-core | median load s | median simulate s |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for engine in engines:
            for path in sorted(
                {m.row_path(d) for d in group if d["engine"]["name"] == engine},
                key=m.path_order,
            ):
                rows = [
                    d
                    for d in group
                    if d["engine"]["name"] == engine and m.row_path(d) == path
                ]
                outcomes = Counter(outcome(d) for d in rows)
                reference = [
                    d["agreement"]["reference"]
                    for d in rows
                    if d["agreement"].get("reference")
                ]
                core = [
                    d["agreement"]["core"] for d in rows if d["agreement"].get("core")
                ]
                rel = [c["max_rel"] for c in core if c.get("max_rel") is not None]
                timings = {
                    phase: [
                        d["timings"][phase]["median"]
                        for d in rows
                        if phase in d["timings"]
                    ]
                    for phase in ("load", "simulate")
                }
                version = ", ".join(sorted({str(d["engine"]["version"]) for d in rows}))
                lines.append(
                    f"| {engine_name(engine)} | {version} | {path} | {len(rows)} | "
                    + ", ".join(f"{k} {v}" for k, v in sorted(outcomes.items()))
                    + f" | {_count(reference)}"
                    + f" | {_count(core)}"
                    + f" | {_number(max(rel) if rel else None)}"
                    + f" | {_number(statistics.median(timings['load']) if timings['load'] else None)}"
                    + f" | {_number(statistics.median(timings['simulate']) if timings['simulate'] else None)} |"
                )
        sections.append("\n".join(lines))
    return "\n\n".join(sections) + "\n"

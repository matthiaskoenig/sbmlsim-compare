"""The baselines of the corpora: the outcome of every model per engine.

A baseline is `baselines/<corpus>/<engine>.json` of the repository: the
corpus, its version, the engine, the versions of the engine its outcomes were
measured with (`engine_versions`, absent in a baseline written before they
were recorded), the number of models and of the ones which pass, and the
outcome of every model (`outcomes`), e.g. `pass`, `tolerance` or
`not_read`. It is written from the measurements of a run (`write`) and a
run is checked against it (`differences`), so a change of an engine, of
sbmlsim-core or of the package which changes an outcome shows up as a
difference.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

#: the outcome of a model which passes
PASS = "pass"


def outcome(document: Mapping[str, Any]) -> str:
    """Get the outcome of a measurement in the words of its corpus."""
    status = document["status"]
    return str(status.get("outcome") or status["code"])


def group(
    documents: Iterable[Mapping[str, Any]],
) -> dict[tuple[str, str, str], dict[str, str]]:
    """Get the outcomes of measurements by corpus, version and engine, keyed by model.

    The baselines are the outcomes of the corpora on the Python path: a
    measurement of the native benchmark (a native path, or a task of
    `sbmlsim_compare.native`) is checked by its equivalence check and never
    enters a baseline.
    """
    groups: dict[tuple[str, str, str], dict[str, str]] = defaultdict(dict)
    for document in documents:
        if document.get("path", "python") != "python" or "task" in document:
            continue
        key = (
            document["corpus"]["name"],
            document["corpus"]["version"],
            document["engine"]["name"],
        )
        groups[key][str(document["model"]["id"])] = outcome(document)
    return groups


def engine_versions(
    documents: Iterable[Mapping[str, Any]],
) -> dict[tuple[str, str, str], list[str]]:
    """Get the versions of the engine of the measurements of every baseline, keyed as `group`."""
    found: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    for document in documents:
        if document.get("path", "python") != "python" or "task" in document:
            continue
        key = (
            document["corpus"]["name"],
            document["corpus"]["version"],
            document["engine"]["name"],
        )
        if document["engine"].get("version"):
            found[key].add(str(document["engine"]["version"]))
    return {key: sorted(values) for key, values in found.items()}


def baseline(
    corpus: str,
    version: str,
    engine: str,
    outcomes: Mapping[str, str],
    versions: Iterable[str] = (),
) -> dict[str, Any]:
    """Get the baseline of the outcomes of an engine on a corpus, with the versions of the engine."""
    ordered = dict(sorted(outcomes.items()))
    content: dict[str, Any] = {"corpus": corpus, "version": version, "engine": engine}
    if sorted(versions):
        content["engine_versions"] = sorted(set(versions))
    return {
        **content,
        "n_models": len(ordered),
        "n_passed": sum(1 for value in ordered.values() if value == PASS),
        "outcomes": ordered,
    }


def path_of(directory: Path, corpus: str, engine: str) -> Path:
    """Get the file of a baseline."""
    return Path(directory) / corpus / f"{engine}.json"


def read(directory: Path, corpus: str, engine: str) -> dict[str, Any] | None:
    """Read a baseline, `None` without one."""
    path = path_of(directory, corpus, engine)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def write(documents: Iterable[Mapping[str, Any]], directory: Path) -> list[Path]:
    """Write the baselines of measurements, one per corpus and engine.

    A baseline of a run of a part of a corpus keeps the outcomes of the
    models which were not run, from the baseline it replaces, when the
    version of the corpus is the same.

    Returns:
        The files written.
    """
    documents = list(documents)
    written = []
    measured = engine_versions(documents)
    for key, outcomes in sorted(group(documents).items()):
        corpus, version, engine = key
        previous = read(directory, corpus, engine)
        versions = measured.get(key, [])
        content = baseline(corpus, version, engine, outcomes, versions)
        if previous is not None and previous.get("version") == version:
            merged = {**previous.get("outcomes", {}), **outcomes}
            # the outcomes kept from the baseline keep their versions
            kept = (
                previous.get("engine_versions", [])
                if len(merged) > len(outcomes)
                else []
            )
            content = baseline(corpus, version, engine, merged, [*kept, *versions])
            if previous.get("unstable"):
                content["unstable"] = previous["unstable"]
        path = path_of(directory, corpus, engine)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content, indent=1) + "\n", encoding="utf-8")
        written.append(path)
    return written


def differences(
    documents: Iterable[Mapping[str, Any]],
    directory: Path,
    full: bool = False,
    any_version: bool = False,
    corpus: str | None = None,
    engines: Iterable[str] | None = None,
) -> list[str]:
    """Get every outcome of measurements which differs from its baseline.

    A model which the baseline does not have, an engine without a baseline
    and a baseline of another version of the corpus are differences as well.

    Args:
        documents: the measurements.
        directory: the directory of the baselines.
        full: the measurements are a run of every model of the corpus, so a
            model of the baseline which the run did not measure, e.g. one a
            new format of the corpus lost, is a difference too.
        any_version: the run is of another version of the corpus than the
            baseline, e.g. the head of a repository of models: the outcomes
            of the models the baseline has are compared and a model it does
            not have is no difference.
        corpus: the corpus of a full run, which names the baselines a run
            without measurements is compared with; the corpora of the
            measurements without.
        engines: the engines of a full run: an engine with a baseline of the
            corpus but no measurement is a difference for every model of its
            baseline; every engine with a baseline of the corpus without.

    Returns:
        A line per difference, empty when every outcome is the one of its
        baseline.
    """
    documents = list(documents)
    lines = []
    groups = group(documents)
    if full:
        lines.extend(_unmeasured(groups, directory, corpus, engines))
    for (corpus, version, engine), outcomes in sorted(groups.items()):
        previous = read(directory, corpus, engine)
        if previous is None:
            lines.append(f"{corpus} {engine}: no baseline")
            continue
        if previous.get("version") != version and not any_version:
            lines.append(
                f"{corpus} {engine}: the baseline is of the version "
                f"{previous.get('version')}, the run of {version}"
            )
            continue
        expected = previous.get("outcomes", {})
        unstable = previous.get("unstable", {})
        for model_id, value in sorted(outcomes.items()):
            if value in unstable.get(model_id, {}).get("outcomes", ()):
                continue
            if any_version and model_id not in expected:
                continue
            if expected.get(model_id) != value:
                lines.append(
                    f"{corpus} {engine} {model_id}: {value}, the baseline "
                    f"{expected.get(model_id, 'has no outcome')}"
                )
        if full:
            lines.extend(
                f"{corpus} {engine} {model_id}: not measured, the baseline {value}"
                for model_id, value in sorted(expected.items())
                if model_id not in outcomes
            )
    return lines


def _unmeasured(
    groups: Mapping[tuple[str, str, str], Mapping[str, str]],
    directory: Path,
    corpus: str | None,
    engines: Iterable[str] | None,
) -> list[str]:
    """Get the differences of the engines of a full run which measured nothing.

    An engine which has a baseline of the corpus but not one measurement, e.g.
    after every shard of its run failed, has measured none of the models of
    its baseline; a check which only looked at the measurements would pass.
    """
    corpora = {corpus} if corpus else {key[0] for key in groups}
    if not corpora:
        return ["nothing was measured"]
    measured = {(key[0], key[2]) for key in groups}
    lines = []
    for name in sorted(corpora):
        if engines is None:
            folder = Path(directory) / name
            names = sorted(p.stem for p in folder.glob("*.json"))
        else:
            names = sorted(set(engines))
        for engine in names:
            if (name, engine) in measured:
                continue
            previous = read(directory, name, engine)
            if previous is None:
                continue
            expected = previous.get("outcomes", {})
            lines.append(
                f"{name} {engine}: not measured, the baseline has "
                f"{len(expected)} models"
            )
            lines.extend(
                f"{name} {engine} {model_id}: not measured, the baseline {value}"
                for model_id, value in sorted(expected.items())
            )
    return lines

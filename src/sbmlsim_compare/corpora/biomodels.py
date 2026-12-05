"""The corpus of BioModels: the curated entries with a SED-ML time course.

The entries are pinned in a committed list, `resources/biomodels.json`, which
`select` writes from the REST API of BioModels (`API`): every manually curated
entry with its latest revision, the SHA-256 of its SBML and of its SED-ML, and
whether it is run. An entry is

- `usable`: its SED-ML has a task of a `uniformTimeCourse` on the SBML of the
  entry which the runner expresses (`simulation`: the start, the output start,
  the end and the steps, the changes of the model and the variables of the
  data generators of the task as selections);
- `no_simulation`: it has no SED-ML;
- `not_expressible`: its SED-ML has no such task, with the reason
  (`reason`), e.g. a `repeatedTask` only, a change of the model other than a
  `changeAttribute` of a value or another model than the SBML of the entry;
- `no_sbml`: its main file is no SBML.

No entry is dropped silently: the list holds every curated entry. A refresh
of the list is `python -m sbmlsim_compare select biomodels`, whose result is a
reviewed diff of the list. The version of the corpus is the first 12 hex
digits of the SHA-256 of the entries of the list, so a new list is a new
directory of the cache.

The SBML and the SED-ML of a usable entry are downloaded at their pinned
revision into `~/.cache/sbmlsim-compare/biomodels/<version>/<entry>/` when a
run first needs them (`entries`), so the smoke set downloads three entries,
and their SHA-256 is checked (`SBMLSIM_COMPARE_BIOMODELS` points at such a
directory instead). A usable entry is one time course (`timecourse.run_engines`):
no reference values exist, so every engine is compared with the engine core.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator, Mapping, Sequence
from importlib import resources
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare.corpora import cache, timecourse

logger = logging.getLogger(__name__)

#: the name of the corpus
CORPUS: Final = "biomodels"

#: the REST API of BioModels
API: Final = "https://www.biomodels.org"

#: the query of the curated entries
QUERY: Final = 'curationstatus:"Manually curated"'

#: the environment variable of a directory of the files instead of the cache
PATH_VARIABLE: Final = "SBMLSIM_COMPARE_BIOMODELS"

#: the version of the format of the list
SELECTION_SCHEMA: Final = "biomodels-selection/1"

#: the name of the committed list in the resources of the package
SELECTION_FILE: Final = "biomodels.json"

USABLE: Final = "usable"
NO_SIMULATION: Final = "no_simulation"
NOT_EXPRESSIBLE: Final = "not_expressible"
NO_SBML: Final = "no_sbml"

#: the statuses of an entry, in the order of the counts of the list
STATUSES: Final = (USABLE, NO_SIMULATION, NOT_EXPRESSIBLE, NO_SBML)

#: the entries of the smoke set
SMOKE: Final = ("BIOMD0000000001", "BIOMD0000000010", "BIOMD0000000012")

#: the seconds between two requests
PAUSE: Final = 0.2

#: the attributes of an SBML element a `changeAttribute` sets, and the
#: selection of the value it sets
_ATTRIBUTES: Final[dict[tuple[str, str], str]] = {
    ("parameter", "value"): "{id}",
    ("compartment", "size"): "{id}",
    ("compartment", "volume"): "{id}",
    ("species", "initialConcentration"): "[{id}]",
    ("species", "initialAmount"): "{id}",
}

_TARGET = re.compile(
    r"^/sbml:sbml/sbml:model/sbml:listOf\w+/sbml:(?P<kind>\w+)"
    r"\[@id=['\"](?P<id>[^'\"]+)['\"]\](?:/@(?P<attribute>\w+))?$"
)


class NotExpressible(ValueError):
    """A SED-ML file whose time course the runner does not express."""


# -- the selection -----------------------------------------------------------


def _local(tag: str) -> str:
    """Get the name of an XML element without its namespace."""
    return tag.rsplit("}", 1)[-1]


def _children(element: ET.Element, name: str) -> list[ET.Element]:
    """Get the elements of a name below an element, at any depth."""
    return [e for e in element.iter() if _local(e.tag) == name]


def _species_only_substance(sbml: str) -> set[str]:
    """Get the species of an SBML which have only substance units."""
    try:
        root = ET.fromstring(sbml)
    except ET.ParseError:
        return set()
    return {
        s.get("id", "")
        for s in _children(root, "species")
        if s.get("hasOnlySubstanceUnits") == "true"
    }


def _selection(target: str, only_substance: set[str]) -> str | None:
    """Get the selection of the XPath of a variable of SED-ML, `None` for another."""
    match = _TARGET.match(target.strip())
    if match is None or match["attribute"] is not None:
        return None
    sid = match["id"]
    if match["kind"] == "species":
        return sid if sid in only_substance else f"[{sid}]"
    if match["kind"] in ("parameter", "compartment", "reaction"):
        return sid
    return None


def _float(text: str, what: str) -> float:
    """Get the number of the text of an attribute, refusing one which is none."""
    try:
        return float(text)
    except ValueError:
        raise NotExpressible(f"the {what} '{text}' is no number") from None


def _number(element: ET.Element, *names: str) -> float:
    """Get the first of the numbers of attributes of an element."""
    for name in names:
        if element.get(name) is not None:
            return _float(element.get(name, ""), f"{name} of the {_local(element.tag)}")
    raise NotExpressible(f"the {_local(element.tag)} has none of {', '.join(names)}")


def _model_changes(
    model: ET.Element, models: Mapping[str, ET.Element], sbml_file: str
) -> dict[str, float]:
    """Get the changes of a model of SED-ML on the SBML of the entry, following its sources."""
    changes: dict[str, float] = {}
    seen: set[str] = set()
    current: ET.Element | None = model
    chain: list[ET.Element] = []
    while current is not None:
        mid = current.get("id", "")
        if mid in seen:
            raise NotExpressible(f"the model '{mid}' is its own source")
        seen.add(mid)
        chain.append(current)
        source = current.get("source", "")
        if source.startswith("#"):
            source = source[1:]
        if source in models:
            current = models[source]
            continue
        name = urllib.parse.unquote(source.rsplit("/", 1)[-1])
        if name != sbml_file and not source.startswith("urn:miriam:biomodels.db:"):
            raise NotExpressible(
                f"the model '{mid}' is '{source}' and not the SBML of the entry"
            )
        current = None
    for element in reversed(chain):
        for change in element:
            if _local(change.tag) != "listOfChanges":
                continue
            for item in change:
                kind = _local(item.tag)
                if kind != "changeAttribute":
                    raise NotExpressible(f"the model has a change '{kind}'")
                match = _TARGET.match(item.get("target", "").strip())
                if match is None or match["attribute"] is None:
                    raise NotExpressible(
                        f"the change of '{item.get('target')}' is no value"
                    )
                key = (match["kind"], match["attribute"])
                if key not in _ATTRIBUTES:
                    raise NotExpressible(
                        f"the change of the {match['attribute']} of a {match['kind']}"
                    )
                target = _ATTRIBUTES[key].format(id=match["id"])
                changes[target] = _float(
                    item.get("newValue", "nan"), f"newValue of '{target}'"
                )
    return changes


def parse_sedml(text: str, sbml_file: str, sbml: str = "") -> dict[str, Any]:
    """Get the time course of a SED-ML file of an entry.

    The first task of a `uniformTimeCourse` on the SBML of the entry, in the
    order of the file, whose data generators name a selection: its start
    (`initialTime`), output start, end and steps (`numberOfSteps`, or
    `numberOfPoints` of level 1 version 1 to 3, which are steps as well), the
    values its model changes and the variables of the data generators of the
    task as selections (`time` first, a species its concentration `[S]`
    unless it has only substance units), with the targets of the variables
    it does not read (`dropped`). A task whose variables name no selection,
    e.g. one whose outputs are of a `repeatedTask` over it (a scan), is not
    expressed, so an entry never compares the time alone.

    Args:
        text: the SED-ML.
        sbml_file: the name of the SBML file of the entry.
        sbml: the SBML, which tells the species of only substance units.

    Returns:
        The simulation of the entry.

    Raises:
        NotExpressible: with the reason, for a file without such a task.
    """
    try:
        root = ET.fromstring(text)
    except ET.ParseError as err:
        raise NotExpressible(f"the SED-ML is no XML: {err}") from err
    models = {e.get("id", ""): e for e in _children(root, "model")}
    simulations = {
        e.get("id", ""): e
        for e in root.iter()
        if _local(e.tag) in ("uniformTimeCourse", "oneStep", "steadyState", "analysis")
    }
    only_substance = _species_only_substance(sbml)
    reasons: list[str] = []
    tasks = _children(root, "task")
    if not tasks:
        kinds = sorted({_local(e.tag) for e in _children(root, "repeatedTask")})
        raise NotExpressible(
            "the SED-ML has no task" + (f", only a {kinds[0]}" if kinds else "")
        )
    for task in tasks:
        tid = task.get("id", "")
        simulation = simulations.get(task.get("simulationReference", ""))
        if simulation is None or _local(simulation.tag) != "uniformTimeCourse":
            kind = "none" if simulation is None else _local(simulation.tag)
            reasons.append(f"the task '{tid}' is a simulation of {kind}")
            continue
        model = models.get(task.get("modelReference", ""))
        if model is None:
            reasons.append(f"the task '{tid}' has no model")
            continue
        try:
            changes = _model_changes(model, models, sbml_file)
            start = _number(simulation, "initialTime")
            output_start = _number(simulation, "outputStartTime")
            end = _number(simulation, "outputEndTime")
            number = _number(simulation, "numberOfSteps", "numberOfPoints")
            if not math.isfinite(number):
                raise NotExpressible(f"the number of steps is {number:g}")
            steps = int(number)
        except NotExpressible as err:
            reasons.append(f"the task '{tid}': {err}")
            continue
        if not (start <= output_start <= end) or steps < 1 or end <= start:
            reasons.append(
                f"the task '{tid}' runs from {start:g} over {output_start:g} to "
                f"{end:g} in {steps} steps"
            )
            continue
        selections = ["time"]
        dropped: list[str] = []
        for variable in _children(root, "variable"):
            if variable.get("taskReference") != tid:
                continue
            if variable.get("symbol", "").endswith(":time"):
                continue
            target = variable.get("target", "")
            selection = _selection(target, only_substance)
            if selection is None:
                dropped.append(target or variable.get("symbol", ""))
            elif selection not in selections:
                selections.append(selection)
        if len(selections) == 1:
            repeated = sorted(
                r.get("id", "")
                for r in _children(root, "repeatedTask")
                if any(sub.get("task") == tid for sub in _children(r, "subTask"))
            )
            if repeated:
                reasons.append(
                    f"the outputs of the task '{tid}' are of the repeatedTask "
                    f"'{repeated[0]}' over it"
                )
            elif dropped:
                reasons.append(
                    f"no variable of the task '{tid}' names a selection the runner "
                    f"reads ({', '.join(dropped[:3])})"
                )
            else:
                reasons.append(f"no variable of the task '{tid}' names a selection")
            continue
        algorithm = next(
            (a.get("kisaoID") for a in _children(simulation, "algorithm")), None
        )
        return {
            "task": tid,
            "start": start,
            "output_start": output_start,
            "end": end,
            "steps": steps,
            "changes": changes,
            "selections": selections,
            "dropped": dropped,
            "algorithm": algorithm,
        }
    raise NotExpressible("; ".join(reasons) or "the SED-ML has no time course")


#: the tries of a request which the API answers with too many requests or an
#: error of the server, the seconds before the first retry, doubled, and the
#: most seconds of one wait; the API limits the rate of every client of a run,
#: which waits for minutes and not seconds
TRIES: Final = 10
BACKOFF: Final = 5.0
MAX_BACKOFF: Final = 300.0


def _now() -> float:
    """Get the seconds since the epoch, which the tests fix."""
    return time.time()


def retry_after(value: str | None, now: float | None = None) -> float | None:
    """Get the seconds of a `Retry-After` header, its seconds or its HTTP date.

    Returns:
        The seconds to wait, at most `MAX_BACKOFF`, `None` without a header
        or for one which is neither.
    """
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return min(float(value), MAX_BACKOFF)
    import email.utils

    try:
        date = email.utils.parsedate_to_datetime(value)
    except TypeError, ValueError:
        return None
    seconds = date.timestamp() - (_now() if now is None else now)
    return min(max(seconds, 0.0), MAX_BACKOFF)


def _request(url: str, accept: str | None = None) -> bytes:
    """Get the content of a URL, retried while the API asks to wait or fails.

    An answer of too many requests (429) or of an error of the server waits
    for the time of its `Retry-After`, else for the backoff, doubled after
    every try up to `MAX_BACKOFF`.
    """
    import urllib.error

    headers = {"User-Agent": "sbmlsim-compare"}
    if accept:
        headers["Accept"] = accept
    delay = BACKOFF
    for attempt in range(TRIES):
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=cache.TIMEOUT) as response:
                return response.read()
        except urllib.error.HTTPError as err:
            if err.code not in (429, 500, 502, 503, 504) or attempt == TRIES - 1:
                raise
            asked = retry_after(err.headers.get("Retry-After") if err.headers else None)
            err.close()
            seconds = asked if asked is not None else delay
            logger.info("%s answered %s, retried in %g s", url, err.code, seconds)
            time.sleep(seconds)
            delay = min(delay * 2, MAX_BACKOFF)
    raise AssertionError("unreachable")


def _get_json(url: str) -> Any:
    """Get the JSON of a URL of the API."""
    return json.loads(_request(url, "application/json").decode("utf-8"))


def _get_bytes(url: str) -> bytes:
    """Get the content of a URL."""
    return _request(url)


def file_url(entry: str, revision: int, name: str) -> str:
    """Get the URL of a file of a revision of an entry."""
    quoted = urllib.parse.quote(name)
    return f"{API}/model/download/{entry}.{revision}?filename={quoted}"


def curated_ids(get: Callable[[str], Any] = _get_json, page: int = 100) -> list[str]:
    """Get the ids of the curated entries, sorted."""
    ids: list[str] = []
    offset = 0
    query = urllib.parse.quote(QUERY)
    while True:
        answer = get(
            f"{API}/search?query={query}&numResults={page}&offset={offset}&format=json"
        )
        found = [str(model["id"]) for model in answer.get("models", [])]
        ids.extend(found)
        offset += page
        if not found or offset >= int(answer.get("matches", 0)):
            break
    return sorted(set(ids))


def _sha256(content: bytes) -> str:
    """Get the SHA-256 of bytes."""
    return hashlib.sha256(content).hexdigest()


def select_entry(
    entry: str,
    get: Callable[[str], Any] = _get_json,
    download: Callable[[str], bytes] = _get_bytes,
) -> dict[str, Any]:
    """Get the line of the list of an entry, see the module.

    Args:
        entry: the id of the entry.
        get: gets the JSON of a URL.
        download: gets the content of a URL.

    Returns:
        The entry: its id, name, revision, SBML and SED-ML files with their
        SHA-256, status, reason and simulation.
    """
    info = get(f"{API}/{entry}?format=json")
    revisions = info.get("history", {}).get("revisions", [])
    revision = max((int(r["version"]) for r in revisions), default=1)
    files = info.get("files", {})
    main = files.get("main", [])
    line: dict[str, Any] = {
        "id": entry,
        "name": info.get("name", ""),
        "revision": revision,
        "format": info.get("format", {}).get("name"),
        "sbml": None,
        "sedml": None,
        "status": NO_SBML,
        "reason": None,
        "simulation": None,
    }
    sbml = next(
        (f for f in main if str(f.get("name", "")).lower().endswith(".xml")),
        main[0] if main else None,
    )
    if line["format"] != "SBML" or sbml is None:
        line["reason"] = f"the main file is {line['format'] or 'no file'}, not SBML"
        return line
    line["sbml"] = {"file": sbml["name"], "sha256": sbml.get("sha256sum")}
    sedmls = sorted(
        (
            f
            for f in files.get("additional", [])
            if str(f.get("name", "")).lower().endswith(".sedml")
        ),
        key=lambda f: str(f["name"]),
    )
    if not sedmls:
        line["status"] = NO_SIMULATION
        line["reason"] = "the entry has no SED-ML"
        return line
    sbml_text = download(file_url(entry, revision, sbml["name"])).decode(
        "utf-8", "replace"
    )
    reasons = []
    for sedml in sedmls:
        content = download(file_url(entry, revision, sedml["name"]))
        try:
            simulation = parse_sedml(
                content.decode("utf-8", "replace"), sbml["name"], sbml_text
            )
        except NotExpressible as err:
            reasons.append(f"{sedml['name']}: {err}")
            continue
        line["sedml"] = {"file": sedml["name"], "sha256": _sha256(content)}
        line["status"] = USABLE
        line["simulation"] = simulation
        return line
    line["sedml"] = {"file": sedmls[0]["name"], "sha256": sedmls[0].get("sha256sum")}
    line["status"] = NOT_EXPRESSIBLE
    line["reason"] = "; ".join(reasons)[:500]
    return line


def version_of(entries: Sequence[Mapping[str, Any]]) -> str:
    """Get the version of a list: the first 12 hex digits of the SHA-256 of its entries."""
    text = json.dumps(list(entries), sort_keys=True, separators=(",", ":"))
    return _sha256(text.encode("utf-8"))[:12]


def selection(
    entries: Sequence[Mapping[str, Any]], selected: str | None = None
) -> dict[str, Any]:
    """Get the list of entries as it is committed, with its counts and version."""
    ordered = sorted(entries, key=lambda e: str(e["id"]))
    counts = dict.fromkeys(STATUSES, 0)
    for entry in ordered:
        counts[str(entry["status"])] = counts.get(str(entry["status"]), 0) + 1
    return {
        "schema": SELECTION_SCHEMA,
        "api": API,
        "query": QUERY,
        "selected": selected or time.strftime("%Y-%m-%d"),
        "version": version_of(ordered),
        "counts": {"curated": len(ordered), **counts},
        "entries": list(ordered),
    }


def select(
    out: Path,
    ids: Sequence[str] | None = None,
    get: Callable[[str], Any] = _get_json,
    download: Callable[[str], bytes] = _get_bytes,
    progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Select the entries from the API and write their list.

    Args:
        out: the file of the list, see `selection_path`.
        ids: the entries, every curated one without.
        get: gets the JSON of a URL.
        download: gets the content of a URL.
        progress: called with the line of every entry.

    Returns:
        The list written.
    """
    entries = []
    for entry in ids or curated_ids(get):
        try:
            line = select_entry(entry, get, download)
        except (OSError, json.JSONDecodeError) as err:
            # an entry the API does not answer is listed; any other error is
            # one of the parser (a SED-ML it cannot express is `NotExpressible`
            # inside `select_entry`) and stops the selection
            line = {
                "id": entry,
                "name": "",
                "revision": None,
                "format": None,
                "sbml": None,
                "sedml": None,
                "status": NO_SBML,
                "reason": f"the API did not answer: {type(err).__name__}: {err}"[:300],
                "simulation": None,
            }
        entries.append(line)
        if progress is not None:
            progress(line)
        time.sleep(PAUSE)
    content = selection(entries)
    write_selection(content, out)
    return content


def write_selection(content: Mapping[str, Any], out: Path) -> Path:
    """Write a list of entries: its fields indented and an entry per line, so a refresh is a diff of lines."""
    head = {k: v for k, v in content.items() if k != "entries"}
    lines = json.dumps(head, indent=1)[:-2]
    entries = ",\n".join(
        "  " + json.dumps(entry, separators=(",", ":")) for entry in content["entries"]
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f'{lines},\n "entries": [\n{entries}\n ]\n}}\n', encoding="utf-8")
    return out


def reparse(
    listing: Mapping[str, Any], root: Path, selected: str | None = None
) -> dict[str, Any]:
    """Get a list with the SED-ML of its usable entries parsed again, from the files of a directory.

    For a change of the parser: the pinned files of every usable entry (the
    directory of the entries, `fetch`) are read again without the API, so an
    entry the parser now refuses becomes `not_expressible` with its reason;
    the other entries are kept as they are.

    Args:
        listing: the list.
        root: the directory of its entries.
        selected: the date of the list, today without.

    Returns:
        The list, of a new version when an entry changed.
    """
    entries = []
    for entry in listing["entries"]:
        line = dict(entry)
        if entry["status"] == USABLE:
            directory = Path(root) / entry["id"]
            sbml = (directory / entry["sbml"]["file"]).read_text("utf-8", "replace")
            sedml = (directory / entry["sedml"]["file"]).read_text("utf-8", "replace")
            try:
                line["simulation"] = parse_sedml(sedml, entry["sbml"]["file"], sbml)
                line["reason"] = None
            except NotExpressible as err:
                line.update(
                    status=NOT_EXPRESSIBLE,
                    simulation=None,
                    reason=f"{entry['sedml']['file']}: {err}"[:500],
                )
        entries.append(line)
    return selection(entries, selected)


# -- the corpus --------------------------------------------------------------


def selection_path() -> Path:
    """Get the committed list of the package."""
    return Path(str(resources.files("sbmlsim_compare") / "resources" / SELECTION_FILE))


def read_selection(path: Path | None = None) -> dict[str, Any]:
    """Read a list of entries, the committed one without."""
    return json.loads((path or selection_path()).read_text(encoding="utf-8"))


def version() -> str:
    """Get the version of the committed list."""
    return str(read_selection()["version"])


def _download_entry(entry: Mapping[str, Any], directory: Path) -> None:
    """Download the SBML and the SED-ML of an entry into a directory, checked by their SHA-256.

    The files go into a staging directory next to it, which is renamed into
    place when both are there, so the directory of an entry is complete or
    missing.
    """
    if directory.is_dir():
        return
    directory.parent.mkdir(parents=True, exist_ok=True)
    staging = directory.with_name(f".{directory.name}.partial")
    staging.mkdir(exist_ok=True)
    for kind in ("sbml", "sedml"):
        pinned = entry[kind]
        path = staging / pinned["file"]
        if path.is_file() and _sha256(path.read_bytes()) == pinned.get("sha256"):
            continue
        content = _get_bytes(file_url(entry["id"], entry["revision"], pinned["file"]))
        if pinned.get("sha256") and _sha256(content) != pinned["sha256"]:
            raise OSError(
                f"The {kind} of {entry['id']}.{entry['revision']} is not the pinned "
                f"one (sha256 {_sha256(content)}, pinned {pinned['sha256']}); "
                "select the entries again."
            )
        path.write_bytes(content)
        time.sleep(PAUSE)
    if not directory.exists():
        staging.replace(directory)


def fetch(listing: Mapping[str, Any] | None = None) -> Path:
    """Get the directory of the entries of the list, which `entries` downloads when it needs them.

    The variable `PATH_VARIABLE` points at a directory of the entries instead,
    which is not downloaded into.
    """
    listing = listing or read_selection()
    return cache.corpus_path(CORPUS, str(listing["version"]), PATH_VARIABLE)


def download(root: Path, ids: Sequence[str], listing: Mapping[str, Any]) -> None:
    """Download the entries of a list which a directory of the cache lacks, one after the other."""
    if os.environ.get(PATH_VARIABLE):
        return
    usable = {e["id"]: e for e in listing["entries"] if e["status"] == USABLE}
    for entry in ids:
        _download_entry(usable[entry], Path(root) / entry)


def output_times(simulation: Mapping[str, Any]) -> tuple[float, ...]:
    """Get the output times of a time course: `steps + 1` from the output start to the end."""
    times = np.linspace(
        float(simulation["output_start"]),
        float(simulation["end"]),
        int(simulation["steps"]) + 1,
    )
    return tuple(float(t) for t in times)


def model_of(entry: Mapping[str, Any], root: Path) -> timecourse.TimecourseModel:
    """Get the model of a usable entry and its time course."""
    simulation = entry["simulation"]
    sedml = Path(entry["id"]) / entry["sedml"]["file"]
    run = timecourse.TimecourseRun(
        id=str(entry["id"]),
        start=float(simulation["start"]),
        times=output_times(simulation),
        uniform_steps=(
            int(simulation["steps"])
            if simulation["output_start"] == simulation["start"]
            else None
        ),
        preinit=dict(simulation["changes"]),
        selections=tuple(simulation["selections"]),
        reference=str(sedml),
        tags=(f"revision:{entry['revision']}",),
    )
    return timecourse.TimecourseModel(
        key=str(entry["id"]),
        source=root / entry["id"] / entry["sbml"]["file"],
        root=root,
        runs=(run,),
    )


def entries(
    root: Path,
    ids: Sequence[str] | None = None,
    listing: Mapping[str, Any] | None = None,
) -> Iterator[timecourse.TimecourseModel]:
    """Get the usable entries of a directory, a selection of ids or all.

    Raises:
        ValueError: for an id which is no usable entry of the list.
    """
    listing = listing or read_selection()
    usable = {e["id"]: e for e in listing["entries"] if e["status"] == USABLE}
    wanted = entry_ids(ids, listing)
    download(root, wanted, listing)
    for entry in wanted:
        yield model_of(usable[entry], root)


def entry_ids(
    ids: Sequence[str] | None = None, listing: Mapping[str, Any] | None = None
) -> list[str]:
    """Get the ids of the usable entries in the order of `entries`, without a download.

    Raises:
        ValueError: for an id which is no usable entry of the list.
    """
    listing = listing or read_selection()
    usable = {e["id"] for e in listing["entries"] if e["status"] == USABLE}
    wanted = list(ids) if ids else sorted(usable)
    unknown = [i for i in wanted if i not in usable]
    if unknown:
        raise ValueError(f"No usable entries of BioModels: {', '.join(unknown)}")
    return wanted

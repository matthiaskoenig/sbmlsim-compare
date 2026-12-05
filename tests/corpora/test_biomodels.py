"""The corpus of BioModels: the selection of the entries, their SED-ML and their time courses."""

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from sbmlsim_compare import backends
from sbmlsim_compare import measurement as m
from sbmlsim_compare.corpora import biomodels as b
from sbmlsim_compare.corpora import timecourse as t

#: the entries of the smoke set as the runner caches them
FIXTURES = Path(__file__).resolve().parents[1] / "data" / "corpora" / "biomodels"

SEDML = """<?xml version="1.0" encoding="UTF-8"?>
<sedML xmlns="http://sed-ml.org/sed-ml/level1/version{version}" level="1" version="{version}">
  <listOfModels>
    <model id="base" language="urn:sedml:language:sbml" source="model.xml"/>
    <model id="changed" language="urn:sedml:language:sbml" source="#base">
      <listOfChanges>{changes}</listOfChanges>
    </model>
  </listOfModels>
  <listOfSimulations>
    <steadyState id="steady"/>
    <uniformTimeCourse id="course" initialTime="0" outputStartTime="5"
        outputEndTime="20" {steps}="30"/>
  </listOfSimulations>
  <listOfTasks>
    <task id="first" modelReference="base" simulationReference="steady"/>
    <task id="second" modelReference="changed" simulationReference="course"/>
  </listOfTasks>
  <listOfDataGenerators>
    <dataGenerator id="d">
      <listOfVariables>
        <variable id="t" symbol="urn:sedml:symbol:time" taskReference="second"/>
        <variable id="a" taskReference="second"
            target="/sbml:sbml/sbml:model/sbml:listOfSpecies/sbml:species[@id='A']"/>
        <variable id="b" taskReference="second"
            target="/sbml:sbml/sbml:model/sbml:listOfSpecies/sbml:species[@id='B']"/>
        <variable id="k" taskReference="second"
            target="/sbml:sbml/sbml:model/sbml:listOfParameters/sbml:parameter[@id='k']"/>
        <variable id="x" taskReference="first"
            target="/sbml:sbml/sbml:model/sbml:listOfParameters/sbml:parameter[@id='x']"/>
      </listOfVariables>
    </dataGenerator>
  </listOfDataGenerators>
</sedML>
"""

CHANGE = (
    '<changeAttribute target="/sbml:sbml/sbml:model/sbml:listOfParameters/'
    'sbml:parameter[@id=\'k\']/@value" newValue="2.5"/>'
    '<changeAttribute target="/sbml:sbml/sbml:model/sbml:listOfSpecies/'
    'sbml:species[@id=\'A\']/@initialConcentration" newValue="3"/>'
)

SBML = '<sbml><model><listOfSpecies><species id="B" hasOnlySubstanceUnits="true"/></listOfSpecies></model></sbml>'


def _sedml(
    version: int = 4, changes: str = CHANGE, steps: str = "numberOfSteps"
) -> str:
    return SEDML.format(version=version, changes=changes, steps=steps)


def test_the_time_course_of_a_sedml_is_its_first_uniform_time_course() -> None:
    simulation = b.parse_sedml(_sedml(), "model.xml", SBML)
    assert simulation == {
        "task": "second",
        "start": 0.0,
        "output_start": 5.0,
        "end": 20.0,
        "steps": 30,
        "changes": {"k": 2.5, "[A]": 3.0},
        "selections": ["time", "[A]", "B", "k"],
        "dropped": [],
        "algorithm": None,
    }
    times = b.output_times(simulation)
    assert len(times) == 31 and times[0] == 5.0 and times[-1] == 20.0


@pytest.mark.parametrize("engine", backends.ENGINES)
def test_a_uniform_sedml_grid_matches_the_explicit_simulation(engine: str) -> None:
    if reason := backends.missing(engine):
        pytest.skip(reason)
    entry = next(
        e for e in b.read_selection()["entries"] if e["id"] == "BIOMD0000000012"
    )
    schedule = dict(
        entry["simulation"], start=1.25, output_start=1.25, end=2.85, steps=17
    )
    model = b.model_of(dict(entry, simulation=schedule), FIXTURES)
    (run,) = model.runs
    uniform = run.simulation()
    explicit = run.simulation(explicit_times=True)
    assert uniform.times is None and uniform.steps == 17
    assert explicit.steps is None and explicit.times == run.times
    simulator = backends.simulator(engine, n_workers=1, **t.TOLERANCES)
    loaded = simulator.load(str(model.source))
    loaded.set_selections(list(run.selections or ()))
    expected = simulator.simulate(loaded, explicit)
    observed = simulator.simulate(loaded, uniform)
    assert observed.columns == expected.columns
    np.testing.assert_array_equal(observed.values, expected.values)
    np.testing.assert_array_equal(observed.values[:, 0], run.times)


def test_delayed_and_irregular_outputs_keep_their_explicit_times() -> None:
    entry = next(
        e for e in b.read_selection()["entries"] if e["id"] == "BIOMD0000000012"
    )
    schedule = dict(
        entry["simulation"], start=0.25, output_start=1.25, end=2.85, steps=17
    )
    (delayed,) = b.model_of(dict(entry, simulation=schedule), FIXTURES).runs
    irregular = t.TimecourseRun(id="irregular", start=0.25, times=(0.25, 0.5, 2.0))
    for run in (delayed, irregular):
        definition = run.simulation()
        assert definition.steps is None and definition.times == run.times
    assert delayed.times[0] == 1.25


def test_a_task_whose_outputs_are_of_a_repeated_task_is_not_expressed() -> None:
    scan = (
        _sedml()
        .replace('taskReference="second"', 'taskReference="scan"')
        .replace(
            "</listOfTasks>",
            '<repeatedTask id="scan" range="r"><listOfSubTasks>'
            '<subTask task="second"/></listOfSubTasks></repeatedTask></listOfTasks>',
        )
    )
    with pytest.raises(b.NotExpressible, match="repeatedTask 'scan' over it"):
        b.parse_sedml(scan, "model.xml", SBML)
    unread = _sedml().replace("species[@id='A']\"/>", "species[@id='A']/@x\"/>")
    simulation = b.parse_sedml(unread, "model.xml", SBML)
    assert simulation["dropped"] == [
        "/sbml:sbml/sbml:model/sbml:listOfSpecies/sbml:species[@id='A']/@x"
    ]
    assert simulation["selections"] == ["time", "B", "k"]
    only_time = _sedml()
    for selection in ("'A'", "'B'", "'k'"):
        only_time = only_time.replace(
            f'[@id={selection}]"/>', f'[@id={selection}]/@x"/>'
        )
    with pytest.raises(b.NotExpressible, match="no variable of the task 'second'"):
        b.parse_sedml(only_time, "model.xml", SBML)


def test_the_points_of_level_1_version_3_are_steps() -> None:
    simulation = b.parse_sedml(_sedml(3, steps="numberOfPoints"), "model.xml", SBML)
    assert simulation["steps"] == 30


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        (_sedml(changes='<computeChange target="x"/>'), "change 'computeChange'"),
        (_sedml().replace('source="model.xml"', 'source="other.xml"'), "not the SBML"),
        (
            _sedml().replace('outputStartTime="5"', 'outputStartTime="50"'),
            "runs from 0 over 50",
        ),
        (
            "<sedML><listOfTasks><repeatedTask id='r'/></listOfTasks></sedML>",
            "repeatedTask",
        ),
        ("<sedML", "no XML"),
        (_sedml(changes=CHANGE.replace('"2.5"', '"two"')), "newValue .* is no number"),
        (_sedml().replace('outputEndTime="20"', 'outputEndTime="t"'), "no number"),
        (_sedml().replace('numberOfSteps="30"', 'numberOfSteps="inf"'), "steps is inf"),
    ],
)
def test_a_sedml_the_runner_does_not_express_is_listed_with_its_reason(
    text: str, reason: str
) -> None:
    with pytest.raises(b.NotExpressible, match=reason):
        b.parse_sedml(text, "model.xml", SBML)


class _Api:
    """The answers of the REST API of BioModels for the tests."""

    def __init__(self) -> None:
        self.sedml = _sedml().encode()
        self.entries: dict[str, Any] = {
            "BIOMD1": {
                "format": {"name": "SBML"},
                "files": {
                    "main": [{"name": "model.xml", "sha256sum": "abc"}],
                    "additional": [{"name": "model.sedml"}],
                },
                "history": {"revisions": [{"version": 1}, {"version": 3}]},
                "name": "one",
            },
            "BIOMD2": {
                "format": {"name": "SBML"},
                "files": {"main": [{"name": "model.xml"}], "additional": []},
                "history": {"revisions": [{"version": 2}]},
                "name": "two",
            },
            "BIOMD3": {
                "format": {"name": "COMBINE archive"},
                "files": {"main": [{"name": "a.omex"}]},
                "history": {"revisions": [{"version": 1}]},
                "name": "three",
            },
        }

    def get(self, url: str) -> Any:
        if "/search?" in url:
            offset = int(url.split("offset=")[1].split("&")[0])
            page = int(url.split("numResults=")[1].split("&")[0])
            ids = sorted(self.entries)
            chosen = ids[offset : offset + page]
            return {"matches": len(ids), "models": [{"id": i} for i in chosen]}
        return self.entries[url.rsplit("/", 1)[1].split("?")[0]]

    def download(self, url: str) -> bytes:
        return self.sedml if url.endswith(".sedml") else SBML.encode()


def test_the_selection_lists_every_curated_entry_with_its_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(b, "PAUSE", 0.0)
    api = _Api()
    assert b.curated_ids(api.get, page=2) == ["BIOMD1", "BIOMD2", "BIOMD3"]
    out = tmp_path / "biomodels.json"
    content = b.select(out, get=api.get, download=api.download)
    assert json.loads(out.read_text()) == content
    lines = {e["id"]: e for e in content["entries"]}
    assert lines["BIOMD1"]["status"] == b.USABLE
    assert lines["BIOMD1"]["revision"] == 3
    assert lines["BIOMD1"]["sedml"]["sha256"] == hashlib.sha256(api.sedml).hexdigest()
    assert lines["BIOMD2"]["status"] == b.NO_SIMULATION
    assert lines["BIOMD3"]["status"] == b.NO_SBML
    assert content["counts"] == {
        "curated": 3,
        "usable": 1,
        "no_simulation": 1,
        "not_expressible": 0,
        "no_sbml": 1,
    }
    assert content["version"] == b.version_of(content["entries"])


def test_an_entry_the_api_does_not_answer_is_listed_and_a_parser_error_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(b, "PAUSE", 0.0)
    api = _Api()

    def unanswered(url: str) -> bytes:
        raise TimeoutError("timed out")

    content = b.select(
        tmp_path / "list.json", ids=["BIOMD1"], get=api.get, download=unanswered
    )
    (line,) = content["entries"]
    assert line["status"] == b.NO_SBML
    assert "did not answer: TimeoutError" in line["reason"]

    def broken(url: str) -> bytes:
        raise KeyError("a bug of the parser")

    with pytest.raises(KeyError, match="a bug of the parser"):
        b.select(tmp_path / "list.json", ids=["BIOMD1"], get=api.get, download=broken)


def test_the_committed_list_has_every_entry_with_a_reason() -> None:
    listing = b.read_selection()
    assert listing["schema"] == b.SELECTION_SCHEMA
    assert listing["version"] == b.version_of(listing["entries"])
    assert listing["counts"]["curated"] == len(listing["entries"])
    for entry in listing["entries"]:
        assert entry["status"] in b.STATUSES
        if entry["status"] == b.USABLE:
            assert entry["simulation"]["steps"] >= 1
            assert entry["sbml"]["sha256"] and entry["sedml"]["sha256"]
        else:
            assert entry["reason"]
    usable = {e["id"] for e in listing["entries"] if e["status"] == b.USABLE}
    assert set(b.SMOKE) <= usable


def test_the_smoke_set_runs_on_the_engines(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(b.PATH_VARIABLE, str(FIXTURES))
    root = b.fetch()
    assert root == FIXTURES
    listing = b.read_selection()
    for entry in b.entries(root, list(b.SMOKE)):
        pinned = next(e for e in listing["entries"] if e["id"] == entry.key)
        assert m.file_sha256(entry.source) == pinned["sbml"]["sha256"]
    model = next(iter(b.entries(root, ["BIOMD0000000012"])))
    documents = t.run_engines(model, ["core", "roadrunner"], b.CORPUS, b.version())
    for document in documents:
        m.validate(document)
    assert [d["status"]["outcome"] for d in documents] == ["pass", "pass"]
    assert documents[1]["simulation"]["reference"] == (
        "BIOMD0000000012/BIOMD0000000012_url.sedml"
    )
    with pytest.raises(ValueError, match="No usable entries"):
        list(b.entries(root, ["BIOMD0000000005"]))


@pytest.mark.network
def test_the_api_answers_an_entry() -> None:
    line = b.select_entry("BIOMD0000000012")
    assert line["status"] == b.USABLE
    assert line["simulation"]["end"] == 10.0


def test_a_shard_runs_every_nth_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sbmlsim_compare.cli import main

    monkeypatch.setenv(b.PATH_VARIABLE, str(FIXTURES))
    out = tmp_path / "results"
    assert (
        main(
            [
                "run",
                "biomodels",
                "--smoke",
                "--shard",
                "2/3",
                "--engines",
                "core",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    assert [d["model"]["id"] for d in m.read(out)] == ["BIOMD0000000010"]
    with pytest.raises(SystemExit) as raised:
        main(["run", "biomodels", "--shard", "4/3"])
    assert raised.value.code == 2


def _fake_downloads(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[str]:
    """Download the entries of the smoke set from the fixtures, recording each."""
    import shutil

    monkeypatch.delenv(b.PATH_VARIABLE, raising=False)
    monkeypatch.setenv("SBMLSIM_COMPARE_CACHE", str(tmp_path / "cache"))
    downloaded: list[str] = []

    def download(entry: dict[str, Any], directory: Path) -> None:
        if directory.is_dir():
            return
        downloaded.append(entry["id"])
        shutil.copytree(FIXTURES / entry["id"], directory)

    monkeypatch.setattr(b, "_download_entry", download)
    return downloaded


def test_a_shard_downloads_only_its_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sbmlsim_compare import corpora

    downloaded = _fake_downloads(monkeypatch, tmp_path)
    corpora.run(
        "biomodels",
        tmp_path / "results",
        engines=["core"],
        smoke=True,
        shard=(2, 3),
    )
    assert downloaded == ["BIOMD0000000010"]
    assert [d["model"]["id"] for d in m.read(tmp_path / "results")] == [
        "BIOMD0000000010"
    ]


def test_the_corpus_is_fetched_once_for_every_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sbmlsim_compare.cli import main

    downloaded = _fake_downloads(monkeypatch, tmp_path)
    monkeypatch.setattr(b, "read_selection", _smoke_selection)
    assert main(["fetch", "biomodels"]) == 0
    assert downloaded == list(b.SMOKE)
    # a second fetch, e.g. of a job which restored the cache, downloads nothing
    assert main(["fetch", "biomodels"]) == 0
    assert downloaded == list(b.SMOKE)


def _smoke_selection(path: Path | None = None) -> dict[str, Any]:
    """The committed list with only the entries of the smoke set usable."""
    listing = json.loads(b.selection_path().read_text(encoding="utf-8"))
    listing["entries"] = [e for e in listing["entries"] if e["id"] in b.SMOKE]
    return listing


def test_too_many_requests_are_retried_after_the_time_the_api_asks_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import email.message
    import io
    import urllib.error
    import urllib.request

    answers = [(429, "7"), (429, "Wed, 02 Dec 2026 12:00:30 GMT"), (429, None)]
    slept: list[float] = []

    class Response:
        def __enter__(self) -> Response:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return b"content"

    def urlopen(request: Any, timeout: float) -> Response:
        if answers:
            code, retry_after = answers.pop(0)
            headers = email.message.Message()
            if retry_after:
                headers["Retry-After"] = retry_after
            raise urllib.error.HTTPError(
                request.full_url, code, "", headers, io.BytesIO(b"")
            )
        return Response()

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(b.time, "sleep", slept.append)
    monkeypatch.setattr(b, "_now", lambda: 1796212800.0)  # 2026-12-02 12:00:00 UTC
    assert b._request("https://www.ebi.ac.uk/biomodels/x") == b"content"
    # the seconds of the API, the seconds until its date, then the backoff
    assert slept == [7.0, 30.0, b.BACKOFF * 4]


def test_a_rate_limit_is_retried_for_minutes_and_not_seconds() -> None:
    waits = [min(b.BACKOFF * 2**k, b.MAX_BACKOFF) for k in range(b.TRIES - 1)]
    assert sum(waits) >= 15 * 60


def test_the_engines_of_an_entry_which_finished_are_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import copy

    monkeypatch.setenv(b.PATH_VARIABLE, str(FIXTURES))
    model = next(iter(b.entries(b.fetch(), ["BIOMD0000000012"])))
    reported: list[list[dict]] = []
    documents = t.run_engines(
        model,
        ["core", "roadrunner"],
        b.CORPUS,
        b.version(),
        timecourses=True,
        finished=lambda done: reported.append(copy.deepcopy(list(done))),
    )
    assert [[d["engine"]["name"] for d in r] for r in reported][:2] == [
        ["core"],
        ["core", "roadrunner"],
    ]
    assert "outputs" in reported[0][0]
    assert reported[-1] == documents

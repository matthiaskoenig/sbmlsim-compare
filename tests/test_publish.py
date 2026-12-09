"""The published results of a run: the data of the dashboard."""

import datetime
import hashlib
import json
import tomllib
from pathlib import Path

import numpy as np
import pytest

from sbmlsim_compare import cli, publish
from sbmlsim_compare import measurement as m
from sbmlsim_compare import timings as tp
from sbmlsim_compare.corpora.timecourse import record_timecourses
from sbmlsim_compare.native.outputs import encode

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "data" / "published"
VENDOR = ROOT / "docs" / "dashboard" / "vendor" / "sbmlsim-core"

TIME = np.linspace(0.0, 10.0, 501)


def _course(scale: float) -> dict[str, np.ndarray]:
    return {
        "time": TIME,
        "A": np.exp(-TIME) * scale,
        "B": (1 - np.exp(-TIME)) * scale,
    }


def _corpus_run(
    model: str = "m1",
    difference: float = 1e-3,
    corpus: str = "biomodels",
    simulate: tuple[float, float] = (0.002, 0.002),
) -> list[dict]:
    """The core and roadrunner on one model of a corpus, with their time courses."""
    measured = []
    core = _course(1.0)
    for engine, columns, seconds in (
        ("core", core, simulate[0]),
        ("roadrunner", _course(1.0 + difference), simulate[1]),
    ):
        agreement = (
            None
            if engine == "core"
            else m.scaled_agreement(core, columns, absolute=1e-12)
        )
        document = m.measurement(
            corpus=corpus,
            corpus_version="v1",
            model_id=model,
            source=f"{model}.xml",
            sha256=None,
            simulation={"kind": "timecourse", "start": 0.0, "end": 10.0},
            engine=engine,
            status=m.status(
                m.OK,
                outcome="pass"
                if agreement is None or agreement["passed"]
                else "differs",
            ),
            timings={
                "load": m.timing([0.01], calls=1),
                "simulate": m.timing([seconds], calls=1),
            },
            agreement_core=agreement,
        )
        measured.append((document, columns))
    record_timecourses(measured)
    for document, _columns in measured:
        document["outputs"]["timecourse"]["units"] = {"time": "min", "A": "mmol/l"}
    return [d for d, _c in measured]


def _native(engine: str, path: str, passed: bool = True) -> dict:
    """A measurement of the native benchmark."""
    document = m.measurement(
        corpus="biomodels",
        corpus_version="v1",
        model_id="m1",
        source="m1.xml",
        sha256=None,
        simulation={"kind": "timecourse", "start": 0.0, "end": 10.0},
        engine=engine,
        engine_version="1.0",
        path=path,
        status=m.status(m.OK, outcome="ok"),
        timings={"simulate": m.timing([0.001], calls=1)},
    )
    document["task"] = {"file": "biomodels/m1/task.json", "sha256": "1" * 64}
    if path != "python":
        document["agreement"]["python"] = {
            "max_abs": 0.0,
            "max_rel": 0.0 if passed else 1e-3,
            "worst": None if passed else "A",
            "criterion": {"kind": "native", "relative": 0.0},
            "passed": passed,
        }
    columns = _course(1.0)
    document["outputs"] = {
        "timed": encode(["time", "A", "B"], np.column_stack(list(columns.values()))),
        "agreement": encode(
            ["time", "A", "B"], np.column_stack(list(columns.values()))
        ),
    }
    return document


def _write(documents: list[dict], out: Path) -> Path:
    for document in documents:
        m.write(document, out)
    return out


def _created(day: int) -> datetime.datetime:
    return datetime.datetime(2026, 11, day, 3, 0, tzinfo=datetime.UTC)


def test_a_run_is_published_with_its_versions_summaries_and_models(
    tmp_path: Path,
) -> None:
    # the native benchmark writes into a directory of its own, the files of
    # its Python path are the ones of a corpus run of the same model
    measurements = _write(_corpus_run(), tmp_path / "measurements")
    native = _write(
        [
            _native("core", "python"),
            _native("core", "rust"),
            _native("roadrunner", "cpp", passed=False),
        ],
        tmp_path / "native",
    )
    root = tmp_path / "published"
    published = publish.publish(
        [measurements, native],
        root,
        "42",
        commit="abc123",
        run_url="https://example.org/run/42",
        created=_created(29),
    )
    assert published.directory == root / "runs" / "2026-11-29-42"
    run = json.loads((published.directory / "run.json").read_text())
    assert run["contract"] == "comparerun/1"
    assert run["commit"] == "abc123"
    assert run["run_url"] == "https://example.org/run/42"
    assert [(e["engine"], e["path"]) for e in run["engines"]] == [
        ("core", "python"),
        ("core", "rust"),
        ("roadrunner", "python"),
        ("roadrunner", "cpp"),
    ]
    assert "sbmlsim" in run["packages"]
    assert [d["id"] for d in run["datasets"]] == ["biomodels", "native-biomodels"]
    assert run["thinning"]["tolerance"] == 1e-4
    assert run["bytes"] == sum(d["bytes"] for d in run["datasets"])
    assert run["notes"]["timings"] == publish.timings_note_of(run["machines"])
    assert run["machines"][0]["runner"] == m.runner()

    summary = json.loads(
        (published.directory / "summary" / "native-biomodels.json").read_text()
    )
    assert summary["contract"] == "comparesummary/1"
    assert summary["kind"] == "native"
    assert "note" in summary
    rows = [dict(zip(summary["columns"], row, strict=True)) for row in summary["rows"]]
    assert [(r["engine"], r["path"], r["result"]) for r in rows] == [
        ("core", "python", "pass"),
        ("core", "rust", "pass"),
        ("roadrunner", "cpp", "differs"),
    ]
    assert rows[2]["python_passed"] is False and rows[2]["python_worst"] == "A"
    assert summary["models"] == [
        {
            "id": "m1",
            "key": publish.model_key("m1"),
            "cluster": None,
            "timecourses": True,
            "size": None,
        }
    ]

    index = json.loads((root / "index.json").read_text())
    assert index["contract"] == "compareindex/1"
    [entry] = index["runs"]
    assert entry["counts"]["biomodels"] == {
        "core/python": [1, 1],
        "roadrunner/python": [0, 1],
    }
    assert entry["counts"]["native-biomodels"]["roadrunner/cpp"] == [0, 1]


def test_the_time_courses_of_a_model_are_thinned_and_stored_in_steps(
    tmp_path: Path,
) -> None:
    measurements = _write(_corpus_run(difference=1e-3), tmp_path / "measurements")
    published = publish.publish(
        [measurements], tmp_path / "published", "1", created=_created(29)
    )
    model = json.loads(
        (
            published.directory
            / "models"
            / "biomodels"
            / f"{publish.model_key('m1')}.json"
        ).read_text()
    )
    assert model["contract"] == "comparemodel/1"
    assert [x["engine"]["name"] for x in model["measurements"]] == [
        "core",
        "roadrunner",
    ]
    assert "outputs" not in model["measurements"][0]
    courses = model["timecourses"]
    assert courses["units"] == {"time": "min", "A": "mmol/l"}
    # the worst column of the agreement first
    worst = model["measurements"][1]["agreement"]["core"]["worst"]
    assert courses["columns"][0] == worst
    assert sorted(courses["columns"]) == ["A", "B"]
    for k, column in enumerate(courses["columns"]):
        scale = courses["scales"][k]
        assert scale["step"] <= 1.0 * publish.RESOLUTION
        for line, factor in zip(courses["lines"], (1.0, 1.001), strict=True):
            x, y = line["points"][k]
            assert all(isinstance(v, int) for v in x + y)
            assert len(x) < len(TIME)
            times = courses["time"]["low"] + np.cumsum(x) * courses["time"]["step"]
            values = scale["low"] + np.cumsum(y) * scale["step"]
            expected = _course(factor)[column]
            kept = np.searchsorted(TIME, times - 1e-9)
            assert np.allclose(times, TIME[kept], atol=courses["time"]["step"])
            assert np.max(np.abs(values - expected[kept])) <= scale["step"]


SIZE = {"species": 4, "parameters": 7, "compartments": 1, "reactions": 3, "events": 0}


def test_source_clusters_and_exact_timing_samples_survive_publication(
    tmp_path: Path,
) -> None:
    first, second, third, separate = (digit * 64 for digit in "abcd")
    rounds = [0.0045, 0.003, 0.0025]
    timing = m.timing(rounds, calls=5, warmups=1)
    documents = []
    for model, hashes in [
        ("first", [first]),
        ("variant", [first]),
        ("other", [separate]),
        ("overlaps", [second, third]),
        ("combined", [first, second]),
        ("reordered", [second, first]),
        ("legacy", []),
    ]:
        [doc, _] = _corpus_run(model, corpus="petab-testsuite")
        doc["model"].update(source="problem.yaml", sha256="d" * 64)
        if hashes:
            doc["model"]["sbml_hashes"] = hashes
        doc["timings"]["simulate"] = timing
        documents.append(doc)
    [plain, _] = _corpus_run("plain")
    plain["model"]["sha256"] = third
    documents.append(plain)
    run = publish.publish(
        [_write(documents, tmp_path / "inputs")], tmp_path / "out", "clusters"
    )

    def clusters(dataset: str) -> dict[str, str | None]:
        summary = json.loads(
            (run.directory / "summary" / f"{dataset}.json").read_bytes()
        )
        return {model["id"]: model["cluster"] for model in summary["models"]}

    actual = clusters("petab-testsuite")
    assert (
        actual["first"]
        == actual["variant"]
        == actual["combined"]
        == actual["reordered"]
        == actual["overlaps"]
        == clusters("biomodels")["plain"]
    )
    assert actual["first"] and actual["first"].startswith("sbml-set:")
    assert actual["other"] == f"sbml:{separate}"
    assert actual["legacy"] is None
    detail = (
        run.directory
        / "models"
        / "petab-testsuite"
        / f"{publish.model_key('first')}.json"
    )
    assert (
        json.loads(detail.read_bytes())["measurements"][0]["timings"]["simulate"]
        == timing
    )


def test_the_size_of_a_model_is_published_with_its_summary(tmp_path: Path) -> None:
    # the Python path records the size of its model, a native path does not:
    # the native rows get the size of the same file, by its sha256
    sha = "a" * 64
    corpus = _corpus_run()
    for document in corpus:
        document["model"]["sha256"] = sha
        document["model"]["size"] = dict(SIZE)
    other = _corpus_run("m2")
    native = [_native("core", "rust"), _native("roadrunner", "cpp")]
    for document in native:
        document["model"]["sha256"] = sha
    published = publish.publish(
        [
            _write([*corpus, *other], tmp_path / "measurements"),
            _write(native, tmp_path / "native"),
        ],
        tmp_path / "published",
        "7",
        created=_created(29),
    )

    def models(dataset: str) -> dict[str, dict | None]:
        summary = json.loads(
            (published.directory / "summary" / f"{dataset}.json").read_text()
        )
        return {model["id"]: model["size"] for model in summary["models"]}

    assert models("biomodels") == {"m1": SIZE, "m2": None}
    assert models("native-biomodels") == {"m1": SIZE}
    assert {d["id"]: d["sized"] for d in published.run["datasets"]} == {
        "biomodels": 1,
        "native-biomodels": 1,
    }
    model = json.loads(
        (
            published.directory
            / "models"
            / "biomodels"
            / f"{publish.model_key('m1')}.json"
        ).read_text()
    )
    assert model["model"]["size"] == SIZE


def test_the_first_measurement_of_a_model_engine_and_path_is_kept(
    tmp_path: Path,
) -> None:
    first = _write(_corpus_run(difference=1e-3), tmp_path / "first")
    second = _write(_corpus_run(difference=1e-9), tmp_path / "second")
    published = publish.publish(
        [first, second, first], tmp_path / "published", "1", created=_created(29)
    )
    assert published.run["duplicates"] == 2
    summary = json.loads(
        (published.directory / "summary" / "biomodels.json").read_text()
    )
    results = [row[summary["columns"].index("result")] for row in summary["rows"]]
    assert results == ["pass", "differs"]


def test_the_models_of_older_runs_are_removed_and_their_summaries_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(publish, "KEEP_MODELS", 2)
    measurements = _write(_corpus_run(), tmp_path / "measurements")
    root = tmp_path / "published"
    for day in (20, 21, 22):
        publish.publish([measurements], root, str(day), created=_created(day))
    index = json.loads((root / "index.json").read_text())
    assert [(r["id"], r["models"]) for r in index["runs"]] == [
        ("2026-11-20-20", False),
        ("2026-11-21-21", True),
        ("2026-11-22-22", True),
    ]
    assert not (root / "runs" / "2026-11-20-20" / "models").exists()
    assert (root / "runs" / "2026-11-20-20" / "summary" / "biomodels.json").is_file()
    # a run published again replaces its directory and its entry
    publish.publish([measurements], root, "22", created=_created(22))
    assert len(json.loads((root / "index.json").read_text())["runs"]) == 3


def test_an_unreadable_measurement_is_listed_and_not_dropped_silently(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    measurements = _write(_corpus_run(), tmp_path / "measurements")
    truncated = measurements / "biomodels" / "copasi" / "python" / "m1.json"
    truncated.parent.mkdir(parents=True)
    truncated.write_text('{"schema": "measurement/1", "corp', encoding="utf-8")
    (measurements / "tasks.json").write_text('{"tasks": []}', encoding="utf-8")
    code = cli.main(
        [
            "publish",
            str(measurements),
            "--out",
            str(tmp_path / "published"),
            "--run",
            "1",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert f"unreadable: {truncated}: JSONDecodeError" in out
    [run] = (tmp_path / "published" / "runs").iterdir()
    [line] = json.loads((run / "run.json").read_text())["unreadable"]
    assert line.startswith(f"{truncated}: JSONDecodeError")


def test_refresh_requires_all_base_keys_before_writing(tmp_path: Path) -> None:
    root = tmp_path / "published"
    previous = _write(_corpus_run(), tmp_path / "previous")
    native = _write([_native("core", "python")], tmp_path / "native")
    base = publish.publish([previous, native], root, "base", created=_created(1))
    fresh = _write(_corpus_run()[:1], tmp_path / "fresh")

    with pytest.raises(ValueError, match=r"Missing measurement.*roadrunner"):
        publish.publish([fresh, native], root, "next", require_coverage=base.directory)
    assert len(publish.read_index(root)["runs"]) == 1

    _write(_corpus_run(), fresh)
    with pytest.raises(ValueError, match=r"Missing measurement.*native-biomodels"):
        publish.publish([fresh], root, "next", require_coverage=base.directory)
    result = publish.publish(
        [fresh, native], root, "next", require_coverage=base.directory
    )
    assert len(result.run["datasets"]) == 2


@pytest.mark.parametrize("package", ["sbmlsim", "sbmlsim-core"])
def test_refresh_rejects_different_library_versions(
    tmp_path: Path, package: str
) -> None:
    root = tmp_path / "published"
    previous = _write(_corpus_run(), tmp_path / "previous")
    retained = _native("core", "python")
    retained["environment"]["sources"][package] = {
        "kind": "vcs",
        "commit": "deadbeef" + "0" * 32,
    }
    native = _write([retained], tmp_path / "native")
    base = publish.publish([previous, native], root, "base")
    changed = _corpus_run()
    for doc in changed:
        doc["environment"]["sources"][package] = {
            "kind": "vcs",
            "commit": "deadbeef" + "1" * 32,
        }
    fresh = _write(changed, tmp_path / "fresh")
    with pytest.raises(ValueError, match=f"inconsistent {package} version"):
        publish.publish([fresh, native], root, "next", require_coverage=base.directory)
    assert len(publish.read_index(root)["runs"]) == 1


def test_a_run_without_measurements_and_a_run_id_without_letters_are_refused(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="No measurement"):
        publish.publish([tmp_path], tmp_path / "published", "1")
    with pytest.raises(ValueError, match="no letter or digit"):
        publish.run_id_of("/..", _created(1))
    assert publish.run_id_of("12 34/x", _created(1)) == "2026-11-01-12-34-x"


def test_the_command_line_publishes_a_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    measurements = _write(_corpus_run(), tmp_path / "measurements")
    code = cli.main(
        [
            "publish",
            str(measurements),
            "--out",
            str(tmp_path / "published"),
            "--run",
            "7",
            "--timings-note",
            "a loaded machine",
        ]
    )
    assert code == 0
    assert "biomodels: 1 models, 2 measurements" in capsys.readouterr().out
    [run] = (tmp_path / "published" / "runs").iterdir()
    assert (
        json.loads((run / "run.json").read_text())["notes"]["run"] == "a loaded machine"
    )


def test_the_committed_fixture_is_published_results() -> None:
    index = json.loads((FIXTURE / "index.json").read_text())
    assert index["contract"] == "compareindex/1"
    assert len(index["runs"]) == 2
    for entry in index["runs"]:
        directory = FIXTURE / "runs" / entry["id"]
        run = json.loads((directory / "run.json").read_text())
        assert run["contract"] == "comparerun/1"
        assert entry["counts"] == {d["id"]: d["counts"] for d in run["datasets"]}
        for dataset in run["datasets"]:
            summary = json.loads(
                (directory / "summary" / f"{dataset['id']}.json").read_text()
            )
            assert len(summary["rows"]) == dataset["measurements"]
            for model in summary["models"]:
                assert (
                    directory / "models" / dataset["id"] / f"{model['key']}.json"
                ).is_file()
    latest = json.loads(
        (FIXTURE / "runs" / index["runs"][-1]["id"] / "run.json").read_text()
    )
    pairs = {(e["engine"], e["path"]) for e in latest["engines"]}
    assert pairs >= {(e, "python") for e in ("core", "roadrunner", "copasi", "amici")}
    assert pairs >= {("core", "rust"), ("roadrunner", "cpp")}
    assert {d["corpus"] for d in latest["datasets"]} >= {
        "sbml-testsuite",
        "petab-testsuite",
        "petab-benchmark",
        "biomodels",
        "complex-models",
    }


def test_the_vendored_renderer_is_the_locked_sbmlsim_core() -> None:
    record = json.loads((VENDOR / "VERSION.json").read_text())
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    [locked] = [p["version"] for p in lock["package"] if p["name"] == "sbmlsim-core"]
    assert record["version"] == locked
    for name, sha256 in record["files"].items():
        assert hashlib.sha256((VENDOR / name).read_bytes()).hexdigest() == sha256, name


def _on(document: dict, runner: str, cpus: int = 4) -> dict:
    document["environment"]["machine"]["runner"] = runner
    document["environment"]["machine"]["cpus"] = cpus
    return document


def test_the_note_of_the_timings_names_the_runner_of_the_measurements(
    tmp_path: Path,
) -> None:
    def note(documents: list[dict], name: str) -> str:
        published = publish.publish(
            [_write(documents, tmp_path / name)],
            tmp_path / f"published-{name}",
            name,
            created=_created(29),
        )
        run = json.loads((published.directory / "run.json").read_text())
        return run["notes"]["timings"]

    hosted = note([_on(d, "github-hosted") for d in _corpus_run()], "hosted")
    assert "shared runners of GitHub Actions" in hosted and "4 CPUs" in hosted
    local = note([_on(d, "local", 256) for d in _corpus_run()], "local")
    assert "a local machine" in local and "256 CPUs" in local
    assert "GitHub" not in local
    # the native paths of a run record no runner and change nothing
    native = _native("core", "rust")
    native["environment"]["machine"].pop("runner", None)
    assert note([*[_on(d, "local", 8) for d in _corpus_run()], native], "mixed") == (
        note([_on(d, "local", 8) for d in _corpus_run()], "same")
    )
    # measurements which name no runner at all, e.g. of an older version
    unnamed = _corpus_run()
    for document in unnamed:
        document["environment"]["machine"].pop("runner", None)
    assert "do not name the runner" in note(unnamed, "unnamed")
    both = note(
        [_on(d, "github-hosted") for d in _corpus_run()[:1]]
        + [_on(d, "local", 8) for d in _corpus_run()[1:]],
        "both",
    )
    assert "GitHub Actions" in both and "a local machine" in both


def test_a_run_with_mixed_cpu_affinity_has_provisional_timings() -> None:
    machines = [
        {"runner": "local", "cpus": 4, "affinity": "0-1"},
        {"runner": "local", "cpus": 4, "affinity": "0-3"},
    ]
    assert "provisional" in publish.timings_note_of(machines)


def test_a_run_of_the_benchmark_is_published_as_its_kind_and_pinned(
    tmp_path: Path,
) -> None:
    documents = []
    for k, document in enumerate(_corpus_run()):
        machine = _on(document, "github-self-hosted", 256)["environment"]["machine"]
        machine["affinity"] = "120-127"
        # the load of every measurement is its own, the machine is one
        machine["load"] = 3.0 + k
        documents.append(document)
    published = publish.publish(
        [_write(documents, tmp_path / "in")],
        tmp_path / "published",
        "77",
        created=_created(29),
        kind="benchmark",
    )
    run = json.loads((published.directory / "run.json").read_text())
    assert run["kind"] == "benchmark"
    assert len(run["machines"]) == 1
    assert "load" not in run["machines"][0]
    assert "pinned to the CPUs 120-127" in run["notes"]["timings"]
    assert "wait" not in run["notes"]["timings"]
    index = json.loads((tmp_path / "published" / "index.json").read_text())
    assert index["runs"][-1]["kind"] == "benchmark"
    # a run of the corpora is its kind too, and a kind is one of the kinds
    ordinary = _corpus_run()
    for document in ordinary:
        document["environment"]["machine"].pop("affinity", None)
    corpora = publish.publish(
        [_write(ordinary, tmp_path / "corpora")],
        tmp_path / "published",
        "78",
        created=_created(30),
    )
    assert json.loads((corpora.directory / "run.json").read_text())["kind"] == "corpora"
    assert (
        "provisional"
        in json.loads((corpora.directory / "run.json").read_text())["notes"]["timings"]
    )
    with pytest.raises(ValueError, match="Unknown kind"):
        publish.publish([tmp_path / "in"], tmp_path / "published", "79", kind="other")


def test_a_run_of_the_benchmark_names_its_engines_release_or_develop(
    tmp_path: Path,
) -> None:
    root = tmp_path / "published"
    release = publish.publish(
        [_write(_corpus_run(), tmp_path / "release")],
        root,
        "80",
        created=_created(29),
        kind="benchmark",
    )
    develop = publish.publish(
        [_write(_corpus_run(), tmp_path / "develop")],
        root,
        "81",
        created=_created(30),
        kind="benchmark",
        channel="develop",
    )
    corpora = publish.publish(
        [_write(_corpus_run(), tmp_path / "corpora")], root, "82", created=_created(30)
    )
    # a run of the benchmark without a channel measured the releases
    assert release.run["channel"] == "release"
    assert develop.run["channel"] == "develop"
    assert (
        json.loads((develop.directory / "run.json").read_text())["channel"] == "develop"
    )
    # a run of the corpora has none
    assert "channel" not in corpora.run
    index = json.loads((root / "index.json").read_text())
    channels = {run["id"]: run.get("channel") for run in index["runs"]}
    assert channels == {
        release.run["id"]: "release",
        develop.run["id"]: "develop",
        corpora.run["id"]: None,
    }
    with pytest.raises(ValueError, match="Unknown engines"):
        publish.publish(
            [tmp_path / "release"], root, "83", kind="benchmark", channel="head"
        )
    with pytest.raises(ValueError, match="Only a run of the benchmark"):
        publish.publish([tmp_path / "release"], root, "84", channel="develop")


def test_the_engines_of_an_environment_are_its_exact_versions_and_sources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GITHUB_RUN_ID", raising=False)
    record = m.engines_record("develop")
    assert record["engines"] == "develop"
    assert "run" not in record
    # a run of the workflow records its id, which names the run on the page
    monkeypatch.setenv("GITHUB_RUN_ID", "47303396226")
    assert m.engines_record("release")["run"] == "47303396226"
    assert list(record["versions"]) == [
        "sbmlsim",
        "sbmlsim-core",
        "libroadrunner",
        "python-copasi",
        "amici",
        "libopencor",
        "sbml2cellml",
    ]
    assert record["versions"]["sbmlsim-core"]["version"] == m.exact_version(
        "sbmlsim-core"
    )
    with pytest.raises(ValueError, match="Unknown engines"):
        m.engines_record("nightly")


def _benchmark(engine: str, model: str, size: int, timings: dict[str, float]) -> dict:
    """A measurement of the Python benchmark of the engines, without an outcome."""
    document = m.measurement(
        corpus="benchmark",
        corpus_version="1",
        model_id=model,
        source=f"{model}.xml",
        sha256=None,
        simulation={"kind": "timecourse", "start": 0.0, "end": 10.0},
        engine=engine,
        status=m.status(m.OK),
        timings={phase: m.timing([value], calls=1) for phase, value in timings.items()},
        agreement_core=None
        if engine == "core"
        else {
            "max_abs": 0.0,
            "max_rel": 0.0,
            "worst": None,
            "criterion": {"kind": "scaled", "relative": 1e-6},
            "passed": True,
        },
    )
    document["model"]["size"] = {
        "species": size,
        "parameters": size,
        "compartments": 1,
        "reactions": 1,
        "events": 0,
    }
    return document


def test_the_phases_of_the_comparison_are_published_with_their_sums(
    tmp_path: Path,
) -> None:
    # the core separates every phase, roadrunner compiles in its first load;
    # the sizes 5, 50 and 500 give the core a time growing with the size and
    # roadrunner twice its time on every model
    documents = []
    for model, size in (("a", 5), ("b", 50), ("c", 500)):
        scale = size / 5
        documents.append(
            _benchmark(
                "core",
                model,
                size,
                {
                    "compile": 0.004 * scale,
                    "load": 0.001 * scale,
                    "instantiate": 0.0005,
                    "simulate": 0.002 * scale,
                },
            )
        )
        documents.append(
            _benchmark(
                "roadrunner",
                model,
                size,
                {
                    "load": 0.003 * scale,
                    "first_compile": 0.05 * scale,
                    "simulate": 0.004 * scale,
                },
            )
        )
    published = publish.publish(
        [_write(documents, tmp_path / "in")],
        tmp_path / "published",
        "80",
        created=_created(29),
        kind="benchmark",
    )
    summary = json.loads(
        (published.directory / "summary" / "benchmark.json").read_text()
    )
    rows = [dict(zip(summary["columns"], row, strict=True)) for row in summary["rows"]]
    # a measurement which ran without an outcome passes with its agreements
    assert {row["result"] for row in rows} == {"pass"}
    core = next(r for r in rows if r["engine"] == "core" and r["model"] == 0)
    assert core["p:compile"] == pytest.approx(0.004)
    assert core["p:load"] == pytest.approx(0.001)
    assert core["p:simulate"] == pytest.approx(0.002)
    assert core["p:load_simulate"] == pytest.approx(0.003)
    # a model seen for the first time is compiled, instantiated and loaded
    assert core["p:compile_load_simulate"] == pytest.approx(0.0075)
    roadrunner = next(
        r for r in rows if r["engine"] == "roadrunner" and r["model"] == 0
    )
    assert roadrunner["p:compile"] is None
    assert roadrunner["p:compile_load_simulate"] == pytest.approx(0.054)
    phases = summary["phases"]
    assert phases["table"] == "warm"
    assert phases["order"] == list(tp.PHASES)
    assert phases["reference"] == "core/python"
    definitions = phases["definitions"]
    assert definitions["core/python"]["compile_load_simulate"] == {
        "sum": ["compile", "instantiate", "load", "simulate"]
    }
    assert definitions["roadrunner/python"]["compile"]["not"] == "separable"
    assert definitions["roadrunner/python"]["compile_load_simulate"] == {
        "sum": ["first_compile", "simulate"]
    }
    # roadrunner is twice the core on every model, the reference has no row
    relative = phases["relative"]["simulate"]
    assert set(relative) == {"roadrunner/python"}
    assert relative["roadrunner/python"]["models"] == 3
    assert relative["roadrunner/python"]["geometric_mean"] == pytest.approx(2.0)
    assert relative["roadrunner/python"]["median"] == pytest.approx(2.0)
    # the time is proportional to the size (species + parameters): slope 1
    trend = phases["trends"]["simulate"]["core/python"]
    assert trend["slope"] == pytest.approx(1.0)
    assert trend["points"] == 3
    assert trend["low"] == pytest.approx(10)
    assert trend["high"] == pytest.approx(1000)
    assert "roadrunner/python" not in phases["trends"]["compile"]


def test_a_corpus_run_has_the_load_and_the_simulation_of_one_call(
    tmp_path: Path,
) -> None:
    published = publish.publish(
        [_write(_corpus_run(), tmp_path / "in")],
        tmp_path / "published",
        "81",
        created=_created(29),
    )
    summary = json.loads(
        (published.directory / "summary" / "biomodels.json").read_text()
    )
    assert summary["phases"]["table"] == "cold"
    rows = [dict(zip(summary["columns"], row, strict=True)) for row in summary["rows"]]
    for row in rows:
        assert row["p:load"] is None
        assert row["p:simulate"] == pytest.approx(0.002)
        assert row["p:compile_load_simulate"] == pytest.approx(0.012)
    assert summary["phases"]["definitions"]["core/python"]["load"]["not"] == "separable"


def test_the_corpora_of_a_run_are_published_together_task_by_task(
    tmp_path: Path,
) -> None:
    # m1 in two corpora: roadrunner twice the core on BioModels and half of it
    # on the SBML Test Suite, so a ratio taken by the model alone would mix
    # the two; the native benchmark is measured apart and not pooled
    documents = [
        *_corpus_run("m1", simulate=(0.002, 0.004)),
        *_corpus_run("m1", corpus="sbml-testsuite", simulate=(0.008, 0.004)),
    ]
    measurements = _write(documents, tmp_path / "in")
    native = _write(
        [_native("core", "python"), _native("core", "rust")], tmp_path / "native"
    )
    published = publish.publish(
        [measurements, native], tmp_path / "published", "90", created=_created(29)
    )
    pooled = published.run["pooled"]
    assert pooled["datasets"] == ["biomodels", "sbml-testsuite"]
    relative = pooled["relative"]["simulate"]["roadrunner/python"]
    assert relative["models"] == 2
    assert relative["geometric_mean"] == pytest.approx(1.0)
    assert relative["median"] == pytest.approx(1.25)
    assert pooled["counts"]["simulate"]["roadrunner/python"] == {
        "biomodels": {"models": 1, "relative": 1},
        "sbml-testsuite": {"models": 1, "relative": 1},
    }
    assert "core/rust" not in pooled["counts"]["simulate"]
    stored = json.loads((published.directory / "run.json").read_text())
    assert stored["pooled"] == json.loads(json.dumps(pooled))
    # a run of one corpus has no pool
    one = publish.publish(
        [_write(_corpus_run(), tmp_path / "one")],
        tmp_path / "published",
        "91",
        created=_created(29),
    )
    assert "pooled" not in one.run


def test_only_reported_physical_equality_of_timed_integrations_reaches_summary(
    tmp_path: Path,
) -> None:
    initial = {"scalar": 1e-12, "initial_sample": True}
    equal = {"scalar": 1e-12, "equivalent": True}
    unequal = {"scalar": 1e-12, "equivalent": False}
    unknown = {"scalar": 1e-12}
    cases = [
        ("matching", [initial, equal, equal], True),
        ("mixed", [equal, unequal], False),
        ("missing", [equal, unknown], None),
        ("known-unequal", [unknown, unequal], False),
        ("initial-only", [initial], None),
        ("no-report", [], None),
    ]
    documents = []
    for model, weights, _ in cases:
        [core, opencor] = _corpus_run(model)
        opencor["engine"]["name"] = "opencor"
        opencor["simulation"]["absolute_tolerances"] = {
            "agreement": [{"first_call": 0, "weights": equal}],
            "timed": [{"first_call": i, "weights": w} for i, w in enumerate(weights)],
        }
        m.validate(opencor)
        documents.extend((core, opencor))
    run = publish.publish(
        [_write(documents, tmp_path / "inputs")], tmp_path / "out", "weights"
    )
    summary = json.loads((run.directory / "summary" / "biomodels.json").read_bytes())
    rows = [dict(zip(summary["columns"], row, strict=True)) for row in summary["rows"]]
    result = {
        summary["models"][r["model"]]["id"]: r["opencor_timed_equivalent"]
        for r in rows
        if r["engine"] == "opencor"
    }
    assert result == {model: expected for model, _, expected in cases}
    assert all(
        r["opencor_timed_equivalent"] is None for r in rows if r["engine"] == "core"
    )


def test_published_engine_detail_keeps_the_physical_tolerances_of_each_experiment(
    tmp_path: Path, corpora: Path
) -> None:
    from sbmlsim_compare import backends
    from sbmlsim_compare.corpora import petab

    if backends.missing("opencor"):
        pytest.skip("OpenCOR is not installed")
    problem = petab.testsuite_problem(petab.fetch_testsuite(), "sbml/0001")
    core, opencor = petab.run_engines(problem, ["core", "opencor"])
    reports = opencor["simulation"]["absolute_tolerances"]
    assert reports["timed"] and all("experiment" in r for r in reports["timed"])
    assert publish._opencor_timed_equivalent(opencor) is True
    for entry in reports["timed"]:
        weights = entry["weights"]
        reference = weights.pop("core_reference")
        assert publish._opencor_timed_equivalent(opencor) is None
        weights["core_reference"] = reference
        state = weights["states"][0]
        applied = state.pop("applied_in_core_coordinate")
        assert publish._opencor_timed_equivalent(opencor) is None
        state["applied_in_core_coordinate"] = applied
    measured = _write([core, opencor], tmp_path / "measurements")
    before = m.file_of(opencor, measured).read_bytes()
    published = publish.publish(
        [measured], tmp_path / "published", "1", created=_created(29)
    )
    [file] = (published.directory / "models" / "petab-testsuite").glob("*.json")
    model = json.loads(file.read_text())
    details = {entry["engine"]["name"]: entry for entry in model["measurements"]}
    assert details["opencor"]["absolute_tolerances"] == reports
    assert "absolute_tolerances" not in details["core"]
    assert "absolute_tolerances" not in model["simulation"]
    assert m.file_of(opencor, measured).read_bytes() == before


def test_the_summary_of_a_dataset_says_what_its_simulations_were_measured_with(
    tmp_path: Path,
) -> None:
    """A reader of the dashboard sees the tolerances and the rounds of a dataset."""
    documents = _corpus_run(corpus="benchmark")
    for document in documents:
        document["simulation"].update(
            tolerances={"absolute": 1e-10, "relative": 1e-10},
            agreement_tolerances={"absolute": 1e-12, "relative": 1e-10},
        )
        document["values"] = {
            "output_times": 101,
            "points": 1000,
            "repetitions": 20,
            "warmups": 3,
            "rounds": 5,
            "workers": 1,
        }
    published = publish.publish(
        [_write(documents, tmp_path / "in")],
        tmp_path / "out",
        "run",
        created=_created(29),
    )
    summary = json.loads(
        (published.directory / "summary" / "benchmark.json").read_text()
    )
    measured = summary["measured"]
    assert measured["tolerances"] == {"absolute": 1e-10, "relative": 1e-10}
    assert measured["agreement_tolerances"] == {"absolute": 1e-12, "relative": 1e-10}
    assert measured["models"]["m1"] == {
        "output_times": 101,
        "points": 1000,
        "repetitions": 20,
        "warmups": 3,
        "rounds": 5,
    }


def test_a_dataset_without_recorded_settings_has_no_measured_block(
    tmp_path: Path,
) -> None:
    """A corpus which records no tolerances and no rounds publishes no empty block."""
    published = publish.publish(
        [_write(_corpus_run(), tmp_path / "in")],
        tmp_path / "out",
        "run",
        created=_created(29),
    )
    summary = json.loads(
        (published.directory / "summary" / "biomodels.json").read_text()
    )
    assert "measured" not in summary


def test_a_measurement_of_the_older_key_publishes_no_timed_tolerances(
    tmp_path: Path,
) -> None:
    """Before `agreement_tolerances`, `tolerances` was the agreement run and not the timed one.

    Such a measurement publishes the rounds it records and no tolerances, rather
    than the tolerances of another run under the name of the timed one.
    """
    documents = _corpus_run(corpus="benchmark")
    for document in documents:
        document["simulation"]["tolerances"] = {"absolute": 1e-12, "relative": 1e-10}
        document["values"] = {"output_times": 101, "rounds": 5}
    published = publish.publish(
        [_write(documents, tmp_path / "in")],
        tmp_path / "out",
        "run",
        created=_created(29),
    )
    measured = json.loads(
        (published.directory / "summary" / "benchmark.json").read_text()
    )["measured"]
    assert "tolerances" not in measured
    assert measured["models"]["m1"] == {"output_times": 101, "rounds": 5}

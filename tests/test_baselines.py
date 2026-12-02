"""The baselines of the corpora."""

import json
from pathlib import Path

from sbmlsim_compare import baselines


def _document(
    model: str, outcome: str, engine: str = "core", version: str = "v1"
) -> dict:
    return {
        "corpus": {"name": "sbml-testsuite", "version": version},
        "engine": {"name": engine, "version": "1"},
        "model": {"id": model},
        "status": {"code": "ok", "message": None, "outcome": outcome},
    }


def test_a_baseline_is_written_per_corpus_and_engine(tmp_path: Path) -> None:
    documents = [
        _document("00002", "pass"),
        _document("00001", "tolerance"),
        _document("00001", "pass", "roadrunner"),
    ]
    written = baselines.write(documents, tmp_path)
    assert written == [
        tmp_path / "sbml-testsuite" / "core.json",
        tmp_path / "sbml-testsuite" / "roadrunner.json",
    ]
    core = json.loads(written[0].read_text(encoding="utf-8"))
    assert core == {
        "corpus": "sbml-testsuite",
        "version": "v1",
        "engine": "core",
        "engine_versions": ["1"],
        "n_models": 2,
        "n_passed": 1,
        "outcomes": {"00001": "tolerance", "00002": "pass"},
    }
    assert baselines.differences(documents, tmp_path) == []


def test_a_baseline_records_the_versions_of_its_engine(tmp_path: Path) -> None:
    first = _document("00001", "pass")
    baselines.write([first, _document("00002", "pass")], tmp_path)
    newer = _document("00002", "pass")
    newer["engine"]["version"] = "2"
    baselines.write([newer], tmp_path)
    # the outcome kept from the first run keeps its version
    content = baselines.read(tmp_path, "sbml-testsuite", "core") or {}
    assert content["engine_versions"] == ["1", "2"]
    baselines.write([first, newer], tmp_path)
    content = baselines.read(tmp_path, "sbml-testsuite", "core") or {}
    assert content["engine_versions"] == ["1", "2"]
    first["engine"]["version"] = "2"
    baselines.write([first, newer], tmp_path)
    content = baselines.read(tmp_path, "sbml-testsuite", "core") or {}
    assert content["engine_versions"] == ["2"]


def test_a_run_of_a_part_keeps_the_other_outcomes(tmp_path: Path) -> None:
    baselines.write([_document("00001", "pass"), _document("00002", "pass")], tmp_path)
    baselines.write([_document("00002", "tolerance")], tmp_path)
    assert (baselines.read(tmp_path, "sbml-testsuite", "core") or {})["outcomes"] == {
        "00001": "pass",
        "00002": "tolerance",
    }
    # another version of the corpus starts a new baseline
    baselines.write([_document("00003", "pass", version="v2")], tmp_path)
    assert (baselines.read(tmp_path, "sbml-testsuite", "core") or {})["outcomes"] == {
        "00003": "pass"
    }


def test_an_outcome_which_changed_is_a_difference(tmp_path: Path) -> None:
    baselines.write([_document("00001", "pass")], tmp_path)
    assert baselines.differences([_document("00001", "tolerance")], tmp_path) == [
        "sbml-testsuite core 00001: tolerance, the baseline pass"
    ]
    assert baselines.differences([_document("00009", "pass")], tmp_path) == [
        "sbml-testsuite core 00009: pass, the baseline has no outcome"
    ]
    assert baselines.differences(
        [_document("00001", "pass", engine="amici")], tmp_path
    ) == ["sbml-testsuite amici: no baseline"]
    assert (
        "the baseline is of the version v1"
        in baselines.differences([_document("00001", "pass", version="v2")], tmp_path)[
            0
        ]
    )


def test_a_full_run_which_lost_a_model_is_a_difference(tmp_path: Path) -> None:
    baselines.write([_document("00001", "pass"), _document("00002", "pass")], tmp_path)
    run = [_document("00001", "pass")]
    assert baselines.differences(run, tmp_path) == []
    assert baselines.differences(run, tmp_path, full=True) == [
        "sbml-testsuite core 00002: not measured, the baseline pass"
    ]


def test_an_unstable_model_may_have_any_of_its_outcomes(tmp_path: Path) -> None:
    baselines.write([_document("00285", "pass")], tmp_path)
    path = baselines.path_of(tmp_path, "sbml-testsuite", "core")
    content = json.loads(path.read_text(encoding="utf-8"))
    content["unstable"] = {
        "00285": {"outcomes": ["pass", "not_read"], "reason": "flaky"}
    }
    path.write_text(json.dumps(content), encoding="utf-8")
    assert baselines.differences([_document("00285", "not_read")], tmp_path) == []
    assert baselines.differences([_document("00285", "tolerance")], tmp_path) != []
    # writing again keeps the list
    baselines.write([_document("00285", "pass")], tmp_path)
    assert "unstable" in json.loads(path.read_text(encoding="utf-8"))


def test_a_run_of_another_version_compares_the_models_of_the_baseline(
    tmp_path: Path,
) -> None:
    baselines.write([_document("a", "pass"), _document("b", "pass")], tmp_path)
    run = [
        _document("a", "pass", version="v2"),
        _document("b", "differs", version="v2"),
        _document("new", "pass", version="v2"),
    ]
    assert baselines.differences(run, tmp_path, any_version=True) == [
        "sbml-testsuite core b: differs, the baseline pass"
    ]


def test_a_full_run_without_measurements_of_an_engine_is_a_difference(
    tmp_path: Path,
) -> None:
    baselines.write(
        [
            _document("00001", "pass"),
            _document("00001", "pass", engine="amici"),
            _document("00002", "tolerance", engine="amici"),
        ],
        tmp_path,
    )
    # the core measured, AMICI not at all: every model of its baseline is
    # not measured, not silently skipped
    run = [_document("00001", "pass")]
    assert baselines.differences(run, tmp_path) == []
    assert baselines.differences(
        run, tmp_path, full=True, engines=["core", "amici"]
    ) == [
        "sbml-testsuite amici: not measured, the baseline has 2 models",
        "sbml-testsuite amici 00001: not measured, the baseline pass",
        "sbml-testsuite amici 00002: not measured, the baseline tolerance",
    ]
    # without the engines named, every engine of a baseline of the corpus
    assert baselines.differences(run, tmp_path, full=True)[0] == (
        "sbml-testsuite amici: not measured, the baseline has 2 models"
    )


def test_a_full_check_of_an_empty_run_is_a_difference(tmp_path: Path) -> None:
    baselines.write([_document("00001", "pass", engine="amici")], tmp_path)
    assert baselines.differences(
        [], tmp_path, full=True, corpus="sbml-testsuite", engines=["amici"]
    ) == [
        "sbml-testsuite amici: not measured, the baseline has 1 models",
        "sbml-testsuite amici 00001: not measured, the baseline pass",
    ]
    # nothing measured and no corpus named: nothing can be compared
    assert baselines.differences([], tmp_path, full=True) == ["nothing was measured"]
    # an engine without a baseline of the corpus expects nothing
    assert (
        baselines.differences(
            [], tmp_path, full=True, corpus="sbml-testsuite", engines=["copasi"]
        )
        == []
    )

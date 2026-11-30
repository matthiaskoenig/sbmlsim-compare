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
        "n_models": 2,
        "n_passed": 1,
        "outcomes": {"00001": "tolerance", "00002": "pass"},
    }
    assert baselines.differences(documents, tmp_path) == []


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

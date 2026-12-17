"""The agreement report of a model package: its data, its page and its figure."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from sbmlsim_compare import agreement
from sbmlsim_compare import measurement as m
from sbmlsim_compare.cli import main


def _document(
    run: str, engine: str, outcome: str, max_rel: float | None = None
) -> dict[str, Any]:
    against = None
    if max_rel is not None:
        against = {
            "max_abs": 0.0,
            "max_rel": max_rel,
            "worst": "[A]",
            "compared": 10,
            "criterion": {"kind": "scaled", "absolute": 1e-12, "relative": 2.7e-7},
            "passed": max_rel <= 2.7e-7,
        }
    code = m.OK if outcome in ("pass", "differs") else m.FAILED
    return m.measurement(
        corpus="complex-models",
        corpus_version="pkdb_models@322cebf4f271",
        model_id=f"pkdb_models/toy/toy_body_flat/{run}",
        source="pkdb_models/models/toy/models/output/models/toy_body_flat.xml",
        sha256="0" * 64,
        simulation={
            "kind": "timecourse",
            "start": 0.0,
            "end": 10.0,
            "tolerances": {"absolute": 1e-12, "relative": 1e-10},
        },
        engine=engine,
        status=m.status(code, None if code == m.OK else "it failed", outcome),
        agreement_core=against,
        tags=["package:pkdb_models", "project:toy", "variant:male", f"panel:{run}"],
    )


@pytest.fixture
def documents() -> list[dict[str, Any]]:
    found = [
        _document("dose_0", "core", "pass"),
        _document("dose_0", "roadrunner", "pass", 1e-9),
        _document("dose_0", "copasi", "differs", 1e-5),
        _document("renal_0", "core", "pass"),
        _document("renal_0", "roadrunner", "pass", 3e-10),
        _document("renal_0", "copasi", "simulation_error"),
    ]
    other = _document("dose_0", "core", "pass")
    other["model"]["id"] = "benchmark/demo"
    other["model"]["tags"] = ["package:sbmlsim"]
    return [*found, other]


def test_the_report_of_a_package_has_every_simulation_and_engine(
    documents: list[dict[str, Any]], tmp_path: Path
) -> None:
    baseline = tmp_path / "core.json"
    baseline.write_text(
        json.dumps(
            {
                "version": "abc",
                "engine": "core",
                "n_models": 3,
                "n_passed": 2,
                "outcomes": {"1": "pass", "2": "pass", "3": "not_read"},
            }
        ),
        encoding="utf-8",
    )
    data = agreement.report(documents, "pkdb_models", baseline)
    assert data["schema"] == agreement.AGREEMENT_SCHEMA
    assert data["url"].endswith("/agreement/pkdb_models/")
    assert data["engines"]["copasi"]["outcomes"] == {
        "differs": 1,
        "simulation_error": 1,
    }
    assert data["testsuite"]["passed"] == 2
    assert data["testsuite"]["outcomes"] == {"not_read": 1, "pass": 2}
    assert data["testsuite"]["engine_versions"] is None
    assert "records no version of the core" in agreement.markdown(data)
    assert "at pkdb_models@322cebf4f271" in agreement.markdown(data)
    assert not data["corpus"]["benchmark"]
    # the models of the benchmark do not carry the commit of pkdb_models
    content = json.loads(baseline.read_text(encoding="utf-8"))
    baseline.write_text(json.dumps({**content, "engine_versions": ["0.53.0"]}))
    benchmark = agreement.report(documents, "sbmlsim", baseline)
    assert benchmark["corpus"]["benchmark"]
    page = agreement.markdown(benchmark)
    assert "pkdb_models@" not in page
    assert "its models of the benchmark" in page
    assert "measured with sbmlsim-core 0.53.0" in page
    runs = {run["panel"]: run for run in data["simulations"]}
    assert set(runs) == {"dose_0", "renal_0"}
    assert runs["dose_0"]["engines"]["copasi"]["max_rel"] == 1e-5
    assert runs["renal_0"]["engines"]["copasi"]["message"] == "it failed"
    with pytest.raises(ValueError, match="No measurements"):
        agreement.report(documents, "unknown", baseline)


def test_the_page_its_data_and_its_figure_are_written(
    documents: list[dict[str, Any]], tmp_path: Path
) -> None:
    measurements = tmp_path / "results"
    for document in documents:
        m.write(document, measurements)
    out = tmp_path / "docs" / "agreement" / "pkdb_models"
    assert main(["agreement", "pkdb_models", str(measurements), "--out", str(out)]) == 0
    page = (out / "index.md").read_text(encoding="utf-8")
    assert "# Agreement of the models of pkdb_models" in page
    assert "| toy | male | dose_0 | pass | pass 1e-09 | differs 1e-05 |" in page
    data = json.loads((out / "agreement.json").read_text(encoding="utf-8"))
    assert data["package"] == "pkdb_models"
    assert (out / "agreement.svg").read_text(encoding="utf-8").startswith("<svg")


def test_a_directory_of_measurements_named_agreement_is_reported(
    documents: list[dict[str, Any]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # `report agreement` is the summary of the directory `agreement`
    for document in documents:
        m.write(document, tmp_path / "agreement")
    monkeypatch.chdir(tmp_path)
    assert main(["report", "agreement"]) == 0
    assert "| COPASI |" in capsys.readouterr().out


def test_a_report_of_the_mixed_criterion_reads_the_ratio_to_the_bound(
    tmp_path: Path,
) -> None:
    """The measurements of the mixed criterion are reported by their ratio to the bound, whose criterion is 1."""
    columns = {"x": np.array([1.0, 2.0]), "flux": np.array([6.0e-9, 6.2e-9])}
    observed = {"x": np.array([1.0, 2.0]), "flux": np.array([6.0e-9 + 7e-14, 6.2e-9])}
    against = m.scaled_agreement(columns, observed, 1e-12)
    assert against["passed"] and against["max_rel"] > 2.7e-7
    documents = [_document("dose_0", "core", "pass")]
    other = _document("dose_0", "roadrunner", "pass")
    other["agreement"]["core"] = against
    documents.append(other)
    data = agreement.report(documents, "pkdb_models", tmp_path / "no-baseline.json")
    assert data["criterion"]["kind"] == m.MIXED
    entry = data["simulations"][0]["engines"]["roadrunner"]
    assert entry["ratio"] == against["ratio"]
    page = agreement.markdown(data)
    assert "plus 1e-12, the absolute tolerance of the runs" in page
    assert f"| pass {against['ratio']:.2g} |" in page
    assert "largest difference of a column over its bound" in page
    agreement.figure(data).save(tmp_path / "agreement.svg")
    assert "over its bound" in (tmp_path / "agreement.svg").read_text(encoding="utf-8")

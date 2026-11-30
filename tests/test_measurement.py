"""The measurement JSON and its schema."""

import json
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from sbmlsim_compare import measurement as m


def _document(**changes: object) -> dict:
    document = m.measurement(
        corpus="sbml-testsuite",
        corpus_version="abc",
        model_id="00001",
        source="00001/00001-sbml-l3v2.xml",
        sha256="0" * 64,
        simulation={"kind": "timecourse", "start": 0.0, "end": 5.0, "steps": 50},
        engine="core",
        status=m.status(m.OK, outcome="pass"),
        timings={"load": m.timing([0.2, 0.1, 0.3], calls=10, warmups=3)},
        agreement_reference=m.pointwise_agreement(
            {"x": np.ones(3)}, {"x": np.ones(3)}, 1e-9, 1e-6
        ),
    )
    document.update(changes)
    return document


def test_the_schema_is_a_valid_json_schema() -> None:
    jsonschema.Draft202012Validator.check_schema(m.schema())
    assert m.schema()["properties"]["schema"]["const"] == m.SCHEMA_VERSION


def test_a_measurement_is_valid_and_records_its_environment() -> None:
    document = _document()
    m.validate(document)
    assert document["schema"] == "measurement/1"
    assert document["engine"]["version"] == m.version_of("sbmlsim-core")
    assert document["environment"]["packages"]["sbmlsim"] == m.version_of("sbmlsim")
    assert document["environment"]["machine"]["cpus"] >= 1
    assert document["timings"]["load"] == {
        "median": 0.2,
        "rounds": [0.2, 0.1, 0.3],
        "calls": 10,
        "warmups": 3,
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"schema": "measurement/2"},
        {"path": "java"},
        {"engine": {"name": "other", "version": None}},
        {"status": {"code": "failed", "message": None}},
        {"timings": {"load": {"median": 1.0, "rounds": []}}},
        {"extra": 1},
    ],
)
def test_a_document_which_is_no_measurement_is_refused(changes: dict) -> None:
    with pytest.raises(jsonschema.ValidationError):
        m.validate(_document(**changes))


def test_a_status_which_is_not_ok_needs_a_message() -> None:
    with pytest.raises(ValueError, match="needs a message"):
        m.status(m.FAILED)
    with pytest.raises(ValueError, match="Unknown status"):
        m.status("broken", "x")


def test_the_scaled_agreement_is_the_one_of_the_benchmark() -> None:
    reference = {"x": np.array([1.0, 2.0]), "zero": np.zeros(2), "only": np.ones(2)}
    observed = {"x": np.array([1.0, 2.0000002]), "zero": np.array([1e-18, 0.0])}
    agreement = m.scaled_agreement(reference, observed)
    assert agreement["max_rel"] == pytest.approx(1e-7, rel=1e-9)
    assert agreement["max_abs"] == 1e-18
    assert agreement["worst"] == "x"
    assert agreement["compared"] == 4
    assert agreement["passed"]
    assert not m.scaled_agreement(reference, {"x": np.array([1.0, 2.1])})["passed"]


def test_a_value_missing_in_one_result_fails_the_agreement() -> None:
    agreement = m.scaled_agreement(
        {"x": np.array([1.0, np.nan])}, {"x": np.array([1.0, 2.0])}
    )
    assert not agreement["passed"]
    assert agreement["worst"] == "x"
    # a value missing in both is equal
    assert m.scaled_agreement(
        {"x": np.array([1.0, np.nan])}, {"x": np.array([1.0, np.nan])}
    )["passed"]


def test_the_pointwise_agreement_is_the_criterion_of_the_test_suite() -> None:
    expected = {"x": np.array([1.0, 100.0, np.nan])}
    agreement = m.pointwise_agreement(
        expected, {"x": np.array([1.0, 100.0001, np.nan])}, 1e-9, 1e-6
    )
    assert agreement["passed"]
    assert agreement["max_abs"] == pytest.approx(1e-4)
    failed = m.pointwise_agreement(
        expected, {"x": np.array([1.0, 100.01, np.nan])}, 1e-9, 1e-6
    )
    assert not failed["passed"] and failed["worst"] == "x"
    assert not m.pointwise_agreement(expected, {}, 1e-9, 1e-6)["passed"]


def test_a_measurement_is_written_and_read_back(tmp_path: Path) -> None:
    document = _document(
        model={"id": "v1/sbml/0001", "source": "a.yaml", "sha256": None}
    )
    path = m.write(document, tmp_path)
    assert (
        path
        == tmp_path / "sbml-testsuite" / "core" / "python" / "v1" / "sbml" / "0001.json"
    )
    assert list(m.read(tmp_path)) == [json.loads(path.read_text(encoding="utf-8"))]
    (tmp_path / "other.json").write_text("[]", encoding="utf-8")
    assert len(list(m.read(tmp_path))) == 1


def test_a_number_which_is_not_finite_is_null() -> None:
    document = _document(values={"llh": float("inf"), "chi2": 1.0})
    m.validate(document)
    assert m.measurement(
        corpus="c",
        corpus_version="v",
        model_id="m",
        source="s",
        sha256=None,
        simulation={"kind": "petab"},
        engine="roadrunner",
        status=m.status(m.OK),
        values={"llh": float("nan")},
    )["values"] == {"llh": None}

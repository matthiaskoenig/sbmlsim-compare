"""The runner of the SBML Test Suite on the cases of `tests/data/corpora`."""

from pathlib import Path

import pytest

from sbmlsim_compare import backends
from sbmlsim_compare import measurement as m
from sbmlsim_compare.corpora import sbml_testsuite as s


def test_the_cases_are_read_with_their_settings(corpora: Path) -> None:
    root = s.fetch()
    assert root == corpora / "sbml-testsuite"
    cases = {case.cid: case for case in s.cases(root)}
    assert set(cases) == {"00001", "00026", "01397"}
    case = cases["00001"]
    assert case.selections[0] == "time"
    assert case.simulation().steps == case.steps
    assert set(case.expected()) == set(case.variables)
    assert "-sbml-l3v2" in case.model_file.name
    assert cases["01397"].model_file.name.endswith("l2v5.xml")
    assert [c.cid for c in s.cases(root, ["00026"])] == ["00026"]


def test_a_case_passes_on_the_core_and_roadrunner_which_is_compared_with_it(
    corpora: Path,
) -> None:
    root = s.fetch()
    [case] = s.cases(root, ["00001"])
    core, roadrunner = s.run_engines(case, ["core", "roadrunner"], root)
    for document in (core, roadrunner):
        m.validate(document)
        assert document["status"] == {"code": "ok", "message": None, "outcome": "pass"}
        assert document["agreement"]["reference"]["passed"]
        assert document["agreement"]["reference"]["criterion"]["kind"] == "pointwise"
        assert document["model"]["source"] == "00001/00001-sbml-l3v2.xml"
        assert document["simulation"]["reference"] == "00001/00001-settings.txt"
        assert {"load", "simulate"} <= set(document["timings"])
    assert core["agreement"]["core"] is None
    against = roadrunner["agreement"]["core"]
    assert against["passed"] and against["max_rel"] < 1e-6
    assert roadrunner["engine"] == {
        "name": "roadrunner",
        "version": backends.version("roadrunner"),
    }


def test_a_case_libsbml_cannot_convert_is_not_converted(corpora: Path) -> None:
    root = s.fetch()
    [case] = s.cases(root, ["01397"])
    [document] = s.run_engines(case, ["core"], root)
    m.validate(document)
    assert document["status"]["code"] == "failed"
    assert document["status"]["outcome"] == s.NOT_CONVERTED
    assert "fast reaction" in document["status"]["message"]


@pytest.mark.parametrize("engine", ["copasi", "amici"])
def test_a_case_passes_on_the_other_engines(corpora: Path, engine: str) -> None:
    if backends.missing(engine):
        pytest.skip(f"{engine} is not installed")
    root = s.fetch()
    [case] = s.cases(root, ["00026"])
    _, document = s.run_engines(case, ["core", engine], root)
    m.validate(document)
    assert document["status"]["outcome"] == s.PASS
    assert document["agreement"]["core"]["passed"]

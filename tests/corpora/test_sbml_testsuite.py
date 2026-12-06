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
        # case 00001: S1 -> S2 in compartment C with k1
        assert document["model"]["size"] == {
            "species": 2,
            "parameters": 1,
            "compartments": 1,
            "reactions": 1,
            "events": 0,
        }
    assert core["engine"]["model_backend"] == "native-c"
    assert len(core["environment"]["native_model"]["library_sha256"]) == 64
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


@pytest.mark.parametrize("engine", ["copasi", "amici", "opencor"])
def test_a_case_passes_on_the_other_engines(corpora: Path, engine: str) -> None:
    if backends.missing(engine):
        pytest.skip(f"{engine} is not installed")
    root = s.fetch()
    [case] = s.cases(root, ["00001" if engine == "opencor" else "00026"])
    _, document = s.run_engines(case, ["core", engine], root)
    m.validate(document)
    assert document["status"]["outcome"] == s.PASS
    if engine == "opencor":
        m.validate(document)
        weights = document["simulation"]["absolute_tolerances"]
        assert set(weights) == {"timed"}
        assert all(entry["weights"]["equivalent"] for entry in weights["timed"])
        assert weights["timed"]

    assert document["agreement"]["core"]["passed"]


class _Result:
    def __init__(self, values: list[list[float]]) -> None:
        self.columns = ["time", "S1"]
        self.values = values


class _Model:
    def set_selections(self, selections: list[str]) -> None:
        self.selections = selections


class _Simulator:
    """Answers the simulations of the repeat check in turn."""

    def __init__(self, answers: list[object]) -> None:
        self.answers = list(answers)

    def load(self, source: object) -> _Model:
        return _Model()

    def simulate(self, model: object, simulation: object) -> object:
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_the_repeat_check_compares_a_steady_state_with_the_one_of_a_fresh_model(
    corpora: Path,
) -> None:
    [case] = s.cases(s.fetch(), ["00001"])
    first = _Result([[0.0, 1.0]])
    other = _Result([[0.0, 1.5]])
    # the same again, a shorter one, the same again, the fresh steady state,
    # the loaded steady state
    passes = _Simulator([first, first, first, first, first])
    assert s.repeat_check(case, passes, _Model(), first, case.model_file) == ""
    differs = _Simulator([first, first, first, first, other])
    message = s.repeat_check(case, differs, _Model(), first, case.model_file)
    assert message.startswith(
        "a steady state after the simulations of the loaded model"
    )
    errors = _Simulator([first, first, first, first, RuntimeError("no steady state")])
    message = s.repeat_check(case, errors, _Model(), first, case.model_file)
    assert message.endswith(
        "gives RuntimeError, a steady state of a fresh model results"
    )
    second = _Simulator([other])
    assert "the second simulation of the loaded model differs" in s.repeat_check(
        case, second, _Model(), first, case.model_file
    )


def test_a_case_records_its_time_course_on_request(corpora: Path) -> None:
    root = s.fetch()
    [case] = s.cases(root, ["00001"])
    plain, _ = s.run_engines(case, ["core", "roadrunner"], root)
    assert "outputs" not in plain
    core, roadrunner = s.run_engines(
        case, ["core", "roadrunner"], root, timecourses=True
    )
    for document in (core, roadrunner):
        m.validate(document)
        output = document["outputs"]["timecourse"]
        assert output["columns"][0] == "time"
        assert sorted(output["columns"][1:]) == sorted(case.variables)
        assert len(output["values"]) == case.steps + 1
        assert output["values"][0][0] == 0.0


def test_the_engines_which_finished_are_reported_after_every_engine(
    corpora: Path,
) -> None:
    import copy

    root = s.fetch()
    [case] = s.cases(root, ["00001"])
    reported: list[list[dict]] = []
    documents = s.run_engines(
        case,
        ["core", "roadrunner"],
        root,
        timecourses=True,
        finished=lambda done: reported.append(copy.deepcopy(list(done))),
    )
    assert [[d["engine"]["name"] for d in r] for r in reported] == [
        ["core"],
        ["core", "roadrunner"],
    ]
    # with its time course, as the measurement of a whole run
    assert "outputs" in reported[0][0]
    assert reported[-1] == documents


def test_opencor_skips_event_cases_before_converting_the_sbml(
    corpora: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = s.fetch()
    [case] = s.cases(root, ["00026"])
    monkeypatch.setattr(
        s.Case, "sbml", lambda self: pytest.fail("converted an event model")
    )
    [document] = s.run_engines(case, ["opencor"], root)
    m.validate(document)
    assert document["status"]["code"] == m.UNSUPPORTED
    assert "events" in document["status"]["message"]
    assert document["timings"] == {}

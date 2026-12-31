"""The measurement JSON and its schema."""

import json
import math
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


def test_multi_model_native_builds_retain_each_library_identity():
    build = {
        "source_sha256": "a" * 64,
        "library_sha256": "b" * 64,
        "compiler_flags": ["-O3"],
        "compiler": "cc",
        "library_path": "/model.so",
    }
    doc = m.measurement(
        corpus="petab-testsuite",
        corpus_version="1",
        model_id="multi",
        source="case.yaml",
        sha256="d" * 64,
        simulation={"kind": "petab"},
        engine="core",
        status=m.status(m.OK),
        native_models={"a": build, "b": {**build, "library_sha256": "c" * 64}},
    )
    m.validate(doc)
    assert doc["engine"]["model_backend"] == "native-c"
    assert len(doc["environment"]["native_models"]) == 2
    assert "native_model" not in doc["environment"]


def test_the_schema_is_a_valid_json_schema() -> None:
    jsonschema.Draft202012Validator.check_schema(m.schema())
    assert m.schema()["properties"]["schema"]["const"] == m.SCHEMA_VERSION


def test_a_measurement_is_valid_and_records_its_environment() -> None:
    document = _document()
    m.validate(document)
    assert document["schema"] == "measurement/1"
    assert document["engine"]["version"] == m.version_of("sbmlsim-core")
    assert "model_backend" not in document["engine"]
    assert document["environment"]["packages"]["sbmlsim-core"] == m.version_of(
        "sbmlsim-core"
    )
    assert "sbmlsim" not in document["environment"]["packages"]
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
    reference = {"x": np.array([1.0, 2.0]), "zero": np.zeros(2)}
    observed = {"x": np.array([1.0, 2.0000002]), "zero": np.array([1e-18, 0.0])}
    agreement = m.scaled_agreement(reference, observed, absolute=1e-12)
    assert agreement["max_rel"] == pytest.approx(1e-7, rel=1e-9)
    assert agreement["max_abs"] == 1e-18
    assert agreement["worst"] == "x"
    assert agreement["compared"] == 4
    assert agreement["missing"] == []
    assert agreement["criterion"] == {
        "kind": "mixed",
        "absolute": 1e-12,
        "relative": 2.7e-7,
    }
    # the largest difference of a column over its bound, 2.7e-7 of 2 plus 1e-12
    assert agreement["ratio"] == pytest.approx(2e-7 / (2.7e-7 * 2.0 + 1e-12), rel=1e-6)
    assert agreement["passed"]
    assert not m.scaled_agreement(
        reference, {**observed, "x": np.array([1.0, 2.1])}, 1e-12
    )["passed"]


def test_a_column_which_is_zero_in_the_reference_is_judged_absolutely() -> None:
    """The core never fires an event, roadrunner does: a zero column which differs fails."""
    agreement = m.scaled_agreement(
        {"S": np.zeros(3)}, {"S": np.array([0.0, 1.0, 5.0])}, 1e-12
    )
    assert agreement["max_abs"] == 5.0 and agreement["max_rel"] is None
    assert agreement["worst"] == "S"
    assert not agreement["passed"]
    # within the absolute tolerance of the integration it agrees
    assert m.scaled_agreement({"S": np.zeros(2)}, {"S": np.array([0.0, 1e-13])}, 1e-12)[
        "passed"
    ]


def test_a_missing_column_or_nothing_compared_fails_the_agreement() -> None:
    missing = m.scaled_agreement(
        {"x": np.ones(3), "y": np.ones(3)}, {"x": np.ones(3)}, 1e-12
    )
    assert missing["missing"] == ["y"] and not missing["passed"]
    assert missing["worst"] is None or missing["worst"] in ("x", "y")
    other_length = m.scaled_agreement({"x": np.ones(3)}, {"x": np.ones(2)}, 1e-12)
    assert other_length["missing"] == ["x"] and not other_length["passed"]
    empty = m.scaled_agreement({"x": np.ones(3)}, {}, 1e-12)
    assert empty["compared"] == 0 and not empty["passed"]
    nothing = m.scaled_agreement(
        {"x": np.array([np.nan])}, {"x": np.array([np.nan])}, 1e-12
    )
    assert nothing["compared"] == 0 and not nothing["passed"]


def test_a_value_not_finite_in_either_result_is_left_out() -> None:
    """The rule of the engine benchmark, which every corpus shares."""
    agreement = m.scaled_agreement(
        {"x": np.array([1.0, np.nan, 2.0])}, {"x": np.array([1.0, 2.0, np.inf])}, 1e-12
    )
    assert agreement["compared"] == 1 and agreement["max_rel"] == 0.0
    assert agreement["passed"]


def test_a_column_at_the_tolerance_of_the_integration_agrees() -> None:
    """A column whose magnitude is near the absolute tolerance is judged by it.

    The flux of the bicarbonate buffer of the perfusion, a difference of two
    nearly equal terms, is about 6e-9: roadrunner and sbmlsim-core differ by
    7e-14 on it, a relative 1e-5 of the column but a fourteenth of the
    absolute tolerance of the integration, which neither engine integrates
    more accurately than. The column agrees; a difference of 1e-10, a hundred
    times the tolerance, does not.
    """
    reference = {"BUF_res": np.array([5.91556e-9, 6.169e-9]), "x": np.array([1.0, 2.0])}
    close = {"BUF_res": np.array([5.91549e-9, 6.169e-9]), "x": np.array([1.0, 2.0])}
    agreement = m.scaled_agreement(reference, close, 1e-12)
    assert agreement["max_rel"] == pytest.approx(7e-14 / 6.169e-9, rel=1e-3)
    assert agreement["max_rel"] > m.AGREEMENT_RTOL
    assert agreement["ratio"] < 0.1
    assert agreement["worst"] == "BUF_res"
    assert agreement["passed"]
    far = {
        "BUF_res": np.array([5.91556e-9 + 1e-10, 6.169e-9]),
        "x": np.array([1.0, 2.0]),
    }
    agreement = m.scaled_agreement(reference, far, 1e-12)
    assert agreement["ratio"] > 1.0
    assert not agreement["passed"]


def test_the_error_multiple_is_the_difference_beyond_the_bound_over_the_error() -> None:
    """A column beyond its bound is measured in the integration error of the baseline."""
    time = np.array([0.0, 1.0, 2.0])
    reference = {"time": time, "A": np.array([1.0, 2.0, 4.0]), "B": np.ones(3)}
    baseline = {"time": time, "A": np.array([1.0, 2.0, 4.0004]), "B": np.ones(3)}
    # within the bound of every column: nothing to explain
    assert m.error_multiple(reference, baseline, reference, 1e-12) is None
    assert m.error_multiple(reference, baseline, baseline, 1e-12) == pytest.approx(1.0)
    # three times the error of the baseline in the column which amplifies it
    thrice = {**reference, "A": np.array([1.0, 2.0, 4.0012])}
    assert m.error_multiple(reference, baseline, thrice, 1e-12) == pytest.approx(3.0)
    # the largest column decides
    both = {**thrice, "A": np.array([1.0, 2.0008, 4.0012])}
    assert m.error_multiple(reference, baseline, both, 1e-12) == pytest.approx(3.0)
    # a column the baseline has no error in is explained by none
    other = {**reference, "B": np.array([1.0, 1.0, 1.1])}
    assert m.error_multiple(reference, baseline, other, 1e-12) == math.inf
    # values which are not finite are left out, as the criterion leaves them out
    holes = {**thrice, "A": np.array([1.0, np.nan, 4.0012])}
    assert m.error_multiple(reference, baseline, holes, 1e-12) == pytest.approx(3.0)
    # a column which is missing fails the agreement and is no part of the measure
    assert m.error_multiple(reference, baseline, {"time": time}, 1e-12) is None


def test_the_mixed_criterion() -> None:
    assert m.mixed_passed(1.0)
    assert m.mixed_passed(0.0)
    assert not m.mixed_passed(1.0001)
    assert not m.mixed_passed(float("nan"))
    assert not m.mixed_passed(None)


def test_the_strict_agreement_of_the_benchmark_reads_both_criteria() -> None:
    """A measurement of the mixed rule is judged by its ratio, an archived one of the scaled rule as it was."""
    mixed = {
        "max_rel": 1e-5,
        "max_abs": None,
        "ratio": 0.07,
        "criterion": {"kind": "mixed", "absolute": 1e-12, "relative": 2.7e-7},
        "passed": True,
    }
    assert m.strict_core_passed(mixed)
    assert not m.strict_core_passed({**mixed, "ratio": 1.5})
    assert not m.strict_core_passed({**mixed, "ratio": None})
    assert not m.strict_core_passed(
        {**mixed, "criterion": {"kind": "mixed", "absolute": 1e-9, "relative": 2.7e-7}}
    )
    scaled = {
        "max_rel": 1e-7,
        "max_abs": None,
        "criterion": {"kind": "scaled", "absolute": 1e-12, "relative": 2.7e-7},
        "passed": True,
    }
    assert m.strict_core_passed(scaled)
    assert not m.strict_core_passed({**scaled, "max_rel": 1e-5})


def test_the_scaled_criterion() -> None:
    assert m.scaled_passed(2.7e-7, 1e-12, 1e-12)
    assert not m.scaled_passed(2.8e-7, None, 1e-12)
    assert not m.scaled_passed(None, 2e-12, 1e-12)
    assert not m.scaled_passed(float("nan"), None, 1e-12)
    assert m.scaled_passed(None, None, 1e-12)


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


class _Distribution:
    def __init__(self, text: str | None) -> None:
        self.text = text

    def read_text(self, name: str) -> str | None:
        assert name == "direct_url.json"
        return self.text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (None, None),
        (
            '{"url": "https://github.com/x/y", "vcs_info": {"vcs": "git", '
            '"commit_id": "abcdef0123456789", "requested_revision": "main"}}',
            {
                "kind": "vcs",
                "url": "https://github.com/x/y",
                "vcs": "git",
                "commit": "abcdef0123456789",
                "requested_revision": "main",
            },
        ),
        (
            '{"url": "https://example.org/y-1.0.tar.gz", "archive_info": {}}',
            {"kind": "archive", "url": "https://example.org/y-1.0.tar.gz"},
        ),
    ],
)
def test_the_source_of_a_distribution_is_its_record_of_pep_610(
    monkeypatch: pytest.MonkeyPatch, text: str | None, expected: dict | None
) -> None:
    monkeypatch.setattr(m.metadata, "distribution", lambda name: _Distribution(text))
    assert m.source_of("y") == expected


def test_a_directory_records_no_path_but_its_commit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    text = json.dumps({"url": tmp_path.as_uri(), "dir_info": {"editable": True}})
    monkeypatch.setattr(m.metadata, "distribution", lambda name: _Distribution(text))
    # no checkout of git: no commit
    assert m.source_of("y") == {"kind": "directory", "editable": True}


def test_a_wheel_built_from_a_commit_has_the_source_its_build_declares(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commit = "5665dc669bc515db9c3449dd0a8c46e9f3f5fac8"
    declared = json.dumps(
        {
            "y": {
                "url": "https://github.com/x/y",
                "commit": commit,
                "requested_revision": "develop",
            }
        }
    )
    monkeypatch.setenv(m.SOURCES_VARIABLE, declared)
    wheel = (
        '{"url": "file:///cache/y-1.0-cp310-abi3-linux_x86_64.whl", "archive_info": {}}'
    )
    monkeypatch.setattr(m.metadata, "distribution", lambda name: _Distribution(wheel))
    assert m.source_of("y") == {
        "kind": "vcs",
        "url": "https://github.com/x/y",
        "vcs": "git",
        "commit": commit,
        "requested_revision": "develop",
    }
    assert m.source_of("z") == {
        "kind": "archive",
        "url": "file:///cache/y-1.0-cp310-abi3-linux_x86_64.whl",
    }
    # the declaration never replaces the record of an index or a repository
    monkeypatch.setattr(m.metadata, "distribution", lambda name: _Distribution(None))
    assert m.source_of("y") is None
    # a declaration needs a commit
    with pytest.raises(ValueError, match="has no commit"):
        m.declared_source("y", json.dumps({"y": {"commit": "develop"}}))
    with pytest.raises(ValueError, match="no JSON object"):
        m.declared_source("y", "[1]")


def test_the_exact_version_names_the_commit() -> None:
    env = {
        "packages": {"sbmlsim-core": "0.59.1", "numpy": "2.5.5"},
        "sources": {"sbmlsim-core": {"kind": "vcs", "commit": "b31b9a00452522ad"}},
    }
    assert m.exact_version("sbmlsim-core", env) == "0.59.1 (git b31b9a00)"
    assert m.exact_version("numpy", env) == "2.5.5"
    assert m.exact_version("missing", env) is None
    # this environment records where its distributions came from
    assert "sources" in m.environment()


@pytest.mark.parametrize(
    ("variables", "runner"),
    [
        ({}, "local"),
        (
            {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted"},
            "github-hosted",
        ),
        (
            {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "self-hosted"},
            "github-self-hosted",
        ),
        ({"GITHUB_ACTIONS": "true"}, "github-hosted"),
    ],
)
def test_a_measurement_names_the_runner_it_ran_on(
    monkeypatch: pytest.MonkeyPatch, variables: dict[str, str], runner: str
) -> None:
    for name in ("GITHUB_ACTIONS", "RUNNER_ENVIRONMENT"):
        monkeypatch.delenv(name, raising=False)
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    assert m.runner() == runner


CPUINFO = """processor\t: 0
vendor_id\t: GenuineIntel
model name\t: Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz
flags\t\t: fpu vme sse4_2 avx avx2 fma avx512f avx512dq avx512bw avx512vl avx512_vnni

processor\t: 1
vendor_id\t: GenuineIntel
model name\t: Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz
flags\t\t: fpu vme sse4_2 avx avx2 fma avx512f avx512dq avx512bw avx512vl avx512_vnni
"""


def test_the_cpu_is_read_from_cpuinfo() -> None:
    assert m.cpu_of_cpuinfo(CPUINFO) == {
        "vendor": "GenuineIntel",
        "model": "Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz",
        "features": [
            "sse4_2",
            "avx",
            "avx2",
            "fma",
            "avx512f",
            "avx512dq",
            "avx512bw",
            "avx512vl",
            "avx512_vnni",
        ],
    }
    amd = CPUINFO.replace("GenuineIntel", "AuthenticAMD").replace(
        "avx512f avx512dq avx512bw avx512vl avx512_vnni", ""
    )
    assert m.cpu_of_cpuinfo(amd)["features"] == ["sse4_2", "avx", "avx2", "fma"]
    assert m.cpu_of_cpuinfo("") == {"vendor": None, "model": None, "features": []}


def test_a_measurement_records_the_cpu_of_its_machine() -> None:
    cpu = m.environment()["machine"]["cpu"]
    assert set(cpu) == {"vendor", "model", "features"}
    m.validate(_document())


_SBML = """<?xml version="1.0" encoding="UTF-8"?>
<sbml xmlns="http://www.sbml.org/sbml/level3/version2/core" level="3" version="2">
  <model id="m">
    <listOfCompartments><compartment id="c" size="1" constant="true"/></listOfCompartments>
    <listOfSpecies>
      <species id="A" compartment="c" initialAmount="1" hasOnlySubstanceUnits="false"
               boundaryCondition="false" constant="false"/>
      <species id="B" compartment="c" initialAmount="0" hasOnlySubstanceUnits="false"
               boundaryCondition="false" constant="false"/>
    </listOfSpecies>
    <listOfParameters>
      <parameter id="k1" value="1" constant="true"/>
      <parameter id="k2" value="2" constant="true"/>
      <parameter id="k3" value="3" constant="true"/>
    </listOfParameters>
    <listOfReactions>
      <reaction id="r" reversible="false">
        <listOfReactants><speciesReference species="A" stoichiometry="1" constant="true"/></listOfReactants>
        <listOfProducts><speciesReference species="B" stoichiometry="1" constant="true"/></listOfProducts>
      </reaction>
    </listOfReactions>
  </model>
</sbml>
"""

_COMP = """<?xml version="1.0" encoding="UTF-8"?>
<sbml xmlns="http://www.sbml.org/sbml/level3/version1/core" level="3" version="1"
      xmlns:comp="http://www.sbml.org/sbml/level3/version1/comp/version1" comp:required="true">
  <model id="top">
    <comp:listOfSubmodels>
      <comp:submodel comp:id="one" comp:modelRef="inner"/>
      <comp:submodel comp:id="two" comp:modelRef="inner"/>
    </comp:listOfSubmodels>
  </model>
  <comp:listOfModelDefinitions>
    <comp:modelDefinition id="inner">
      <listOfCompartments><compartment id="c" size="1" constant="true"/></listOfCompartments>
      <listOfSpecies>
        <species id="S" compartment="c" initialAmount="1" hasOnlySubstanceUnits="false"
                 boundaryCondition="false" constant="false"/>
      </listOfSpecies>
      <listOfParameters><parameter id="k" value="1" constant="true"/></listOfParameters>
    </comp:modelDefinition>
  </comp:listOfModelDefinitions>
</sbml>
"""


def test_the_size_of_a_model_is_counted_from_its_sbml(tmp_path: Path) -> None:
    path = tmp_path / "model.xml"
    path.write_text(_SBML, encoding="utf-8")
    size = m.model_size(path)
    assert size == {
        "species": 2,
        "parameters": 3,
        "compartments": 1,
        "reactions": 1,
        "events": 0,
    }
    # a copy of the size, which a caller may change
    size["species"] = 99
    again = m.model_size(path)
    assert again is not None and again["species"] == 2


def test_the_size_of_a_hierarchical_model_is_the_one_flattened(tmp_path: Path) -> None:
    path = tmp_path / "comp.xml"
    path.write_text(_COMP, encoding="utf-8")
    size = m.model_size(path)
    assert size is not None
    assert (size["species"], size["parameters"], size["compartments"]) == (2, 2, 2)


def test_a_file_without_an_sbml_model_has_no_size(tmp_path: Path) -> None:
    assert m.model_size(tmp_path / "missing.xml") is None
    other = tmp_path / "problem.yaml"
    other.write_text("format_version: 2.0.0\n", encoding="utf-8")
    assert m.model_size(other) is None


def test_a_measurement_records_the_size_of_its_model(tmp_path: Path) -> None:
    path = tmp_path / "model.xml"
    path.write_text(_SBML, encoding="utf-8")
    document = m.measurement(
        corpus="biomodels",
        corpus_version="v1",
        model_id="m",
        source="model.xml",
        sha256=m.file_sha256(path),
        simulation={"kind": "timecourse", "start": 0.0, "end": 1.0},
        engine="core",
        status=m.status(m.OK, outcome="pass"),
        size=m.model_size(path),
    )
    m.validate(document)
    assert document["model"]["size"]["parameters"] == 3
    with pytest.raises(jsonschema.ValidationError):
        m.validate(
            {**document, "model": {**document["model"], "size": {"species": -1}}}
        )


def test_a_measurement_of_the_jit_of_the_core_is_a_row_of_its_own(tmp_path: Path):
    """The JIT is filed and shown as its path followed by `-jit`, the C model as its path."""
    jit = _document()
    jit["engine"].update(integrator_backend="native", model_backend=m.NATIVE_JIT)
    m.validate(jit)
    assert m.row_path(jit) == "python-jit"
    assert m.row_path(_document()) == "python"
    assert m.base_path("python-jit") == "python"
    assert m.base_path("rust-jit") == "rust"
    assert m.base_path("cpp") == "cpp"
    assert m.file_of(jit, tmp_path) == (
        tmp_path / "sbml-testsuite" / "core" / "python-jit" / "00001.json"
    )
    # the order of every table: by the path, the native C model before its JIT,
    # a path the package does not know after the known ones
    rows = ["cpp", "rust-jit", "wasm", "python-jit", "rust", "python"]
    assert sorted(rows, key=m.path_order) == [
        "python",
        "python-jit",
        "rust",
        "rust-jit",
        "cpp",
        "wasm",
    ]


def test_a_measurement_of_the_jit_records_its_backend_and_no_native_c_build():
    jit = m.measurement(
        corpus="benchmark",
        corpus_version="1",
        model_id="demo",
        source="demo.xml",
        sha256="0" * 64,
        simulation={"kind": "timecourse", "start": 0.0, "end": 1.0, "steps": 10},
        engine="core",
        model_backend=m.NATIVE_JIT,
        status=m.status(m.OK, outcome="ok"),
    )
    assert jit["engine"]["model_backend"] == m.NATIVE_JIT
    with pytest.raises(ValueError, match="native C build"):
        m.measurement(
            corpus="benchmark",
            corpus_version="1",
            model_id="demo",
            source="demo.xml",
            sha256="0" * 64,
            simulation={"kind": "timecourse", "start": 0.0, "end": 1.0, "steps": 10},
            engine="core",
            model_backend=m.NATIVE_JIT,
            native_models={"demo": {"library_sha256": "a" * 64}},
            status=m.status(m.OK, outcome="ok"),
        )

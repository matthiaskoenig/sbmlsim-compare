"""The records of libroadrunner before the switch to the engine core load and are complete.

The records of `records/before-switch` were written by the scripts
`scripts/record_<package>.py` in the environments of sbmlsim, pkpdsim and
pkdb_models (see its README); this test runs none of them, it checks that
every record the manifest of a package lists is there with its size and
SHA-256, reads as JSON with its provenance, and that every part of every
package and every case of a part is recorded.
"""

import gzip
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

#: the records of the switch
RECORDS = Path(__file__).resolve().parents[1] / "records" / "before-switch"

#: the scripts of the tissue models of pkdb_models whose calls of roadrunner are recorded
TPM_SCRIPTS = (
    "acetaminophen.simulations.apap_liver_minimal",
    "fat.simulations.droplets_liver",
    "fat.simulations.fat_liver",
    "iri.simulations.iri_liver_core",
    "iri.simulations.simulate_model",
    "spt.simulations.spt_liver_core",
    "spt.simulations.spt_liver_perfusion",
    "spt.simulations.spt_liver_substrate_scan",
    "spt.simulations.spt_liver_zonation_patterns",
    "spt.simulations.tumor.spt_liver_tumor",
    "tumor_growth.simulations.simulate_model",
)

#: the models of pkdb_models which declare their contexts of use
CREDIBILITY_MODELS = (
    "apixaban",
    "creatinine",
    "gdeobdtpa",
    "glimepiride",
    "hctz",
    "inulin",
    "lenvatinib",
    "torasemide",
)

#: the record files of every package, but the pieces of the records of the tests
EXPECTED: dict[str, set[str]] = {
    "sbmlsim": {
        "battery.json",
        "scales.json",
        "parameters.json",
        "models.json",
        "panels.json",
        "verify.json",
    },
    "pkpdsim": {"battery.json", "sensitivity.json"},
    "pkdb_models": {
        *(f"credibility/{model}.json.gz" for model in CREDIBILITY_MODELS),
        "parameters.json.gz",
        "equilibration.json.gz",
        *(f"tpm/{script}.json.gz" for script in TPM_SCRIPTS),
    },
}

#: the records of the tests of every package, a directory of pieces each
SUITES: dict[str, tuple[str, ...]] = {
    "sbmlsim": ("tests",),
    "pkpdsim": ("tests",),
    "pkdb_models": ("tests", "tests_slow"),
}

#: the fields of the provenance of a record
PROVENANCE = {"package", "part", "script", "command", "commit", "versions", "seconds"}


def _read(path: Path) -> Any:
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    return json.loads(path.read_text(encoding="utf-8"))


def _manifest(package: str) -> dict[str, Any]:
    return _read(RECORDS / package / "manifest.json")


def _data(package: str, name: str) -> Any:
    return _read(RECORDS / package / name)["data"]


def _pieces(package: str, suite: str) -> list[str]:
    return sorted(n for n in _manifest(package)["records"] if n.startswith(f"{suite}/"))


def _files(package: str) -> set[str]:
    """Get the names of the records of a package the manifest must list."""
    return EXPECTED[package] | {
        name for suite in SUITES[package] for name in _pieces(package, suite)
    }


@pytest.mark.parametrize("package", sorted(EXPECTED))
def test_the_manifest_lists_every_record_of_a_package(package: str) -> None:
    manifest = _manifest(package)
    assert manifest["package"] == package
    assert set(manifest["records"]) == _files(package)
    for suite in SUITES[package]:
        assert _pieces(package, suite), f"no record of {suite}"
    on_disk = {
        str(p.relative_to(RECORDS / package))
        for p in (RECORDS / package).rglob("*")
        if p.is_file() and p.name != "manifest.json"
    }
    assert on_disk == _files(package)
    for entry in manifest["records"].values():
        assert entry["what"] and entry["guards"] and entry["after"]


@pytest.mark.parametrize(
    ("package", "name"),
    [
        (package, name)
        for package in sorted(EXPECTED)
        for name in sorted(_files(package))
    ],
)
def test_a_record_is_the_file_of_its_manifest_with_its_provenance(
    package: str, name: str
) -> None:
    path = RECORDS / package / name
    entry = _manifest(package)["records"][name]
    content = path.read_bytes()
    assert len(content) == entry["bytes"]
    assert hashlib.sha256(content).hexdigest() == entry["sha256"]
    record = _read(path)
    provenance = record["provenance"]
    assert set(provenance) == PROVENANCE
    assert provenance["package"] == package
    assert provenance["script"] == f"scripts/record_{package}.py"
    assert provenance["versions"]["libroadrunner"].startswith("2.12.0")
    assert record["data"]


@pytest.mark.parametrize(
    ("package", "suite"),
    [(package, suite) for package, suites in SUITES.items() for suite in suites],
)
def test_the_tests_of_a_package_are_recorded(package: str, suite: str) -> None:
    pieces = [_data(package, name) for name in _pieces(package, suite)]
    assert any(t["roadrunner"] for piece in pieces for t in piece["tests"].values())
    for piece in pieces:
        assert piece["count"] == len(piece["tests"]) + len(piece["without"])
        for test in piece["tests"].values():
            assert test["outcome"] in {"passed", "failed", "skipped"}
            assert test["roadrunner"] or test["records"]
            for value in test["records"]:
                assert {"kind", "line"} <= set(value)


def test_the_batteries_have_every_check_and_every_simulation() -> None:
    for package, projects in (
        ("sbmlsim", {"credibility_toy", "project_toy"}),
        ("pkpdsim", {"drug", "toy", "credibility"}),
    ):
        batteries = _data(package, "battery.json")
        assert set(batteries) == projects
        for battery in batteries.values():
            assert battery["battery"]["results"]
            for run in battery["runs"].values():
                assert "without a change" in run["simulations"]
                for simulation in run["simulations"].values():
                    values = simulation["values"]["__ndarray__"]
                    assert len(simulation["rows"]) == len(values)
                    assert all(len(row) == len(run["columns"]) for row in values)


def test_the_helpers_of_sbmlsim_are_recorded_for_every_model() -> None:
    models = {"repressilator", "demo", "midazolam", "hctz", "toy/default", "toy/slow"}
    assert set(_data("sbmlsim", "parameters.json")) == models
    loaded = _data("sbmlsim", "models.json")
    assert set(loaded) == models | {"Project.load_roadrunner toy"}
    for name in models:
        assert loaded[name]["state_ids"]
        assert set(loaded[name]["tolerances"]) == set(loaded[name]["state_ids"])
    scales = _data("sbmlsim", "scales.json")
    assert set(scales) == {
        "repressilator",
        "demo",
        "midazolam",
        "hctz",
        "test_scales.DRUG",
    }
    assert set(_data("sbmlsim", "panels.json")) == {"hctz", "hctz_variants"}
    assert set(_data("sbmlsim", "verify.json")) == {"project_toy", "credibility_toy"}


def test_the_records_of_pkdb_models_have_every_case() -> None:
    for name in CREDIBILITY_MODELS:
        model = _data("pkdb_models", f"credibility/{name}.json.gz")
        verdicts = {c["id"]: c["verdict"] for c in model["assessment"]["contexts"]}
        assert verdicts == model["verdicts"]
        assert model["battery"]
    equilibration = _data("pkdb_models", "equilibration.json.gz")
    assert "control" in equilibration["groups"]
    for script in TPM_SCRIPTS:
        calls = _data("pkdb_models", f"tpm/{script}.json.gz")
        assert any(call["call"] == "simulate" for call in calls), script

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

#: the output calls of the traces which carry an error of a mirror, by script and
#: mirror: every call of the scripts of spt, whose model draws with distrib, and
#: the 60-day simulate of droplets_liver, which the core fails at rtol 1e-6
ERRORS: dict[tuple[str, str], set[int] | str] = {
    **{
        (script, field): "all"
        for script in TPM_SCRIPTS
        if script.startswith("spt.simulations.spt_liver")
        for field in ("core", "tight")
    },
    ("fat.simulations.droplets_liver", "core"): {145},
}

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
    "pkpdsim": {"battery.json.gz", "sensitivity.json", "equilibration.json.gz"},
    "pkdb_models": {
        *(f"credibility/{model}.json.gz" for model in CREDIBILITY_MODELS),
        "parameters.json.gz",
        "equilibration.json.gz",
    },
}

#: the records of the tests of every package, a directory of pieces each
SUITES: dict[str, tuple[str, ...]] = {
    "sbmlsim": ("tests",),
    "pkpdsim": ("tests",),
    "pkdb_models": ("tests", "tests_slow"),
}

#: the records cut into pieces: the tests and the traces of the tissue models
PIECED: dict[str, tuple[str, ...]] = {
    **SUITES,
    "pkdb_models": (
        *SUITES["pkdb_models"],
        *(f"tpm/{script}" for script in TPM_SCRIPTS),
    ),
}

#: the number of the tests of every record of the tests (the ids of a module
#: which skips itself at its import are not counted)
COUNTS = {
    ("sbmlsim", "tests"): 8713,
    ("pkpdsim", "tests"): 4193,
    ("pkdb_models", "tests"): 3055,
    ("pkdb_models", "tests_slow"): 32,
}

#: the start of the rule of a record of the tests and of the tissue models
TEST_RULE = "After the switch the actual value of a test"
RULE = "After the switch the result of the engine core equals the reference"

#: what every rule which is no rule of the tests names: the version of
#: sbmlsim-core, the magnitude of a scalar and the floor of the absolute tolerance
RULE_TERMS = (
    "the version of sbmlsim-core in the provenance",
    "for a scalar record the magnitude of the value itself",
    "the absolute tolerance the record ran with",
)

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


def _trace(script: str) -> list[dict[str, Any]]:
    """Get the calls of a trace of a tissue model, its pieces joined."""
    names = _pieces("pkdb_models", f"tpm/{script}")
    return [call for name in names for call in _data("pkdb_models", name)]


def _files(package: str) -> set[str]:
    """Get the names of the records of a package the manifest must list."""
    return EXPECTED[package] | {
        name for part in PIECED[package] for name in _pieces(package, part)
    }


@pytest.mark.parametrize("package", sorted(EXPECTED))
def test_the_manifest_lists_every_record_of_a_package(package: str) -> None:
    manifest = _manifest(package)
    assert manifest["package"] == package
    assert set(manifest["records"]) == _files(package)
    for part in PIECED[package]:
        assert _pieces(package, part), f"no record of {part}"
    on_disk = {
        str(p.relative_to(RECORDS / package))
        for p in (RECORDS / package).rglob("*")
        if p.is_file() and p.name != "manifest.json"
    }
    assert on_disk == _files(package)
    for name, entry in manifest["records"].items():
        assert entry["what"] and entry["guards"] and entry["after"]
        suite = name.split("/")[0] in SUITES[package]
        tpm = name.startswith("tpm/")
        assert entry["rule"].startswith(TEST_RULE) == suite, name
        if suite:
            assert "absolute tolerance of the simulator" in entry["rule"], name
        else:
            assert entry["rule"].startswith(RULE), name
            assert all(term in entry["rule"] for term in RULE_TERMS), name
        assert ("stepper of sbmlsim-core" in entry["rule"]) == tpm, name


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


@pytest.mark.parametrize(("package", "suite"), sorted(COUNTS))
def test_the_tests_of_a_package_are_recorded(package: str, suite: str) -> None:
    pieces = [_data(package, name) for name in _pieces(package, suite)]
    assert sum(piece["count"] for piece in pieces) == COUNTS[package, suite]
    tests = [t for piece in pieces for t in piece["tests"].values()]
    assert any(t["roadrunner"] for t in tests)
    assert sum(len(t["records"]) for t in tests) > 0
    for piece in pieces:
        assert piece["count"] == len(piece["tests"]) + len(piece["without"])
    for test in tests:
        assert test["outcome"] in {"passed", "failed", "skipped"}
        assert test["roadrunner"] or test["records"]
        for value in test["records"]:
            assert {"kind", "file", "line", "source", "actual", "passed"} <= set(value)
            assert value["file"].startswith("tests/")
            assert "positional" in value or value["kind"] == "approx"


def _simulations(runs: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for run in runs.values() for s in run["simulations"].values()]


def _battery_runs(battery: dict[str, Any]) -> None:
    """Check the simulations of a battery and their reference of the core."""
    assert battery["settings"]["relative_tolerance"] > 0
    simulations = _simulations(battery["runs"])
    assert simulations
    for run in battery["runs"].values():
        assert "without a change" in run["simulations"]
        for simulation in run["simulations"].values():
            values = simulation["values"]["__ndarray__"]
            assert len(simulation["rows"]) == len(values)
            assert all(len(row) == len(run["columns"]) for row in values)
            if simulation["core"] is None:
                assert simulation["core_error"]
            else:
                assert len(simulation["core"]["__ndarray__"]) == len(values)
    assert any(s["core"] is not None for s in simulations)


def test_the_batteries_have_every_check_every_simulation_and_the_core() -> None:
    for package, name, projects in (
        ("sbmlsim", "battery.json", {"credibility_toy", "project_toy"}),
        ("pkpdsim", "battery.json.gz", {"drug", "toy", "credibility"}),
    ):
        batteries = _data(package, name)
        assert set(batteries) == projects
        for battery in batteries.values():
            assert battery["battery"]["results"]
            _battery_runs(battery)


MODELS = {"repressilator", "demo", "midazolam", "hctz", "toy/default", "toy/slow"}


def test_the_helpers_of_sbmlsim_are_recorded_with_settings_and_the_core() -> None:
    parameters = _data("sbmlsim", "parameters.json")
    assert set(parameters) == MODELS | {"settings"}
    for name in MODELS:
        table = parameters[name]["default"]
        assert table
        assert all("core" in p for p in table)
        assert any(p["core"] is not None for p in table)
    loaded = _data("sbmlsim", "models.json")
    assert set(loaded) == MODELS | {"settings", "Project.load_roadrunner toy"}
    for name in MODELS:
        for entry in (loaded[name], loaded[name]["core"]):
            assert entry["state_ids"]
            assert set(entry["tolerances"]) == set(entry["state_ids"])
            assert entry["values"]
    scales = _data("sbmlsim", "scales.json")
    assert set(scales) == {
        "settings",
        "repressilator",
        "demo",
        "midazolam",
        "hctz",
        "test_scales.DRUG",
    }
    for name in ("repressilator", "demo", "midazolam", "hctz"):
        assert set(scales[name]["scales"]) == {"roadrunner", "default"}
    panels = _data("sbmlsim", "panels.json")
    assert set(panels) == {"hctz", "hctz_variants"}
    for bundle in panels.values():
        assert bundle
        for model in bundle.values():
            assert model["settings"] and model["absolute_tolerances"]
            assert set(model["core"]) == set(model["absolute_tolerances"])
    verify = _data("sbmlsim", "verify.json")
    assert set(verify) == {"project_toy", "credibility_toy"}
    for dump in verify.values():
        assert dump["results"] and dump["simulator"]["engine"] == "roadrunner"
        assert set(dump["core"]["results"]) == set(dump["results"])
        assert dump["core"]["simulator"]["engine"] == "core"


def test_the_records_of_pkpdsim_have_settings_and_the_core() -> None:
    sensitivity = _data("pkpdsim", "sensitivity.json")
    assert {
        "parameters.tsv",
        "sampling/men/samples.tsv",
        "sampling/women/samples.tsv",
        "settings",
        "core",
    } <= set(sensitivity)
    assert set(sensitivity["core"]) == {"male", "female"}
    equilibration = _data("pkpdsim", "equilibration.json.gz")
    assert equilibration["settings"]["steady_state"]
    builds = equilibration["builds"]
    assert set(builds) == {
        "homeostasis",
        "sink",
        "sink_female",
        "oscillator",
        "endogenous",
    }
    assert builds["sink"]["growing"] == ["HOMEO__V"]
    assert "growing_error" in builds["oscillator"]
    for name in ("homeostasis", "sink", "sink_female", "endogenous"):
        for engine in ("roadrunner", "core"):
            assert builds[name][engine]["start"], (name, engine)


@pytest.mark.parametrize("script", TPM_SCRIPTS)
def test_every_value_of_a_trace_has_a_floor_under_the_rule(script: str) -> None:
    """The settings a floor reads hold from the call which records them on.

    Across the pieces of a trace: every output call of every piece has, from
    itself or a call before it in the trace, the per-state tolerances with
    their states and the compartments of the species of each mirror which
    gives it a value, and a call without a mirror the scalar absolute
    tolerance of roadrunner's integrator.
    """
    held: dict[str, Any] = {}
    for name in _pieces("pkdb_models", f"tpm/{script}"):
        for call in _data("pkdb_models", name):
            for field in ("core", "tight"):
                settings = call.get(f"{field}_settings")
                if settings:
                    held[field] = settings
                    if "species_compartments" in settings:
                        held[f"{field}_compartments"] = settings["species_compartments"]
            if "integrator" in call:
                held["integrator"] = call["integrator"]
            if call["call"] not in ("simulate", "oneStep", "getValue", "__getitem__"):
                continue
            mirrored = [f for f in ("core", "tight") if call.get(f) is not None]
            for field in mirrored:
                settings = held[field]
                per_state = settings["absolute_tolerance"]["per_state"]
                assert len(per_state) == len(settings["state_ids"]) > 0, (name, field)
                assert f"{field}_compartments" in held, (name, field)
            if not mirrored:
                assert isinstance(held["integrator"]["absolute_tolerance"], float), name


def test_the_records_of_pkdb_models_have_every_case_settings_and_the_core() -> None:
    for name in CREDIBILITY_MODELS:
        model = _data("pkdb_models", f"credibility/{name}.json.gz")
        verdicts = {c["id"]: c["verdict"] for c in model["assessment"]["contexts"]}
        assert verdicts == model["verdicts"]
        _battery_runs(model["battery"])
    equilibration = _data("pkdb_models", "equilibration.json.gz")
    assert equilibration["settings"]
    assert set(equilibration["groups"]) == {"control", "mildRI", "modRI", "sevRI"}
    for group in equilibration["groups"].values():
        assert group["start"] and group["observables"]
        assert set(group["core"]["start"]) == set(group["start"])
    parameters = _data("pkdb_models", "parameters.json.gz")
    assert len(parameters) > 40
    assert parameters["hctz"]["parameters"]
    assert any(p["core"] is not None for p in parameters["hctz"]["parameters"])
    for script in TPM_SCRIPTS:
        calls = _trace(script)
        assert any(call["call"] == "simulate" for call in calls), script
        assert any("integrator" in call for call in calls), script
        # every call has its reference of the core or the reason it has none
        outputs = {"simulate", "oneStep", "getValue", "__getitem__"}
        for call in calls:
            if call["call"] in outputs:
                for field in ("core", "tight"):
                    assert field in call or f"{field}_error" in call, (script, call)
            if call["call"] == "simulate":
                assert call["core_mode"] == "continuous"
        made = [call for call in calls if call.get("tight_settings")]
        for call in made:
            settings = call["tight_settings"]
            assert settings["relative_tolerance"] <= 1e-12
            assert settings["maximum_num_steps"] == 1e7
            per_state = settings["absolute_tolerance"]["per_state"]
            assert len(per_state) == len(settings["state_ids"])
        # the floor of a concentration: the size of its compartment at every row
        compartments = next(
            (c["tight_settings"]["species_compartments"] for c in made), {}
        )
        columns: list[str] = []
        for call in calls:
            if call["call"] != "simulate" or "tight" not in call:
                continue
            columns = call["columns"] or columns
            needed = {
                compartments[c[1:-1]]
                for c in columns
                if c.startswith("[") and c[1:-1] in compartments
            }
            assert set(call.get("tight_volumes", {})) == needed, script
        # exactly the known failures carry an error
        outputs_at = [k for k, c in enumerate(calls) if c["call"] in outputs]
        for field in ("core", "tight"):
            failed = {k for k in outputs_at if f"{field}_error" in calls[k]}
            expected = ERRORS.get((script, field), set())
            if expected == "all":
                expected = set(outputs_at)
            assert failed == expected, (script, field, sorted(failed)[:5])
    # the scripts whose model the stepper compiles have the rows of the core
    for script in (
        "acetaminophen.simulations.apap_liver_minimal",
        "fat.simulations.fat_liver",
        "iri.simulations.simulate_model",
    ):
        calls = _trace(script)
        simulations = [c for c in calls if c["call"] == "simulate"]
        for field in ("core", "tight"):
            assert all(
                len(c[field]["__ndarray__"]) == len(c["rows"]) for c in simulations
            )

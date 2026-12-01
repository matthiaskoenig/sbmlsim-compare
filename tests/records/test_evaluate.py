"""The evaluator of the records: the manifests, their rules and the current results."""

import json
from pathlib import Path

import pytest

from sbmlsim_compare import records
from sbmlsim_compare.cli import main
from sbmlsim_compare.records import produce, texts


@pytest.mark.parametrize("package", ["sbmlsim", "pkpdsim", "pkdb_models"])
def test_every_record_states_one_of_the_three_rules(package: str) -> None:
    manifest = records.Manifest.read(package)
    for name in manifest.entries:
        assert manifest.entries[name]["rule"] in (
            texts.RESULT_RULE,
            texts.TEST_RULE,
            texts.TRACE_RULE,
        )
        assert manifest.rule(name) in ("result", "test", "trace")
    for name in manifest.names():
        assert manifest.rule(name) in ("result", "test", "trace")


def test_a_trace_is_its_pieces_joined() -> None:
    manifest = records.Manifest.read("pkdb_models")
    trace = "tpm/iri.simulations.simulate_model"
    assert manifest.pieces(trace) == [f"{trace}/0{i}.json.gz" for i in (1, 2, 3)]
    assert trace in manifest.names()
    joined = manifest.record(trace)["data"]
    assert len(joined) == sum(
        len(manifest.record(piece)["data"]) for piece in manifest.pieces(trace)
    )


def test_the_native_rule_follows_the_version_of_the_core() -> None:
    manifest = records.Manifest.read("sbmlsim")
    record = manifest.record("battery.json")
    recorded = record["provenance"]["versions"]["sbmlsim-core"]
    current = json.loads(json.dumps(record))
    simulation = current["data"]["credibility_toy"]["runs"]["default"]["simulations"][
        "dose"
    ]
    simulation["core"] = simulation["values"]
    # the value of roadrunner is no native result of the recorded core
    same = records.evaluate(manifest, {"battery.json": current}, core_version=recorded)
    assert same and all(f.term == "native rule" for f in same)
    assert (
        records.evaluate(manifest, {"battery.json": current}, core_version="9.9.9")
        == []
    )
    with pytest.raises(ValueError, match="No records"):
        records.evaluate(manifest, {"unknown.json": current})


def test_the_native_rule_needs_both_versions_of_the_core(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = records.Manifest.read("sbmlsim")
    record = json.loads(json.dumps(manifest.record("battery.json")))
    del record["provenance"]["versions"]["sbmlsim-core"]
    current = json.loads(json.dumps(record))
    simulation = current["data"]["credibility_toy"]["runs"]["default"]["simulations"][
        "dose"
    ]
    simulation["core"] = simulation["values"]
    monkeypatch.setattr(records.Manifest, "record", lambda self, name: record)
    monkeypatch.setattr(records, "installed_core", lambda: None)
    # no version in the record, in the current result or installed: no native rule
    assert records.evaluate(manifest, {"battery.json": current}) == []


def test_the_current_results_are_read_from_a_directory(tmp_path: Path) -> None:
    manifest = records.Manifest.read("pkdb_models")
    record = manifest.record("tpm/acetaminophen.simulations.apap_liver_minimal")
    trace = tmp_path / "tpm" / "acetaminophen.simulations.apap_liver_minimal"
    trace.mkdir(parents=True)
    (trace / "01.json").write_text(json.dumps(record), encoding="utf-8")
    (tmp_path / "parameters.json").write_text(
        json.dumps(manifest.record("parameters.json.gz")), encoding="utf-8"
    )
    current = records.read_current(tmp_path, manifest)
    assert sorted(current) == [
        "parameters.json.gz",
        "tpm/acetaminophen.simulations.apap_liver_minimal",
    ]
    assert records.evaluate(manifest, current) == []


def test_the_command_line_checks_a_file_of_current_results(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest = records.Manifest.read("sbmlsim")
    record = manifest.record("parameters.json")
    current = tmp_path / "current.json"
    current.write_text(json.dumps({"parameters.json": record}), encoding="utf-8")
    assert main(["records", "check", "sbmlsim", "--current", str(current)]) == 0
    assert "sbmlsim parameters.json: 0 findings" in capsys.readouterr().out
    record["data"]["repressilator"]["default"][0]["core"] = 1e9
    current.write_text(json.dumps({"parameters.json": record}), encoding="utf-8")
    out = tmp_path / "findings.json"
    code = main(
        ["records", "check", "sbmlsim", "--current", str(current), "--json", str(out)]
    )
    assert code == 1
    assert (
        json.loads(out.read_text())[0]["path"] == "repressilator/default/uid=eff/core"
    )


def test_the_records_of_the_runs_of_a_package_are_not_produced_here() -> None:
    with pytest.raises(ValueError, match="computed by the runs of their package"):
        produce.produce(records.Manifest.read("pkpdsim"))
    with pytest.raises(ValueError, match="computed by the runs"):
        produce.produce(records.Manifest.read("sbmlsim"), ["tests/fit.json.gz"])


def test_the_recipes_of_the_producer_are_the_ones_of_the_record() -> None:
    from sbmlsim_compare.records import recipes

    data = records.Manifest.read("sbmlsim").record("scales.json")["data"]
    for name, (_, end, preinit) in recipes.PACKAGED.items():
        assert data[name]["simulation"] == {"end": end, "preinit_changes": preinit}
    assert data["test_scales.DRUG"]["simulation"] == recipes.DRUG_DESCRIPTION
    assert set(data["test_scales.DRUG"]["scales"]["default"]) == set(recipes.DRUG_CASES)

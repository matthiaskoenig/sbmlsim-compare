"""The reference of the engine core of the spt scripts of pkdb_models is complete and an addition.

`records/core-reference/pkdb_models` holds the traces of the four spt scripts
of `pkdb_models/tpm` with the engine core at the tolerances the scripts run at
after the switch (`core`) and its tight reference (`tight`), written by
`scripts/record_core_reference_pkdb_models.py` next to their frozen record of
roadrunner in `records/before-switch/pkdb_models`, which it leaves as it is.
This test runs no simulation: it checks that every record the manifest lists is
there with its size and SHA-256, that it is under the rule of the traces, that
every call of the frozen trace is there with every field of roadrunner unchanged,
that every compared call has both references of the core, and that the core of
the reference held to its own rule gives no finding.
"""

import gzip
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from sbmlsim_compare.records import Manifest, evaluate, texts

ROOT = Path(__file__).resolve().parents[1] / "records"
REFERENCE = ROOT / "core-reference"
FROZEN = ROOT / "before-switch"

#: the scripts of spt, whose liver model draws with distrib
SCRIPTS = (
    "spt.simulations.spt_liver_core",
    "spt.simulations.spt_liver_perfusion",
    "spt.simulations.spt_liver_substrate_scan",
    "spt.simulations.spt_liver_zonation_patterns",
)

#: the fields of a call which are the references of the core
MIRROR_FIELDS = frozenset(
    {
        "core",
        "core_error",
        "core_settings",
        "core_volumes",
        "core_mode",
        "tight",
        "tight_error",
        "tight_settings",
        "tight_volumes",
    }
)


def _read(path: Path) -> Any:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def _calls(root: Path, script: str) -> list[dict[str, Any]]:
    pieces = sorted((root / "pkdb_models" / "tpm" / script).glob("*.json.gz"))
    return [call for piece in pieces for call in _read(piece)["data"]]


def test_the_manifest_lists_every_record_with_the_rule_of_the_traces() -> None:
    manifest = json.loads(
        (REFERENCE / "pkdb_models" / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["package"] == "pkdb_models"
    assert set(manifest["records"]) == {f"tpm/{s}/01.json.gz" for s in SCRIPTS}
    for name, entry in manifest["records"].items():
        data = (REFERENCE / "pkdb_models" / name).read_bytes()
        assert entry["bytes"] == len(data), name
        assert entry["sha256"] == hashlib.sha256(data).hexdigest(), name
        assert entry["rule"] == texts.TRACE_RULE, name


@pytest.mark.parametrize("script", SCRIPTS)
def test_the_frozen_calls_are_kept_and_have_both_references(script: str) -> None:
    frozen = _calls(FROZEN, script)
    reference = _calls(REFERENCE, script)
    assert len(reference) == len(frozen)
    settings = None
    for k, (then, now) in enumerate(zip(frozen, reference, strict=True)):
        assert {f: v for f, v in now.items() if f not in MIRROR_FIELDS} == {
            f: v for f, v in then.items() if f not in MIRROR_FIELDS
        }, k
        settings = now.get("core_settings") or settings
        if then["call"] in ("simulate", "getValue"):
            assert now["core"] is not None, k
            assert now["tight"] is not None, k
            assert settings is not None and settings["state_ids"], k
            assert "seed" in settings, k


@pytest.mark.parametrize("script", SCRIPTS)
def test_the_core_of_the_reference_holds_to_its_rule(script: str) -> None:
    manifest = Manifest.read("pkdb_models", REFERENCE)
    name = f"tpm/{script}"
    record = manifest.record(name)
    current = {
        "provenance": record["provenance"],
        "data": [
            {k: call[k] for k in ("call", "core") if k in call}
            for call in record["data"]
        ],
    }
    assert evaluate(manifest, {name: current}) == []

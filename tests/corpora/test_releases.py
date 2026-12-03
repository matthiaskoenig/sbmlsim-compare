"""The copies of the complex models from their releases: the simulations of the panels and the manifest."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from sbmlsim_compare.corpora import complex_models as c
from sbmlsim_compare.corpora import releases as r

#: a decay of a species, the model of a project of the fixture
SBML = """<?xml version="1.0" encoding="UTF-8"?>
<sbml xmlns="http://www.sbml.org/sbml/level3/version2/core" level="3" version="2">
  <model id="decay" timeUnits="min">
    <listOfUnitDefinitions>
      <unitDefinition id="min"><listOfUnits>
        <unit kind="second" exponent="1" scale="0" multiplier="60"/>
      </listOfUnits></unitDefinition>
    </listOfUnitDefinitions>
    <listOfCompartments>
      <compartment id="V" size="1" constant="true" spatialDimensions="3"/>
    </listOfCompartments>
    <listOfSpecies>
      <species id="A" compartment="V" initialConcentration="1" hasOnlySubstanceUnits="false"
               boundaryCondition="false" constant="false"/>
    </listOfSpecies>
    <listOfParameters>
      <parameter id="k" value="K_VALUE" constant="true"/>
    </listOfParameters>
    <listOfReactions>
      <reaction id="R" reversible="false">
        <listOfReactants>
          <speciesReference species="A" stoichiometry="1" constant="true"/>
        </listOfReactants>
        <kineticLaw><math xmlns="http://www.w3.org/1998/Math/MathML">
          <apply><times/><ci>k</ci><ci>A</ci></apply>
        </math></kineticLaw>
      </reaction>
    </listOfReactions>
  </model>
</sbml>
"""


def _panels() -> list[Any]:
    """Get two panels of one simulation and a panel of another one: a dose, a protocol, a derived target."""
    from sbmlsim.panel import Knob, Panel, PanelCurve, PanelDosing, PanelSimulation

    knobs = (
        Knob(
            id="dose",
            label="dose",
            target="A",
            kind="range",
            min=0.0,
            max=4.0,
            default=2.0,
        ),
        Knob(
            id="interval",
            label="interval",
            unit="min",
            kind="range",
            min=1.0,
            max=5.0,
            default=2.0,
        ),
        Knob(
            id="clearance",
            label="clearance",
            kind="range",
            min=1.0,
            max=8.0,
            default=4.0,
        ),
    )
    simulation = PanelSimulation(
        end=10.0,
        points=20,
        derived={"k": "clearance / 20"},
        dosing=(PanelDosing(target="A", dose="dose", interval="interval"),),
    )
    first = Panel(
        id="decay",
        title="decay",
        knobs=knobs,
        curves=(PanelCurve(id="[A]", label="A"),),
        simulation=simulation,
    )
    second = first.model_copy(
        update={"id": "rate", "curves": (PanelCurve(id="k", label="k"),)}
    )
    other = first.model_copy(
        update={"id": "long", "simulation": simulation.model_copy(update={"end": 20.0})}
    )
    return [first, second, other]


@pytest.fixture
def release(tmp_path: Path) -> Path:
    """Get the checkout of a release: a flat model with panels, a model without, a license and a README."""
    from sbmlsim.panel_sbml import write_panels

    checkout = tmp_path / "release"
    (checkout / "models").mkdir(parents=True)
    plain = checkout / "models" / "toy_plain.xml"
    plain.write_text(SBML.replace("K_VALUE", "0.1"), encoding="utf-8")
    write_panels(plain, checkout / "models" / "toy_flat.xml", _panels())
    (checkout / "cc-by-sa-4.0.txt").write_text("the license\n", encoding="utf-8")
    (checkout / "README.md").write_text(
        "[DOI](https://doi.org/10.5281/zenodo.1)\n\n## License\n\n&copy; 2026 A. Author\n",
        encoding="utf-8",
    )
    (checkout / "release.json").write_text(
        json.dumps({"framework": "pkpdsim", "version": "1.0.0", "files": {}}),
        encoding="utf-8",
    )
    return checkout


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Get a project of a corpus: the manifest a new project starts with."""
    directory = tmp_path / "corpus" / "toy"
    directory.mkdir(parents=True)
    (directory / c.SOURCES_FILE).write_text(
        json.dumps(
            {
                "repository": "https://github.com/example/toy-model",
                "license": "CC BY-SA 4.0",
                "license_file": "cc-by-sa-4.0.txt",
                "files": {
                    "toy_flat.xml": {"path": "models/toy_flat.xml"},
                    "toy_plain.xml": {"path": "models/toy_plain.xml"},
                },
                "variants": {
                    "toy_flat": {"file": "toy_flat.xml"},
                    "toy_plain": {"file": "toy_plain.xml"},
                    "toy_again": {"file": "toy_plain.xml", "runs": "toy_flat"},
                },
            }
        ),
        encoding="utf-8",
    )
    return directory


def test_the_panels_of_one_simulation_are_one_entry(release: Path) -> None:
    entries, skipped = r.derive(release / "models" / "toy_flat.xml")
    assert skipped == {}
    assert [e["panels"] for e in entries] == [["decay", "rate"], ["long"]]
    first = entries[0]
    assert first["id"] == "decay"
    # the knobs at their defaults, the derived target of its formula
    assert first["preinit"] == {"A": 2.0, "k": 0.2}
    # the doses of the protocol after the first, which is the value of the knob
    assert first["changes"] == [
        {"times": [2.0, 4.0, 6.0, 8.0], "values": {"A": "A + 2.0"}}
    ]
    assert first["selections"] == ["time", "[A]", "k"]
    assert first["times"][0] == 0.0 and first["times"][-1] == 10.0
    assert entries[1]["times"][-1] == 20.0


def test_a_model_without_panels_runs_the_default_time_course(release: Path) -> None:
    entries, skipped = r.derive(release / "models" / "toy_plain.xml")
    assert skipped == {}
    [entry] = entries
    assert entry["selections"] == ["time", "[A]"]


def test_a_release_is_copied_with_its_manifest(release: Path, project: Path) -> None:
    manifest = r.install(project, release, "1.0.0", "a" * 40)
    assert manifest["release"] == "1.0.0" and manifest["commit"] == "a" * 40
    assert manifest["copyright"] == "© 2026 A. Author"
    assert manifest["doi"] == "10.5281/zenodo.1"
    assert manifest["framework"] == {"framework": "pkpdsim"}
    for name, described in manifest["files"].items():
        assert (project / name).read_bytes() == (
            release / described["path"]
        ).read_bytes()
        assert described["sha256"] == r.sha256(project / name)
    assert manifest["simulations"]["sha256"] == r.sha256(project / r.SIMULATIONS_FILE)
    assert (project.parent / "cc-by-sa-4.0.txt").read_text() == "the license\n"
    assert "toy-model" in (project.parent / "README.md").read_text(encoding="utf-8")
    # the corpus reads the copy, the variant of the runs of another one with them
    models = c.pkdb_models(project.parent)
    assert [model.key for model in models] == [
        "pkdb_models/toy/toy_flat",
        "pkdb_models/toy/toy_plain",
        "pkdb_models/toy/toy_again",
    ]
    assert [run.id for run in models[2].runs] == [
        "pkdb_models/toy/toy_again/decay",
        "pkdb_models/toy/toy_again/long",
    ]
    assert models[2].source.name == "toy_plain.xml"
    # a second copy of the same release writes the same files
    simulations = (project / r.SIMULATIONS_FILE).read_bytes()
    assert r.install(project, release, "1.0.0", "a" * 40) == manifest
    assert (project / r.SIMULATIONS_FILE).read_bytes() == simulations


def test_a_release_without_a_file_or_with_another_license_is_refused(
    release: Path, project: Path
) -> None:
    (project.parent / "cc-by-sa-4.0.txt").write_text("another text\n", encoding="utf-8")
    with pytest.raises(r.ReleaseError, match="differs"):
        r.install(project, release, "1.0.0", "a" * 40)
    (project.parent / "cc-by-sa-4.0.txt").unlink()
    (release / "models" / "toy_plain.xml").unlink()
    with pytest.raises(r.ReleaseError, match=r"has no 'models/toy_plain\.xml'"):
        r.install(project, release, "1.0.0", "a" * 40)


def test_the_newest_release_is_the_largest_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tags = ["v0.9.5", "0.10.0", "0.2.0", "latest", "1.0.0-rc1"]
    monkeypatch.setattr(
        r,
        "_git",
        lambda *arguments, **options: "".join(f"x\trefs/tags/{tag}\n" for tag in tags),
    )
    assert r.latest_release("https://github.com/example/toy-model") == "0.10.0"
    tags[:] = ["latest"]
    with pytest.raises(r.ReleaseError, match="no release tag"):
        r.latest_release("https://github.com/example/toy-model")


def test_the_committed_simulations_are_the_ones_of_their_models(tmp_path: Path) -> None:
    """The simulations of the smallest committed project, derived again from its copied models."""
    directory = tmp_path / "icg"
    shutil.copytree(c.MODELS / "icg", directory)
    committed = c.read_json(directory / r.SIMULATIONS_FILE)
    entries, skipped = r.derive(directory / "icg_body_flat.xml")
    assert entries == committed["variants"]["icg_body_flat"]
    assert skipped == committed["skipped"].get("icg_body_flat", {})

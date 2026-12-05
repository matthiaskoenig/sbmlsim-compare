"""The copies of the complex models from the public releases of their repositories.

Every project of `corpora/complex-models` (`complex_models.MODELS`) is a copy
of files of the public release repository of a model of pkdb_models, e.g.
`matthiaskoenig/icg-model`, described by its manifest `SOURCES.json`
(`SCHEMA`):

- `repository`, `release` and `commit`: the release the files are copied
  from, a tag of the repository, and its commit,
- `license`, `license_file`: the license of the models, as the README of the
  release states it, and its text in the release, which is committed once
  per license next to the projects (`LICENSE_TEXTS`),
- `copyright`, `doi`: the authors and the DOI of the model, as the README
  of the release states them,
- `framework`: what the release was built with (`release.json`),
- `files`: every copied file by its name with its `path` in the release and
  its `sha256`,
- `variants`: the SBML file of every variant the corpus simulates by its
  name, and `runs`, the variant whose simulations it is simulated with (a
  hierarchical model with the ones of its flattened variant),
- `simulations`: `simulations.json` with its `sha256` and the version of
  sbmlsim which derived it.

`simulations.json` (`SIMULATIONS_SCHEMA`) holds the simulations of the panels
the SBML of every variant declares (the annotation of sbmlsim, `ns/panel/2`),
derived by `derive`: the knobs of a panel at their defaults, which is the
simulation the web app of the model shows when it opens, resolved as
sbmlsim's service of the panels resolves it (`panel_simulation`: the values
before the initialization, the derived targets, the dosing protocols and
the changes of a protocol, the output times). The panels of one simulation
are one entry with the curves of all of them. A panel which starts from a
steady state is left out (`skipped`, the runs of the corpus have no
presimulation); the shift of the time of a panel is recorded and not
applied, every engine runs the time of the model. A variant which declares
no panel is simulated by the default time course of sbmlsim's web app
(`sbmlsim.webapp.assets.default_panel`).

`refresh` copies a release into a project and writes both files again, so
the corpus follows a new release on purpose (`scripts/refresh_complex_models.py`);
the repositories are public, the clone needs no credentials. It writes the
README of the directory as well (`write_readme`), the table of the projects
with their releases, licenses and authors.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterable, Mapping
from importlib import metadata
from pathlib import Path
from typing import Any, Final

#: the version of the format of a manifest
SCHEMA: Final = "modelsources/1"

#: the version of the format of the simulations of a project
SIMULATIONS_SCHEMA: Final = "complexsimulations/1"

#: the file of the simulations of a project
SIMULATIONS_FILE: Final = "simulations.json"

#: the committed text of every license of the models, by its name
LICENSE_TEXTS: Final = {"CC BY-SA 4.0": "cc-by-sa-4.0.txt"}

#: a release tag of a model repository: a version, `v` before it allowed
_VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")


class ReleaseError(RuntimeError):
    """A release which cannot be copied, e.g. a file the manifest names is missing."""


def sha256(path: Path) -> str:
    """Get the SHA-256 of a file."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _git(*arguments: str, cwd: Path | None = None) -> str:
    """Run git without a prompt for credentials and get its output.

    Raises:
        ReleaseError: for a command which fails.
    """
    completed = subprocess.run(
        ["git", *arguments],
        cwd=cwd,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise ReleaseError(
            f"git {' '.join(arguments)} failed with exit code "
            f"{completed.returncode}: {completed.stderr.strip()}"
        )
    return completed.stdout


def latest_release(repository: str) -> str:
    """Get the newest release tag of a repository, the largest version of its tags.

    Raises:
        ReleaseError: for a repository without a tag of a version.
    """
    tags = [
        line.rsplit("/", 1)[-1]
        for line in _git("ls-remote", "--tags", "--refs", repository).splitlines()
    ]
    versions = {
        tag: tuple(int(n) for n in match.groups())
        for tag in tags
        if (match := _VERSION.fullmatch(tag))
    }
    if not versions:
        raise ReleaseError(f"The repository {repository} has no release tag.")
    return max(versions, key=lambda tag: versions[tag])


def clone_release(
    repository: str, release: str, paths: Iterable[str], target: Path
) -> str:
    """Check out files of a release sparsely into a directory and get its commit.

    Args:
        repository: the URL of the repository.
        release: the tag of the release.
        paths: the files, relative to the root of the repository.
        target: the directory of the checkout, which must not exist.

    Returns:
        The commit of the release.
    """
    _git(
        "clone",
        "--quiet",
        "--depth",
        "1",
        "--branch",
        release,
        "--filter=blob:none",
        "--no-checkout",
        repository,
        str(target),
    )
    _git(
        "sparse-checkout",
        "set",
        "--no-cone",
        *(f"/{path}" for path in sorted(set(paths))),
        cwd=target,
    )
    _git("checkout", "--quiet", release, cwd=target)
    return _git("rev-parse", "HEAD", cwd=target).strip()


def panel_simulation(model: Any, panel: Any) -> dict[str, Any] | str:
    """Get the simulation of a panel with its knobs at their defaults, as sbmlsim's service runs it.

    The values before the initialization are the ones of the simulation of
    the panel, the target of every knob its default in the unit of its target
    (`value * factor + offset`, `knob_conversion`) and every derived target
    its formula of the knobs (`compile_formula`); the changes are the doses
    of the dosing protocols after the first (`"<target> + <dose>"` at
    `dose_times`, the dose and the times converted by `knob_factor` and
    `time_factor`) and the changes of the protocol of the knobs
    (`point_changes`), the values of one time together; the output times are
    the grid of the panel (`output_times`), with the times of its changes
    after the start, or its times.

    Args:
        model: the loaded model of the variant, which resolves the units.
        panel: the panel.

    Returns:
        The simulation as an entry of `simulations.json` without its curves,
        every value a number in the units of the model or a formula, or the
        reason a panel is left out.
    """
    from sbmlsim.panel import dose_times
    from sbmlsim.serve.runner import (
        knob_conversion,
        knob_factor,
        output_times,
        point_changes,
        time_factor,
    )
    from sbmlsim.simulator.formula import compile_formula

    simulation = panel.simulation
    if simulation.steady_state is not None:
        return "it starts from a steady state"
    if simulation.output == "steps":
        return "it outputs the steps of the integrator"
    knobs = {knob.id: knob for knob in panel.knobs}
    numbers = {knob.id: float(knob.default) for knob in panel.knobs}
    preinit: dict[str, float] = {
        str(k): float(v) for k, v in simulation.preinit.items()
    }
    for knob in panel.knobs:
        if knob.target is not None:
            factor, offset = knob_conversion(model, knob)
            preinit[str(knob.target)] = numbers[knob.id] * factor + offset
    for target, formula in simulation.derived.items():
        compiled = compile_formula(str(formula))
        preinit[str(target)] = float(
            compiled.evaluate([numbers[s] for s in compiled.symbols])
        )
    changes: list[dict[str, Any]] = []
    for dosing in simulation.dosing:
        dose = numbers[dosing.dose] * knob_factor(model, knobs[dosing.dose])
        interval = numbers[dosing.interval] * time_factor(model, knobs[dosing.interval])
        duration = (
            None
            if dosing.duration is None
            else numbers[dosing.duration] * time_factor(model, knobs[dosing.duration])
        )
        times = dose_times(interval, duration, simulation.end)
        if times:
            target = str(dosing.target)
            changes.append(
                {
                    "times": [float(t) for t in times],
                    "values": {target: f"{target} + {dose!r}"},
                }
            )
    timed: dict[float, dict[str, float | str]] = {}
    for time, target, value in point_changes(panel, numbers):
        timed.setdefault(float(time), {})[str(target)] = (
            value if isinstance(value, str) else float(value)
        )
    changes.extend(
        {"times": [time], "values": values} for time, values in sorted(timed.items())
    )
    if simulation.output == "times":
        times = sorted(float(t) for t in simulation.times)
    else:
        grid = {float(t) for t in output_times(panel)}
        after = {float(c.time) for c in simulation.changes if c.time > simulation.start}
        times = sorted(grid | after)
    return {
        "start": float(simulation.start),
        "times": times,
        "time_shift": float(simulation.time_shift),
        "preinit": dict(sorted(preinit.items())),
        "changes": changes,
    }


def derive(sbml: Path) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Get the simulations of the panels an SBML declares, the knobs at their defaults.

    Args:
        sbml: the SBML of a variant.

    Returns:
        The entries of the simulations, in the order of their first panel,
        and the panels which are left out with the reason.

    Raises:
        ReleaseError: for a panel of the SBML which cannot be read.
    """
    from sbmlsim.model import SBMLModel
    from sbmlsim.panel_sbml import read_panels
    from sbmlsim.webapp.assets import default_panel

    read = read_panels(sbml)
    if read.problems:
        raise ReleaseError(f"The panels of '{sbml}' cannot be read: {read.problems}")
    panels = dict(read.panels) or {(panel := default_panel(sbml)).id: panel}
    model = SBMLModel(source=sbml, backend="native-c", parameter_jacobian=True)
    entries: dict[str, dict[str, Any]] = {}
    skipped: dict[str, str] = {}
    for panel_id, panel in panels.items():
        simulation = panel_simulation(model, panel)
        if isinstance(simulation, str):
            skipped[panel_id] = simulation
            continue
        selections = [str(curve.id) for curve in panel.curves]
        key = json.dumps(simulation)
        if key not in entries:
            entries[key] = {
                "id": panel_id,
                "panels": [panel_id],
                **simulation,
                "selections": ["time", *selections],
            }
            continue
        known = entries[key]
        known["panels"].append(panel_id)
        known["selections"] = list(dict.fromkeys(known["selections"] + selections))
    return list(entries.values()), skipped


def _write_json(path: Path, content: Mapping[str, Any]) -> None:
    """Write a JSON file of the corpus, indented, keys in their order, with a final line end."""
    Path(path).write_text(
        json.dumps(content, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def read_manifest(directory: Path) -> dict[str, Any]:
    """Read the manifest of a project."""
    return json.loads((Path(directory) / "SOURCES.json").read_text(encoding="utf-8"))


def _release_metadata(checkout: Path) -> dict[str, Any]:
    """Get what a release was built with from its `release.json`, nothing without one."""
    path = checkout / "release.json"
    if not path.is_file():
        return {}
    content = json.loads(path.read_text(encoding="utf-8"))
    return {
        key: content[key]
        for key in ("framework", "framework_version", "libraries", "source_commit")
        if key in content
    }


def _attribution(checkout: Path) -> dict[str, str]:
    """Get the copyright and the DOI of a release from its README, the ones it states."""
    path = checkout / "README.md"
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    found: dict[str, str] = {}
    if match := re.search(r"^(?:&copy;|©)\s*(.+?)\s*$", text, re.M):
        found["copyright"] = f"© {match.group(1)}"
    if match := re.search(r"https://doi\.org/(10\.\d+/[^\s)\]]+)", text):
        found["doi"] = match.group(1)
    return found


def write_readme(root: Path) -> None:
    """Write the README of the committed models: every project with its release, license and authors."""
    rows = []
    for path in sorted(Path(root).glob("*/SOURCES.json")):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        repository = str(manifest["repository"])
        name = repository.rsplit("/", 1)[-1]
        doi = manifest.get("doi")
        doi_text = f"[{doi}](https://doi.org/{doi})" if doi else ""
        rows.append(
            f"| `{manifest['project']}` | [{name}]({repository}) "
            f"| [{manifest['release']}]({repository}/releases/tag/{manifest['release']}) "
            f"| `{str(manifest['commit'])[:12]}` | {', '.join(manifest['variants'])} "
            f"| {manifest['license']} | {manifest.get('copyright', '')} | {doi_text} |"
        )
    licenses = sorted(
        {
            json.loads(p.read_text(encoding="utf-8"))["license"]
            for p in Path(root).glob("*/SOURCES.json")
        }
    )
    texts = ", ".join(f"[`{LICENSE_TEXTS[n]}`]({LICENSE_TEXTS[n]})" for n in licenses)
    lines = [
        "# The complex models",
        "",
        "The models of pkdb_models which the corpus `complex-models` simulates on every engine, copied from the public release repository of every model: the SBML files of a release as it published them, unchanged, and the simulations of their panels (`simulations.json`), which `sbmlsim_compare.corpora.releases` derives from the panels the SBML declares. `SOURCES.json` of a project names the repository, the release, its commit, the path and the SHA-256 of every file and the license. This file is written by the refresh and not by hand.",
        "",
        "| project | repository | release | commit | variants | license | copyright | DOI |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
        *rows,
        "",
        f"The models are licensed by their authors under the licenses above, whose texts are {texts}; the files are copies of the releases without changes, and `simulations.json` of a project is derived from its models and shared under the same license.",
        "",
        "Copy the newest releases, or a given one, and derive the simulations again with the installed sbmlsim:",
        "",
        "```bash",
        "uv run --no-sync python scripts/refresh_complex_models.py [PROJECT ...] [--release PROJECT=TAG]",
        "```",
        "",
        "A refresh changes the version of the corpus, and the baselines of the complex models are recorded again, see `docs/corpora.md`.",
        "",
    ]
    (Path(root) / "README.md").write_text("\n".join(lines), encoding="utf-8")


def install(
    directory: Path, checkout: Path, release: str, commit: str
) -> dict[str, Any]:
    """Copy the files of a release checked out into a project and write its manifest and simulations.

    Args:
        directory: the project, whose manifest names the repository, the
            files with their paths, the variants and the license.
        checkout: the files of the release, at their paths.
        release: the tag of the release.
        commit: its commit.

    Returns:
        The new manifest.

    Raises:
        ReleaseError: for a file of the manifest the release does not have,
            or a license text which differs from the committed one.
    """
    directory = Path(directory)
    manifest = read_manifest(directory)
    root = directory.parent
    license_name = str(manifest["license"])
    if license_name not in LICENSE_TEXTS:
        raise ReleaseError(f"No committed text of the license '{license_name}'.")
    license_source = checkout / str(manifest["license_file"])
    license_text = root / LICENSE_TEXTS[license_name]
    if not license_source.is_file():
        raise ReleaseError(
            f"The release {release} has no '{manifest['license_file']}'."
        )
    if not license_text.is_file():
        shutil.copyfile(license_source, license_text)
    elif license_text.read_bytes() != license_source.read_bytes():
        raise ReleaseError(
            f"The license text '{manifest['license_file']}' of {release} differs "
            f"from '{license_text.name}'."
        )
    files: dict[str, dict[str, str]] = {}
    for name, described in manifest["files"].items():
        source = checkout / str(described["path"])
        if not source.is_file():
            raise ReleaseError(f"The release {release} has no '{described['path']}'.")
        shutil.copyfile(source, directory / name)
        files[name] = {
            "path": str(described["path"]),
            "sha256": sha256(directory / name),
        }
    variants: dict[str, list[dict[str, Any]]] = {}
    skipped: dict[str, dict[str, str]] = {}
    for stem, variant in manifest["variants"].items():
        if variant["file"] not in files:
            raise ReleaseError(f"The variant '{stem}' names no copied file.")
        if "runs" in variant:
            continue
        variants[stem], left = derive(directory / variant["file"])
        if left:
            skipped[stem] = left
    for stem, variant in manifest["variants"].items():
        if "runs" in variant and variant["runs"] not in variants:
            raise ReleaseError(f"The variant '{stem}' runs no derived variant.")
    simulations = directory / SIMULATIONS_FILE
    _write_json(
        simulations,
        {
            "schema": SIMULATIONS_SCHEMA,
            "project": directory.name,
            "variants": variants,
            "skipped": skipped,
        },
    )
    new = {
        "schema": SCHEMA,
        "project": directory.name,
        "repository": manifest["repository"],
        "release": release,
        "commit": commit,
        "license": license_name,
        "license_file": manifest["license_file"],
        **_attribution(checkout),
        "framework": _release_metadata(checkout),
        "files": files,
        "variants": manifest["variants"],
        "simulations": {
            "file": SIMULATIONS_FILE,
            "sha256": sha256(simulations),
            "sbmlsim": metadata.version("sbmlsim"),
        },
    }
    _write_json(directory / "SOURCES.json", new)
    write_readme(root)
    return new


def refresh(directory: Path, release: str | None = None) -> dict[str, Any]:
    """Copy a release of the repository of a project into it, the newest one without.

    Args:
        directory: the project.
        release: the tag of the release, the newest one without.

    Returns:
        The new manifest.
    """
    manifest = read_manifest(directory)
    repository = str(manifest["repository"])
    tag = release or latest_release(repository)
    paths = [str(f["path"]) for f in manifest["files"].values()]
    paths += [str(manifest["license_file"]), "release.json", "README.md"]
    with tempfile.TemporaryDirectory(prefix="sbmlsim-compare-release-") as staging:
        checkout = Path(staging) / "release"
        commit = clone_release(repository, tag, paths, checkout)
        return install(directory, checkout, tag, commit)

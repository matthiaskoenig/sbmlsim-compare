"""The corpus of the complex models: the models of the benchmark and of pkdb_models.

The models of the benchmark (`benchmark.MODELS`: the packaged models of
sbmlsim, HCTZ among them, and the liver of a machine perfusion of
`benchmarks/models`) are run with the simulation the benchmark times
(`benchmark/<name>`), and every SBML variant of every model project of
pkdb_models with the simulations of its panels (`pkdb_models/<project>/<variant
file>/<panel>`), the physiologically based models of the model packages which
cite this corpus as the verification of their code.

pkdb_models is a git source pinned by commit (`PKDB_MODELS_COMMIT`, the
variable `SBMLSIM_COMPARE_PKDB_MODELS_COMMIT` another one, e.g. the head of
`develop` of the weekly run); its model files are checked out sparsely into
`~/.cache/sbmlsim-compare/complex-models/<commit>/` (`SBMLSIM_COMPARE_PKDB_MODELS`
points at a checkout instead). The repository is private, so the clone needs
credentials of git, or a token in `SBMLSIM_COMPARE_GITHUB_TOKEN`.

The variants of a project are the SBML files its factory compiled for its web
app (`wasm/<stem>/model.json` beside `<stem>.xml`). The simulations of a
variant are read from the bundle of the web app of its project
(`<name>_app.html`, the contract `panelbundle/1`, which sbmlsim writes with the
factory): the recipe of the run of every panel (`run`: the end and the points
in the time unit of the model, the values before the initialization, the knobs
with the factors of their units, the dosing protocols) with the knobs at their
defaults (`declaration.axes`), a derived target its formula of the knobs
(`declaration.simulation.derived`), so the simulation is the one the web app
shows when it opens. The panels of a variant which share a run are one
simulation, named by the first of them. A variant which no panel shows is
simulated by the default time course of sbmlsim's web app
(`sbmlsim.webapp.assets.default_panel`). Every engine is compared with the
engine core on the curves of the panels (`timecourse.run_engines`).
"""

from __future__ import annotations

import base64
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare.corpora import cache, timecourse

#: the name of the corpus
CORPUS: Final = "complex-models"

#: the repository of pkdb_models
PKDB_MODELS_REPOSITORY: Final = "https://github.com/matthiaskoenig/pkdb_models"

#: the pinned commit of pkdb_models (develop, on sbmlsim 0.59.3 and
#: sbmlsim-core 0.51.1)
PKDB_MODELS_COMMIT: Final = "322cebf4f27182aa09916adf1dd68871fb1108bf"

#: the environment variable of another commit of pkdb_models
COMMIT_VARIABLE: Final = "SBMLSIM_COMPARE_PKDB_MODELS_COMMIT"

#: the environment variable of a checkout of pkdb_models instead of the cache
PATH_VARIABLE: Final = "SBMLSIM_COMPARE_PKDB_MODELS"

#: the environment variable of a token which reads the repository
TOKEN_VARIABLE: Final = "SBMLSIM_COMPARE_GITHUB_TOKEN"

#: the files of pkdb_models the corpus reads, patterns of a sparse checkout
SPARSE: Final = (
    "/pkdb_models/**/output/**/*.xml",
    "/pkdb_models/**/output/**/*_app.html",
    "/pkdb_models/**/output/**/wasm/*/model.json",
)

#: the package of the models of pkdb_models, the tag of their measurements
PACKAGE: Final = "pkdb_models"

#: the smoke set: two models of the benchmark, which need no clone of pkdb_models
SMOKE: Final = ("benchmark/demo", "benchmark/hctz")

#: the bundle of a web app in its page
_BUNDLE = re.compile(
    r'<script type="application/json" id="sbmlsim-bundle">(.*?)</script>', re.S
)

#: the most doses of a dosing protocol, `sbmlsim.panel.MAX_DOSES`
MAX_DOSES: Final = 1000


def commit() -> str:
    """Get the commit of pkdb_models of a run, the pinned one unless the variable names another.

    A name of a branch or a tag in the variable, e.g. `develop` for the weekly
    run on its head, is resolved to its commit once per process, so the
    version of a run and its checkout are one commit while the branch moves.
    """
    named = os.environ.get(COMMIT_VARIABLE) or PKDB_MODELS_COMMIT
    if re.fullmatch(r"[0-9a-f]{40}", named):
        return named
    return _resolve(named)


@functools.cache
def _resolve(named: str) -> str:
    """Get the commit of a branch or a tag of pkdb_models, once per process."""
    answer = _git("ls-remote", PKDB_MODELS_REPOSITORY, named).split()
    if not answer:
        raise ValueError(f"No commit '{named}' of {PKDB_MODELS_REPOSITORY}.")
    return answer[0]


def version(of: str | None = None) -> str:
    """Get the version of the corpus: `pkdb_models@<12 hex digits of the commit>`."""
    return f"pkdb_models@{(of or commit())[:12]}"


class GitError(RuntimeError):
    """A command of git which failed, its message without the token of the clone."""


def redact(text: str, secrets: Sequence[str]) -> str:
    """Get a text with every secret replaced by `***`."""
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text


def _git(*arguments: str, cwd: Path | None = None) -> str:
    """Run git and get its output.

    A token (`TOKEN_VARIABLE`) reaches git as the header of its requests to
    GitHub through the environment of the process (`GIT_CONFIG_COUNT`,
    `GIT_CONFIG_KEY_0`, `GIT_CONFIG_VALUE_0`), never on its command line,
    which the process list of a runner shows; a failure is a `GitError`
    whose message has the token and its base64 form redacted, so neither
    reaches a log of continuous integration.

    Raises:
        GitError: for a command which fails.
    """
    token = os.environ.get(TOKEN_VARIABLE) or ""
    environment = dict(os.environ)
    secrets: list[str] = []
    if token:
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        secrets = [basic, token]
        environment.pop(TOKEN_VARIABLE, None)
        environment.update(
            {
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
                "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
                "GIT_TERMINAL_PROMPT": "0",
            }
        )
    completed = subprocess.run(
        ["git", *arguments],
        cwd=cwd,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        message = (
            f"git {' '.join(arguments)} failed with exit code "
            f"{completed.returncode}: {completed.stderr.strip()}"
        )
        raise GitError(redact(message, secrets))
    return completed.stdout


def fetch() -> Path:
    """Get the directory of the checkout of pkdb_models, which `models` clones when it needs it."""
    if os.environ.get(PATH_VARIABLE):
        return Path(os.environ[PATH_VARIABLE])
    return cache.corpus_path(CORPUS, commit())


def checkout(root: Path) -> Path:
    """Get the checkout of pkdb_models of a directory of `fetch`, a sparse clone once."""
    if Path(root).is_dir() or os.environ.get(PATH_VARIABLE):
        return Path(root)
    return fetch_commit(commit(), SPARSE, PATH_VARIABLE)


def fetch_commit(
    revision: str, patterns: Sequence[str], variable: str | None = None
) -> Path:
    """Get the files of a commit of pkdb_models, a sparse clone into the cache once.

    Args:
        revision: the commit.
        patterns: the files, patterns of a sparse checkout (`/pkdb_models/...`).
        variable: the environment variable of a checkout instead.

    Returns:
        The checkout, `<cache>/complex-models/<commit>` for the files of the
        corpus, `<cache>/pkdb_models/<commit>-<hash of the patterns>` else.
    """
    if tuple(patterns) == SPARSE:
        target = cache.corpus_path(CORPUS, revision, variable)
    else:
        digest = hashlib.sha256("\n".join(patterns).encode()).hexdigest()[:12]
        target = cache.corpus_path("pkdb_models", f"{revision}-{digest}", variable)
    if target.is_dir():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}.", dir=target.parent))
    try:
        clone = staging / "pkdb_models"
        _git(
            "clone",
            "--quiet",
            "--filter=blob:none",
            "--no-checkout",
            "--sparse",
            PKDB_MODELS_REPOSITORY,
            str(clone),
        )
        _git("sparse-checkout", "set", "--no-cone", *patterns, cwd=clone)
        _git("checkout", "--quiet", revision, cwd=clone)
        shutil.rmtree(clone / ".git")
        if not target.exists():
            clone.replace(target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return target


def read_bundle(app: Path) -> dict[str, Any]:
    """Read the bundle `panelbundle/1` of a web app.

    Raises:
        ValueError: for a file without a bundle.
    """
    match = _BUNDLE.search(app.read_text(encoding="utf-8"))
    if match is None:
        raise ValueError(f"The web app '{app}' has no bundle.")
    bundle = json.loads(match.group(1))
    if bundle.get("contract") != "panelbundle/1":
        raise ValueError(f"The bundle of '{app}' is {bundle.get('contract')}.")
    return bundle


def dose_times(interval: float, duration: float | None, end: float) -> list[float]:
    """Get the times of the doses after the first: `k * interval` before the duration and the end.

    The arithmetic of the contract `panelbundle/1` (`sbmlsim.panel.dose_times`).
    """
    if not interval > 0.0:
        return []
    until = end if duration is None else min(duration, end)
    times = []
    for k in range(1, MAX_DOSES + 1):
        t = k * interval
        if not t < until:
            break
        times.append(t)
    return times


def panel_run(
    panel: Mapping[str, Any],
) -> tuple[dict[str, float], tuple[Any, ...], tuple[float, ...], tuple[str, ...]]:
    """Get the simulation of a panel of a bundle with its knobs at their defaults.

    Args:
        panel: the panel of a bundle, its `declaration` and its `run`.

    Returns:
        The values before the initialization by target, the changes of the
        doses, the output times (`points + 1` from 0 to the end, in the time
        unit of the model) and the selections of the curves, `time` first.
    """
    from sbmlsim.simulator.formula import compile_formula

    run = panel["run"]
    declaration = panel["declaration"]
    defaults = {
        str(axis["id"]): float(axis["default"]) for axis in declaration.get("axes", [])
    }
    preinit: dict[str, float] = {str(k): float(v) for k, v in run.get("preinit", [])}
    knobs = run.get("knobs", {})
    for knob_id, knob in knobs.items():
        if knob.get("target") is not None:
            preinit[str(knob["target"])] = defaults[knob_id] * float(knob["factor"])
    derived = (declaration.get("simulation") or {}).get("derived") or {}
    for target, formula in derived.items():
        compiled = compile_formula(str(formula))
        preinit[str(target)] = float(
            compiled.evaluate([defaults[s] for s in compiled.symbols])
        )
    end = float(run["end"])
    changes = []
    for dosing in run.get("dosing", []):
        dose = defaults[dosing["dose"]] * float(knobs[dosing["dose"]]["factor"])
        interval = (
            defaults[dosing["interval"]] * float(dosing["interval_factor"])
            if dosing.get("interval")
            else 0.0
        )
        duration = (
            defaults[dosing["duration"]] * float(dosing["duration_factor"])
            if dosing.get("duration")
            else None
        )
        times = dose_times(interval, duration, end)
        if times:
            target = str(dosing["target"])
            changes.append((tuple(times), {target: f"{target} + {dose!r}"}))
    start = float(run.get("start", 0.0))
    output = np.linspace(start, end, int(run["points"]) + 1)
    selections = ["time"]
    for curve in run.get("curves", {}).values():
        if curve["selection"] not in selections:
            selections.append(str(curve["selection"]))
    return (
        dict(sorted(preinit.items())),
        tuple(changes),
        tuple(float(t) for t in output),
        tuple(selections),
    )


def _sha256(path: Path) -> str:
    """Get the SHA-256 of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _project_of(app: Path, root: Path) -> str:
    """Get the name of the project of a web app: the directory below `models` or `misc`."""
    parts = app.relative_to(root).parts
    if len(parts) > 3 and parts[1] in ("models", "misc"):
        return parts[2]
    return app.stem.removesuffix("_app")


def _variants(directory: Path) -> dict[str, Path]:
    """Get the variants of the directory of a web app: the SBML of every compiled model."""
    variants = {}
    for described in sorted(directory.glob("wasm/*/model.json")):
        sbml = directory / f"{described.parent.name}.xml"
        if sbml.is_file():
            variants[described.parent.name] = sbml
    return variants


def _default_run(sbml: Path) -> tuple[str, dict[str, Any]]:
    """Get the panel of sbmlsim's web app of a variant which no panel shows, as a bundle panel."""
    from sbmlsim.webapp.assets import default_panel

    panel = default_panel(sbml)
    run = {
        "start": 0.0,
        "end": float(panel.simulation.end),
        "points": int(panel.simulation.points),
        "preinit": sorted(panel.simulation.preinit.items()),
        "knobs": {},
        "dosing": [],
        "curves": {c.id: {"selection": c.id} for c in panel.curves},
    }
    return panel.id, {"declaration": {"axes": []}, "run": run}


def pkdb_models(root: Path, package: str = PACKAGE) -> list[timecourse.TimecourseModel]:
    """Get the variants of the projects of pkdb_models and their simulations.

    Args:
        root: the checkout of pkdb_models.
        package: the tag of the package of the measurements.

    Returns:
        A model per variant, in the order of their files.
    """
    models = []
    for app in sorted(root.glob("pkdb_models/**/output/**/*_app.html")):
        project = _project_of(app, root)
        variants = _variants(app.parent)
        by_sha = {_sha256(path): stem for stem, path in variants.items()}
        bundle = read_bundle(app)
        runs: dict[str, dict[str, tuple[str, Any]]] = {stem: {} for stem in variants}
        names: dict[str, str] = {}
        for answer in bundle.get("answers", {}).values():
            for panel_id, panel in answer.get("panels", {}).items():
                stem = by_sha.get(panel["run"].get("model_sha256"))
                if stem is None:
                    continue
                names.setdefault(stem, str(panel["run"].get("variant") or ""))
                recipe = panel_run(panel)
                key = json.dumps([sorted(recipe[0].items()), recipe[1], recipe[2]])
                if key not in runs[stem]:
                    runs[stem][key] = (panel_id, recipe)
                    continue
                first, known = runs[stem][key]
                selections = tuple(dict.fromkeys(known[3] + recipe[3]))
                runs[stem][key] = (first, (*known[:3], selections))
        for stem, path in variants.items():
            if not runs[stem]:
                panel_id, panel = _default_run(path)
                runs[stem]["default"] = (panel_id, panel_run(panel))
            variant = names.get(stem, "")
            tags = (
                f"package:{package}",
                f"project:{project}",
                f"variant:{variant or stem}",
            )
            models.append(
                timecourse.TimecourseModel(
                    key=f"{package}/{project}/{stem}",
                    source=path,
                    root=root,
                    runs=tuple(
                        timecourse.TimecourseRun(
                            id=f"{package}/{project}/{stem}/{panel_id}",
                            start=times[0],
                            times=times,
                            preinit=preinit,
                            changes=changes,
                            selections=selections,
                            reference=str(app.relative_to(root)),
                            tags=(*tags, f"panel:{panel_id}"),
                        )
                        for panel_id, (preinit, changes, times, selections) in runs[
                            stem
                        ].values()
                    ),
                )
            )
    return models


def benchmark_models() -> list[timecourse.TimecourseModel]:
    """Get the models of the benchmark with the simulation the benchmark times."""
    from sbmlsim_compare import benchmark

    models = []
    root = benchmark.BENCHMARK_MODELS.parent.parent
    for name, model in benchmark.MODELS.items():
        simulation = model.simulation
        steps = int(simulation.steps or 100)
        times = np.linspace(float(simulation.start), float(simulation.end), steps + 1)
        source = Path(model.source)
        models.append(
            timecourse.TimecourseModel(
                key=f"benchmark/{name}",
                source=source,
                root=root if source.resolve().is_relative_to(root) else source.parent,
                runs=(
                    timecourse.TimecourseRun(
                        id=f"benchmark/{name}",
                        start=float(simulation.start),
                        times=tuple(float(t) for t in times),
                        preinit={
                            k: float(v) for k, v in simulation.preinit_changes.items()
                        },
                        selections=None,
                        tags=("package:sbmlsim", f"project:{name}"),
                    ),
                ),
            )
        )
    return models


def models(
    root: Path, ids: Sequence[str] | None = None
) -> Iterator[timecourse.TimecourseModel]:
    """Get the models of the corpus, a selection of ids or all.

    An id selects a model (`benchmark/hctz`, `pkdb_models/hctz/hctz_body_flat`)
    or every model below it (`pkdb_models/hctz`).

    Raises:
        ValueError: for an id which selects no model.
    """
    wanted = list(ids or ())
    every = benchmark_models()
    if not wanted or any(not i.startswith("benchmark") for i in wanted):
        every = [*every, *pkdb_models(checkout(root))]
    if not wanted:
        yield from every
        return
    ids = wanted
    unknown = [
        i
        for i in ids
        if not any(m.key == i or m.key.startswith(f"{i}/") for m in every)
    ]
    if unknown:
        raise ValueError(f"No complex models: {', '.join(unknown)}")
    for model in every:
        if any(model.key == i or model.key.startswith(f"{i}/") for i in ids):
            yield model


def catalogue(
    models: Sequence[timecourse.TimecourseModel],
) -> dict[str, Any]:
    """Get the variants of pkdb_models as models of the benchmark, `benchmark.measure(catalogue=)`.

    The first simulation of every variant on an equidistant output of its
    points, scanned over the first value it sets before the initialization
    from half to twice that value (0 to 1 for a value of 0), so the Python
    benchmark measures the complex models by the method of its own models.

    Args:
        models: the variants, see `pkdb_models`.

    Returns:
        The models of the benchmark by the keys of the variants; a variant
        whose simulation sets no value is left out.
    """
    from sbmlsim.simulation import Change, Simulation

    from sbmlsim_compare.benchmark import ModelBenchmark

    found: dict[str, Any] = {}
    for model in models:
        run = model.runs[0]
        if not run.preinit:
            continue
        target, value = next(iter(run.preinit.items()))
        low, high = (0.5 * value, 2.0 * value) if value else (0.0, 1.0)
        simulation = Simulation(
            start=run.start,
            end=run.end,
            preinit_changes=dict(run.preinit),
            changes=[Change(list(t), dict(v)) for t, v in run.changes],
            steps=len(run.times) - 1,
        )
        found[model.key] = ModelBenchmark(
            source=model.source,
            simulation=simulation,
            target=target,
            low=low,
            high=high,
        )
    return found

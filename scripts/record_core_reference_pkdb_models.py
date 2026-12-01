r"""Record the reference of the engine core of the spt scripts of pkdb_models, next to their frozen record.

The traces of the four spt scripts of `pkdb_models/tpm` in
`records/before-switch/pkdb_models/tpm` have no reference of the core: their
liver model draws its random zonation pattern with `uniform()` of distrib,
which the compiler of sbmlsim-core refuses (matthiaskoenig/sbmlsim-core#251),
so the frozen record compares them with roadrunner at its rtol 1e-6, whose own
error is larger than the rule. After the switch pkdb_models draws the pattern on
the host (`pkdb_models/tpm/common/simulation.py`, a seed, `DRAW_SEED`) and the
scripts run on the core. This script records the core as the reference of these
scripts, an addition next to the frozen record, which it never changes:
`records/core-reference/pkdb_models/tpm/<script>/01.json.gz` with its
`manifest.json`, under the rule of the traces (`texts.TRACE_RULE`).

Every recorded call of the frozen trace keeps its fields of roadrunner
(`values`, `integrator`, `rows`, ...) and gets the core at the tolerances the
scripts run at (`core`, `core_settings`: rtol 1e-10, atol 1e-12 of an amount,
the absolute tolerance of every state with its `state_ids`) and the tight
reference of the core (`tight`, `tight_settings`: rtol 1e-12, the absolute
tolerances scaled by the same factor, 1e-2). The calls of a `CellModel` are
traced in the vocabulary of the recorded calls of roadrunner and aligned with
them (`align`: the `getReducedJacobian` the scripts no longer print is a call
without a value, the columns in the recorded order).

Run it in the environment of a checkout of pkdb_models at the commit of the
switch (its tissue models on the core):

    cd ~/git/pkdb_models && uv run --no-sync python \\
        ~/git/sbmlsim-compare/scripts/record_core_reference_pkdb_models.py --repository .

`records check pkdb_models --records records/core-reference --current DIR`
holds a later run of the scripts (the current results of the traces) to it.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib
import json
import os
import runpy
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from recording.common import encode, git_revision, read_json, versions, write_json

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "records" / "before-switch" / "pkdb_models"
OUT = ROOT / "records" / "core-reference" / "pkdb_models"
SCRIPTS = (
    "spt.simulations.spt_liver_core",
    "spt.simulations.spt_liver_perfusion",
    "spt.simulations.spt_liver_substrate_scan",
    "spt.simulations.spt_liver_zonation_patterns",
)
PACKAGES = ("pkdb-models", "pkpdsim", "sbmlsim", "sbmlsim-core", "sbmlutils", "numpy")
#: the calls whose values the rule compares
COMPARED = ("simulate", "getValue", "getReducedJacobian", "oneStep")
#: the rows kept of a simulate, as the frozen record keeps them
MAX_ROWS = 61
FULL_CALLS = 25
#: the relative tolerance of the tight reference
TIGHT_RTOL = 1e-12
#: the fields of a frozen call which belong to its mirrors of the core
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


def _rows(n: int, limit: int) -> list[int]:
    if n == 0:
        return []
    if limit == 1:
        return [n - 1]
    stride = max(1, -(-(n - 1) // (limit - 1)))
    rows = list(range(0, n, stride))
    if rows[-1] != n - 1:
        rows.append(n - 1)
    return rows


@contextlib.contextmanager
def tracing() -> Iterator[list[dict[str, Any]]]:
    """Trace the calls of the cell models in the vocabulary of the recorded calls."""
    import libsbml

    simulation = importlib.import_module("pkdb_models.tpm.common.simulation")
    cls = simulation.CellModel
    pending: dict[str, Any] = {}

    class Calls(list):
        def append(self, entry: dict[str, Any]) -> None:
            if "settings" in pending:
                entry["core_settings"] = pending.pop("settings")
            super().append(entry)

    calls: list[dict[str, Any]] = Calls()
    quiet = {"on": False}
    simulates = {"n": 0}
    originals = {
        "load_sbml": simulation.load_sbml,
        "reset": cls.reset,
        "set_values": cls.set_values,
        "value": cls.value,
        "simulate": cls.simulate,
    }

    def load_sbml(
        sbml,
        selections=None,
        absolute_tolerance=None,
        relative_tolerance=None,
        seed=simulation.DRAW_SEED,
        source=None,
    ):
        model = originals["load_sbml"](
            sbml, selections, absolute_tolerance, relative_tolerance, seed, source
        )
        for key, value in (
            ("absolute_tolerance", absolute_tolerance),
            ("relative_tolerance", relative_tolerance),
        ):
            if value is not None:
                calls.append({"call": "Integrator.setValue", "arguments": [key, value]})
        document = libsbml.readSBMLFromString(model.model.sbml)
        pending["settings"] = encode(
            {
                **model.settings,
                "state_ids": list(model._stepper.state_ids),
                "species_compartments": {
                    s.getId(): s.getCompartment()
                    for s in document.getModel().getListOfSpecies()
                },
                "seed": model.seed,
            }
        )
        return model

    def reset(self, changes=None):
        quiet["on"] = True
        try:
            originals["reset"](self, changes)
        finally:
            quiet["on"] = False
        calls.append({"call": "resetToOrigin"})
        for key, value in (changes or {}).items():
            calls.append({"call": "setValue", "arguments": [key, float(value)]})

    def set_values(self, changes):
        originals["set_values"](self, changes)
        if not quiet["on"]:
            for key, value in changes.items():
                calls.append({"call": "setValue", "arguments": [key, float(value)]})

    def value(self, selection):
        result = originals["value"](self, selection)
        calls.append({"call": "getValue", "selection": selection, "core": result})
        return result

    def simulate(self, start, end, steps, selections=None):
        entry: dict[str, Any] = {"call": "simulate"}
        calls.append(entry)
        df = originals["simulate"](self, start, end, steps, selections)
        values = df.to_numpy()
        rows = _rows(len(values), MAX_ROWS if simulates["n"] < FULL_CALLS else 1)
        simulates["n"] += 1
        entry.update({"columns": list(df.columns), "rows": rows, "core": values[rows]})
        return df

    simulation.load_sbml = load_sbml
    cls.reset, cls.set_values, cls.value, cls.simulate = (
        reset,
        set_values,
        value,
        simulate,
    )
    try:
        yield calls
    finally:
        simulation.load_sbml = originals["load_sbml"]
        for name in ("reset", "set_values", "value", "simulate"):
            setattr(cls, name, originals[name])


def traced(repository: Path, script: str, rtol: float | None) -> list[dict[str, Any]]:
    """Run a script as its `__main__` on the core, the tolerance of the tight reference given."""
    simulation = importlib.import_module("pkdb_models.tpm.common.simulation")
    defaults = (
        simulation.DEFAULT_ABSOLUTE_TOLERANCE,
        simulation.DEFAULT_RELATIVE_TOLERANCE,
    )
    if rtol is not None:
        factor = rtol / simulation.DEFAULT_RELATIVE_TOLERANCE
        simulation.DEFAULT_RELATIVE_TOLERANCE = rtol
        simulation.DEFAULT_ABSOLUTE_TOLERANCE = defaults[0] * factor
    module = f"pkdb_models.tpm.{script}"
    argv, cwd = sys.argv, os.getcwd()
    sys.argv = [module]
    os.chdir(repository)
    try:
        with tracing() as calls:
            runpy.run_module(module, run_name="__main__", alter_sys=True)
    finally:
        sys.argv = argv
        os.chdir(cwd)
        simulation.DEFAULT_ABSOLUTE_TOLERANCE, simulation.DEFAULT_RELATIVE_TOLERANCE = (
            defaults
        )
        changed = subprocess.run(
            ["git", "-C", str(repository), "diff", "--name-only"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        if changed:
            subprocess.run(
                ["git", "-C", str(repository), "checkout", "--", *changed], check=True
            )
    return calls


def align(
    recorded: list[dict[str, Any]], current: list[dict[str, Any]]
) -> list[dict[str, Any] | None]:
    """The call now of every recorded call, `None` for a compared call without one.

    Raises:
        ValueError: for a recorded compared call the scripts no longer make, but
            `getReducedJacobian`, or columns which are not the recorded ones.
    """
    out: list[dict[str, Any] | None] = []
    j = 0
    columns: list[str] | None = None
    for call in recorded:
        name = call["call"]
        if name == "simulate" and isinstance(call.get("columns"), list):
            columns = list(call["columns"])
        if name not in COMPARED:
            if j < len(current) and current[j]["call"] in (name, "resetToOrigin"):
                out.append(current[j])
                j += 1
            else:
                out.append(None)
            continue
        if name == "getReducedJacobian":
            out.append(None)
            continue
        while j < len(current) and current[j]["call"] != name:
            j += 1
        if j >= len(current):
            raise ValueError(f"the recorded {name} has no call now")
        now = dict(current[j])
        j += 1
        if name == "simulate":
            if columns is None or sorted(columns) != sorted(now["columns"]):
                raise ValueError("the columns now are not the recorded ones")
            core = np.asarray(now["core"], dtype=float)
            now["core"] = core[:, [now["columns"].index(c) for c in columns]]
            if call.get("rows") != now["rows"]:
                raise ValueError("the rows now are not the recorded ones")
        out.append(now)
    return out


def reference(repository: Path, script: str) -> list[dict[str, Any]]:
    """The frozen calls of a script with the core and its tight reference."""
    recorded: list[dict[str, Any]] = []
    for piece in sorted((FROZEN / "tpm" / script).glob("*.json.gz")):
        recorded.extend(read_json(piece)["data"])
    core = align(recorded, traced(repository, script, None))
    tight = align(recorded, traced(repository, script, TIGHT_RTOL))
    calls: list[dict[str, Any]] = []
    for call, now, ref in zip(recorded, core, tight, strict=True):
        entry = {k: v for k, v in call.items() if k not in MIRROR_FIELDS}
        if now is not None and now.get("core_settings"):
            entry["core_settings"] = now["core_settings"]
        if ref is not None and ref.get("core_settings"):
            entry["tight_settings"] = ref["core_settings"]
        if call["call"] in COMPARED:
            if call["call"] == "simulate":
                entry["core_mode"] = "continuous"
            if now is None:
                entry["core"] = None
                entry["tight"] = None
                entry["core_error"] = "the engine core computes no reduced Jacobian"
                entry["tight_error"] = entry["core_error"]
            else:
                entry["core"] = encode(now["core"])
                entry["tight"] = encode(ref["core"])
        calls.append(entry)
    return calls


def _trace_rule() -> str:
    """The text of the rule of the traces, read from the evaluator of this checkout.

    The environment of pkdb_models has no sbmlsim_compare, so the module of the
    texts is loaded from its file (it imports only the standard library).
    """
    import importlib.util

    path = ROOT / "src" / "sbmlsim_compare" / "records" / "texts.py"
    spec = importlib.util.spec_from_file_location("_record_texts", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.TRACE_RULE


def main() -> int:
    """Record the reference of the core of every spt script, see the module."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    repository = args.repository.resolve()
    sys.path.insert(0, str(repository))
    manifest: dict[str, Any] = {"package": "pkdb_models", "records": {}}
    for script in SCRIPTS:
        start = time.time()
        calls = reference(repository, script)
        name = f"tpm/{script}/01.json.gz"
        path = write_json(
            args.out / name,
            {
                "provenance": {
                    "package": "pkdb_models",
                    "part": f"tpm/{script}",
                    "script": Path(__file__).name,
                    "command": f"python -m pkdb_models.tpm.{script}",
                    "commit": git_revision(repository),
                    "versions": versions(PACKAGES),
                    "seconds": round(time.time() - start, 1),
                },
                "data": calls,
            },
        )
        data = path.read_bytes()
        manifest["records"][name] = {
            "what": (
                f"the calls of `python -m pkdb_models.tpm.{script}` as the frozen trace "
                "of roadrunner records them (`records/before-switch`), each with the "
                "engine core at the tolerances the script runs at after the switch "
                "(`core`, rtol 1e-10, the draws of distrib on the host of the seed in "
                "`core_settings`) and its tight reference (`tight`, rtol 1e-12)"
            ),
            "guards": (
                "pkdb_models/tpm/common/simulation.py (CellModel, the host draws of "
                "distrib) and the spt scripts on the engine core"
            ),
            "after": (
                "a later run of the scripts: every value of a call by the rule, "
                "against the tight reference of the core of the same call"
            ),
            "rule": _trace_rule(),
            "check_rtol": 0.0,
            "seconds": manifest_seconds(path),
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        print(name, len(calls), "calls", flush=True)
    (args.out / "manifest.json").write_text(
        json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return 0


def manifest_seconds(path: Path) -> float:
    """The seconds of the run of a record, from its provenance."""
    return float(read_json(path)["provenance"]["seconds"])


if __name__ == "__main__":
    sys.exit(main())

"""Record the results of the engines of sbmlsim 0.59.0 for the equivalence tests.

The engines of the package moved from sbmlsim 0.59.0, the last release which
carries them; later releases of sbmlsim have none, so their results are
frozen here and `tests/test_sbmlsim_equivalence.py` compares the moved engines
with them. Run it in an environment of sbmlsim 0.59.0 with libroadrunner,
COPASI and AMICI (the environment of this repository before it moved onto
sbmlsim without engines):

    uv run --no-sync python scripts/record_equivalence.py

It writes `tests/data/sbmlsim_0_59/`: a simulation of every case as
`simulate-<case>-roadrunner.npz` (the columns and the values), every scan as
netCDF (`ScanResult.to_netcdf`) and `manifest.json` with the versions and the
checksums of the files.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from importlib import metadata
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sbmlsim.simulator import Simulator  # the engines of sbmlsim 0.59.0

from tests.equivalence_cases import (
    AMICI_CASES,
    CASES,
    COPASI_CASES,
    KEEP,
    OBSERVABLES,
    POOL_CASES,
    RECORDS,
    cases,
    grid,
    observable_scan,
    record_name,
    scan_of,
)

#: the distributions whose versions the manifest names
PACKAGES = (
    "sbmlsim",
    "sbmlsim-core",
    "libroadrunner",
    "python-copasi",
    "amici",
    "numpy",
    "xarray",
    "h5netcdf",
    "pkpdutils",
)


def _scan(engine: str, n_workers: int, case: str, **kwargs: object) -> object:
    model, _, _ = cases()[case]
    return Simulator(n_workers=n_workers, engine=engine).run(
        model, scan_of(case), progress=False, **kwargs
    )


def main() -> None:
    """Record every case."""
    RECORDS.mkdir(parents=True, exist_ok=True)
    for path in RECORDS.iterdir():
        path.unlink()
    for case in CASES:
        model, simulation, _ = cases()[case]
        result = Simulator(n_workers=1, engine="roadrunner").simulate(model, simulation)
        np.savez_compressed(
            record_name("simulate", case, "roadrunner", ".npz"),
            columns=np.asarray(list(result.columns), dtype=str),
            values=np.asarray(result.values, dtype=float),
        )
        _scan("roadrunner", 1, case).to_netcdf(
            record_name("scan", case, "roadrunner", ".nc")
        )
    for case in POOL_CASES:
        _, simulation, _ = cases()[case]
        _scan("roadrunner", 2, case, time=grid(simulation, 13)).to_netcdf(
            record_name("grid", case, "roadrunner", ".nc")
        )
    for steps in (True, False):
        for n_workers in (1, 2):
            result = Simulator(n_workers=n_workers, engine="roadrunner").run(
                cases()["hctz"][0],
                observable_scan(steps),
                OBSERVABLES,
                keep=KEEP,
                progress=False,
            )
            label = f"{'steps' if steps else 'times'}{n_workers}"
            result.to_netcdf(record_name("observables", label, "roadrunner", ".nc"))
    for case in COPASI_CASES:
        _, simulation, _ = cases()[case]
        _scan("copasi", 1, case, time=grid(simulation, 25)).to_netcdf(
            record_name("grid", case, "copasi", ".nc")
        )
    for case in AMICI_CASES:
        _scan("amici", 1, case).to_netcdf(record_name("scan", case, "amici", ".nc"))

    files = {
        path.name: {
            "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
        for path in sorted(RECORDS.iterdir())
        if path.name != "manifest.json"
    }
    manifest = {
        "what": "the results of the engines of sbmlsim 0.59.0 (Simulator(engine=...)) "
        "of the cases of tests/equivalence_cases.py",
        "recorded_with": "scripts/record_equivalence.py",
        "versions": {name: metadata.version(name) for name in PACKAGES},
        "python": platform.python_version(),
        "machine": f"{platform.system()} {platform.machine()}",
        "files": files,
    }
    (RECORDS / "manifest.json").write_text(
        json.dumps(manifest, indent=1) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()

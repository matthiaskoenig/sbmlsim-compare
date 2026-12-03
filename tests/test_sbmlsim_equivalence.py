"""The engines of the package give the results of the engines of sbmlsim 0.59.0.

The executors, the models and the python scan path moved from sbmlsim 0.59.0,
the last release which carries them. Its results of the cases of
`tests.equivalence_cases` are frozen in `tests/data/sbmlsim_0_59` (recorded by
`scripts/record_equivalence.py`, the versions in its `manifest.json`), and
the moved engines are compared with them: the same plans of sbmlsim-core on
the same libroadrunner give the same numbers to the last bit, for one
simulation and for a scan, on the packaged models of sbmlsim and on a model
with events, with changes, events at the changes and a steady state, and with
the observables of the run (a `Formula`, its reduction and a `PK`
observable). COPASI, whose results are not bitwise reproducible across loads
of a model, is compared within its integration, on a grid.

A scan is compared after a round trip through netCDF, the format of the
record, so that both sides carry the same encoding of their attributes.
"""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
import xarray as xr
from sbmlsim.result import ScanResult

from sbmlsim_compare.engine import Engine
from sbmlsim_compare.measurement import cpu
from sbmlsim_compare.runner import run, simulate
from tests.engines import require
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

#: the values COPASI computes for a value which is 0 in roadrunner, about
#: 1e-19 to 2e-16, which differ between two loads of a model
NOISE = 1e-15


def _read_back(result: ScanResult, tmp_path: Path) -> ScanResult:
    """Write a scan to netCDF and read it back, as the record was."""
    path = tmp_path / "result.nc"
    result.to_netcdf(path)
    return ScanResult.from_netcdf(path)


def _equal_to_record(result: ScanResult, record: Path, tmp_path: Path) -> None:
    """Assert that a scan is its record to the last bit, coordinates and attributes included."""
    xr.testing.assert_identical(
        _read_back(result, tmp_path).ds, ScanResult.from_netcdf(record).ds
    )


@pytest.mark.parametrize("case", CASES)
def test_a_simulation_of_roadrunner_is_the_one_of_sbmlsim(case: str) -> None:
    model, simulation, _ = cases()[case]
    result = simulate("roadrunner", model, simulation)
    with np.load(record_name("simulate", case, "roadrunner", ".npz")) as record:
        assert list(result.columns) == record["columns"].tolist()
        np.testing.assert_array_equal(result.values, record["values"], strict=True)


@pytest.mark.parametrize("case", CASES)
def test_a_scan_of_roadrunner_is_the_one_of_sbmlsim(case: str, tmp_path: Path) -> None:
    model, _, _ = cases()[case]
    result = run("roadrunner", model, scan_of(case))
    _equal_to_record(result, record_name("scan", case, "roadrunner", ".nc"), tmp_path)


@pytest.mark.parametrize("case", POOL_CASES)
def test_a_scan_on_a_grid_in_a_pool_is_the_one_of_sbmlsim(
    case: str, tmp_path: Path
) -> None:
    """A scan interpolated onto a grid, in a pool of two workers."""
    model, simulation, _ = cases()[case]
    result = run(
        "roadrunner", model, scan_of(case), time=grid(simulation, 13), n_workers=2
    )
    _equal_to_record(result, record_name("grid", case, "roadrunner", ".nc"), tmp_path)


@pytest.mark.parametrize("n_workers", [1, 2])
@pytest.mark.parametrize("steps", [True, False], ids=["steps", "times"])
def test_the_observables_of_a_scan_of_roadrunner_are_the_ones_of_sbmlsim(
    n_workers: int, steps: bool, tmp_path: Path
) -> None:
    """A `Formula`, a reduction of it and a `PK` observable, kept with a timecourse.

    The observable graph and the non-compartmental analysis of the python scan
    path moved with the engines; on the steps of the integrator every point
    has its own times and the analysis pads them, on a grid of output times
    they share them.
    """
    model, _, _ = cases()["hctz"]
    result = run(
        "roadrunner",
        model,
        observable_scan(steps),
        OBSERVABLES,
        keep=KEEP,
        n_workers=n_workers,
    )
    assert "pk.cmax" in result.ds and "cpmax" in result.ds
    label = f"{'steps' if steps else 'times'}{n_workers}"
    _equal_to_record(
        result, record_name("observables", label, "roadrunner", ".nc"), tmp_path
    )


@pytest.mark.parametrize("case", COPASI_CASES)
def test_a_scan_of_copasi_is_the_one_of_sbmlsim(case: str, tmp_path: Path) -> None:
    """COPASI agrees with sbmlsim's COPASI within its integrator, not bitwise.

    COPASI sums the rates of a species in an order which depends on the memory
    of its process, so two loads of a model differ in the last bits and the
    steps of LSODA differ in their number: the scans are compared on a grid,
    within 1e-4 of the largest value of a variable (two loads of the HCTZ
    model differ by up to 3e-5 of a value after its second dose).
    """
    require(Engine.COPASI)
    model, simulation, _ = cases()[case]
    result = _read_back(
        run("copasi", model, scan_of(case), time=grid(simulation, 25)), tmp_path
    )
    expected = ScanResult.from_netcdf(record_name("grid", case, "copasi", ".nc"))
    assert result.ds.attrs == expected.ds.attrs
    assert set(result.ds.data_vars) == set(expected.ds.data_vars)
    for name in expected.ds.data_vars:
        values = expected.ds[name].values
        # relative to the largest value of the variable, as the agreement of
        # two engines is measured (`tests/simulator/test_simulator_engines.py`)
        scale = float(np.nanmax(np.abs(values))) if np.isfinite(values).any() else 0
        np.testing.assert_allclose(
            result.ds[name].values,
            values,
            rtol=1e-4,
            atol=max(1e-4 * scale, NOISE),
            err_msg=name,
        )


#: the relative difference of a scan of AMICI to its record on a CPU with
#: AVX-512. AMICI is compiled from source on the machine it runs on, and the
#: records were written on a CPU without AVX-512 (an Intel Core i7-12700): on
#: such a CPU (also an AMD EPYC 7763) AMICI gives their numbers bitwise, on an
#: AMD EPYC 9V74 runner with AVX-512 the case `events` differs by at most
#: 7e-10 relative (2.6e-9 absolute of values near 4) and 9 of its 1399 steps of
#: the integrator by 3e-10 in their time, while `demo` stays bitwise
AMICI_AVX512_RTOL = 1e-8


def _avx512() -> bool:
    """Whether the CPU of this machine has AVX-512, which the machine of the records had not."""
    return "avx512f" in cpu()["features"]


def _close_to_record(
    result: ScanResult, record: Path, tmp_path: Path, rtol: float
) -> None:
    """Assert that a scan is its record but for its numbers, which agree within `rtol` of their scale."""
    got, expected = _read_back(result, tmp_path).ds, ScanResult.from_netcdf(record).ds
    assert got.attrs == expected.attrs
    assert list(got.data_vars) == list(expected.data_vars)
    xr.testing.assert_identical(got.coords.to_dataset(), expected.coords.to_dataset())
    for name in expected.data_vars:
        values = expected[name].values
        assert got[name].dims == expected[name].dims, name
        scale = float(np.nanmax(np.abs(values))) if np.isfinite(values).any() else 0.0
        np.testing.assert_allclose(
            got[name].values, values, rtol=rtol, atol=rtol * scale, err_msg=name
        )


@pytest.mark.parametrize("case", AMICI_CASES)
def test_a_scan_of_amici_is_the_one_of_sbmlsim(case: str, tmp_path: Path) -> None:
    """AMICI, which is deterministic, gives the numbers of sbmlsim's AMICI.

    Bitwise on a CPU without AVX-512, as the machine of the records; within
    `AMICI_AVX512_RTOL` on one with it, see there.
    """
    require(Engine.AMICI)
    model, _, _ = cases()[case]
    result = run("amici", model, scan_of(case))
    record = record_name("scan", case, "amici", ".nc")
    if _avx512():
        _close_to_record(result, record, tmp_path, AMICI_AVX512_RTOL)
    else:
        _equal_to_record(result, record, tmp_path)


def test_the_records_are_the_ones_of_the_manifest() -> None:
    """Every record is the file its manifest names, byte for byte."""
    manifest = json.loads((RECORDS / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["versions"]["sbmlsim"] == "0.59.0"
    files = {p.name for p in RECORDS.iterdir()} - {"manifest.json"}
    assert files == set(manifest["files"])
    for name, entry in manifest["files"].items():
        data = (RECORDS / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], name

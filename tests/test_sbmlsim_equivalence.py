"""Roadrunner in the package gives the results of roadrunner in sbmlsim 0.59.0.

The executors and the models moved from sbmlsim 0.59.0, the last release
which carries them. Its results of the cases of `tests.equivalence_cases` are
frozen in `tests/data/sbmlsim_0_59`, the versions in its `manifest.json`, and
roadrunner in the package is compared with them: the same plans on the same
libroadrunner give the same numbers to the last bit, on the packaged models
and on a model with events, with changes, events at the changes and a steady
state.

The records are frozen: the script which recorded them needed sbmlsim 0.59.0
and is gone with the dependency on sbmlsim. A record is not written again, a
test which fails is a change of the numbers of the package.
"""

import hashlib
import json

import numpy as np
import pytest

from sbmlsim_compare.runner import simulate
from tests.equivalence_cases import CASES, RECORDS, cases, record_name


@pytest.mark.parametrize("case", CASES)
def test_a_simulation_of_roadrunner_is_the_one_of_sbmlsim(case: str) -> None:
    model, simulation = cases()[case]
    result = simulate("roadrunner", model, simulation)
    with np.load(record_name(case)) as record:
        assert list(result.columns) == record["columns"].tolist()
        np.testing.assert_array_equal(result.values, record["values"], strict=True)


def test_the_records_are_the_ones_of_the_manifest() -> None:
    """Every record is the file its manifest names, byte for byte."""
    manifest = json.loads((RECORDS / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["versions"]["sbmlsim"] == "0.59.0"
    files = {p.name for p in RECORDS.iterdir()} - {"manifest.json"}
    assert files == set(manifest["files"]) == {record_name(c).name for c in CASES}
    for name, entry in manifest["files"].items():
        data = (RECORDS / name).read_bytes()
        assert len(data) == entry["bytes"], name
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], name

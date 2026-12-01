"""The computations of the records of sbmlsim, shared by their recording and their producer.

The recording (`scripts/record_sbmlsim.py`) runs in the environment of sbmlsim
0.59, where sbmlsim-compare is not installed, and loads this file by its path;
the producer (`sbmlsim_compare.records.produce`) imports it. So both compute
the same simulations and the same fit from one definition, and the module
imports nothing but the standard library.
"""

from __future__ import annotations

from typing import Any, Final

#: the fit of the toy credibility package, as `tests/credibility/conftest.py` fits it
CREDIBILITY_FIT: Final[dict[str, Any]] = {
    "project": "tests.credibility_toy:PROJECT",
    "subset": "DECAY",
    "repeats": 1,
    "seed": 1,
    "identifiability": True,
    "profile": {"max_points": 5},
    "fisher": False,
    "report": True,
    "mapping_figures": False,
    "adopt": True,
}

#: the packaged models of sbmlsim by the names of the records: the name of the
#: path in `sbmlsim.resources`, and the simulation of the record of the scales
#: (the one of `scripts/engine_benchmark.py` of sbmlsim, in the steps of the
#: integrator): its end and the changes before the initialization
PACKAGED: Final[dict[str, tuple[str, float, dict[str, float]]]] = {
    "repressilator": ("REPRESSILATOR_SBML", 100.0, {}),
    "demo": ("DEMO_SBML", 100.0, {}),
    "midazolam": ("MIDAZOLAM_SBML", 24 * 60.0, {"PODOSE_mid": 10.0}),
    "hctz": ("HCTZ_SBML", 24 * 60.0, {"PODOSE_hctz": 25.0}),
}

#: the cases of the test model of `tests/simulator/test_scales.py` in the record
#: of the scales, by their keys
DRUG_CASES: Final[dict[str, str]] = {
    "dose": "the dose",
    "dose_and_scan": "the dose and its scan",
    "no_dose": "no dose",
}

#: the description of the simulations of the test model in the record
DRUG_DESCRIPTION: Final = "tests/simulator/test_scales.py: " + ", ".join(
    DRUG_CASES.values()
)

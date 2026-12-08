"""Print the Python engine groups for a trusted corpus dispatch.

The groups are `sbmlsim_compare.plan`, which the slurm harness reads as well,
so the matrix of this workflow and the tasks of a job array are one list. The
dispatch job runs this script with a bare `python3` right after the checkout,
with nothing installed, so the module is loaded from its file and never
through the package, whose `__init__` imports third-party packages.
"""

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

PLAN = Path(__file__).resolve().parents[3] / "src/sbmlsim_compare/plan.py"


def _plan() -> ModuleType:
    """Load the plan of the work units from its file."""
    specification = importlib.util.spec_from_file_location("_plan", PLAN)
    if specification is None or specification.loader is None:
        raise RuntimeError(f"{PLAN} is no module.")
    module = importlib.util.module_from_spec(specification)
    sys.modules["_plan"] = module
    specification.loader.exec_module(module)
    return module


def matrix(scope: str) -> list[dict]:
    """List each measurement job once, splitting the large AMICI corpus."""
    plan = _plan()
    return plan.github_matrix(plan.plan(scope))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", choices=_plan().SCOPES)
    print(json.dumps(matrix(parser.parse_args().scope)))

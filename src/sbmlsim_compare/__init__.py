"""sbmlsim-compare: comparison and benchmarking of SBML simulators.

The engine core (sbmlsim-core) is compared with roadrunner, COPASI, AMICI and
OpenCOR. Every engine runs the plans which sbmlsim-core compiles, so every
engine simulates the same simulation and a difference between two engines
points at their integrators.

`simulate` (`sbmlsim_compare.runner`) is the entry point; it is imported on
first use, so `import sbmlsim_compare` imports no engine. The
import checks the installed libroadrunner against the requirement of the
package, see `sbmlsim_compare.engine.check_roadrunner`.
"""

from typing import Any

from sbmlsim_compare.engine import check_roadrunner

__version__ = "0.1.0a3"

check_roadrunner()

__all__ = ["check_roadrunner", "simulate"]


def __getattr__(name: str) -> Any:
    """Get the entry point `simulate` on first use."""
    if name == "simulate":
        from sbmlsim_compare import runner

        return getattr(runner, name)
    raise AttributeError(f"module 'sbmlsim_compare' has no attribute '{name}'")

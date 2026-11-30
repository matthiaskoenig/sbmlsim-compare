"""sbmlsim-compare: comparison and benchmarking of SBML simulators.

The engines roadrunner, COPASI and AMICI run the plans which sbmlsim (and with
it sbmlsim-core) compiles, so every engine simulates what sbmlsim specifies and
a difference between two engines points at their integrators.

`simulate` and `run` (`sbmlsim_compare.runner`) are the entry points; they are
imported on first use, so `import sbmlsim_compare` imports no engine. The
import checks the installed libroadrunner against the requirement of the
package, see `sbmlsim_compare.engine.check_roadrunner`.
"""

from typing import Any

from sbmlsim_compare.engine import check_roadrunner

__version__ = "0.1.0.dev0"

check_roadrunner()

__all__ = ["check_roadrunner", "run", "simulate"]


def __getattr__(name: str) -> Any:
    """Get the entry points `simulate` and `run` on first use."""
    if name in ("simulate", "run"):
        from sbmlsim_compare import runner

        return getattr(runner, name)
    raise AttributeError(f"module 'sbmlsim_compare' has no attribute '{name}'")

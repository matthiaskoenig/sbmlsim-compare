"""One simulation of a packaged model on every installed engine.

The repressilator is simulated with sbmlsim-core, the reference of the package,
and with roadrunner, COPASI, AMICI and OpenCOR at the tolerances the engines
agree at; an engine whose extra is not installed is skipped. For every engine
the time of one simulation and its agreement with sbmlsim-core are printed,
the largest difference of a column over its bound, which is at most 1 where
the engine agrees (`sbmlsim_compare.measurement.scaled_agreement`).

Run it from the root of the repository:

    python -m examples.engines
"""

from time import perf_counter

from sbmlsim_compare import backends
from sbmlsim_compare.measurement import AGREEMENT_ATOL, scaled_agreement
from sbmlsim_compare.resources import REPRESSILATOR_SBML
from sbmlsim_compare.simulation import Simulation

#: the tolerances of the integrator at which the engines agree
TOLERANCES = {"absolute_tolerance": AGREEMENT_ATOL, "relative_tolerance": 1e-10}


def main() -> None:
    """Simulate the repressilator on every installed engine and print the agreement."""
    simulation = Simulation(end=100, steps=100)
    reference = None
    for engine in backends.ENGINES:
        reason = backends.missing(engine)
        if reason is not None:
            print(f"{engine:<12}skipped: {reason}")
            continue
        simulator = backends.simulator(engine, **TOLERANCES)
        model = simulator.load(REPRESSILATOR_SBML)
        simulator.simulate(model, simulation)
        started = perf_counter()
        result = simulator.simulate(model, simulation)
        seconds = perf_counter() - started
        columns = {c: result[c] for c in result.columns}
        if reference is None:
            reference = columns
        agreement = scaled_agreement(reference, columns, AGREEMENT_ATOL)
        print(
            f"{engine:<12}{seconds * 1e3:8.3f} ms  "
            f"difference / bound {agreement['ratio']:.3g}  "
            f"{'agrees' if agreement['passed'] else 'differs'}"
        )


if __name__ == "__main__":
    main()

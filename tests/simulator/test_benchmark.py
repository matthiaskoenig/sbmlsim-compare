"""The speed of the simulator: `pytest -m benchmark -n 0 -s tests/simulator/test_benchmark.py`.

A benchmark compares times measured in the same process, so it does not
depend on the speed of the machine: it fails when the simulator costs more
than the work it does. The times of 0.8.5 are reported.
"""

import statistics
import time
from collections.abc import Callable

import pytest

from sbmlsim_compare.model.model_roadrunner import RoadrunnerSBMLModel
from sbmlsim_compare.resources import MIDAZOLAM_SBML, REPRESSILATOR_SBML
from sbmlsim_compare.simulation import Simulation
from sbmlsim_compare.simulator import Simulator
from sbmlsim_compare.simulator.executor import execute

pytestmark = pytest.mark.benchmark

#: ms per 0.8.5 `simulate` of the repressilator (end=100, steps=100),
#: measured on the machine of the benchmarks; reported, the time of the
#: machine is not asserted
BASE_SIMULATE_MS = 0.711

#: the most `Simulator.simulate` may cost more than the work of 0.8.5
#: `simulate`, as a fraction of it: the settings of the integrator, which it
#: compares with the ones of roadrunner, and the check of the plan against
#: the model, about 15 to 30 µs per call. Measured 2.0 to 2.5 % for the
#: repressilator and 2.6 to 3.2 % for midazolam, a simulation of 0.7 and
#: 0.9 ms; the limit leaves room for the noise of the machine
SIMULATE_OVERHEAD = 0.05


#: the models of `test_a_simulation`: a model, its selections and a simulation
SIMULATIONS = {
    "repressilator": (
        REPRESSILATOR_SBML,
        ["time", "PX", "PY", "PZ"],
        Simulation(end=100, steps=100),
    ),
    "midazolam": (
        MIDAZOLAM_SBML,
        ["time", "[Cve_mid]", "[Cve_mid1oh]", "Aurine_mid1oh"],
        Simulation(end=24 * 60, steps=100, preinit_changes={"PODOSE_mid": 10.0}),
    ),
}


def _medians(
    functions: dict[str, Callable[[], object]], n: int = 600
) -> dict[str, float]:
    """Get the median time of every function, called in turn.

    The functions are called one after the other, n times, so that a change of
    the load of the machine hits every one of them alike.
    """
    for function in functions.values():
        function()
    times: dict[str, list[float]] = {key: [] for key in functions}
    for _ in range(n):
        for key, function in functions.items():
            start = time.perf_counter()
            function()
            times[key].append(time.perf_counter() - start)
    return {key: statistics.median(values) for key, values in times.items()}


@pytest.mark.parametrize("name", list(SIMULATIONS))
def test_a_simulation(name: str) -> None:
    """`Simulator.simulate` costs little more than the execution of its plan.

    0.8.5 `simulate` compiled the simulation and executed the plan,
    `Simulator.simulate` adds the settings of the integrator, which it sets
    only when they changed, and the check of the plan against the model:
    a simulation costs at most
    `SIMULATE_OVERHEAD` more than the compile and the execution of its plan,
    and a plan at most that more than its execution. The times are measured
    in the same process, the result does not depend on the speed of the
    machine.

    The comparison is against `executor.execute`, the executor of roadrunner,
    so the simulator is the one of roadrunner.
    """
    source, selections, simulation = SIMULATIONS[name]
    model = RoadrunnerSBMLModel(source=source)
    model.set_selections(selections)
    simulator = Simulator("roadrunner")
    plan = simulator.compile(simulator.load(model), simulation)
    selected = model.selections or []
    times = _medians(
        {
            "simulation": lambda: simulator.simulate(model, simulation),
            "0.8.5": lambda: execute(
                simulator.compile(model, simulation), model, selected
            ),
            "plan": lambda: simulator.simulate(model, plan),
            "execute": lambda: execute(plan, model, selected),
        }
    )
    simulation_overhead = times["simulation"] / times["0.8.5"] - 1
    plan_overhead = times["plan"] / times["execute"] - 1
    base = f" (0.8.5: {BASE_SIMULATE_MS:.3f} ms)" if name == "repressilator" else ""
    print(
        f"\nSimulator.simulate of the {name}: {times['simulation'] * 1e3:.3f} ms"
        f"{base}, {simulation_overhead * 100:+.1f} % against compile and execute; "
        f"of its plan {times['plan'] * 1e3:.3f} ms, {plan_overhead * 100:+.1f} % "
        f"against execute ({(times['plan'] - times['execute']) * 1e6:+.0f} µs)"
    )
    assert simulation_overhead <= SIMULATE_OVERHEAD
    assert plan_overhead <= SIMULATE_OVERHEAD

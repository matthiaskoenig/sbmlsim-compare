"""The CPU sets a benchmark slot pins to."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/slurm"))

import cpuset

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).parent / "data/topology-epyc-7713.json"


@pytest.fixture
def topology() -> cpuset.Topology:
    """Get the topology of a node of hu-hpc, recorded from `lscpu -p`."""
    return cpuset.Topology.from_dict(json.loads(DATA.read_text()))


def test_the_fixture_is_a_node_of_two_epyc_7713(topology: cpuset.Topology) -> None:
    assert len(topology.socket_of) == 256
    assert set(topology.socket_of.values()) == {0, 1}
    assert set(topology.node_of.values()) == set(range(8))
    assert topology.siblings_of[0] == (0, 128)


def test_two_slots_of_eight_are_on_different_sockets_and_numa_nodes(
    topology: cpuset.Topology,
) -> None:
    sets = cpuset.slots(range(256), slots=2, cpus_per_slot=8, topology=topology)
    assert [len(one) for one in sets] == [8, 8]
    assert not set(sets[0]) & set(sets[1])
    assert {topology.socket_of[cpu] for cpu in sets[0]} != {
        topology.socket_of[cpu] for cpu in sets[1]
    }
    for one in sets:
        assert len({topology.node_of[cpu] for cpu in one}) == 1


def test_a_slot_never_holds_two_threads_of_one_core(
    topology: cpuset.Topology,
) -> None:
    for one in cpuset.slots(range(256), slots=2, cpus_per_slot=8, topology=topology):
        assert len({min(topology.siblings_of[cpu]) for cpu in one}) == len(one)


def test_four_slots_still_do_not_overlap(topology: cpuset.Topology) -> None:
    sets = cpuset.slots(range(256), slots=4, cpus_per_slot=8, topology=topology)
    assert len({cpu for one in sets for cpu in one}) == 32
    assert len({topology.node_of[one[0]] for one in sets}) == 4


def test_a_node_too_small_for_the_slots_is_refused(
    topology: cpuset.Topology,
) -> None:
    with pytest.raises(ValueError, match="8 CPUs"):
        cpuset.slots(range(8), slots=2, cpus_per_slot=8, topology=topology)


def test_more_slots_than_the_numa_nodes_hold_are_refused(
    topology: cpuset.Topology,
) -> None:
    with pytest.raises(ValueError, match="16 slots"):
        cpuset.slots(range(256), slots=16, cpus_per_slot=16, topology=topology)


def test_the_sets_do_not_depend_on_the_order_of_the_allowed_cpus(
    topology: cpuset.Topology,
) -> None:
    assert cpuset.slots(
        range(256), slots=2, cpus_per_slot=8, topology=topology
    ) == cpuset.slots(
        sorted(range(256), reverse=True), slots=2, cpus_per_slot=8, topology=topology
    )


def test_a_slot_takes_only_the_cpus_of_the_allocation(
    topology: cpuset.Topology,
) -> None:
    # a job of one socket must not pin a CPU of the other
    sets = cpuset.slots(range(64), slots=2, cpus_per_slot=8, topology=topology)
    assert {topology.socket_of[cpu] for one in sets for cpu in one} == {0}


def test_the_topology_is_read_from_the_sysfs_of_the_machine() -> None:
    # the machine which runs the tests, whatever it is
    read = cpuset.read_topology()
    assert read.socket_of
    assert set(read.node_of) == set(read.socket_of)
    for cpu, siblings in read.siblings_of.items():
        assert cpu in siblings


def test_the_command_line_prints_one_set_per_line() -> None:
    printed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/slurm/cpuset.py"),
            "--slots",
            "2",
            "--cpus-per-slot",
            "8",
            "--topology",
            str(DATA),
            "--allowed",
            "0-255",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    lines = printed.stdout.split()
    assert len(lines) == 2
    assert lines[0] == "0,1,2,3,4,5,6,7"
    assert len(lines[1].split(",")) == 8


def test_given_sets_are_checked_for_their_count_size_and_overlap() -> None:
    assert cpuset.check_sets(("0-7", "64-71"), slots=2, cpus_per_slot=8) == ()
    assert cpuset.check_sets(("0-7",), slots=2, cpus_per_slot=8)
    assert cpuset.check_sets(("0-7", "0-7"), slots=2, cpus_per_slot=8)
    assert cpuset.check_sets(("0-3", "64-71"), slots=2, cpus_per_slot=8)
    # the problems name the CPUs they are about, so a profile can be fixed
    problems = cpuset.check_sets(("0-7", "4-11"), slots=2, cpus_per_slot=8)
    assert any("4" in problem for problem in problems)

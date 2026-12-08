"""The CPU sets the slots of a benchmark job pin to.

A benchmark job of the harness holds a whole node and measures several
channels on it at once, one per slot. A slot takes the CPUs of one NUMA node
and never a second thread of a core it already has, and consecutive slots are
placed on different sockets first and different NUMA nodes second, so two
measurements share neither an L3 instance nor a memory controller.

Run it to see the sets of the allocation of the moment:

    python scripts/slurm/cpuset.py --slots 2 --cpus-per-slot 8
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

#: the sysfs of the CPUs of the machine
SYSFS = Path("/sys/devices/system/cpu")


def parse_list(text: str) -> tuple[int, ...]:
    """Read a CPU list of the kernel, e.g. `0-7,128-135`.

    Args:
        text: the list, ranges and single numbers separated by commas.

    Returns:
        The CPUs, in ascending order and without repetition.
    """
    cpus: set[int] = set()
    for part in text.replace("\n", "").split(","):
        if not part:
            continue
        first, dash, last = part.partition("-")
        cpus.update(
            range(int(first), int(last) + 1) if dash else (int(first),),
        )
    return tuple(sorted(cpus))


def format_list(cpus: Iterable[int]) -> str:
    """Write CPUs as the comma separated list `taskset -c` takes."""
    return ",".join(str(cpu) for cpu in cpus)


@dataclass(frozen=True, slots=True)
class Topology:
    """Where the CPUs of a machine sit.

    Attributes:
        socket_of: the socket of every CPU.
        node_of: the NUMA node of every CPU.
        siblings_of: the CPUs of the core of every CPU, itself included.
    """

    socket_of: Mapping[int, int]
    node_of: Mapping[int, int]
    siblings_of: Mapping[int, tuple[int, ...]]

    @classmethod
    def from_dict(cls, recorded: Mapping[str, object]) -> Topology:
        """Read a topology which was recorded as JSON.

        Args:
            recorded: the `socket_of`, `node_of` and `siblings_of` of a machine,
                keyed by the CPU as a string; any other key is ignored, so a
                record may carry a note of where it comes from.

        Returns:
            The topology.
        """

        def numbers(key: str) -> dict[int, int]:
            mapping = recorded[key]
            assert isinstance(mapping, dict)
            return {int(cpu): int(value) for cpu, value in mapping.items()}

        siblings = recorded["siblings_of"]
        assert isinstance(siblings, dict)
        return cls(
            socket_of=numbers("socket_of"),
            node_of=numbers("node_of"),
            siblings_of={
                int(cpu): tuple(int(one) for one in value)
                for cpu, value in siblings.items()
            },
        )

    def to_dict(self) -> dict[str, object]:
        """Write the topology as the JSON a record of it is read from."""
        return {
            "socket_of": {str(cpu): value for cpu, value in self.socket_of.items()},
            "node_of": {str(cpu): value for cpu, value in self.node_of.items()},
            "siblings_of": {
                str(cpu): list(value) for cpu, value in self.siblings_of.items()
            },
        }


def read_topology(root: Path = SYSFS) -> Topology:
    """Read the topology of the machine from its sysfs.

    Args:
        root: the directory of the CPUs, `/sys/devices/system/cpu` of the
            machine without.

    Returns:
        The topology. A CPU whose sysfs names no NUMA node is on the node 0,
        so a machine without NUMA reads as one node.
    """
    socket_of: dict[int, int] = {}
    node_of: dict[int, int] = {}
    siblings_of: dict[int, tuple[int, ...]] = {}
    for directory in sorted(root.glob("cpu[0-9]*")):
        topology = directory / "topology"
        if not topology.is_dir():
            continue
        cpu = int(directory.name.removeprefix("cpu"))
        package = topology / "physical_package_id"
        socket_of[cpu] = int(package.read_text()) if package.is_file() else 0
        nodes = sorted(directory.glob("node[0-9]*"))
        node_of[cpu] = int(nodes[0].name.removeprefix("node")) if nodes else 0
        siblings = topology / "thread_siblings_list"
        siblings_of[cpu] = (
            parse_list(siblings.read_text()) if siblings.is_file() else (cpu,)
        )
    return Topology(socket_of=socket_of, node_of=node_of, siblings_of=siblings_of)


def _node_order(nodes: Sequence[int], topology: Topology) -> list[int]:
    """Order the NUMA nodes so that consecutive slots differ in their socket.

    Args:
        nodes: the NUMA nodes which can give a slot, ascending.
        topology: the topology of the machine.

    Returns:
        The nodes, taken from the sockets in turn: the first node of the first
        socket, the first of the second, the second of the first, and so on.
    """
    by_socket: dict[int, list[int]] = {}
    for node in nodes:
        socket = min(
            (
                topology.socket_of[cpu]
                for cpu, one in topology.node_of.items()
                if one == node
            ),
            default=0,
        )
        by_socket.setdefault(socket, []).append(node)
    ordered: list[int] = []
    sockets = sorted(by_socket)
    for index in range(max(len(by_socket[socket]) for socket in sockets)):
        for socket in sockets:
            if index < len(by_socket[socket]):
                ordered.append(by_socket[socket][index])
    return ordered


def slots(
    allowed: Iterable[int], *, slots: int, cpus_per_slot: int, topology: Topology
) -> list[list[int]]:
    """Get the CPU set of every slot of a benchmark job.

    Args:
        allowed: the CPUs of the allocation, in any order.
        slots: the measurements which run at once.
        cpus_per_slot: the CPUs one measurement pins to.
        topology: the topology of the machine.

    Returns:
        One ascending set of `cpus_per_slot` CPUs per slot, the sets disjoint,
        each within one NUMA node and holding one thread of a core at most.

    Raises:
        ValueError: the allocation has too few CPUs, or its NUMA nodes cannot
            give every slot a whole set of its own.
    """
    cpus = sorted(set(allowed))
    if slots < 1 or cpus_per_slot < 1:
        raise ValueError(
            f"{slots} slots of {cpus_per_slot} CPUs is no benchmark; "
            "both must be positive."
        )
    if len(cpus) < slots * cpus_per_slot:
        raise ValueError(
            f"The allocation has {len(cpus)} CPUs, and {slots} slots of "
            f"{cpus_per_slot} need {slots * cpus_per_slot}."
        )
    # one thread of a core at most, so two slots never share an execution unit
    primary = [cpu for cpu in cpus if cpu == min(topology.siblings_of.get(cpu, (cpu,)))]
    by_node: dict[int, list[int]] = {}
    for cpu in primary:
        by_node.setdefault(topology.node_of.get(cpu, 0), []).append(cpu)
    usable = sorted(node for node, its in by_node.items() if len(its) >= cpus_per_slot)
    if len(usable) < slots:
        raise ValueError(
            f"{slots} slots of {cpus_per_slot} CPUs need {slots} NUMA nodes of "
            f"the allocation with that many cores, and it has {len(usable)}: "
            f"{len(primary)} cores over the nodes "
            f"{format_list(sorted(by_node))}."
        )
    return [
        by_node[node][:cpus_per_slot] for node in _node_order(usable, topology)[:slots]
    ]


def check_sets(
    sets: Sequence[str], *, slots: int, cpus_per_slot: int
) -> tuple[str, ...]:
    """Check the CPU sets a site states by hand.

    They are used as they are, so they get the guarantees `slots` gives the
    derived ones: one set per slot, every set of the stated size, and no CPU in
    two of them, since two slots on one CPU contend and every timing of the run
    would be wrong without a warning.

    Args:
        sets: the CPU sets, each a list such as `0-7` or `0,2,4`.
        slots: the slots of the node, one measurement each.
        cpus_per_slot: the CPUs one measurement pins to.

    Returns:
        One sentence per problem, empty for sets which may be used.
    """
    problems: list[str] = []
    if len(sets) != slots:
        problems.append(f"{len(sets)} sets for {slots} slots")
    seen: dict[int, int] = {}
    for index, text in enumerate(sets):
        try:
            cpus = parse_list(text)
        except ValueError as error:
            problems.append(f"the set {index + 1} is no list of CPUs: {error}")
            continue
        if len(cpus) != cpus_per_slot:
            problems.append(
                f"the set {index + 1} ({text}) has {len(cpus)} CPUs,"
                f" not the {cpus_per_slot} of a slot"
            )
        for cpu in cpus:
            if cpu in seen:
                problems.append(
                    f"the CPU {cpu} is in the sets {seen[cpu] + 1} and {index + 1},"
                    " so the two slots would contend on it"
                )
            else:
                seen[cpu] = index
    return tuple(problems)


def main(argv: Sequence[str] | None = None) -> int:
    """Print the CPU set of every slot, one per line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slots", type=int, default=2)
    parser.add_argument("--cpus-per-slot", type=int, default=8)
    parser.add_argument(
        "--allowed",
        help="the CPUs of the allocation, e.g. 0-255; the affinity of this process without",
    )
    parser.add_argument(
        "--topology",
        type=Path,
        help="a recorded topology; the sysfs of the machine without",
    )
    parser.add_argument(
        "--check",
        help="check these CPU sets, as `0-7;64-71`, instead of deriving them",
    )
    arguments = parser.parse_args(argv)
    if arguments.check is not None:
        problems = check_sets(
            [text for text in arguments.check.split(";") if text],
            slots=arguments.slots,
            cpus_per_slot=arguments.cpus_per_slot,
        )
        for problem in problems:
            print(problem, file=sys.stderr)
        return 2 if problems else 0
    topology = (
        Topology.from_dict(json.loads(arguments.topology.read_text()))
        if arguments.topology
        else read_topology()
    )
    allowed = (
        parse_list(arguments.allowed)
        if arguments.allowed
        else tuple(sorted(os.sched_getaffinity(0)))
    )
    try:
        chosen = slots(
            allowed,
            slots=arguments.slots,
            cpus_per_slot=arguments.cpus_per_slot,
            topology=topology,
        )
    except ValueError as error:
        print(f"cpuset.py: {error}", file=sys.stderr)
        return 2
    for one in chosen:
        print(format_list(one))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

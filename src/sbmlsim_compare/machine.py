"""The machine of the speed benchmarks: its CPUs, how busy they are, and waiting for it to be quiet.

The benchmarks run on a fixed machine which other work shares (`docs/benchmarks.md`, The run):
the run is pinned to a set of CPUs (`taskset`), and before it measures it waits until those
CPUs and their hardware siblings are idle and the load of the machine is low (`wait_quiet`),
since a sibling which runs other work halves the speed of its core and a busy machine takes
the bandwidth of the memory and the boost of the clocks. The load is the number of CPUs the
machine keeps busy, on average over the window the busy share is measured in (`busy_cpus`):
the load average without the tasks which wait uninterruptibly, which take no CPU, no memory
bandwidth and no clock. The node hpc-cms01-018 of hu-hpc held a load average of 136 for six
hours with every CPU idle, which kept the run of 2026-12-13 from measuring anything.

Without root no CPU can be reserved, so the wait is the best the run can do; the conditions it
measured with (`conditions`) are written beside the measurements, and every measurement records
the CPUs its process could run on and the load average when it started
(`environment.machine.affinity` and `load`).

```bash
# wait at most six hours for CPUs 120 to 127 to be quiet, then write the conditions
python -m sbmlsim_compare.machine wait --cpus 120-127 --max-load 32 --timeout 21600 --out conditions.json
python -m sbmlsim_compare.machine conditions --cpus 120-127
```

The exit code of `wait` is 0 when the machine became quiet and 75 (`EX_TEMPFAIL`) when it did not
within the time, so a run fails visibly instead of measuring a busy machine.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

#: the exit code of a wait which timed out, `EX_TEMPFAIL` of sysexits
TIMED_OUT: Final = 75

#: the share of the time the pinned CPUs and their siblings may be busy for the machine to be quiet
MAX_BUSY: Final = 0.05

#: the seconds over which the busy share is measured
WINDOW: Final = 30.0

#: the seconds between two looks at a machine which is not quiet
PAUSE: Final = 60.0


def parse_cpus(text: str) -> list[int]:
    """Get the CPUs of a list in the format of the kernel and of `taskset -c`, e.g. `0-3,8,10-11`.

    Raises:
        ValueError: for a list which is not one.
    """
    cpus: set[int] = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        low, _, high = part.partition("-")
        first, last = int(low), int(high or low)
        if first < 0 or last < first:
            raise ValueError(f"Not a list of CPUs: {text!r}")
        cpus.update(range(first, last + 1))
    if not cpus:
        raise ValueError(f"Not a list of CPUs: {text!r}")
    return sorted(cpus)


def format_cpus(cpus: Iterable[int]) -> str:
    """Get CPUs as a list in the format of the kernel, consecutive CPUs as a range."""
    ordered = sorted(set(cpus))
    parts: list[str] = []
    start = previous = None
    for cpu in ordered:
        if previous is not None and cpu == previous + 1:
            previous = cpu
            continue
        if start is not None:
            parts.append(str(start) if start == previous else f"{start}-{previous}")
        start = previous = cpu
    if start is not None:
        parts.append(str(start) if start == previous else f"{start}-{previous}")
    return ",".join(parts)


def siblings(
    cpus: Sequence[int], root: Path = Path("/sys/devices/system/cpu")
) -> list[int]:
    """Get the CPUs with their hardware siblings, the threads of the same cores (`thread_siblings_list`)."""
    found = set(cpus)
    for cpu in cpus:
        listed = root / f"cpu{cpu}" / "topology" / "thread_siblings_list"
        try:
            found.update(parse_cpus(listed.read_text(encoding="utf-8")))
        except OSError, ValueError:
            continue
    return sorted(found)


def cpu_times(text: str) -> dict[int, tuple[int, int]]:
    """Get the busy and the total time of every CPU of the text of `/proc/stat`, in ticks.

    The idle time is `idle` and `iowait`; `guest` is counted in `user` already.
    """
    result = {}
    for line in text.splitlines():
        name, *fields = line.split()
        if not name.startswith("cpu") or name == "cpu":
            continue
        values = [int(v) for v in fields[:8]]
        total = sum(values)
        idle = values[3] + values[4]
        result[int(name[3:])] = (total - idle, total)
    return result


def busy_share(
    before: Mapping[int, tuple[int, int]],
    after: Mapping[int, tuple[int, int]],
    cpus: Sequence[int],
) -> float:
    """Get the share of the time CPUs were busy between two readings of `cpu_times`."""
    busy = total = 0
    for cpu in cpus:
        if cpu not in before or cpu not in after:
            continue
        busy += after[cpu][0] - before[cpu][0]
        total += after[cpu][1] - before[cpu][1]
    return busy / total if total > 0 else 0.0


def busy_cpus(
    before: Mapping[int, tuple[int, int]], after: Mapping[int, tuple[int, int]]
) -> float:
    """Get the number of CPUs of the machine busy on average between two readings of `cpu_times`.

    The load of the machine: the load average counts the tasks which wait
    uninterruptibly as well, e.g. on a file system, which take no CPU.
    """
    every = sorted(set(before) & set(after))
    return busy_share(before, after, every) * len(every)


def _read_stat() -> dict[int, tuple[int, int]]:
    return cpu_times(Path("/proc/stat").read_text(encoding="utf-8"))


def measure(cpus: Sequence[int], window: float = WINDOW) -> Look:
    """Look at the machine over a window of seconds: how busy CPUs are and its load."""
    before = _read_stat()
    time.sleep(window)
    after = _read_stat()
    return Look(busy_share(before, after, cpus), busy_cpus(before, after))


@dataclass(frozen=True)
class Look:
    """One look at the machine.

    Attributes:
        busy: the share of the time the pinned CPUs and their siblings were busy.
        load: the CPUs of the machine busy on average over the window,
            see `busy_cpus`.
    """

    busy: float
    load: float

    def quiet(self, max_busy: float, max_load: float) -> bool:
        """Get whether the machine is quiet enough to measure."""
        return self.busy <= max_busy and self.load <= max_load


def wait_quiet(
    cpus: Sequence[int],
    *,
    max_busy: float = MAX_BUSY,
    max_load: float,
    timeout: float,
    look: Callable[[], Look],
    pause: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    log: Callable[[str], None] = lambda text: print(text, file=sys.stderr, flush=True),
) -> tuple[bool, list[Look]]:
    """Wait until the machine is quiet, at most `timeout` seconds.

    Args:
        cpus: the pinned CPUs with their siblings.
        max_busy: the largest busy share of the CPUs.
        max_load: the largest load, the CPUs of the machine busy on average.
        timeout: the seconds to wait at most.
        look: takes one look at the machine.
        pause: sleeps between two looks.
        clock: the clock the timeout is measured with.
        log: reports every look which is not quiet.

    Returns:
        Whether the machine became quiet, and every look.
    """
    start = clock()
    looks: list[Look] = []
    while True:
        seen = look()
        looks.append(seen)
        if seen.quiet(max_busy, max_load):
            return True, looks
        log(
            f"not quiet: CPUs {format_cpus(cpus)} {seen.busy:.1%} busy (at most "
            f"{max_busy:.0%}), load {seen.load:.1f} (at most {max_load:g})"
        )
        if clock() - start >= timeout:
            return False, looks
        pause(PAUSE)


def governor(cpu: int, root: Path = Path("/sys/devices/system/cpu")) -> str | None:
    """Get the frequency governor of a CPU, `None` without one."""
    try:
        return (
            (root / f"cpu{cpu}" / "cpufreq" / "scaling_governor")
            .read_text(encoding="utf-8")
            .strip()
        )
    except OSError:
        return None


def conditions(cpus: Sequence[int], looks: Sequence[Look] = ()) -> dict[str, Any]:
    """Get the conditions of a measurement: the pinned CPUs, their siblings, the load and the looks."""
    load = os.getloadavg()
    return {
        "time": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "cpus": format_cpus(cpus),
        "siblings": format_cpus(siblings(cpus)),
        "governor": governor(cpus[0]) if cpus else None,
        "load": [round(v, 2) for v in load],
        "cpu_count": os.cpu_count(),
        "looks": [{"busy": round(x.busy, 4), "load": round(x.load, 2)} for x in looks],
    }


def wait(
    cpus: Sequence[int],
    *,
    max_load: float,
    timeout: float,
    max_busy: float = MAX_BUSY,
    window: float = WINDOW,
) -> dict[str, Any]:
    """Wait until pinned CPUs, their siblings and the machine are quiet, and get the conditions.

    Args:
        cpus: the pinned CPUs, whose siblings are watched with them.
        max_load: the largest load, the CPUs of the machine busy on average.
        timeout: the seconds to wait at most.
        max_busy: the largest busy share of the CPUs and their siblings.
        window: the seconds over which a look measures the busy share.

    Returns:
        The conditions (`conditions`) with every look and `quiet`, whether
        the machine became quiet within the time.
    """
    watched = siblings(cpus)
    quiet, looks = wait_quiet(
        watched,
        max_busy=max_busy,
        max_load=max_load,
        timeout=timeout,
        look=lambda: measure(watched, window),
    )
    return {**conditions(cpus, looks), "quiet": quiet}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m sbmlsim_compare.machine",
        description="The machine of the speed benchmarks: wait for it to be quiet.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("wait", "conditions"):
        command = commands.add_parser(name)
        command.add_argument(
            "--cpus", required=True, help="the pinned CPUs, e.g. 120-127"
        )
        command.add_argument(
            "--out", type=Path, help="write the conditions into a file"
        )
        if name == "wait":
            command.add_argument("--max-load", type=float, required=True)
            command.add_argument("--max-busy", type=float, default=MAX_BUSY)
            command.add_argument("--timeout", type=float, default=6 * 3600)
            command.add_argument("--window", type=float, default=WINDOW)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line."""
    arguments = _parser().parse_args(argv)
    cpus = parse_cpus(arguments.cpus)
    if arguments.command == "wait":
        found = wait(
            cpus,
            max_load=arguments.max_load,
            timeout=arguments.timeout,
            max_busy=arguments.max_busy,
            window=arguments.window,
        )
    else:
        found = {**conditions(cpus), "quiet": True}
    quiet = found["quiet"]
    text = json.dumps(found, indent=1) + "\n"
    if arguments.out:
        arguments.out.parent.mkdir(parents=True, exist_ok=True)
        arguments.out.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if quiet else TIMED_OUT


if __name__ == "__main__":
    raise SystemExit(main())

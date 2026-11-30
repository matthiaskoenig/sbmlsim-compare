"""The run of the tests of a package with the plugin `recording.capture` and its record.

`run_suite` runs pytest in the environment of the calling script (the
interpreter of the package) in the checkout of the package with the plugin,
merges the captures of the workers and returns the record of the tests: every
test which compared a value or called libroadrunner with its outcome, its calls
of roadrunner and the values it compared, and the ids of the other tests.
`check_suite` compares the record of a run again with a stored one: every value
the same double.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from recording.common import differences, read_json

#: the directory of the package `recording`, which pytest imports the plugin from
SCRIPTS = Path(__file__).resolve().parents[1]


def run_suite(
    repository: Path,
    arguments: Sequence[str],
    *,
    workers: int,
    environment: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Run the tests of a package with the capture and get their record.

    Args:
        repository: the checkout of the package, the working directory of pytest.
        arguments: the arguments of pytest after the plugin, e.g. the paths and
            the markers.
        workers: the processes of pytest-xdist.
        environment: variables set for the run.

    Returns:
        The record: the command, the exit code of pytest, the number of the
        tests, every test which compared a value or called roadrunner, and
        the ids of the others.
    """
    with tempfile.TemporaryDirectory(prefix="recording-") as tmp:
        out = Path(tmp)
        command = [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "recording.capture",
            "-p",
            "no:cacheprovider",
            "-n",
            str(workers),
            "-q",
            "--no-header",
            "-p",
            "no:randomly",
            *arguments,
        ]
        env = {
            **os.environ,
            **(environment or {}),
            "PYTHONPATH": os.pathsep.join(
                [str(SCRIPTS), *filter(None, [os.environ.get("PYTHONPATH")])]
            ),
            "RECORDING_TESTS": str((repository / "tests").resolve()),
            "RECORDING_OUT": str(out),
            # the iteration order of the sets of the tests, so the order of
            # their comparisons and of their sums is the same in every run
            "PYTHONHASHSEED": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        completed = subprocess.run(command, cwd=repository, env=env, check=False)
        tests: dict[str, Any] = {}
        without: list[str] = []
        for path in sorted(out.glob("capture-*.json")):
            capture = read_json(path)
            tests.update(capture["tests"])
            without.extend(capture["without"])
    shown = [
        "python" if k == 0 else a.replace(str(SCRIPTS), "<scripts>")
        for k, a in enumerate(command)
    ]
    return {
        "command": shlex.join(shown),
        "exit_code": completed.returncode,
        "count": len(tests) + len(without),
        "tests": dict(sorted(tests.items())),
        "without": sorted(without),
    }


def check_suite(record: Mapping[str, Any], run: Mapping[str, Any]) -> list[str]:
    """Compare a run of the tests again with their record.

    Only the tests the run again ran are compared, so a check of a selection
    of the tests (`--select` of a script) compares that selection. The calls
    of roadrunner are not compared: which test of a process calls roadrunner
    first depends on the order of the tests in the workers.

    Args:
        record: the stored record of `run_suite`.
        run: the record of the run again.

    Returns:
        A line per test whose outcome or values differ, or which compared
        values in one run only.
    """
    ran = set(run["tests"]) | set(run["without"])
    if not ran:
        return ["no test ran again"]
    stored = {k: v for k, v in record["tests"].items() if k in ran}
    again = run["tests"]
    problems: list[str] = []
    for nodeid in sorted(set(stored) | set(again)):
        a = stored.get(nodeid, {"outcome": None, "records": []})
        b = again.get(nodeid, {"outcome": None, "records": []})
        if a["outcome"] and b["outcome"] and a["outcome"] != b["outcome"]:
            problems.append(f"{nodeid}: outcome {a['outcome']} != {b['outcome']}")
        found = differences(a["records"], b["records"], where="records", limit=5)
        problems.extend(f"{nodeid}: {line}" for line in found)
    return problems


def suite_summary(record: Mapping[str, Any]) -> dict[str, int]:
    """Get the counts of a record of the tests."""
    tests = record["tests"].values()
    return {
        "tests": record["count"],
        "kept": len(record["tests"]),
        "on_roadrunner": sum(1 for t in tests if t["roadrunner"]),
        "values": sum(len(t["records"]) for t in tests),
        "failed": sum(1 for t in tests if t["outcome"] == "failed"),
    }


#: the most bytes of the JSON of a piece of a record of the tests (a quarter
#: to a sixth of it once compressed)
PIECE_BYTES = 4_000_000


def split_suite(record: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Cut a record of the tests into pieces by the directories of the tests.

    The tests of a file stay together; the files of a directory below
    `tests` (`root` for the files of `tests` itself) are one piece, or
    several (`<directory>-<k>`) when their JSON exceeds `PIECE_BYTES`.

    Args:
        record: the record of `run_suite`.

    Returns:
        The pieces by their key, each a record of its tests.
    """
    files: dict[str, dict[str, Any]] = {}
    for nodeid, test in record["tests"].items():
        files.setdefault(_file_of(nodeid), {"tests": {}, "without": []})
        files[_file_of(nodeid)]["tests"][nodeid] = test
    for nodeid in record["without"]:
        files.setdefault(_file_of(nodeid), {"tests": {}, "without": []})
        files[_file_of(nodeid)]["without"].append(nodeid)
    groups: dict[str, list[str]] = {}
    for file in sorted(files):
        parts = file.split("/")
        groups.setdefault(parts[1] if len(parts) > 2 else "root", []).append(file)
    pieces: dict[str, dict[str, Any]] = {}
    for group, names in groups.items():
        chunks: list[list[str]] = [[]]
        size = 0
        for name in names:
            n = len(json.dumps(files[name]["tests"]))
            if chunks[-1] and size + n > PIECE_BYTES:
                chunks.append([])
                size = 0
            chunks[-1].append(name)
            size += n
        for k, chunk in enumerate(chunks):
            key = group if len(chunks) == 1 else f"{group}-{k + 1}"
            tests = {i: t for name in chunk for i, t in files[name]["tests"].items()}
            without = sorted(i for name in chunk for i in files[name]["without"])
            pieces[key] = {
                "command": record["command"],
                "exit_code": record["exit_code"],
                "count": len(tests) + len(without),
                "tests": dict(sorted(tests.items())),
                "without": without,
            }
    return pieces


def merge_suite(pieces: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Join the pieces of `split_suite` into the record of the tests."""
    tests: dict[str, Any] = {}
    without: list[str] = []
    for piece in pieces:
        tests.update(piece["tests"])
        without.extend(piece["without"])
    return {
        "command": pieces[0]["command"],
        "exit_code": pieces[0]["exit_code"],
        "count": len(tests) + len(without),
        "tests": dict(sorted(tests.items())),
        "without": sorted(without),
    }


def _file_of(nodeid: str) -> str:
    """Get the file of a test from its id."""
    return nodeid.split("::", 1)[0]

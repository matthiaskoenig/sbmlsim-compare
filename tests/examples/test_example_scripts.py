"""Run the example scripts.

Every example is run as a module in a temporary working directory, so a file
it would write does not end up in the repository. An example which breaks
fails the test suite. `examples.engines` simulates with every installed
engine and skips an engine whose extra is not installed.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

#: the root of the repository, `python -m examples.<module>` is run from here
REPO_DIR = Path(__file__).parent.parent.parent

#: the examples, run as modules
SCRIPTS = ["examples.engines"]

#: seconds an example may take, one which hangs fails its test
TIMEOUT = 900


def run_example(module: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run an example as a module in `cwd`."""
    env = dict(os.environ, PYTHONPATH=str(REPO_DIR), PYTHONUTF8="1", COLUMNS="400")
    result = subprocess.run(
        [sys.executable, "-m", module],
        cwd=cwd,
        env=env,
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=TIMEOUT,
    )
    assert result.returncode == 0, result.stderr
    return result


@pytest.mark.parametrize("module", SCRIPTS)
def test_example_script(module: str, tmp_path: Path) -> None:
    """Every example runs without an error."""
    run_example(module, tmp_path)


def test_every_engine_of_the_example_agrees_with_the_core(tmp_path: Path) -> None:
    """The engines which ran agree with sbmlsim-core, the first row."""
    lines = run_example("examples.engines", tmp_path).stdout.splitlines()
    ran = [line for line in lines if "skipped" not in line]
    assert ran and ran[0].startswith("core")
    assert all(line.endswith("agrees") for line in ran), lines

"""Run the example scripts.

Every example is run as a module in a temporary working directory, so the
files it writes do not end up in the repository. An example which breaks
fails the test suite.

`examples.comparison.icg_amici_simulation` needs the extra `amici`, which
`dev` does not install, and is skipped without it;
`examples.comparison.example_comparison` compares roadrunner with COPASI, the
extra `copasi`, and with AMICI when the extra `amici` is installed.
"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

#: the root of the repository, `python -m examples.<module>` is run from here
REPO_DIR = Path(__file__).parent.parent.parent

#: the examples, run as modules
SCRIPTS = [
    "examples.comparison.diff_example",
    "examples.comparison.example_comparison",
    "examples.comparison.icg_amici_simulation",
]

#: the examples which take ten seconds and more, deselected with `--skip-slow`
SLOW = {"examples.comparison.icg_amici_simulation"}

#: seconds an example may take, one which hangs, e.g. on a pool, fails its test
TIMEOUT = 900

#: the extra an example needs, by the module it is skipped without
EXTRAS = {
    "examples.comparison.example_comparison": ("COPASI", "copasi"),
    "examples.comparison.icg_amici_simulation": ("amici", "amici"),
}


def run_example(module: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run an example as a module in `cwd`."""
    # COPASI is not imported here, which would set the locale of the test
    # process, see `sbmlsim_compare.engine.import_copasi`
    if module in EXTRAS:
        name, extra = EXTRAS[module]
        if importlib.util.find_spec(name) is None:
            pytest.skip(f"the extra `{extra}` is not installed")
    # the output of rich is utf-8 on every platform, the locale of windows is not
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


@pytest.mark.parametrize(
    "module",
    [
        pytest.param(module, marks=pytest.mark.slow) if module in SLOW else module
        for module in SCRIPTS
    ],
)
def test_example_script(module: str, tmp_path: Path) -> None:
    """Every example runs without an error and writes into the working directory."""
    run_example(module, tmp_path)

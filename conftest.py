"""Test session configuration.

- **the examples and scripts are importable.** They are not part of the
  package, they live in `examples/` and `scripts/` at the root of the
  repository; pytest puts the directory of this file on `sys.path`.
- **`--skip-slow` deselects the tests marked `slow`.** They run by default,
  locally and in the scheduled runs; the runs of pull requests pass the
  option, so the long end-to-end runs do not pay for every push.
"""

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add `--skip-slow`, which the runs of pull requests pass."""
    parser.addoption(
        "--skip-slow",
        action="store_true",
        default=False,
        help="deselect the tests marked `slow`, which run by default",
    )


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Deselect the tests marked `slow` with `--skip-slow`."""
    if not config.getoption("--skip-slow"):
        return
    slow = [item for item in items if item.get_closest_marker("slow")]
    if slow:
        config.hook.pytest_deselected(items=slow)
        items[:] = [item for item in items if not item.get_closest_marker("slow")]

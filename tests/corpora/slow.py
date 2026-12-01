"""A model runner for the tests of the time limit of a pooled corpus run, which the workers import."""

import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any


def run(item: str, engines: Sequence[str], root: Path) -> list[dict[str, Any]]:
    """Answer at once, sleep for a `slow` model, 2 s for a `wait*` one and end the worker for a `crash` model."""
    if item == "slow":
        time.sleep(60)
    if item.startswith("wait"):
        time.sleep(2)
    if item == "crash":
        import os

        os._exit(1)
    return [{"model": item, "engine": engine} for engine in engines]

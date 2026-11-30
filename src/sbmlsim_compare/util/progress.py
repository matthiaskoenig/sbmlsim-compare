"""The progress bar of a scan of the engines of the package.

A scan of more than one point which is asked for its progress shows a bar of
its points on the console (`rich`), unless a bar is shown already, so a scan
inside a scan shows one bar.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar

from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    TaskID,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)

#: whether a bar is shown in the context
_SHOWN: ContextVar[bool] = ContextVar("sbmlsim_compare_progress", default=False)


class ScanProgress:
    """The progress of the points of a scan, shown as a bar or not at all."""

    def __init__(self, progress: Progress | None, task: TaskID | None) -> None:
        """Initialize the progress of a scan.

        Args:
            progress: the bar, `None` for a scan which shows none.
            task: the task of the scan in the bar.
        """
        self._progress = progress
        self._task = task

    def advance(self, steps: int = 1) -> None:
        """Count points of the scan as done."""
        if self._progress is not None and self._task is not None:
            self._progress.advance(self._task, steps)


@contextmanager
def scan_progress(total: int, workers: int, show: bool) -> Generator[ScanProgress]:
    """Show the progress of a scan.

    Args:
        total: the points of the scan.
        workers: the workers which run it, in the description of the bar.
        show: whether a bar is shown; nothing is shown inside another bar.

    Yields:
        The progress of the scan.
    """
    if not show or _SHOWN.get():
        yield ScanProgress(None, None)
        return
    token = _SHOWN.set(True)
    try:
        with Progress(
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            TimeElapsedColumn(),
            TimeRemainingColumn(),
            transient=True,
        ) as progress:
            task = progress.add_task(f"scan ({workers} workers)", total=total)
            yield ScanProgress(progress, task)
    finally:
        _SHOWN.reset(token)

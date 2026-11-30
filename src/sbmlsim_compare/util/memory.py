"""Give the memory which the C allocator holds free back to the system.

glibc keeps memory which a program freed in its heap for later allocations
and returns it to the system only from the top of the heap. The compilation of
a model by LLVM makes many small allocations which it frees again, about 0.9 GB
for a large model, so `release_freed_memory` returns it (`malloc_trim`) after
a model of roadrunner was compiled. Its cost grows with the free memory of the
heap, from microseconds for a heap without freed memory to about 0.3 s for
10 GB of freed small allocations.
"""

import ctypes
import functools
import sys
from collections.abc import Callable

__all__ = ["release_freed_memory"]


def release_freed_memory() -> None:
    """Return the memory which the C allocator holds free to the system.

    Nothing happens on a platform without glibc (macOS, windows, musl).
    """
    trim = _malloc_trim()
    if trim is not None:
        trim(0)


@functools.cache
def _malloc_trim() -> Callable[[int], int] | None:
    """Get `malloc_trim` of glibc, `None` without it."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        return ctypes.CDLL(None).malloc_trim
    except OSError, AttributeError:
        return None

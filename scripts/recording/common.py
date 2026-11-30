"""The encoding of the values of a record, the versions and the comparison with a run again.

A record is JSON (`.json`, or `.json.gz` for a large one), its numbers the
doubles of the run written by `repr`, so a record read back is the run to the
bit; `NaN` and the infinities are the tokens of python's `json`
(`NaN`, `Infinity`), which `json.load` reads. An array is
`{"__ndarray__": nested lists, "dtype": ...}`; an array of more than
`ARRAY_LIMIT` elements keeps its shape, dtype, the SHA-256 of its bytes, its
extremes and every `stride`-th element (`"__summary__"`), since a test which
compares a large array compares it with one tolerance and the extremes and the
samples are what a comparison after the switch needs.
"""

from __future__ import annotations

import gzip
import hashlib
import importlib.metadata
import json
import math
import platform
import subprocess
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import numpy as np

#: the largest array kept element by element
ARRAY_LIMIT = 20_000

#: the elements kept of a larger array
SUMMARY_SAMPLES = 200

#: the longest text kept of a value which is no number
TEXT_LIMIT = 300


def encode(value: Any) -> Any:
    """Get a value as JSON data, the numbers as doubles of the run.

    Args:
        value: a number, an array, a quantity of pint, a pandas or xarray
            object, a mapping, a sequence or anything else, which is kept as
            its `repr`.

    Returns:
        The JSON data.
    """
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value[:TEXT_LIMIT]
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, int | np.integer):
        return int(value)
    if isinstance(value, float | np.floating):
        return float(value)
    if hasattr(value, "magnitude") and hasattr(value, "units"):
        return {"magnitude": encode(value.magnitude), "unit": str(value.units)}
    if isinstance(value, np.ndarray):
        return _array(value)
    if hasattr(value, "to_numpy") and callable(value.to_numpy):
        try:
            return _array(np.asarray(value.to_numpy()))
        except TypeError, ValueError:
            return {"__repr__": repr(value)[:TEXT_LIMIT]}
    if hasattr(value, "values") and type(value).__name__ == "DataArray":
        return _array(np.asarray(value.values))
    if isinstance(value, Mapping):
        return {str(k): encode(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        items = sorted(value, key=repr) if isinstance(value, set | frozenset) else value
        return [encode(v) for v in items]
    if isinstance(value, Path):
        return str(value)
    return {"__repr__": repr(value)[:TEXT_LIMIT]}


def _array(array: np.ndarray) -> dict[str, Any]:
    """Get an array as JSON data, see the module."""
    if array.dtype.kind not in "biufc":
        return {"__ndarray__": encode(array.tolist()), "dtype": str(array.dtype)}
    if array.dtype.kind == "c":
        return {"__repr__": repr(array)[:TEXT_LIMIT]}
    if array.size <= ARRAY_LIMIT:
        return {"__ndarray__": array.tolist(), "dtype": str(array.dtype)}
    flat = np.ascontiguousarray(array).ravel()
    stride = max(1, flat.size // SUMMARY_SAMPLES)
    finite = flat[np.isfinite(flat)] if flat.dtype.kind == "f" else flat
    return {
        "__summary__": {
            "shape": list(array.shape),
            "dtype": str(array.dtype),
            "sha256": hashlib.sha256(flat.tobytes()).hexdigest(),
            "min": float(finite.min()) if finite.size else math.nan,
            "max": float(finite.max()) if finite.size else math.nan,
            "stride": stride,
            "samples": flat[::stride].tolist(),
        }
    }


def write_json(path: Path, data: Any) -> Path:
    """Write a record, gzip compressed for a name which ends in `.gz`.

    The compressed file has no time stamp, so the same record is the same
    bytes.

    Args:
        path: the file.
        data: the JSON data.

    Returns:
        The file.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    if path.suffix == ".gz":
        with (
            path.open("wb") as raw,
            gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as f,
        ):
            f.write(text.encode("utf-8"))
    else:
        path.write_text(text, encoding="utf-8")
    return path


def read_json(path: Path) -> Any:
    """Read a record written by `write_json`."""
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    return json.loads(path.read_text(encoding="utf-8"))


def versions(packages: Iterable[str]) -> dict[str, str]:
    """Get the versions of the packages, python and the platform.

    Args:
        packages: the distributions.

    Returns:
        The versions by name, `missing` for a distribution which is not
        installed.
    """
    found: dict[str, str] = {}
    for name in packages:
        try:
            found[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            found[name] = "missing"
    found["python"] = sys.version.split()[0]
    found["platform"] = platform.platform()
    return found


def git_revision(path: Path) -> str:
    """Get the commit of a checkout, with `-dirty` for uncommitted changes."""
    commit = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    status = subprocess.run(
        ["git", "-C", str(path), "status", "--porcelain", "--untracked-files=no"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    return f"{commit}-dirty" if status else commit


def same(a: Any, b: Any) -> bool:
    """Whether two numbers are the same double, `NaN` the same as `NaN`."""
    if isinstance(a, float) or isinstance(b, float):
        if not isinstance(a, int | float) or not isinstance(b, int | float):
            return False
        if math.isnan(a) and math.isnan(b):
            return True
        return float(a) == float(b) and math.copysign(1.0, a) == math.copysign(1.0, b)
    return a == b


def differences(
    record: Any, run: Any, *, rtol: float = 0.0, where: str = "", limit: int = 50
) -> list[str]:
    """Get where a run differs from a record.

    Args:
        record: the JSON data of the record.
        run: the JSON data of the run again.
        rtol: the relative tolerance of a number, `0` the same double.
        where: the path of the data, for the messages.
        limit: the most differences reported.

    Returns:
        A line per difference, empty for a run which is the record.
    """
    found: list[str] = []
    _differ(record, run, rtol, where or "$", found, limit)
    return found


def _differ(
    a: Any, b: Any, rtol: float, where: str, found: list[str], limit: int
) -> None:
    """Collect the differences of two values, see `differences`."""
    if len(found) >= limit:
        return
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a) != set(b):
            found.append(f"{where}: keys {sorted(set(a) ^ set(b))[:10]} differ")
            return
        for key in a:
            _differ(a[key], b[key], rtol, f"{where}.{key}", found, limit)
        return
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            found.append(f"{where}: length {len(a)} != {len(b)}")
            return
        for k, (x, y) in enumerate(zip(a, b, strict=True)):
            _differ(x, y, rtol, f"{where}[{k}]", found, limit)
        return
    if isinstance(a, int | float) and isinstance(b, int | float):
        if same(a, b):
            return
        if (
            rtol > 0
            and not isinstance(a, bool)
            and not isinstance(b, bool)
            and math.isfinite(a)
            and math.isfinite(b)
            and abs(a - b) <= rtol * max(abs(a), abs(b))
        ):
            return
        found.append(f"{where}: {a!r} != {b!r}")
        return
    if a != b:
        found.append(f"{where}: {str(a)[:80]} != {str(b)[:80]}")

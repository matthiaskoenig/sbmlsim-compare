"""The arithmetic of the rules of the records: the native rule, the bounds and the findings.

A value of a record is held to its rule by `bounded`: it lies within the
largest of the terms of its bound around its reference, element by element,
and every element beyond is reported as one `Finding` of the leaf, with the
largest excess, the value, the reference, the bound and the name of the term
which set the bound there. The native rule (`native`) holds while the
installed sbmlsim-core is the one of the record: the same double where the C
library is glibc, `NATIVE_RTOL` relative elsewhere.
"""

from __future__ import annotations

import math
import platform
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

import numpy as np

#: the agreement of the integrators, the criterion of `docs/benchmarks.md` of
#: sbmlsim at atol 1e-12 and rtol 1e-10
AGREEMENT_RTOL: Final = 2.7e-7

#: the native rule where the C library is not glibc
NATIVE_RTOL: Final = 1e-7

#: the terms of the bounds, the names a finding gives
RECORDED = "2 x recorded difference"
MAGNITUDE = "2.7e-7 x largest magnitude"
FLOOR = "absolute tolerance of the record"
NATIVE = "native rule"
SPT = "10 x relative tolerance x largest magnitude"
TOLERANCE = "tolerance of the test"
EXACT = "exact"
MISSING = "missing"
KNOWN_FAILURE = "known failure"


@dataclass(frozen=True)
class Finding:
    """A value beyond its rule.

    Attributes:
        package: the package of the record.
        record: the record, its file in the directory of the package.
        path: where the value is in the record.
        value: the value of the core now, the worst element of the leaf.
        reference: the value it is compared with.
        bound: the largest difference the rule allows there.
        term: the term of the bound which set it, e.g. `RECORDED`.
        count: the elements of the leaf beyond the rule.
        message: what differs, for a value which is no number.
    """

    package: str
    record: str
    path: str
    value: Any
    reference: Any
    bound: float | None
    term: str
    count: int = 1
    message: str = ""

    def __str__(self) -> str:
        """Get the finding in one line."""
        where = f"{self.package} {self.record} {self.path}"
        if self.message:
            return f"{where}: {self.message} ({self.term})"
        excess = _difference(self.value, self.reference)
        elements = f", {self.count} elements" if self.count > 1 else ""
        return (
            f"{where}: {self.value!r} against {self.reference!r}, difference "
            f"{excess:.3g} > bound {self.bound:.3g} set by {self.term}{elements}"
        )

    def to_dict(self) -> dict[str, Any]:
        """Get the finding as JSON data."""
        return {
            "package": self.package,
            "record": self.record,
            "path": self.path,
            "value": _plain(self.value),
            "reference": _plain(self.reference),
            "bound": self.bound,
            "term": self.term,
            "count": self.count,
            "message": self.message,
        }


def _plain(value: Any) -> Any:
    """Get a value as JSON data."""
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    return value


def _difference(value: Any, reference: Any) -> float:
    """Get the absolute difference of two numbers, `inf` for a non-finite pair."""
    try:
        return abs(float(value) - float(reference))
    except TypeError, ValueError:
        return math.inf


def is_glibc() -> bool:
    """Whether the C library of the process is glibc, where the native rule is bitwise."""
    return platform.libc_ver()[0] == "glibc"


def decode(value: Any) -> Any:
    """Get a value of a record as python: an array as a numpy array of floats.

    An array of more than 20000 elements is kept by its samples
    (`__summary__`, every `stride`-th element), which is the array compared;
    a value kept as its `repr` is that text.
    """
    if isinstance(value, Mapping):
        if "__ndarray__" in value:
            data = value["__ndarray__"]
            kind = str(value.get("dtype", "float64"))
            if kind[:1] in ("f", "i", "u", "b") or kind.startswith(("float", "int")):
                return np.asarray(data, dtype=float)
            return data
        if "__summary__" in value:
            return np.asarray(value["__summary__"]["samples"], dtype=float)
        if set(value) == {"__repr__"}:
            return str(value["__repr__"])
    return value


def numeric(value: Any) -> np.ndarray | None:
    """Get a decoded value as an array of floats, `None` for one which is no number."""
    value = decode(value)
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float | np.floating | np.integer):
        return np.asarray(float(value))
    if isinstance(value, np.ndarray):
        return value
    if (
        isinstance(value, list)
        and value
        and all(isinstance(v, int | float) and not isinstance(v, bool) for v in value)
    ):
        return np.asarray(value, dtype=float)
    return None


def native(value: np.ndarray, reference: np.ndarray, glibc: bool) -> np.ndarray:
    """Get the elements of a value beyond the native rule, as a mask.

    Bitwise on glibc (the same double, a NaN of the same bits), else
    `NATIVE_RTOL` relative to the reference.
    """
    value = np.asarray(value, dtype=float)
    reference = np.asarray(reference, dtype=float)
    if value.shape != reference.shape:
        return np.ones(np.broadcast_shapes(value.shape, reference.shape) or (1,), bool)
    if glibc:
        same = np.ascontiguousarray(value).view(np.uint64) == np.ascontiguousarray(
            reference
        ).view(np.uint64)
        return ~(same | (np.isnan(value) & np.isnan(reference)))
    with np.errstate(invalid="ignore", over="ignore"):
        close = np.abs(value - reference) <= NATIVE_RTOL * np.abs(reference)
    return ~(close | (np.isnan(value) & np.isnan(reference)) | (value == reference))


def bounded(
    value: Any,
    reference: Any,
    terms: Mapping[str, Any],
) -> tuple[int, Any, Any, float, str] | None:
    """Check a value within the largest of the terms of its bound around its reference.

    Args:
        value: the value, a number or an array.
        reference: the reference, of the same shape.
        terms: the terms of the bound by their names, numbers or arrays
            which broadcast against the value.

    Returns:
        `None` when every element is within its bound, else the number of
        elements beyond, the value, the reference and the bound of the worst
        element (the largest excess over its bound) and the name of the term
        which set the bound there. A shape which differs is every element.
    """
    v = np.asarray(value, dtype=float)
    r = np.asarray(reference, dtype=float)
    if v.shape != r.shape:
        return (max(v.size, r.size), v.shape, r.shape, 0.0, "shape")
    names = list(terms)
    stacked = np.stack(
        [np.broadcast_to(np.asarray(terms[n], dtype=float), v.shape) for n in names]
    )
    stacked = np.where(np.isnan(stacked), -np.inf, stacked)
    bound = stacked.max(axis=0)
    which = stacked.argmax(axis=0)
    with np.errstate(invalid="ignore", over="ignore"):
        difference = np.abs(v - r)
        both_nan = np.isnan(v) & np.isnan(r)
        same_infinity = np.isinf(v) & (v == r)
        beyond = ~((difference <= bound) | both_nan | same_infinity)
        if not beyond.any():
            return None
        excess = np.where(
            beyond, np.nan_to_num(difference - bound, nan=np.inf), -np.inf
        )
    worst = np.unravel_index(int(np.argmax(excess)), v.shape) if v.shape else ()
    return (
        int(beyond.sum()),
        float(v[worst]),
        float(r[worst]),
        float(bound[worst]),
        names[int(which[worst])],
    )


def column_magnitude(values: Any) -> np.ndarray:
    """Get the largest magnitude of every column of a result, the finite values of it, 0 without one."""
    if values is None:
        return np.asarray(0.0)
    values = np.asarray(values, dtype=float)
    if values.ndim == 0:
        return np.abs(values)
    finite = np.where(np.isfinite(values), np.abs(values), 0.0)
    if values.ndim == 1:
        return np.asarray(finite.max(initial=0.0))
    return finite.reshape(-1, values.shape[-1]).max(axis=0, initial=0.0)

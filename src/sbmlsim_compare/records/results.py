"""The rule of a record of results (`texts.RESULT_RULE`): the batteries, scales, parameters, models and equilibrations.

A record of results holds what a helper of a package computed on roadrunner
and, beside it, the same computation on the engine core in the same
environment (`core`). Its shapes:

- a simulation on a grid, `{rows, values, core}`: the rows of roadrunner and
  of the core, a column per quantity;
- a value, `{value, core}`;
- a mirror, a node with `core` whose content has the shape of a part of the
  node: `roadrunner` when the node has it, else the rest of the node when its
  keys are the ones of `core`, else the child whose keys are; a `core`
  without such a part has no value of roadrunner beside it;
- `{roadrunner, default}` (the scales of a simulator of roadrunner and of
  the default engine, the core).

The current result (`current`) is the same computation on the core now in
the shape of the record: the result of the core where the record has its
reference of the core, and every other result of the record (a status, a
list of states, a table) in its own place. `evaluate` holds every value of
the core now to the rule:

- while the installed sbmlsim-core is the one of the record, the native rule
  against the reference of the core;
- otherwise within max(2 x |roadrunner - core of the record|, 2.7e-7 x the
  largest magnitude of the quantity in roadrunner, the absolute tolerance of
  the record) of the value of roadrunner. The magnitude of a quantity is the
  largest absolute value of its column in the simulation (a grid), of the
  array (an array) or the value itself (a number); the absolute tolerance is
  the smallest absolute tolerance of the nearest `settings` (or `simulator`)
  of the record above the value, 0 without one;
- a value of the core without a value of roadrunner beside it, and a result
  outside of the references of the core, within max(2.7e-7 x its magnitude,
  the absolute tolerance) of the recorded value; a text, a flag and an
  integer equal to it.

A case the core did not compute in the record (`core_error`, or a reference
of the core which is `None`) is a known failure: a core which still fails is
no finding, a core which now computes it lies within max(2.7e-7 x the
magnitude, the absolute tolerance) of roadrunner. The keys which describe a run and are no result (`settings`,
`simulator`, `options`, the texts of a check) are not compared, nor is the
retired `cross_simulator` check of a battery.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

import numpy as np

from sbmlsim_compare.records import rules as r

#: the keys of a record which describe a run and are no result
DESCRIPTIVE: Final = frozenset(
    {
        "settings",
        "simulator",
        "options",
        "statement",
        "problems",
        "label",
        "integrator",
        "roadrunner_settings",
        "command",
        "model",
        "settings_core",
    }
)

#: the checks of a battery which are retired with the switch
RETIRED_CHECKS: Final = frozenset({"cross_simulator"})

#: the keys which identify an item of a list, which items are matched by
_IDENTITY: Final = ("check", "uid", "id", "variant", "case")

#: the failure of a value which has no reference of the core in its record
NO_REFERENCE: Final = "no reference of the core"

#: the last key of the path of the order of the items of a list
ORDER: Final = "@order"

_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


@dataclass(frozen=True)
class Leaf:
    """A value of a record to compare.

    Attributes:
        path: where it is in the record.
        role: `core` a reference of the core beside a value of roadrunner,
            `core-only` one without, `result` a result outside the references
            of the core, `exact` a text, a flag or an integer.
        recorded: the recorded value: the reference of the core, or the
            result of the record.
        roadrunner: the value of roadrunner beside a reference of the core.
        magnitude: the largest magnitude of its quantity.
        floor: the absolute tolerance of the record there.
        failure: the error of the core in the record, a known failure.
    """

    path: tuple[str, ...]
    role: str
    recorded: Any
    roadrunner: Any = None
    magnitude: Any = None
    floor: float = 0.0
    failure: str | None = None


def tolerance_floor(settings: Any) -> float | None:
    """Get the smallest absolute tolerance of settings, `None` without one.

    A number, a text of numbers (`"1e-10"`, the `repr` of an
    `AbsoluteTolerance`) or a mapping of them below the keys which name an
    absolute tolerance (`absolute_tolerance`, `atol`).
    """
    found: list[float] = []

    def collect(value: Any, named: bool) -> None:
        value = r.decode(value)
        if isinstance(value, Mapping):
            for key, item in value.items():
                collect(
                    item, named or "absolute_tolerance" in str(key) or key == "atol"
                )
        elif isinstance(value, list | tuple):
            for item in value:
                collect(item, named)
        elif named and isinstance(value, int | float) and not isinstance(value, bool):
            found.append(float(value))
        elif named and isinstance(value, str):
            found.extend(float(n) for n in _NUMBER.findall(value) if float(n) > 0)
        elif named and isinstance(value, np.ndarray):
            found.extend(float(x) for x in value.ravel() if x > 0)

    collect(settings, False)
    positive = [x for x in found if x > 0]
    return min(positive) if positive else None


def _key(item: Any, index: int) -> str:
    """Get the key of an item of a list: its identity (`check=decay,case=dose`) or its position."""
    if isinstance(item, Mapping):
        parts = [
            f"{name}={item[name]}"
            for name in _IDENTITY
            if isinstance(item.get(name), str | int)
            and not isinstance(item[name], bool)
        ]
        if parts:
            return ",".join(parts)
    return str(index)


def child(node: Any, key: str) -> Any:
    """Get the child of a node by a key of `leaves`, `None` without one."""
    if isinstance(node, Mapping):
        return node.get(key)
    if isinstance(node, list):
        if "=" in key:
            for index, item in enumerate(node):
                if _key(item, index) == key:
                    return item
            return None
        if key.isdigit() and int(key) < len(node):
            return node[int(key)]
    return None


def _retired(key: str) -> bool:
    """Whether a key of a list is a retired check of a battery."""
    return key.startswith("check=") and key.split(",")[0][6:] in RETIRED_CHECKS


def identities(items: list[Any]) -> list[str]:
    """Get the keys of the items of a list in their order, without the retired checks."""
    return [
        key
        for key in (_key(item, i) for i, item in enumerate(items))
        if not _retired(key)
    ]


def lookup(data: Any, path: Sequence[str]) -> Any:
    """Get the value at a path of `leaves`, `None` without one."""
    node = data
    for key in path:
        if key == ORDER:
            return identities(node) if isinstance(node, list) else None
        node = child(node, key)
        if node is None:
            return None
    return node


def _items(node: Any) -> Iterator[tuple[str, Any]]:
    """Get the children of a mapping or a list with their keys."""
    if isinstance(node, Mapping):
        yield from ((str(k), v) for k, v in node.items())
    elif isinstance(node, list):
        yield from ((_key(v, i), v) for i, v in enumerate(node))


def _is_value(node: Any) -> bool:
    """Whether a node is a value: an array, a text, a number or a list of numbers or of texts."""
    decoded = r.decode(node)
    if isinstance(decoded, np.ndarray | str) or decoded is None:
        return True
    if isinstance(node, Mapping):
        return False
    if isinstance(node, list):
        numbers = all(
            isinstance(v, int | float) and not isinstance(v, bool) for v in node
        )
        texts = all(isinstance(v, str) for v in node)
        return not node or numbers or texts
    return True


def _value_leaf(
    path: tuple[str, ...], value: Any, role: str, floor: float, **fields: Any
) -> Leaf:
    """Get the leaf of a value: `exact` for one which is no float."""
    decoded = r.decode(value)
    is_float = isinstance(decoded, float | np.ndarray) or (
        isinstance(decoded, list)
        and decoded
        and all(isinstance(v, float) for v in decoded)
    )
    if not is_float:
        return Leaf(path, "exact", decoded)
    array = r.numeric(decoded)
    return Leaf(
        path,
        role,
        array,
        magnitude=r.column_magnitude(
            array if fields.get("roadrunner") is None else fields["roadrunner"]
        ),
        floor=floor,
        **fields,
    )


def _pairs(
    path: tuple[str, ...], roadrunner: Any, core: Any, floor: float
) -> Iterator[Leaf]:
    """Get the leaves of a reference of the core and the values of roadrunner beside it."""
    if _is_value(core):
        rr = r.numeric(roadrunner) if roadrunner is not None else None
        decoded = r.numeric(core)
        if decoded is None or rr is None or rr.shape != decoded.shape:
            yield _value_leaf(path, core, "core-only", floor)
            return
        yield Leaf(
            path,
            "core",
            decoded,
            roadrunner=rr,
            magnitude=r.column_magnitude(rr),
            floor=floor,
        )
        return
    for key, item in _items(core):
        yield from _pairs((*path, key), child(roadrunner, key), item, floor)


def _mirror(node: Mapping[str, Any]) -> tuple[Any, frozenset[str]]:
    """Get the part of a node which its reference of the core mirrors, and its keys in the node.

    Returns:
        The values of roadrunner beside the reference of the core and the
        keys of the node they are, `None` and none without such a part.
    """
    core = node.get("core")
    if "roadrunner" in node:
        return node["roadrunner"], frozenset({"roadrunner"})
    rest = {k: v for k, v in node.items() if k not in ("core", "core_error")}
    if isinstance(core, Mapping):
        if set(core) <= set(rest):
            return rest, frozenset(core)
        for key, value in rest.items():
            if isinstance(value, Mapping) and set(value) == set(core):
                return value, frozenset({key})
    return None, frozenset()


def leaves(data: Any, path: tuple[str, ...] = (), floor: float = 0.0) -> Iterator[Leaf]:
    """Get every value of a record to compare, see the module."""
    if isinstance(data, Mapping):
        if "settings" in data:
            found = tolerance_floor(data["settings"])
            floor = found if found is not None else floor
        elif "simulator" in data:
            found = tolerance_floor(data["simulator"])
            floor = found if found is not None else floor
        if "core" in data or "core_error" in data:
            yield from _with_core(data, path, floor)
            return
        if set(data) == {"roadrunner", "default"}:
            yield from _pairs(
                (*path, "default"), data["roadrunner"], data["default"], floor
            )
            return
    if _is_value(data):
        if path:
            yield _value_leaf(path, data, "result", floor)
        return
    if isinstance(data, list) and data and "=" in _key(data[0], 0):
        # the items of a list matched by their identity keep their order
        yield Leaf((*path, ORDER), "exact", identities(data))
    for key, item in _items(data):
        if key in DESCRIPTIVE or _retired(key):
            continue
        yield from leaves(item, (*path, key), floor)


def _with_core(
    data: Mapping[str, Any], path: tuple[str, ...], floor: float
) -> Iterator[Leaf]:
    """Get the leaves of a node with a reference of the core."""
    error = data.get("core_error")
    if "values" in data and "rows" in data:
        rr = r.numeric(data["values"])
        core = r.numeric(data.get("core"))
        magnitude = r.column_magnitude(rr) if rr is not None else None
        yield Leaf(
            (*path, "core"),
            "core" if core is not None else "core-only",
            core,
            roadrunner=rr,
            magnitude=magnitude,
            floor=floor,
            failure=error or (NO_REFERENCE if core is None else None),
        )
        return
    if "value" in data:
        rr = r.numeric(data["value"])
        core = r.numeric(data.get("core"))
        yield Leaf(
            (*path, "core"),
            "core" if core is not None and rr is not None else "core-only",
            core,
            roadrunner=rr,
            magnitude=r.column_magnitude(rr if rr is not None else core),
            floor=floor,
            failure=error or (NO_REFERENCE if core is None else None),
        )
        return
    mirrored, sides = _mirror(data)
    if data.get("core") is not None:
        yield from _pairs((*path, "core"), mirrored, data["core"], floor)
    for key, item in data.items():
        if key in ("core", "core_error") or key in sides or key in DESCRIPTIVE:
            continue
        yield from leaves(item, (*path, key), floor)


def _check(
    leaf: Leaf, now: Any, same_core: bool, glibc: bool
) -> tuple[str, Any, Any, float | None, int, str] | None:
    """Check a value of the core now against its leaf, see the module.

    Returns:
        `None` within the rule, else the term, the value, the reference, the
        bound, the count and a message.
    """
    if leaf.role == "exact":
        current = r.decode(now)
        if isinstance(current, np.ndarray):
            current = current.tolist()
        expected = leaf.recorded
        if isinstance(expected, np.ndarray):
            expected = expected.tolist()
        if current != expected:
            return (
                r.EXACT,
                current,
                expected,
                None,
                1,
                f"{current!r} is not {expected!r}",
            )
        return None
    value = r.numeric(now)
    if leaf.recorded is None and leaf.failure is not None:
        # a known failure of the core: a value which is computed now is
        # held to the magnitude and the floor around roadrunner
        if value is None:
            return None
        if leaf.roadrunner is None:
            return None
        found = r.bounded(
            value,
            leaf.roadrunner,
            {r.MAGNITUDE: r.AGREEMENT_RTOL * leaf.magnitude, r.FLOOR: leaf.floor},
        )
        return None if found is None else (found[4], *found[1:4], found[0], "")
    if value is None:
        return (r.MISSING, None, None, None, 1, "no value of the core now")
    if same_core and leaf.role in ("core", "core-only"):
        beyond = np.ravel(r.native(value, leaf.recorded, glibc))
        if not beyond.any():
            return None
        v = np.asarray(value, dtype=float)
        ref = np.asarray(leaf.recorded, dtype=float)
        if v.shape != ref.shape:
            return (
                r.NATIVE,
                v.shape,
                ref.shape,
                0.0,
                int(beyond.size),
                "another shape",
            )
        index = int(np.argmax(beyond))
        return (
            r.NATIVE,
            float(np.ravel(v)[index]),
            float(np.ravel(ref)[index]),
            0.0,
            int(beyond.sum()),
            "",
        )
    if leaf.role == "core":
        terms = {
            r.RECORDED: 2.0 * np.abs(leaf.recorded - leaf.roadrunner),
            r.MAGNITUDE: r.AGREEMENT_RTOL * leaf.magnitude,
            r.FLOOR: leaf.floor,
        }
        found = r.bounded(value, leaf.roadrunner, terms)
    else:
        terms = {
            r.MAGNITUDE: r.AGREEMENT_RTOL * r.column_magnitude(leaf.recorded),
            r.FLOOR: leaf.floor,
        }
        found = r.bounded(value, leaf.recorded, terms)
    if found is None:
        return None
    count, v, ref, bound, term = found
    if term == "shape":
        return (r.MISSING, v, ref, None, count, f"the shape {v} is not {ref}")
    return (term, v, ref, bound, count, "")


def evaluate(
    package: str,
    record: str,
    data: Any,
    current: Any,
    *,
    same_core: bool,
    glibc: bool,
) -> list[r.Finding]:
    """Hold the current result of a record to the rule of results, see the module.

    Args:
        package: the package of the record.
        record: the name of the record.
        data: the data of the record.
        current: the data of the same computation on the core now.
        same_core: whether the installed sbmlsim-core is the one of the record.
        glibc: whether the C library is glibc.

    Returns:
        The findings, one per value beyond the rule.
    """
    findings = []
    for leaf in leaves(data):
        if leaf.recorded is None and leaf.failure is None and leaf.role != "exact":
            continue
        found = _check(leaf, lookup(current, leaf.path), same_core, glibc)
        if found is None:
            continue
        term, value, reference, bound, count, message = found
        findings.append(
            r.Finding(
                package=package,
                record=record,
                path="/".join(leaf.path),
                value=value,
                reference=reference,
                bound=bound,
                term=term,
                count=count,
                message=message,
            )
        )
    return findings

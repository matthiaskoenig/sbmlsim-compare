"""The work units of a complete run.

A run of the corpora is the same list of measurements wherever it runs: the
matrix of the trusted dispatch of `corpora.yml` and the tasks of a slurm job
array are two readings of this module, so the two cannot drift apart.

The workers of a unit and the seconds a model of it may take are measurement
relevant: a published timing is comparable only against one measured with the
same number of workers, so `WORKERS` and `TIMEOUT` are fixed here and no site
of a cluster and no command line of the harness changes them.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

#: the corpora of a run, in the order a run walks them
CORPORA_ORDER: Final[tuple[str, ...]] = (
    "sbml-testsuite",
    "petab-testsuite",
    "petab-benchmark",
    "biomodels",
    "complex-models",
)

#: the engine groups of a corpus, the name of the group and the engines it measures
GROUPS: Final[tuple[tuple[str, str], ...]] = (
    ("core roadrunner copasi", "core roadrunner copasi"),
    ("amici", "core amici"),
    ("opencor", "core opencor"),
)

#: the shards a group is split into, by corpus and group name
DEFAULT_SHARDS: Final[Mapping[tuple[str, str], int]] = {("biomodels", "amici"): 8}

#: the workers of every measurement of a corpus, a measurement relevant setting
WORKERS: Final[int] = 4

#: the seconds a model of a corpus may take on its engines
TIMEOUT: Final[int] = 1800

#: the hours a unit of a group needs, the `timeout-minutes` of `corpora.yml`
HOURS: Final[Mapping[str, int]] = {"amici": 6}

#: the hours a unit of every other group needs
DEFAULT_HOURS: Final[int] = 3

#: the CPUs a unit of a corpus is allocated
CPUS: Final[int] = 16

#: the gigabytes of memory a unit of a corpus is allocated
MEMORY_GB: Final[int] = 64

#: the environment a unit of a group is installed into
EXTRAS: Final[Mapping[str, str]] = {"amici": "--extra dev --extra amici"}

#: the environment a unit of every other group is installed into
DEFAULT_EXTRAS: Final[str] = "--extra dev"

#: the corpora of a scope which measures some of them
SCOPE_CORPORA: Final[Mapping[str, tuple[str, ...]]] = {
    "biomodels-python": ("biomodels",),
    "petab-python": ("petab-testsuite", "petab-benchmark"),
}

#: the scopes which measure no corpus, the ones of the native paths
NATIVE_SCOPES: Final[tuple[str, ...]] = ("native-profile", "native-fixtures")

#: the corpus and the models of the scope which only checks that a runner works
SMOKE_CORPUS: Final[str] = "complex-models"

#: the models of the smoke scope, the `SELECTION` of `corpora.yml`
SMOKE_MODELS: Final[tuple[str, ...]] = ("benchmark/demo",)

#: the engines the smoke scope measures, every one of them at once
SMOKE_ENGINES: Final[tuple[str, ...]] = (
    "core",
    "roadrunner",
    "copasi",
    "amici",
    "opencor",
)

#: the scopes of a run
SCOPES: Final[tuple[str, ...]] = (
    "full",
    "biomodels-python",
    "petab-python",
    "runner-smoke",
    *NATIVE_SCOPES,
)


@dataclass(frozen=True, slots=True)
class WorkUnit:
    """One measurement of a run, a row of the matrix and a task of the array.

    Attributes:
        corpus: the corpus it measures.
        name: the name of its engine group, which its key is built from.
        engines: the engines it measures, the first of them the reference.
        checked: the group whose agreement is checked afterwards, empty for none.
        extras: the extras its environment is installed with, empty for the default.
        models: the models it measures, every model of the corpus without.
        shard: the shard of the corpus it measures, e.g. `3/8`, `None` for all of it.
        part: the number of its shard, `None` for a unit which is not split.
        hours: the hours it needs at most.
        cpus: the CPUs it is allocated.
        memory_gb: the gigabytes of memory it is allocated.
        workers: the workers it measures with, never changed by a site.
        timeout: the seconds a model of it may take, never changed by a site.
    """

    corpus: str
    name: str
    engines: tuple[str, ...]
    checked: str = ""
    extras: str = ""
    models: tuple[str, ...] = ()
    shard: str | None = None
    part: int | None = None
    hours: int = DEFAULT_HOURS
    cpus: int = CPUS
    memory_gb: int = MEMORY_GB
    workers: int = WORKERS
    timeout: int = TIMEOUT

    @property
    def key(self) -> str:
        """Get the name of the unit, which its out and its artifact are named by."""
        key = f"{self.corpus}-{self.name.replace(' ', '-')}"
        return f"{key}-{self.part}" if self.part else key

    def run_arguments(self) -> tuple[str, ...]:
        """Get the arguments of the command line which measures the unit."""
        return (
            "run",
            self.corpus,
            "--engines",
            *self.engines,
            "--workers",
            str(self.workers),
            "--timeout",
            str(self.timeout),
            *(("--shard", self.shard) if self.shard else ()),
            *(("--models", *self.models) if self.models else ()),
            "--timecourses",
        )


def _unit(corpus: str, name: str, engines: str) -> WorkUnit:
    """Get the unit of a corpus and an engine group."""
    return WorkUnit(
        corpus=corpus,
        name=name,
        engines=tuple(engines.split()),
        checked=name,
        extras=EXTRAS.get(name, DEFAULT_EXTRAS),
        hours=HOURS.get(name, DEFAULT_HOURS),
    )


def plan(
    scope: str, *, shards: Mapping[tuple[str, str], int] | None = None
) -> tuple[WorkUnit, ...]:
    """Get the units of a scope.

    Args:
        scope: the scope of the run, one of `SCOPES`.
        shards: the shards of a group, by corpus and group name, `DEFAULT_SHARDS`
            of the groups of the scope without; a count of 1 leaves its group
            whole. Every group it names must be one the scope measures.

    Returns:
        The units, in the order a run walks them.

    Raises:
        ValueError: the scope is not one of `SCOPES`, or `shards` names a group
            which the scope does not measure.
    """
    if scope not in SCOPES:
        raise ValueError(f"{scope} is no scope of a run, one of {', '.join(SCOPES)}.")
    groups: tuple[tuple[str, str, str], ...] = ()
    if scope == "runner-smoke":
        groups = ((SMOKE_CORPUS, "runner-smoke", " ".join(SMOKE_ENGINES)),)
    elif scope not in NATIVE_SCOPES:
        groups = tuple(
            (corpus, name, engines)
            for corpus in SCOPE_CORPORA.get(scope, CORPORA_ORDER)
            for name, engines in GROUPS
        )
    known = {(corpus, name) for corpus, name, _ in groups}
    if shards is None:
        # the default splits a group of the scopes which have it and no other
        shards = {group: n for group, n in DEFAULT_SHARDS.items() if group in known}
    else:
        unknown = sorted(
            f"{corpus}:{name}" for corpus, name in shards if (corpus, name) not in known
        )
        if unknown:
            raise ValueError(
                f"The scope {scope} measures no {', '.join(unknown)}, "
                "so it has no shards of it."
            )
    unsplittable = sorted(
        f"{corpus}:{name}"
        for corpus, name in shards
        if name == "runner-smoke" and shards[corpus, name] > 1
    )
    if unsplittable:
        raise ValueError(
            f"The smoke group {', '.join(unsplittable)} measures the models "
            f"{', '.join(SMOKE_MODELS)} and is never split, so it has no shards."
        )
    units: list[WorkUnit] = []
    for corpus, name, engines in groups:
        if name == "runner-smoke":
            units.append(
                WorkUnit(
                    corpus=corpus,
                    name=name,
                    engines=tuple(engines.split()),
                    models=SMOKE_MODELS,
                )
            )
            continue
        unit = _unit(corpus, name, engines)
        parts = shards.get((corpus, name), 1)
        if parts > 1:
            units.extend(
                replace(unit, shard=f"{part}/{parts}", part=part)
                for part in range(1, parts + 1)
            )
        else:
            units.append(unit)
    return tuple(units)


def github_matrix(units: Sequence[WorkUnit]) -> list[dict[str, object]]:
    """Get the units as the matrix of the trusted dispatch of `corpora.yml`.

    Args:
        units: the units of the run.

    Returns:
        One row per unit, the engines as the one string the workflow splits.
    """
    rows: list[dict[str, object]] = []
    for unit in units:
        row: dict[str, object] = {
            "corpus": unit.corpus,
            "name": unit.name,
            "engines": " ".join(unit.engines),
        }
        if unit.checked:
            row["checked"] = unit.checked
        if unit.extras:
            row["extras"] = unit.extras
        if unit.shard:
            row["shard"] = unit.shard
        if unit.part:
            row["part"] = unit.part
        rows.append(row)
    return rows


def slurm_lines(units: Sequence[WorkUnit]) -> list[str]:
    """Get the units as the lines of the plan a task of a job array reads.

    The plan of a run is also what collects it: the collection reads these
    lines instead of planning the run again, so a run measured with other
    shards is checked and published as it was measured.

    Args:
        units: the units of the run.

    Returns:
        One tab separated line per unit: its key, its corpus, the group whose
        agreement is checked afterwards (empty for none), its shard (empty for
        a unit which measures the whole corpus) and then the arguments which
        measure it.
    """
    return [
        "\t".join(
            (
                unit.key,
                unit.corpus,
                unit.checked,
                unit.shard or "",
                *unit.run_arguments(),
            )
        )
        for unit in units
    ]


def parse_shards(texts: Sequence[str]) -> dict[tuple[str, str], int]:
    """Read the shards of the command line.

    Args:
        texts: one `<corpus>:<group>=<count>` per group to split.

    Returns:
        The count by corpus and group name.

    Raises:
        ValueError: a text is no group and count, or the count is not positive.
    """
    shards: dict[tuple[str, str], int] = {}
    for text in texts:
        group, _, count = text.partition("=")
        corpus, colon, name = group.partition(":")
        if not colon or not corpus or not name or not count.isdigit() or int(count) < 1:
            raise ValueError(
                f"{text} is no shard of a group: "
                "give it as <corpus>:<group>=<count>, e.g. biomodels:amici=8."
            )
        shards[(corpus, name)] = int(count)
    return shards

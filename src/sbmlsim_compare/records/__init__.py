"""The evaluator of the records before the switch: every record held to the rule its manifest states.

The records of `records/before-switch/<package>` (see their README) hold
the results of sbmlsim, pkpdsim and pkdb_models on roadrunner before the
switch to the engine core, with the reference of the core beside them. After
the switch the same computations on the core (the current results) are held
to the rule each entry of a manifest states by its text (`texts`):

- `texts.RESULT_RULE`, the results of a helper: `results.evaluate`;
- `texts.TEST_RULE`, the tests of a package: `tests.evaluate`;
- `texts.TRACE_RULE`, the traces of the tissue models of pkdb_models,
  every piece of a trace one list: `traces.evaluate`.

`evaluate(manifest, current)` evaluates the records `current` names, by the
name of the record (`battery.json`, `tests/simulator-1.json.gz`) or of a
trace (`tpm/<script>`, the pieces joined), each the document of the same
computation on the core now in the format of its record
(`{"provenance": ..., "data": ...}`, or the data alone). Whether the native
rule applies is decided by the version of sbmlsim-core of the provenance of
the record against the one the current result was computed with (its
provenance, else the installed one). A value beyond its rule is a `Finding`;
a finding is to be explained, never a new record.

`produce` computes the current results which sbmlsim-compare computes
itself; the others are the results of later runs of pkpdsim and pkdb_models
in the formats `tests.CURRENT_FORMAT` and `traces.CURRENT_FORMAT`.
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from sbmlsim_compare.records import results, tests, texts, traces
from sbmlsim_compare.records.rules import Finding, is_glibc

__all__ = [
    "RECORDS",
    "Finding",
    "Manifest",
    "evaluate",
    "read_current",
    "read_document",
]

#: the records before the switch in the repository
RECORDS: Final = Path(__file__).resolve().parents[3] / "records" / "before-switch"

#: the prefix of the records of the traces
TRACE_PREFIX: Final = "tpm/"


@dataclass(frozen=True)
class Manifest:
    """The manifest of the records of a package.

    Attributes:
        package: the package.
        directory: the directory of its records.
        entries: the entries by the name of their record.
    """

    package: str
    directory: Path
    entries: Mapping[str, Mapping[str, Any]]

    @classmethod
    def read(cls, package: str, root: Path = RECORDS) -> Manifest:
        """Read the manifest of a package."""
        directory = Path(root) / package
        content = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        return cls(str(content["package"]), directory, content["records"])

    def rule(self, name: str) -> str:
        """Get the kind of the rule of a record or a trace: `result`, `test` or `trace`.

        Raises:
            ValueError: for a record whose rule is none of `texts`.
        """
        names = [name] if name in self.entries else self.pieces(name)
        if not names or names[0] not in self.entries:
            raise ValueError(f"No record '{name}' of {self.package}.")
        text = self.entries[names[0]]["rule"]
        kinds = {
            texts.RESULT_RULE: "result",
            texts.TEST_RULE: "test",
            texts.TRACE_RULE: "trace",
        }
        if text not in kinds:
            raise ValueError(f"The rule of '{name}' of {self.package} is unknown.")
        return kinds[text]

    def pieces(self, trace: str) -> list[str]:
        """Get the records of the pieces of a trace, in their order."""
        prefix = trace.rstrip("/") + "/"
        return sorted(n for n in self.entries if n.startswith(prefix))

    def names(self) -> list[str]:
        """Get the names a current result is given by: the records, a trace once."""
        found: list[str] = []
        for name in self.entries:
            if name.startswith(TRACE_PREFIX):
                trace = name.rsplit("/", 1)[0]
                if trace not in found:
                    found.append(trace)
            else:
                found.append(name)
        return found

    def record(self, name: str) -> dict[str, Any]:
        """Read a record, a trace with its pieces joined."""
        if name.startswith(TRACE_PREFIX) and name not in self.entries:
            documents = [read_document(self.directory / n) for n in self.pieces(name)]
            if not documents:
                raise ValueError(f"No record '{name}' of {self.package}.")
            data: list[Any] = []
            for document in documents:
                data.extend(document["data"])
            return {"provenance": documents[0]["provenance"], "data": data}
        return read_document(self.directory / name)


def read_document(path: Path) -> dict[str, Any]:
    """Read a record or a current result, gzip compressed or not."""
    path = Path(path)
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def read_current(path: Path, manifest: Manifest) -> dict[str, Any]:
    """Read the current results of a package.

    Args:
        path: a JSON file of the documents by their names, or a directory with
            a document at the name of every record it has (`battery.json`,
            `tests/simulator-1.json.gz`, a trace as `tpm/<script>.json` or
            its pieces).
        manifest: the manifest of the package.

    Returns:
        The documents by the names of `Manifest.names`.
    """
    path = Path(path)
    if path.is_file():
        return dict(read_document(path))
    found: dict[str, Any] = {}
    for name in manifest.names():
        candidates = [path / name, path / f"{name}.json", path / f"{name}.json.gz"]
        if name.endswith(".gz"):
            candidates.append(path / name.removesuffix(".gz"))
        hit = next((c for c in candidates if c.is_file()), None)
        if hit is not None:
            found[name] = read_document(hit)
        elif name.startswith(TRACE_PREFIX) and (path / name).is_dir():
            data: list[Any] = []
            provenance: dict[str, Any] = {}
            for piece in sorted((path / name).glob("*.json*")):
                document = read_document(piece)
                provenance = provenance or document.get("provenance", {})
                data.extend(document["data"])
            found[name] = {"provenance": provenance, "data": data}
    return found


def _data(document: Any) -> Any:
    """Get the data of a document, the document itself without provenance."""
    if (
        isinstance(document, Mapping)
        and "data" in document
        and "provenance" in document
    ):
        return document["data"]
    return document


def _core_version(document: Any) -> str | None:
    """Get the version of sbmlsim-core in the provenance of a document."""
    if isinstance(document, Mapping):
        versions = (document.get("provenance") or {}).get("versions") or {}
        version = versions.get("sbmlsim-core")
        return str(version) if version else None
    return None


def installed_core() -> str | None:
    """Get the installed version of sbmlsim-core."""
    from sbmlsim_compare.measurement import version_of

    return version_of("sbmlsim-core")


def evaluate(
    manifest: Manifest,
    current: Mapping[str, Any],
    *,
    core_version: str | None = None,
    glibc: bool | None = None,
) -> list[Finding]:
    """Hold the current results to the rules of their records, see the module.

    Args:
        manifest: the manifest of the package.
        current: the documents of the current results by the names of their
            records or traces.
        core_version: the version of sbmlsim-core the current results were
            computed with, the one of their provenance or the installed one
            without.
        glibc: whether the C library is glibc, the one of the process without.

    Returns:
        The findings of every record, in the order of the manifest.

    Raises:
        ValueError: for a name which is no record of the package, or a record
            whose rule is unknown.
    """
    glibc = is_glibc() if glibc is None else glibc
    findings: list[Finding] = []
    known = set(manifest.names())
    unknown = [name for name in current if name not in known]
    if unknown:
        raise ValueError(
            f"No records of {manifest.package}: {', '.join(sorted(unknown))}"
        )
    for name in manifest.names():
        if name not in current:
            continue
        document = current[name]
        record = manifest.record(name)
        version = core_version or _core_version(document) or installed_core()
        recorded = _core_version(record)
        # the native rule needs both versions: two unknown ones are not the same
        same_core = version is not None and recorded is not None and version == recorded
        kind = manifest.rule(name)
        now = _data(document)
        if kind == "result":
            findings += results.evaluate(
                manifest.package,
                name,
                record["data"],
                now,
                same_core=same_core,
                glibc=glibc,
            )
        elif kind == "test":
            findings += tests.evaluate(manifest.package, name, record["data"], now)
        else:
            findings += traces.evaluate(
                manifest.package,
                name,
                record["data"],
                now,
                same_core=same_core,
                glibc=glibc,
            )
    return findings

"""The records of a package on disk: the files, their provenance and the manifest.

A record file is `{"provenance": ..., "data": ...}`; the provenance names the
script and the part which wrote it, the commit of the package, the versions of
the environment and the seconds the part took. The manifest
(`manifest.json`) of the directory of a package lists every record with what it
holds, which helper of the package it guards, how a result after the switch to
the engine core is compared with it, its size and its SHA-256, so the test of
sbmlsim-compare checks that the records are complete without running them.
`--check` of a script runs a part again and compares its data with the stored
one (`Store.check`), the provenance is not compared.
"""

from __future__ import annotations

import hashlib
import shlex
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from recording.common import differences, git_revision, read_json, versions, write_json

#: the root of the records of the switch, `records/before-switch` of sbmlsim-compare
RECORDS = Path(__file__).resolve().parents[2] / "records" / "before-switch"


@dataclass(frozen=True)
class Part:
    """A part of the records of a package.

    Attributes:
        name: the name of the part, the stem of its file.
        what: what it holds.
        guards: the helper or the results of the package it guards.
        after: how a result after the switch is compared with it.
        compute: the function which computes its data.
        compressed: whether the file is gzip compressed JSON.
        rtol: the relative tolerance of `--check`, `0` the same double.
        compare: the comparison of `--check` (the stored data, the data of
            the run again, a line per difference), `differences` with `rtol`
            without.
        split: cuts the data into pieces by a key, each written as a file
            `<name>/<key>.json.gz` of its own, so no file is larger than the
            limit of the repository; `None` writes one file.
        merge: joins the pieces of `split` back into the data, for `--check`.
    """

    name: str
    what: str
    guards: str
    after: str
    compute: Callable[[], Any]
    compressed: bool = False
    rtol: float = 0.0
    compare: Callable[[Any, Any], list[str]] | None = None
    split: Callable[[Any], dict[str, Any]] | None = None
    merge: Callable[[list[Any]], Any] | None = None

    @property
    def file(self) -> str:
        """Get the name of the file of the part."""
        return f"{self.name}.json.gz" if self.compressed else f"{self.name}.json"


@dataclass
class Store:
    """The records of a package, see the module.

    Attributes:
        package: the name of the package.
        repository: the checkout of the package.
        packages: the distributions whose versions the provenance records.
        out: the directory of the records of the package.
    """

    package: str
    repository: Path
    packages: Iterable[str]
    out: Path = field(default=RECORDS)

    def __post_init__(self) -> None:
        """Place the records of the package below the root."""
        self.out = Path(self.out)

    def run(self, parts: Iterable[Part], *, check: bool) -> int:
        """Record or check parts.

        Args:
            parts: the parts.
            check: compare with the stored records instead of writing them.

        Returns:
            The exit code: 0 recorded or the same, 1 a difference.
        """
        problems: list[str] = []
        for part in parts:
            print(f"[{self.package}] {part.name} ...", flush=True)
            start = time.perf_counter()
            data = part.compute()
            seconds = round(time.perf_counter() - start, 1)
            print(f"[{self.package}] {part.name}: {seconds} s", flush=True)
            if check:
                found = self.check(part, data)
                problems.extend(f"{part.name}: {line}" for line in found)
                print(
                    f"[{self.package}] {part.name}: "
                    f"{'the same' if not found else f'{len(found)} differences'}",
                    flush=True,
                )
            else:
                self.write(part, data, seconds)
        for line in problems:
            print(line)
        return 1 if problems else 0

    def write(self, part: Part, data: Any, seconds: float) -> None:
        """Write a record, or its pieces, and the entries of the manifest."""
        manifest_path = self.out / "manifest.json"
        manifest = read_json(manifest_path) if manifest_path.exists() else {}
        manifest.setdefault("package", self.package)
        records = manifest.setdefault("records", {})
        if part.split is None:
            pieces = {part.file: data}
        else:
            for name in [n for n in records if n.startswith(f"{part.name}/")]:
                del records[name]
                (self.out / name).unlink(missing_ok=True)
            pieces = {
                f"{part.name}/{key}.json.gz": piece
                for key, piece in part.split(data).items()
            }
        for name, piece in pieces.items():
            path = write_json(
                self.out / name,
                {"provenance": self._provenance(part, seconds), "data": piece},
            )
            records[name] = {
                "what": part.what,
                "guards": part.guards,
                "after": part.after,
                "check_rtol": part.rtol,
                "seconds": seconds,
                "bytes": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        manifest["records"] = dict(sorted(records.items()))
        write_json(manifest_path, manifest)

    def _provenance(self, part: Part, seconds: float) -> dict[str, Any]:
        """Get the provenance of a record of a part."""
        return {
            "package": self.package,
            "part": part.name,
            "script": f"scripts/record_{self.package}.py",
            "command": shlex.join(
                ["python", f"scripts/record_{self.package}.py", *sys.argv[1:]]
            ).replace(str(self.repository), "<repository>"),
            "commit": git_revision(self.repository),
            "versions": versions(self.packages),
            "seconds": seconds,
        }

    def stored(self, part: Part) -> Any:
        """Read the stored data of a part, its pieces merged; `None` without."""
        if part.split is None:
            path = self.out / part.file
            return read_json(path)["data"] if path.exists() else None
        paths = sorted(self.out.glob(f"{part.name}/*.json.gz"))
        if not paths or part.merge is None:
            return None
        return part.merge([read_json(path)["data"] for path in paths])

    def check(self, part: Part, data: Any) -> list[str]:
        """Compare the data of a run again with the stored record of a part."""
        stored = self.stored(part)
        if stored is None:
            return [f"no record of {part.name} in {self.out}"]
        if part.compare is not None:
            return part.compare(stored, read_back(data))
        return differences(stored, read_back(data), rtol=part.rtol)


def read_back(data: Any) -> Any:
    """Get data as it reads back from its JSON, e.g. tuples as lists."""
    import json

    return json.loads(json.dumps(data))

"""The description of a model, which loads it in any engine.

An `AbstractModel` is what does not depend on the engine of a model: where
its SBML is (`Source`), its id and its name, the values it sets before the
initialization of every simulation (`changes`), the selections of its
simulations and the constant parameters added to it. Every engine loads a
model from its description, see `sbmlsim_compare.model.model_engine.load_model`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

__all__ = ["AbstractModel", "Source"]


@dataclass
class Source:
    """The source of a model: the path of its file or the SBML itself.

    Attributes:
        source: the source as it was given.
        path: the resolved path of the file, `None` for the SBML itself.
        content: the SBML itself, `None` for a path.
    """

    source: str
    path: Path | None = None
    content: str | None = None

    @classmethod
    def from_source(
        cls, source: Source | str | Path, base_dir: Path | None = None
    ) -> Source:
        """Resolve a source.

        Args:
            source: path of the model or the SBML itself.
            base_dir: directory a relative path is resolved against, the
                current working directory by default.

        Returns:
            The resolved source.

        Raises:
            OSError: if the path of the source does not exist.
        """
        if isinstance(source, Source):
            return source
        if isinstance(source, str) and source.lstrip().startswith("<"):
            return Source(source, None, source)
        path = (Path(base_dir) / Path(source) if base_dir else Path(source)).resolve()
        if not path.exists():
            raise OSError(f"Path '{path}' for model source '{source}' does not exist.")
        return Source(str(source), path, None)


class AbstractModel:
    """The description of a model, see the module.

    Attributes:
        source: the source of the SBML.
        sid: id of the model.
        name: name of the model.
        base_path: directory a relative path is resolved against.
        changes: target -> value in the unit of the target in the model, set
            before the initialization of every simulation of the model unless
            the simulation sets the target.
        selections: the selections of the simulations, `None` for the default
            selections of the engine.
        parameters: constant parameters which are added to the model, by their
            id and value.
    """

    def __init__(
        self,
        source: str | Path | Source,
        sid: str | None = None,
        name: str | None = None,
        base_path: Path | None = None,
        changes: Mapping[str, float] | None = None,
        selections: list[str] | None = None,
        parameters: Mapping[str, float] | None = None,
    ) -> None:
        """Create the description of a model, see the class.

        Raises:
            OSError: if the path of the source does not exist.
        """
        self.sid = sid
        self.name = name
        self.base_path = base_path
        self.source: Source = Source.from_source(source, base_dir=base_path)
        self.changes: dict[str, float] = {
            k: float(v) for k, v in (changes or {}).items()
        }
        self.selections = selections
        self.parameters: dict[str, float] = dict(parameters or {})

    def __repr__(self) -> str:
        """Get the representation."""
        return f"SBML({self.source.source[:80]}, changes={len(self.changes)})"

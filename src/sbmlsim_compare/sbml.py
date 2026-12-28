"""The SBML of a model as text, read by sbmlsim-core.

The SBML of a model is text which sbmlsim-core reads in Rust: `read_sbml_file`
reads a file in the encoding of its XML declaration, `flat` flattens a
hierarchical model (the package `comp`), `with_parameters` adds constant
parameters to it and `model_info` answers what the model holds (its entities,
rules, initial assignments, reactions and events, `modelinfo/1`), from which
the symbols of a model are derived (`sbmlsim_compare.model.symbols`).
"""

from __future__ import annotations

import codecs
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

import sbmlsim_core

from sbmlsim_compare.engine import UnsupportedModelError

#: the encoding of an XML declaration
_ENCODING = re.compile(
    rb'^(?:\xef\xbb\xbf)?\s*<\?xml[^>]*?encoding\s*=\s*["\']([A-Za-z0-9._-]+)["\']'
)

#: the encoding of the XML declaration of a text
_DECLARED = re.compile(r'^(\s*<\?xml[^>]*?encoding\s*=\s*["\'])[A-Za-z0-9._-]+(["\'])')

#: the namespace of the package `comp` of hierarchical models
_COMP_NS: Final = "http://www.sbml.org/sbml/level3/version1/comp/version1"

#: the attribute of a unit of the kind celsius as libsbml writes it, also into a
#: document it converted to level 3, whose units keep the kind
_LIBSBML_CELSIUS = re.compile(r'(<unit\b[^>]*\bkind=")Celsius(")')

#: what sbmlsim-core read of the SBML read last, by the text, see `model_info`
_INFO: dict[str, dict[str, Any]] = {}

#: the number of texts `_INFO` keeps
_INFO_SIZE: Final = 8


def read_sbml_file(path: Path) -> str:
    """Read an SBML file in the encoding of its XML declaration, UTF-8 without one.

    A byte order mark of UTF-8 is dropped, a file with the byte order mark
    of UTF-16 is read as UTF-16, and every line end is LF, as XML reads it.
    The SBML is text, which libsbml and the engines read as UTF-8, so the XML
    declaration of a file of another encoding names UTF-8 in it.

    Args:
        path: the SBML file.

    Returns:
        The SBML.

    Raises:
        ValueError: for an encoding which python does not know.
    """
    data = path.read_bytes()
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = "utf-16"
    else:
        match = _ENCODING.match(data)
        encoding = match.group(1).decode("ascii") if match else "utf-8"
    if encoding.lower().replace("_", "-") in ("utf-8", "utf8"):
        return _xml_line_ends(data.decode("utf-8-sig"))
    try:
        text = data.decode(encoding)
    except LookupError as err:
        raise ValueError(
            f"The SBML file '{path}' declares the encoding '{encoding}', which is "
            f"no encoding python knows."
        ) from err
    return _xml_line_ends(_DECLARED.sub(r"\1UTF-8\2", text, count=1))


def _xml_line_ends(text: str) -> str:
    """Get a text with every line end of CR LF or CR as LF, as XML reads them."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def is_hierarchical(sbml: str) -> bool:
    """Check whether an SBML declares the package `comp` of hierarchical models."""
    return _COMP_NS in sbml


def flat(
    sbml: str, label: str, path: Path | None, base_path: Path | None = None
) -> tuple[str, bool]:
    """Get an SBML flat.

    A hierarchical model (the package `comp`) is flattened by sbmlsim-core
    (`sbmlsim_core.flatten_comp`, as the specification of the package and
    libSBML flatten it), the documents of its external model definitions read
    relative to the file of the model, else to `base_path`, else to the
    current directory.

    Args:
        sbml: the SBML.
        label: the name of the model in a message.
        path: the file of the SBML, which its submodels are relative to.
        base_path: the directory a hierarchical model given as a string
            resolves its submodels against.

    Returns:
        The SBML and whether the model was hierarchical.

    Raises:
        UnsupportedModelError: if the model cannot be flattened.
    """
    if not is_hierarchical(sbml):
        return sbml, False
    directory = (
        path.parent if path is not None else (base_path or Path.cwd())
    ).resolve()

    def source(name: str) -> str:
        return read_sbml_file(directory / name)

    try:
        flattened = str(sbmlsim_core.flatten_comp(sbml, sources=source))
    except sbmlsim_core.CompileError as err:
        raise UnsupportedModelError(
            f"The hierarchical model '{label}' cannot be flattened: {err}"
        ) from err
    return flattened, flattened != sbml


def with_parameters(sbml: str, parameters: Mapping[str, float] | None) -> str:
    """Get an SBML with constant parameters added to it.

    The parameters are written into the text as constant parameters of their
    values, every other byte of the text as it is
    (`sbmlsim_core.with_parameters`).

    Raises:
        ValueError: if the model already has an entity of the id of a
            parameter.
    """
    if not parameters:
        return sbml
    return str(
        sbmlsim_core.with_parameters(
            sbml, [(pid, float(value)) for pid, value in parameters.items()]
        )
    )


def unit_kinds(sbml: str) -> str:
    """Get an SBML with the unit kind celsius spelled as the specification spells it.

    libsbml writes the kind of a unit of SBML Level 2 Version 1 in degrees
    Celsius as `Celsius`, also when it writes a model it read or converted to
    level 3, while SBML names it `celsius`, which the compiler of sbmlsim-core
    reads as the temperature on the Celsius scale. Every other text is
    unchanged.
    """
    if "Celsius" not in sbml:
        return sbml
    return _LIBSBML_CELSIUS.sub(r"\1celsius\2", sbml)


def model_info(sbml: str, label: str = "model") -> dict[str, Any]:
    """Get what sbmlsim-core reads of the model of an SBML, `modelinfo/1`.

    The units, entities, rules, initial assignments, reactions and events of
    the model, read in Rust from the text. The answer of the texts read last
    is kept, a model loaded again reads nothing; it is data, which a caller
    does not change.

    Args:
        sbml: the SBML, flat.
        label: the name of the model in a message.

    Returns:
        The information, see `sbmlsim_core.model_info`.

    Raises:
        UnsupportedModelError: if sbmlsim-core cannot read the SBML.
    """
    info = _INFO.get(sbml)
    if info is not None:
        return info
    try:
        info = sbmlsim_core.model_info(sbml)
    except sbmlsim_core.CompileError as err:
        raise UnsupportedModelError(
            f"sbmlsim-core cannot read the model '{label}': {err}"
        ) from err
    if len(_INFO) >= _INFO_SIZE:
        _INFO.pop(next(iter(_INFO)))
    _INFO[sbml] = info
    return info

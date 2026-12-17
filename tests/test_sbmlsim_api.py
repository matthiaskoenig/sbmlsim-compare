"""sbmlsim-compare builds on the public names of sbmlsim only.

Every name of sbmlsim the package, the tests, the examples and the scripts
use is collected from their syntax trees as `parent:child`, every step of its
path: `from sbmlsim.a import b` is `sbmlsim:a` and `sbmlsim.a:b`, and an import
binds a name to its path in sbmlsim (`import sbmlsim.a.b` binds `sbmlsim`,
`import sbmlsim.a.b as x` binds `x`, `from sbmlsim.a import b as c` binds `c`
whether `b` is a module, a class, a function or a constant), so every
attribute chain rooted at such a name is followed to its end:
`sbmlsim.a.b._c`, `model.model_sbml._flatten` and `SBMLModel._planning` are
all names of sbmlsim. A name set or read by its text (`setattr(parallel,
"pool", ...)`, `monkeypatch.setattr("sbmlsim.a.b", ...)`) and the code of a
script in a string, which a test runs in a process of its own, are scanned as
well. No component may be private (a leading underscore, dunders such as
`__version__` excepted), no module of sbmlsim may be imported by its name as
text (`importlib.import_module`, `__import__`), which the syntax tree cannot
follow, and the set must be the committed `sbmlsim_api.txt`, so a new
dependency on sbmlsim is a visible change of that file;
`python -m tests.test_sbmlsim_api` writes it and the table of the names in
`docs/public-api.md`.

The names must hold against the stable API of sbmlsim, the names sbmlsim
keeps within a minor (`docs/api-stability.md` and `tests/test_api_stability.py`
of sbmlsim), whose list is copied into `sbmlsim_stable_api.txt`
(`python -m tests.test_sbmlsim_api --stable <sbmlsim checkout>`): every name
in use is a stable name, a module on the path of one, or an attribute of a
stable object which is no part of sbmlsim (e.g. `dict.get`), except the
names below `UNSTABLE`, each with its reason (e.g. the runners of sbmlsim's
PEtab corpora which the runners of the PEtab corpora of this package reuse);
and every name resolves in the installed sbmlsim.
"""

import ast
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

#: the root of the repository
ROOT = Path(__file__).resolve().parents[1]

#: the directories whose python files are scanned
SCANNED = ("src", "tests", "examples", "scripts")

#: the files not scanned: the scripts which recorded the results of
#: libroadrunner before the switch to the engine core (`records/before-switch`)
#: run in the environment of sbmlsim 0.59, a release with libroadrunner, and use
#: names of sbmlsim which later releases remove; they are a tool of that
#: environment, not users of the sbmlsim the package builds on
EXCLUDED = ("scripts/record_*.py", "scripts/recording/*.py")

#: the committed list of the names of sbmlsim the repository uses
API_FILE = ROOT / "sbmlsim_api.txt"

#: the copy of the stable API of sbmlsim
STABLE_FILE = ROOT / "sbmlsim_stable_api.txt"

#: the paths of sbmlsim outside its stable API which the package uses, with
#: the reason: a change of them is a change of this package to follow
UNSTABLE: dict[str, str] = {
    "sbmlsim.simulator.simulator.plan_key": "the comparison uses the same content "
    "key as the core for repeated simulation plans",
    "sbmlsim.simulator.simulator.PLAN_CACHE": "use the same per-model limit for all engines",
    "sbmlsim.fit.petab_v2": "the PEtab corpora are read, converted and evaluated "
    "by the core as sbmlsim's own runners of the PEtab test suite and the "
    "benchmark collection do (`sbmlsim_compare.corpora.petab`)",
    "sbmlsim.credibility": "the current results of the records of the battery "
    "of sbmlsim are the battery of sbmlsim itself on the core "
    "(`sbmlsim_compare.records.produce`)",
    "sbmlsim.run": "the fit the battery of the toy credibility package adopts "
    "is the one of sbmlsim's tests (`sbmlsim_compare.records.produce`)",
    "sbmlsim.sensitivity": "the current results of the records of "
    "`parameters_from_sbml` are that function itself on the core "
    "(`sbmlsim_compare.records.produce`)",
    "sbmlsim.simulator.scales": "the current results of the records of "
    "`typical_scales` are that function itself on the core "
    "(`sbmlsim_compare.records.produce`)",
    "sbmlsim.serve": "the current tolerances of the record of the panels are "
    "the ones of sbmlsim's export of the panel bundles "
    "(`sbmlsim_compare.records.produce`), and the simulation of a panel of the "
    "complex models is resolved as its service resolves it "
    "(`sbmlsim_compare.corpora.releases`)",
    "sbmlsim.verify": "the current dumps of the record of `verify` are read "
    "with sbmlsim's own reader (`sbmlsim_compare.records.produce`)",
    "sbmlsim.simulator.executor_core": "the task of the native benchmark carries "
    "the request of `simulation/1` sbmlsim sends to the engine for a plan "
    "(`request_of`), which the Rust path sends to the crates of sbmlsim-core "
    "(`sbmlsim_compare.native.tasks`)",
    "sbmlsim.webapp": "a variant of the complex models which no panel shows is "
    "simulated by the default panel of sbmlsim's web app "
    "(`sbmlsim_compare.corpora.releases`)",
    "sbmlsim.panel": "the simulations of the complex models are the panels "
    "their SBML declares, with the knobs at their defaults "
    "(`sbmlsim_compare.corpora.releases`)",
    "sbmlsim.panel_sbml": "the panels of the complex models are read from the "
    "annotation of their SBML (`sbmlsim_compare.corpora.releases`)",
}

#: the page of the documentation whose last section is the table of the list
API_PAGE = ROOT / "docs" / "public-api.md"

#: the heading of that section, which runs to the end of the page
NAMES_HEADING = "## The names in use"


def _private(part: str) -> bool:
    """Whether a component of a name is private: a leading underscore, not a dunder."""
    return part.startswith("_") and not (part.startswith("__") and part.endswith("__"))


def _of_sbmlsim(name: str) -> bool:
    """Whether a dotted name is sbmlsim or in it (and not, e.g., sbmlsim_compare)."""
    return name == "sbmlsim" or name.startswith("sbmlsim.")


def _steps(path: str) -> Iterator[str]:
    """Get every step of a dotted path of sbmlsim as `parent:child`."""
    parts = path.split(".")
    for k in range(1, len(parts)):
        yield f"{'.'.join(parts[:k])}:{parts[k]}"


#: the functions which import a module by its name
IMPORTERS = ("import_module", "__import__")

#: the functions which read or write an attribute by its name
ACCESSORS = ("setattr", "getattr", "delattr", "hasattr")


def _bindings(tree: ast.Module) -> dict[str, str]:
    """Get every name an import binds to sbmlsim or to a name of it, by its path.

    `import sbmlsim.a.b` binds `sbmlsim`, `import sbmlsim.a.b as x` binds `x`
    to `sbmlsim.a.b` and `from sbmlsim.a import b as c` binds `c` to
    `sbmlsim.a.b`, whether `b` is a module, a class, a function or a constant.
    """
    bound: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            if _of_sbmlsim(node.module):
                for alias in node.names:
                    bound[alias.asname or alias.name] = f"{node.module}.{alias.name}"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if _of_sbmlsim(alias.name):
                    if alias.asname:
                        bound[alias.asname] = alias.name
                    else:
                        bound["sbmlsim"] = "sbmlsim"
    return bound


def _path(node: ast.expr, bound: dict[str, str]) -> str | None:
    """Get the path of sbmlsim of an attribute chain rooted at a bound name."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name) or node.id not in bound:
        return None
    return ".".join([bound[node.id], *reversed(parts)])


def _called(node: ast.Call) -> str:
    """Get the name of the function a call calls, e.g. `setattr` of `monkeypatch.setattr`."""
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def _text(node: ast.AST) -> str | None:
    """Get the text of a string constant."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _names(tree: ast.Module) -> Iterator[str]:
    """Get the names of sbmlsim a module uses, as `parent:child`, see the module."""
    bound = _bindings(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            if _of_sbmlsim(node.module):
                for alias in node.names:
                    yield from _steps(f"{node.module}.{alias.name}")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if _of_sbmlsim(alias.name):
                    yield from _steps(alias.name)
        elif isinstance(node, ast.Attribute):
            path = _path(node, bound)
            if path is not None:
                yield from _steps(path)
        elif isinstance(node, ast.Call) and _called(node) in ACCESSORS and node.args:
            # `setattr(module, "name", ...)` and `setattr("sbmlsim.a.name", ...)`
            first = node.args[0]
            target = _text(first)
            if target is not None and _of_sbmlsim(target):
                yield from _steps(target)
            elif len(node.args) >= 2 and (name := _text(node.args[1])) is not None:
                path = _path(first, bound)
                if path is not None:
                    yield from _steps(f"{path}.{name}")
        elif (text := _text(node)) is not None and "sbmlsim" in text:
            # the code of a script which a test runs in a process of its own
            if "import" not in text:
                continue
            try:
                script = ast.parse(text)
            except SyntaxError:
                continue
            yield from _names(script)


def _dynamic(tree: ast.Module) -> Iterator[str]:
    """Get the modules of sbmlsim a module imports by their names as text.

    `importlib.import_module("sbmlsim...")` and `__import__("sbmlsim...")`
    reach a module the syntax tree cannot follow, so they are refused.
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _called(node) in IMPORTERS and node.args:
            module = _text(node.args[0])
            if module is not None and _of_sbmlsim(module):
                yield module
        elif (text := _text(node)) is not None and "sbmlsim" in text and "(" in text:
            try:
                script = ast.parse(text)
            except SyntaxError:
                continue
            yield from _dynamic(script)


def _scanned() -> Iterator[ast.Module]:
    """Get the syntax tree of every python file of the repository which is scanned."""
    for directory in SCANNED:
        for path in sorted((ROOT / directory).rglob("*.py")):
            # this module names private names in the test of the scan
            if path == Path(__file__).resolve():
                continue
            if any(path.relative_to(ROOT).match(pattern) for pattern in EXCLUDED):
                continue
            yield ast.parse(path.read_text(encoding="utf-8"))


def used_names() -> set[str]:
    """Get every name of sbmlsim the repository uses, see the module."""
    return {name for tree in _scanned() for name in _names(tree)}


def _privates(names: Iterator[str] | set[str]) -> list[str]:
    """Get the names which have a private component."""
    return sorted(
        name
        for name in names
        if any(_private(part) for part in name.replace(":", ".").split("."))
    )


def test_no_private_name_of_sbmlsim_is_used() -> None:
    private = _privates(used_names())
    assert not private, f"private names of sbmlsim: {private}"


def test_no_module_of_sbmlsim_is_imported_by_its_name() -> None:
    dynamic = sorted({module for tree in _scanned() for module in _dynamic(tree)})
    assert not dynamic, f"modules of sbmlsim imported by their names: {dynamic}"


def test_the_names_of_sbmlsim_are_the_committed_list() -> None:
    expected = API_FILE.read_text(encoding="utf-8").splitlines()
    used = sorted(used_names())
    added = sorted(set(used) - set(expected))
    removed = sorted(set(expected) - set(used))
    assert used == expected, (
        f"the names of sbmlsim changed, added {added}, removed {removed}; "
        f"write the list with `python -m tests.test_sbmlsim_api`"
    )


def stable_names() -> set[str]:
    """Get the copy of the stable API of sbmlsim, without its comments."""
    return {
        line
        for line in STABLE_FILE.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    }


def _covered(name: str, stable: set[str]) -> bool:
    """Whether a name in use is held by the stable API of sbmlsim or by `UNSTABLE`."""
    parent, _, child = name.partition(":")
    path = f"{parent}.{child}"
    if name in stable:
        return True
    parents = {s.partition(":")[0] for s in stable}
    leaves = {s.replace(":", ".") for s in stable}
    # a module on the path of a stable name, or an attribute of a stable object
    if any(p == path or p.startswith(f"{path}.") for p in parents) or parent in leaves:
        return True
    return any(
        path == u or path.startswith(f"{u}.") or u.startswith(f"{path}.")
        for u in UNSTABLE
    )


def test_the_names_in_use_are_stable_names_of_sbmlsim() -> None:
    stable = stable_names()
    outside = sorted(n for n in used_names() if not _covered(n, stable))
    assert not outside, f"names of sbmlsim outside its stable API: {outside}"


def _resolve(path: str) -> object:
    """Get the object of a dotted path of sbmlsim, importing its modules."""
    import importlib

    parts = path.split(".")
    for k in range(len(parts), 0, -1):
        try:
            value: object = importlib.import_module(".".join(parts[:k]))
        except ImportError:
            continue
        for part in parts[k:]:
            value = getattr(value, part)
        return value
    raise ImportError(path)


def test_every_name_in_use_resolves_in_the_installed_sbmlsim() -> None:
    missing = []
    for name in sorted(used_names()):
        parent, _, child = name.partition(":")
        try:
            owner = _resolve(parent)
            if not hasattr(owner, child):
                _resolve(f"{parent}.{child}")
        except ImportError, AttributeError:
            missing.append(name)
    assert not missing, f"names of sbmlsim which do not resolve: {missing}"


def test_the_coverage_of_a_name() -> None:
    stable = {"sbmlsim.model:SBMLModel", "sbmlsim.console:console"}
    assert _covered("sbmlsim.model:SBMLModel", stable)
    assert _covered("sbmlsim:model", stable)
    assert _covered("sbmlsim.console.console:log", stable)
    assert _covered("sbmlsim.fit.petab_v2.core:evaluate", stable)
    assert not _covered("sbmlsim.model:load_model", stable)
    assert not _covered("sbmlsim:memory", stable)


def write_stable(checkout: Path) -> None:
    """Copy the stable API of a checkout of sbmlsim into `STABLE_FILE`."""
    import subprocess

    source = checkout / "tests" / "test_api_stability.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    names: tuple[str, ...] = ()
    for node in tree.body:
        if (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "STABLE_API"
            and node.value is not None
        ):
            names = ast.literal_eval(node.value)
    commit = subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    header = [
        "# The stable API of sbmlsim (`STABLE_API` of `tests/test_api_stability.py` and the page",
        "# `docs/api-stability.md` of sbmlsim), one `parent:child` per step of a path, copied from",
        f"# sbmlsim at {commit} by",
        "# `python -m tests.test_sbmlsim_api --stable <sbmlsim checkout>`; see tests/test_sbmlsim_api.py.",
    ]
    STABLE_FILE.write_text("\n".join([*header, *sorted(names)]) + "\n", "utf-8")


def names_table(names: list[str]) -> str:
    """Get the section of the page of the documentation which lists the names."""
    by_module: dict[str, list[str]] = {}
    for name in names:
        module, _, attribute = name.partition(":")
        by_module.setdefault(module, []).append(attribute)
    rows = "".join(
        f"| `{module}` | {', '.join(f'`{a}`' for a in attributes)} |\n"
        for module, attributes in sorted(by_module.items())
    )
    return f"{NAMES_HEADING}\n\n| Module | Names |\n|---|---|\n{rows}"


def _page_with(names: list[str]) -> str:
    """Get the page of the documentation with the section of the names."""
    page = API_PAGE.read_text(encoding="utf-8")
    return page[: page.index(NAMES_HEADING)] + names_table(names)


def test_the_documentation_lists_the_committed_names() -> None:
    names = API_FILE.read_text(encoding="utf-8").splitlines()
    assert API_PAGE.read_text(encoding="utf-8") == _page_with(names), (
        "write the page with `python -m tests.test_sbmlsim_api`"
    )


def test_the_scan_finds_an_import_a_module_and_its_attributes() -> None:
    tree = ast.parse(
        "from sbmlsim import parallel\n"
        "from sbmlsim.simulation import Simulation as S\n"
        "import sbmlsim.simulator.plan as plan_module\n"
        "parallel.pool(2)\n"
        "plan_module.Plan\n"
        "monkeypatch.setattr(parallel, '_CACHE', {})\n"
        "SCRIPT = 'from sbmlsim.units import ureg\\n'\n"
    )
    assert set(_names(tree)) == {
        "sbmlsim:parallel",
        "sbmlsim.parallel:pool",
        "sbmlsim.parallel:_CACHE",
        "sbmlsim:units",
        "sbmlsim.units:ureg",
        "sbmlsim:simulation",
        "sbmlsim.simulation:Simulation",
        "sbmlsim:simulator",
        "sbmlsim.simulator:plan",
        "sbmlsim.simulator.plan:Plan",
    }
    assert _private("_flatten")
    assert not _private("__version__")


#: a private name of sbmlsim reached through every form of an import, each of
#: which the scan flags
PRIVATE_FORMS = {
    "a name of a module": "from sbmlsim.model.model_sbml import _flatten\n",
    "a private module": "from sbmlsim import _forkserver\n",
    "a plain import of a module": (
        "import sbmlsim.model.model_sbml\nsbmlsim.model.model_sbml._flatten('')\n"
    ),
    "a plain import of the package": "import sbmlsim\nsbmlsim._anything\n",
    "an alias of a module": ("import sbmlsim.model.model_sbml as m\nm._flatten('')\n"),
    "a chain from a package": "from sbmlsim import model\nmodel.model_sbml._flatten\n",
    "a member of a class": "from sbmlsim.model import SBMLModel\nSBMLModel._planning\n",
    "a member of an aliased class": (
        "from sbmlsim.model import SBMLModel as M\nM()._planning\nM._planning\n"
    ),
    "a member of a function": (
        "from sbmlsim.simulator.plans import compile_scan\ncompile_scan._cache\n"
    ),
    "an attribute by its name": (
        "from sbmlsim import parallel\nmonkeypatch.setattr(parallel, '_CACHE', {})\n"
    ),
    "a chain by its name": (
        "from sbmlsim import model\ngetattr(model.model_sbml, '_flatten')\n"
    ),
    "a path by its name": "monkeypatch.setattr('sbmlsim.parallel._CACHE', {})\n",
    "the code of a script": "SCRIPT = 'import sbmlsim\\nsbmlsim._x\\n'\n",
}

#: a module of sbmlsim imported by its name, which the scan refuses
DYNAMIC_FORMS = {
    "import_module": "import importlib\nimportlib.import_module('sbmlsim.model')\n",
    "a bare import_module": (
        "from importlib import import_module\nimport_module('sbmlsim')\n"
    ),
    "__import__": "__import__('sbmlsim.parallel')\n",
    "the code of a script": "SCRIPT = '__import__(\\'sbmlsim.parallel\\')\\n'\n",
}


@pytest.mark.parametrize("form", list(PRIVATE_FORMS))
def test_a_private_name_is_flagged_in_every_form(form: str) -> None:
    assert _privates(set(_names(ast.parse(PRIVATE_FORMS[form])))), form


@pytest.mark.parametrize("form", list(DYNAMIC_FORMS))
def test_an_import_by_its_name_is_flagged(form: str) -> None:
    assert list(_dynamic(ast.parse(DYNAMIC_FORMS[form]))), form


def test_the_package_itself_is_no_name_of_sbmlsim() -> None:
    tree = ast.parse(
        "import sbmlsim_compare\nfrom sbmlsim_compare import engine\n"
        "engine._import_optional\nimport_module('sbmlsim_compare._x')\n"
    )
    assert not set(_names(tree))
    assert not list(_dynamic(tree))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--stable":
        write_stable(Path(sys.argv[2]))
        sys.stdout.write(f"{STABLE_FILE}\n")
        raise SystemExit(0)
    used = sorted(used_names())
    API_FILE.write_text("".join(f"{n}\n" for n in used), "utf-8")
    API_PAGE.write_text(_page_with(used), "utf-8")
    sys.stdout.write(f"{API_FILE}\n{API_PAGE}\n")

"""sbmlsim-compare builds on the public names of sbmlsim only.

Every import of sbmlsim in the package, the tests, the examples and the
scripts is collected from their syntax trees: `from sbmlsim.a import b` is
`sbmlsim.a:b`, a module of sbmlsim bound to a name (`from sbmlsim import
parallel`, `import sbmlsim.simulator.plan as plan`) is `sbmlsim:parallel` and
`sbmlsim.simulator:plan`, and every attribute read from such a module is
`sbmlsim.parallel:pool`, also a name set or read by its text on such a module
(`monkeypatch.setattr(parallel, "pool", ...)`); the code of a script in a
string, which a test runs in a process of its own, is scanned as well. No path
component and no name may be private (a
leading underscore, dunders such as `__version__` excepted), and the set must
be the committed `sbmlsim_api.txt`, so a new dependency on sbmlsim is a
visible change of that file; `python -m tests.test_sbmlsim_api` writes it.
"""

import ast
import importlib.util
import sys
from collections.abc import Iterator
from pathlib import Path

#: the root of the repository
ROOT = Path(__file__).resolve().parents[1]

#: the directories whose python files are scanned
SCANNED = ("src", "tests", "examples", "scripts")

#: the committed list of the names of sbmlsim the repository uses
API_FILE = ROOT / "sbmlsim_api.txt"


def _is_module(name: str) -> bool:
    """Whether a dotted name of sbmlsim is a module (and not a name in one)."""
    try:
        return importlib.util.find_spec(name) is not None
    except ModuleNotFoundError:
        return False


def _private(part: str) -> bool:
    """Whether a component of a name is private: a leading underscore, not a dunder."""
    return part.startswith("_") and not (part.startswith("__") and part.endswith("__"))


def _names(tree: ast.Module) -> Iterator[str]:
    """Get the names of sbmlsim a module imports, as `module:name`."""
    modules: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            if node.module != "sbmlsim" and not node.module.startswith("sbmlsim."):
                continue
            for alias in node.names:
                yield f"{node.module}:{alias.name}"
                full = f"{node.module}.{alias.name}"
                if _is_module(full):
                    modules[alias.asname or alias.name] = full
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name != "sbmlsim" and not alias.name.startswith("sbmlsim."):
                    continue
                parent, _, child = alias.name.rpartition(".")
                if parent:
                    yield f"{parent}:{child}"
                if alias.asname:
                    modules[alias.asname] = alias.name
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in modules
        ):
            yield f"{modules[node.value.id]}:{node.attr}"
        elif (
            isinstance(node, ast.Call)
            and len(node.args) >= 2
            and isinstance(node.args[0], ast.Name)
            and node.args[0].id in modules
            and isinstance(node.args[1], ast.Constant)
            and isinstance(node.args[1].value, str)
            and _called(node) in ("setattr", "getattr", "delattr", "hasattr")
        ):
            yield f"{modules[node.args[0].id]}:{node.args[1].value}"
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and "import" in node.value
            and "sbmlsim" in node.value
        ):
            try:
                script = ast.parse(node.value)
            except SyntaxError:
                continue
            yield from _names(script)


def _called(node: ast.Call) -> str:
    """Get the name of the function a call calls, e.g. `setattr` of `monkeypatch.setattr`."""
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def used_names() -> set[str]:
    """Get every name of sbmlsim the repository uses, see the module."""
    names: set[str] = set()
    for directory in SCANNED:
        for path in sorted((ROOT / directory).rglob("*.py")):
            # this module names private names in the test of the scan
            if path == Path(__file__).resolve():
                continue
            names.update(_names(ast.parse(path.read_text(encoding="utf-8"))))
    return names


def test_no_private_name_of_sbmlsim_is_used() -> None:
    private = sorted(
        name
        for name in used_names()
        if any(_private(part) for part in name.replace(":", ".").split("."))
    )
    assert not private, f"private names of sbmlsim: {private}"


def test_the_names_of_sbmlsim_are_the_committed_list() -> None:
    expected = API_FILE.read_text(encoding="utf-8").splitlines()
    used = sorted(used_names())
    added = sorted(set(used) - set(expected))
    removed = sorted(set(expected) - set(used))
    assert used == expected, (
        f"the names of sbmlsim changed, added {added}, removed {removed}; "
        f"write the list with `python -m tests.test_sbmlsim_api`"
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
        "sbmlsim.units:ureg",
        "sbmlsim.simulation:Simulation",
        "sbmlsim.simulator:plan",
        "sbmlsim.simulator.plan:Plan",
    }
    assert _private("_flatten")
    assert not _private("__version__")


if __name__ == "__main__":
    API_FILE.write_text("".join(f"{n}\n" for n in sorted(used_names())), "utf-8")
    sys.stdout.write(f"{API_FILE}\n")

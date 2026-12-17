"""The palette of the static figures is the light palette of the dashboard."""

from __future__ import annotations

import ast
import json
import os
import re
import urllib.request
from pathlib import Path

import pytest

from sbmlsim_compare import agreement, benchmark, palette

DATA_JS = Path(__file__).parents[1] / "docs" / "dashboard" / "data.js"


def dashboard_palette() -> dict[str, dict[str, str]]:
    """The `ENGINE_COLORS` of the dashboard, read from its source."""
    source = DATA_JS.read_text(encoding="utf-8")
    block = source[source.index("export const ENGINE_COLORS = {") :]
    block = block[: block.index("};")]
    return {
        engine: {"light": light, "dark": dark}
        for engine, light, dark in re.findall(
            r'(\w+): \{ light: "(#[0-9a-f]{6})", dark: "(#[0-9a-f]{6})" \}', block
        )
    }


def test_the_static_figures_take_the_light_colours_of_the_dashboard() -> None:
    """An engine is one colour on every page of the site."""
    colours = dashboard_palette()
    assert set(colours) == {"core", "roadrunner", "copasi", "amici", "opencor"}
    assert dict(palette.ENGINE_COLOURS) == {e: c["light"] for e, c in colours.items()}


def test_the_pages_name_the_engines_as_the_dashboard() -> None:
    """An engine has one name on every page of the site, its tables and its figures."""
    source = DATA_JS.read_text(encoding="utf-8")
    line = next(
        line for line in source.splitlines() if "export const ENGINE_NAMES" in line
    )
    names = dict(re.findall(r'(\w+): "([^"]+)"', line))
    assert dict(palette.ENGINE_NAMES) == names
    assert benchmark.engine_label(benchmark.Engine.CORE) == "sbmlsim-core"
    assert benchmark.engine_label(benchmark.Engine.COPASI) == "COPASI"
    assert palette.engine_name("unknown") == "unknown"


def test_the_figures_draw_with_the_palette() -> None:
    """The engine benchmark and the agreement report colour an engine by the palette."""
    # the JIT of the core is the engine core, in its colour
    assert {e.value: c for e, c in benchmark.ENGINE_COLOURS.items()} == {
        **palette.ENGINE_COLOURS,
        "core-jit": palette.ENGINE_COLOURS["core"],
    }
    assert palette.engine_colour("core (rust)") == palette.UNKNOWN_COLOUR
    report = (
        Path(__file__).parents[1] / "docs" / "agreement" / "sbmlsim" / "agreement.json"
    )
    data = json.loads(report.read_text(encoding="utf-8"))
    spec = agreement.figure(data).to_json()
    for column, entry in data["engines"].items():
        if column != "core":
            assert palette.engine_colour(entry.get("engine", column)) in spec


#: the script of sbmlsim-core which draws its own benchmark of the hosts
CORE_SCRIPT = "scripts/bench_figure.py"

#: the script on the default branch of sbmlsim-core
CORE_SCRIPT_URL = (
    "https://raw.githubusercontent.com/matthiaskoenig/sbmlsim-core/develop/"
    + CORE_SCRIPT
)


def core_palette(source: str) -> dict[str, dict[str, str]] | None:
    """The `ENGINE_COLORS` of the benchmark script of sbmlsim-core, `None` without one."""
    for node in ast.parse(source).body:
        if isinstance(node, ast.AnnAssign) and node.value is not None:
            target, value = node.target, node.value
        elif isinstance(node, ast.Assign):
            target, value = node.targets[0], node.value
        else:
            continue
        if isinstance(target, ast.Name) and target.id == "ENGINE_COLORS":
            return ast.literal_eval(value)
    return None


def _core_checkout() -> Path:
    """A checkout of sbmlsim-core, `SBMLSIM_CORE_CHECKOUT` or the one next to this one."""
    named = os.environ.get("SBMLSIM_CORE_CHECKOUT")
    return Path(named) if named else Path(__file__).parents[2] / "sbmlsim-core"


def test_the_benchmark_of_sbmlsim_core_draws_with_the_palette_of_a_checkout() -> None:
    """sbmlsim-core draws its benchmark of the hosts with the palette of the dashboard.

    The palette is copied into `scripts/bench_figure.py` of sbmlsim-core, so an engine is
    one colour in both repositories, light and dark; this reads a checkout of it.
    """
    script = _core_checkout() / CORE_SCRIPT
    if not script.exists():
        pytest.skip(f"no checkout of sbmlsim-core at {script.parents[1]}")
    colours = core_palette(script.read_text(encoding="utf-8"))
    if colours is None:
        pytest.skip(f"the checkout at {script.parents[1]} predates the shared palette")
    assert colours == dashboard_palette()


@pytest.mark.network
def test_the_benchmark_of_sbmlsim_core_draws_with_the_palette_of_its_branch() -> None:
    """The same on the default branch of sbmlsim-core, read from GitHub."""
    with urllib.request.urlopen(CORE_SCRIPT_URL, timeout=30) as response:
        source = response.read().decode("utf-8")
    assert core_palette(source) == dashboard_palette()

"""The palette of the static figures is the light palette of the dashboard."""

from __future__ import annotations

import json
import re
from pathlib import Path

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
    assert set(colours) == {"core", "roadrunner", "copasi", "amici"}
    assert dict(palette.ENGINE_COLOURS) == {e: c["light"] for e, c in colours.items()}


def test_the_figures_draw_with_the_palette() -> None:
    """The engine benchmark and the agreement report colour an engine by the palette."""
    assert {e.value: c for e, c in benchmark.ENGINE_COLOURS.items()} == dict(
        palette.ENGINE_COLOURS
    )
    assert palette.engine_colour("core (rust)") == palette.UNKNOWN_COLOUR
    report = (
        Path(__file__).parents[1] / "docs" / "agreement" / "sbmlsim" / "agreement.json"
    )
    data = json.loads(report.read_text(encoding="utf-8"))
    spec = agreement.figure(data).to_json()
    for column, entry in data["engines"].items():
        if column != "core":
            assert palette.engine_colour(entry.get("engine", column)) in spec

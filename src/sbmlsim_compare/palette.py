"""The colours of the engines in the static figures of the documentation.

The palette of the site is defined once, in `ENGINE_COLORS` of the dashboard
(`docs/dashboard/data.js`), with a value for the light and one for the dark
theme: each has a contrast of at least 3:1 against the backgrounds of its theme
and the five stay apart under deuteranopia, protanopia and tritanopia. The
static figures of the documentation (the engine benchmark and the agreement
reports) are drawn on white, so they take the light values, which
`tests/test_palette.py` keeps equal to the ones of the dashboard. An engine is
one colour on every page of the site, and on the benchmark of sbmlsim-core,
whose `scripts/bench_figure.py` carries a copy of the palette (both values of
every engine), which the same test compares with a checkout of sbmlsim-core
and, with `-m network`, with its default branch.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Final

#: the colour of every engine on a light background, `ENGINE_COLORS[engine].light`
#: of the dashboard
ENGINE_COLOURS: Final = MappingProxyType(
    {
        "core": "#1a71e6",
        "roadrunner": "#a95117",
        "copasi": "#219d7e",
        "amici": "#be7e09",
        "opencor": "#6c2c74",
    }
)

#: the colour of an engine the palette does not name, the grey of the dashboard
UNKNOWN_COLOUR: Final = "#666666"


def engine_colour(engine: str) -> str:
    """The colour of an engine in a static figure.

    Args:
        engine: the name of the engine, e.g. `roadrunner`.

    Returns:
        Its colour as `#rrggbb`, `UNKNOWN_COLOUR` for an engine without one.
    """
    return ENGINE_COLOURS.get(engine, UNKNOWN_COLOUR)

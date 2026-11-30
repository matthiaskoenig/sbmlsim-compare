"""The code of the documentation runs.

Every `python` block of a page runs in the order of the page, in one namespace
per page, so a page whose code is out of step with the package fails here.
"""

import re
from pathlib import Path

import pytest

#: the pages of the documentation
DOCS = Path(__file__).resolve().parents[2] / "docs"

#: a block of python code of a page
BLOCK = re.compile(r"^```python\n(.*?)^```$", re.MULTILINE | re.DOTALL)

#: the pages with python blocks
PAGES = sorted(
    path.name
    for path in DOCS.glob("*.md")
    if BLOCK.search(path.read_text(encoding="utf-8"))
)


def test_the_pages_with_code_are_found() -> None:
    assert PAGES == ["engines.md", "index.md", "measurement.md"]


@pytest.mark.parametrize("page", PAGES)
def test_the_code_of_a_page_runs(page: str) -> None:
    namespace: dict[str, object] = {}
    for k, block in enumerate(BLOCK.findall((DOCS / page).read_text(encoding="utf-8"))):
        exec(compile(block, f"{page}:{k}", "exec"), namespace)

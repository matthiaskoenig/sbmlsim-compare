"""The page which documents the slurm harness."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "docs/hpc.md"
SITES = ROOT / "scripts/slurm/sites"
KEY = re.compile(r"^(SITE_[A-Z0-9_]+)=", re.MULTILINE)


def test_the_page_documents_every_key_of_the_default_profile() -> None:
    page = PAGE.read_text()
    for key in sorted(KEY.findall((SITES / "default.env").read_text())):
        assert key in page, key


def test_the_page_names_every_script_of_the_harness() -> None:
    page = PAGE.read_text()
    for script in sorted(
        one.name for one in (ROOT / "scripts/slurm").iterdir() if one.is_file()
    ):
        assert script in page, script


def test_the_page_is_in_the_navigation() -> None:
    assert "hpc.md" in (ROOT / "zensical.toml").read_text()


def test_the_published_results_name_the_page() -> None:
    assert "hpc" in (ROOT / "docs/published-results.md").read_text()


def test_the_readme_names_the_page() -> None:
    assert "sbmlsim-compare/hpc/" in (ROOT / "README.md").read_text()


def test_the_page_carries_no_hard_line_wrap() -> None:
    # a paragraph, a list item or a table row is one line, so two prose lines
    # never follow one another outside a fence
    inside_fence = False
    previous = ""
    for number, line in enumerate(PAGE.read_text().splitlines(), start=1):
        if line.startswith("```"):
            inside_fence = not inside_fence
            previous = ""
            continue
        if inside_fence:
            continue
        prose = bool(line.strip()) and not line.lstrip().startswith(
            ("#", "-", "*", "|", ">", "1.")
        )
        assert not (prose and previous), f"line {number} continues the one before it"
        previous = line.strip() if prose else ""

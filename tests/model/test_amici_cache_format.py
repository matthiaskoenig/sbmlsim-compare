"""The compiled models of AMICI which the weekly run caches are keyed by the format of the cache."""

import re
from pathlib import Path

from sbmlsim_compare.model.model_amici import CACHE_FORMAT

WORKFLOW = Path(__file__).parents[2] / ".github" / "workflows" / "corpora.yml"


def test_the_cache_of_the_weekly_run_is_keyed_by_the_format() -> None:
    """A model of an older format is never loaded again, so its entry is not restored."""
    formats = re.findall(r"amici-models-(\d+)-", WORKFLOW.read_text(encoding="utf-8"))
    assert len(formats) == 3
    assert set(formats) == {str(CACHE_FORMAT)}

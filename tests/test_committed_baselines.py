"""The committed baselines of the corpora, and the engine core against sbmlsim's own baselines.

The engine core runs through sbmlsim in every runner of a corpus, so its
outcomes are the ones sbmlsim's own runners record: on the SBML Test Suite the
cases sbmlsim lists as its expected failures (1754 of 1789 pass), on the PEtab
test suite every case, and on the PEtab benchmark collection the problems
sbmlsim lists as its expected failures (`tests/data/sbmlsim_baselines`).
"""

import json
from pathlib import Path

import pytest

from sbmlsim_compare.backends import ENGINES
from sbmlsim_compare.corpora import CORPORA, corpus

#: the root of the repository
ROOT = Path(__file__).resolve().parents[1]

#: the committed baselines and the copies of sbmlsim's
BASELINES = ROOT / "baselines"
SBMLSIM = ROOT / "tests" / "data" / "sbmlsim_baselines"

#: every committed baseline
FILES = sorted(BASELINES.glob("*/*.json"))


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_there_is_a_baseline_of_every_corpus_and_engine() -> None:
    assert {(p.parent.name, p.stem) for p in FILES} == {
        (name, engine) for name in CORPORA for engine in ENGINES
    }


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_a_baseline_is_of_the_pinned_version_of_its_corpus(path: Path) -> None:
    baseline = _read(path)
    assert baseline["corpus"] == path.parent.name
    assert baseline["engine"] == path.stem
    assert baseline["version"] == corpus(path.parent.name).version
    assert baseline["n_models"] == len(baseline["outcomes"])
    assert baseline["n_passed"] == sum(
        v == "pass" for v in baseline["outcomes"].values()
    )
    assert list(baseline["outcomes"]) == sorted(baseline["outcomes"])


def _failures(outcomes: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in outcomes.items() if v != "pass"}


def test_the_core_has_the_outcomes_of_sbmlsim_on_the_sbml_testsuite() -> None:
    ours = _read(BASELINES / "sbml-testsuite" / "core.json")
    theirs = _read(SBMLSIM / "testsuite_baseline.json")
    assert ours["version"] == theirs["suite_commit"]
    assert (ours["n_models"], ours["n_passed"]) == (
        theirs["n_cases"],
        theirs["n_passed"],
    )
    assert (ours["n_models"], ours["n_passed"]) == (1789, 1754)
    assert _failures(ours["outcomes"]) == theirs["expected_failures"]


def test_the_core_passes_the_petab_testsuite_as_in_sbmlsim() -> None:
    ours = _read(BASELINES / "petab-testsuite" / "core.json")
    theirs = _read(SBMLSIM / "petab_baseline.json")
    assert ours["version"] == theirs["suite_commit"]
    assert theirs["expected_failures"] == {}
    # the cases of the models; sbmlsim's baseline counts its math cases too,
    # and one case whose conversion failed is no case of either
    assert _failures(ours["outcomes"]) == {}


def test_the_core_has_the_outcomes_of_sbmlsim_on_the_benchmark_collection() -> None:
    ours = _read(BASELINES / "petab-benchmark" / "core.json")
    theirs = _read(SBMLSIM / "benchmark_baseline.json")
    assert ours["version"] == theirs["suite_commit"]
    assert (ours["n_models"], ours["n_passed"]) == (
        theirs["n_cases"],
        theirs["n_passed"],
    )
    assert _failures(ours["outcomes"]) == {
        name: entry["status"] for name, entry in theirs["expected_failures"].items()
    }

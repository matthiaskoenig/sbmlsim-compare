"""A corpus run in a pool gives a model which hangs or ends its worker a failed measurement."""

from pathlib import Path
from typing import Any

from sbmlsim_compare.corpora import Corpus, _run_pooled
from tests.corpora.slow import run


def _corpus() -> Corpus:
    return Corpus(
        name="test",
        version="1",
        fetch=lambda: Path("."),
        items=lambda root, ids: [],
        run_item=lambda item, engines, root, timecourses: [],
        key=str,
        failed=lambda item, engines, root, message: [
            {"model": item, "engine": engine, "failed": message} for engine in engines
        ],
        smoke=(),
    )


def test_a_model_past_its_time_limit_is_failed_and_the_others_run() -> None:
    kept: dict[str, list[dict[str, Any]]] = {}
    _run_pooled(
        _corpus(),
        run,
        ["a", "slow", "b", "c"],
        ["core"],
        Path("."),
        2,
        3.0,
        lambda item, documents: kept.__setitem__(item, documents),
    )
    assert set(kept) == {"a", "slow", "b", "c"}
    assert "time limit of 3 s" in kept["slow"][0]["failed"]
    assert all("failed" not in kept[item][0] for item in ("a", "b", "c"))


def test_a_model_which_ends_its_worker_is_failed_and_the_others_run() -> None:
    kept: dict[str, list[dict[str, Any]]] = {}
    _run_pooled(
        _corpus(),
        run,
        ["a", "crash", "b"],
        ["core", "roadrunner"],
        Path("."),
        1,
        None,
        lambda item, documents: kept.__setitem__(item, documents),
    )
    assert set(kept) == {"a", "crash", "b"}
    assert kept["crash"][0]["failed"].startswith("the worker of the model ended")
    assert [d["engine"] for d in kept["b"]] == ["core", "roadrunner"]
    assert "failed" not in kept["b"][0]


def test_a_model_which_ends_the_worker_of_a_pool_is_found_alone() -> None:
    kept: dict[str, list[dict[str, Any]]] = {}
    _run_pooled(
        _corpus(),
        run,
        ["wait1", "wait2", "crash", "wait3", "d"],
        ["core"],
        Path("."),
        4,
        None,
        lambda item, documents: kept.__setitem__(item, documents),
    )
    assert set(kept) == {"wait1", "wait2", "crash", "wait3", "d"}
    assert kept["crash"][0]["failed"].startswith("the worker of the model ended")
    # the models of the pool the crash ended are measured alone
    assert all(
        "failed" not in kept[item][0] for item in ("wait1", "wait2", "wait3", "d")
    )

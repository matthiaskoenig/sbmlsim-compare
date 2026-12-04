"""A corpus run in a pool gives a model which hangs or ends its worker a failed measurement."""

from concurrent.futures import ProcessPoolExecutor, wait
from pathlib import Path
from typing import Any

import pytest

from sbmlsim_compare.corpora import Corpus, _run_pooled
from tests.corpora.slow import run


def _corpus() -> Corpus:
    return Corpus(
        name="test",
        version="1",
        fetch=lambda: Path("."),
        items=lambda root, ids: [],
        run_item=lambda item, engines, root, timecourses, finished=None: [],
        key=str,
        failed=lambda item, engines, root, message: [
            {"model": item, "engine": {"name": engine}, "failed": message}
            for engine in engines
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
    assert [d["engine"]["name"] for d in kept["b"]] == ["core", "roadrunner"]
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


def test_a_crash_during_submission_keeps_finished_and_unsubmitted_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    submitted: list[str] = []
    kept: list[tuple[str, list[dict[str, Any]]]] = []
    submit = ProcessPoolExecutor.submit

    def submit_and_wait(executor, function, *args):
        future = submit(executor, function, *args)
        if function is not run:
            return future
        item = args[0]
        submitted.append(item)
        # Finish the first model and let the next model actually kill its
        # worker before the runner can submit the last model to the same pool.
        if item in ("finished", "crash"):
            done, _ = wait([future], timeout=30)
            assert done
        return future

    monkeypatch.setattr(ProcessPoolExecutor, "submit", submit_and_wait)
    _run_pooled(
        _corpus(),
        run,
        ["finished", "crash", "last"],
        ["core"],
        Path("."),
        3,
        None,
        lambda item, documents: kept.append((item, documents)),
    )
    assert submitted == ["finished", "crash", "last"]
    assert sorted(item for item, _ in kept) == ["crash", "finished", "last"]
    outcomes = dict(kept)
    assert outcomes["crash"][0]["failed"].startswith("the worker of the model ended")
    assert "failed" not in outcomes["finished"][0]
    assert "failed" not in outcomes["last"][0]


def test_the_engines_which_finished_before_a_hang_keep_their_measurements() -> None:
    # COPASI hung on a model: the core and roadrunner had answered, and keep
    # their measurements; only COPASI is past its time limit
    kept: dict[str, list[dict[str, Any]]] = {}
    _run_pooled(
        _corpus(),
        run,
        ["a", "hang-copasi", "b"],
        ["core", "roadrunner", "copasi"],
        Path("."),
        2,
        3.0,
        lambda item, documents: kept.__setitem__(item, documents),
    )
    assert set(kept) == {"a", "hang-copasi", "b"}
    hung = kept["hang-copasi"]
    assert [d["engine"]["name"] for d in hung] == ["core", "roadrunner", "copasi"]
    assert "failed" not in hung[0] and "failed" not in hung[1]
    assert "time limit of 3 s on copasi" in hung[2]["failed"]


def test_an_engine_which_ends_its_worker_keeps_the_ones_before() -> None:
    kept: dict[str, list[dict[str, Any]]] = {}
    _run_pooled(
        _corpus(),
        run,
        ["crash-roadrunner", "b"],
        ["core", "roadrunner", "copasi"],
        Path("."),
        1,
        None,
        lambda item, documents: kept.__setitem__(item, documents),
    )
    crashed = kept["crash-roadrunner"]
    assert [d["engine"]["name"] for d in crashed] == ["core", "roadrunner", "copasi"]
    assert "failed" not in crashed[0]
    assert crashed[1]["failed"].startswith("the worker of the model ended")
    assert "on roadrunner" in crashed[1]["failed"]
    assert "failed" in crashed[2]
    assert all("failed" not in d for d in kept["b"])

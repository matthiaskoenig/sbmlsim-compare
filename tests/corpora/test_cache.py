"""The cache of the corpora: the directory of a version and the unpacking of an archive."""

import zipfile
from pathlib import Path

import pytest

from sbmlsim_compare.corpora import cache


def test_a_corpus_is_cached_by_its_version_or_found_by_its_variable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(cache.CACHE_VARIABLE, str(tmp_path))
    assert (
        cache.corpus_path("sbml-testsuite", "abc")
        == tmp_path / "sbml-testsuite" / "abc"
    )
    monkeypatch.setenv("SOME_CORPUS", str(tmp_path / "elsewhere"))
    assert cache.corpus_path("x", "v", "SOME_CORPUS") == tmp_path / "elsewhere"
    monkeypatch.delenv(cache.CACHE_VARIABLE)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert cache.cache_root() == tmp_path / "xdg" / "sbmlsim-compare"


def test_a_directory_of_an_archive_is_unpacked_into_place(tmp_path: Path) -> None:
    archive = tmp_path / "repository.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("repository-abc/README.md", "readme")
        zf.writestr(
            "repository-abc/cases/semantic/00001/00001-settings.txt", "duration: 5"
        )
        zf.writestr(
            "repository-abc/cases/semantic/00002/00002-settings.txt", "duration: 1"
        )
        zf.writestr("repository-abc/cases/other/x.txt", "x")
    prepared: list[Path] = []
    target = cache.fetch_archive(
        archive.as_uri(), tmp_path / "cache" / "abc", "cases/semantic", prepared.append
    )
    assert sorted(p.name for p in target.iterdir()) == ["00001", "00002"]
    assert (target / "00001" / "00001-settings.txt").read_text() == "duration: 5"
    assert len(prepared) == 1
    # nothing of the download is left next to the target, and a cached
    # directory is not fetched again
    assert [p.name for p in target.parent.iterdir()] == ["abc"]
    assert cache.fetch_archive("file:///nothing.zip", target) == target


def test_an_interrupted_download_leaves_no_corpus(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        cache.fetch_archive(
            (tmp_path / "missing.zip").as_uri(), tmp_path / "cache" / "abc"
        )
    assert not (tmp_path / "cache" / "abc").exists()
    assert list((tmp_path / "cache").iterdir()) == []


def _require_network() -> None:
    """Skip a test of a download without a network."""
    import socket

    try:
        socket.create_connection(("github.com", 443), timeout=5).close()
    except OSError:
        pytest.skip("no network")


@pytest.mark.network
def test_the_suite_of_a_commit_is_downloaded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The archive of the pinned commit of the SBML Test Suite (about 100 MB)."""
    from sbmlsim_compare.corpora import sbml_testsuite

    _require_network()
    monkeypatch.setenv(cache.CACHE_VARIABLE, str(tmp_path))
    monkeypatch.delenv(sbml_testsuite.PATH_VARIABLE, raising=False)
    root = sbml_testsuite.fetch()
    assert (root / "00001" / "00001-settings.txt").is_file()


@pytest.mark.network
def test_the_petab_suite_of_a_commit_is_downloaded_and_converted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cases of the PEtab test suite, those of PEtab v1 converted to PEtab v2."""
    from sbmlsim_compare.corpora import petab

    _require_network()
    monkeypatch.setenv(cache.CACHE_VARIABLE, str(tmp_path))
    monkeypatch.delenv(petab.TESTSUITE_VARIABLE, raising=False)
    root = petab.fetch_testsuite()
    ids = [problem.pid for problem in petab.testsuite_problems(root)]
    assert "sbml/0001" in ids and any(pid.startswith("v1/sbml/") for pid in ids)


@pytest.mark.network
def test_the_benchmark_collection_of_a_commit_is_downloaded_and_converted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The problems of the collection in PEtab v2 and the log-likelihoods of AMICI."""
    from sbmlsim_compare.corpora import petab

    _require_network()
    monkeypatch.setenv(cache.CACHE_VARIABLE, str(tmp_path))
    monkeypatch.delenv(petab.BENCHMARK_VARIABLE, raising=False)
    root = petab.fetch_benchmark()
    assert (root / "amici.yaml").is_file()
    problem = petab.benchmark_problem(root, "Boehm_JProteomeRes2014")
    assert problem.yaml_file is not None and problem.llh is not None

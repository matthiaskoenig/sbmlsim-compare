"""The command line: a run of a corpus, its report and its baselines."""

from pathlib import Path

import pytest

from sbmlsim_compare import measurement as m
from sbmlsim_compare.cli import main


def test_a_run_writes_measurements_which_the_report_and_the_baselines_read(
    corpora: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out, saved = tmp_path / "results", tmp_path / "baselines"
    assert (
        main(
            [
                "run",
                "sbml-testsuite",
                "--engines",
                "core",
                "roadrunner",
                "--models",
                "00001",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    assert "00001: core pass, roadrunner pass" in capsys.readouterr().out
    documents = list(m.read(out))
    assert {d["engine"]["name"] for d in documents} == {"core", "roadrunner"}

    summary = tmp_path / "summary.md"
    assert main(["report", str(out), "--out", str(summary)]) == 0
    text = summary.read_text(encoding="utf-8")
    assert "## sbml-testsuite" in text and "| roadrunner |" in text

    assert main(["baseline", str(out), "--baselines", str(saved), "--check"]) == 1
    assert main(["baseline", str(out), "--baselines", str(saved), "--write"]) == 0
    assert main(["baseline", str(out), "--baselines", str(saved), "--check"]) == 0
    assert (
        main(["baseline", str(out), "--baselines", str(saved), "--check", "--full"])
        == 0
    )
    # the baselines of one engine
    other = tmp_path / "other"
    assert (
        main(
            [
                "baseline",
                str(out),
                "--baselines",
                str(other),
                "--write",
                "--engines",
                "core",
            ]
        )
        == 0
    )
    assert [p.name for p in (other / "sbml-testsuite").iterdir()] == ["core.json"]


def test_an_unknown_corpus_is_a_bad_command_line() -> None:
    with pytest.raises(SystemExit) as raised:
        main(["run", "unknown-corpus"])
    assert raised.value.code == 2


def test_a_full_check_of_an_engine_without_measurements_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # the shards of AMICI on BioModels all failed: their artifacts hold no
    # measurement of AMICI, which is no green check
    saved = tmp_path / "baselines" / "biomodels"
    saved.mkdir(parents=True)
    (saved / "amici.json").write_text(
        '{"corpus": "biomodels", "version": "v1", "engine": "amici", '
        '"n_models": 1, "n_passed": 1, "outcomes": {"BIOMD1": "pass"}}',
        encoding="utf-8",
    )
    (tmp_path / "shards").mkdir()
    arguments = [
        "baseline",
        str(tmp_path / "shards"),
        "--baselines",
        str(tmp_path / "baselines"),
        "--check",
        "--full",
        "--engines",
        "amici",
    ]
    assert main([*arguments, "--corpus", "biomodels"]) == 1
    out = capsys.readouterr().out
    assert "biomodels amici BIOMD1: not measured, the baseline pass" in out
    # without the corpus an empty run compares nothing, which fails as well
    assert main(arguments) == 1
    assert "nothing was measured" in capsys.readouterr().out

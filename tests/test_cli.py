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

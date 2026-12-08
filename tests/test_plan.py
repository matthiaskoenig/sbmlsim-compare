"""The work units of a run, read by the workflow matrix and by the slurm array."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from sbmlsim_compare import plan

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "scripts/benchmark/runner/corpus-matrix.py"


def _matrix_of_the_script(scope: str) -> list[dict[str, object]]:
    """Get the matrix the script of the workflow prints."""
    printed = subprocess.run(
        [sys.executable, str(MATRIX), scope],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(printed.stdout)


# The matrix of every scope as the script of the workflow printed it before the
# plan module existed (commit 53b3a5e0), the rows the published history of the
# dashboard was measured from. The script is now a wrapper of
# `plan.github_matrix`, so comparing the two with each other proves nothing: a
# change of the plan would move both. These files are the independent record.
RECORDED = ROOT / "tests/data/matrix"
SCOPES = ["full", "biomodels-python", "petab-python", "runner-smoke", "native-fixtures"]


@pytest.mark.parametrize("scope", SCOPES)
def test_every_scope_is_the_matrix_the_workflow_measured(scope: str) -> None:
    recorded = json.loads((RECORDED / f"{scope}.json").read_text())
    assert plan.github_matrix(plan.plan(scope)) == recorded


@pytest.mark.parametrize("scope", SCOPES)
def test_the_script_of_the_workflow_prints_that_matrix(scope: str) -> None:
    recorded = json.loads((RECORDED / f"{scope}.json").read_text())
    assert _matrix_of_the_script(scope) == recorded


def test_the_scope_full_is_the_twentytwo_rows_of_the_workflow() -> None:
    assert len(plan.plan("full")) == 22


def test_every_unit_measures_with_the_workers_and_timeout_of_the_workflow() -> None:
    for unit in plan.plan("full"):
        assert unit.workers == 4
        assert unit.timeout == 1800
        arguments = unit.run_arguments()
        assert arguments[arguments.index("--workers") + 1] == "4"
        assert arguments[arguments.index("--timeout") + 1] == "1800"
        assert "--timecourses" in arguments


def test_the_smoke_unit_measures_the_one_model_of_the_workflow() -> None:
    (unit,) = plan.plan("runner-smoke")
    arguments = unit.run_arguments()
    assert arguments[arguments.index("--models") + 1] == "benchmark/demo"


def test_the_shards_of_a_group_can_be_given() -> None:
    units = plan.plan(
        "full", shards={("biomodels", "amici"): 2, ("sbml-testsuite", "opencor"): 3}
    )
    assert [
        u.shard for u in units if u.corpus == "biomodels" and u.name == "amici"
    ] == ["1/2", "2/2"]
    assert [
        u.shard for u in units if u.corpus == "sbml-testsuite" and u.name == "opencor"
    ] == ["1/3", "2/3", "3/3"]


def test_a_shard_of_a_group_which_is_not_in_the_scope_is_refused() -> None:
    with pytest.raises(ValueError, match="petab-testsuite:nosuch"):
        plan.plan("full", shards={("petab-testsuite", "nosuch"): 2})
    with pytest.raises(ValueError, match="biomodels:amici"):
        plan.plan("petab-python", shards={("biomodels", "amici"): 2})


def test_the_keys_of_the_units_are_distinct_and_name_the_part() -> None:
    units = plan.plan("full")
    keys = [unit.key for unit in units]
    assert len(set(keys)) == len(keys)
    assert "biomodels-amici-3" in keys
    assert "sbml-testsuite-core-roadrunner-copasi" in keys


def test_the_keys_are_the_artifact_names_of_the_workflow() -> None:
    # `corpora.yml` uploads measurements-<corpus>-<name with dashes>[-<part>]
    for unit in plan.plan("full"):
        assert unit.key == (
            f"{unit.corpus}-{unit.name.replace(' ', '-')}"
            + (f"-{unit.part}" if unit.part else "")
        )


def test_the_scopes_of_the_native_jobs_have_no_units() -> None:
    assert plan.plan("native-profile") == ()
    assert plan.plan("native-fixtures") == ()


def test_the_hours_of_a_unit_of_amici_are_the_ones_of_the_workflow() -> None:
    units = {(unit.corpus, unit.name): unit for unit in plan.plan("full")}
    assert units[("sbml-testsuite", "amici")].hours == 6
    assert units[("sbml-testsuite", "opencor")].hours == 3


def test_a_slurm_line_is_the_key_and_the_arguments_of_a_unit() -> None:
    units = plan.plan("full")
    lines = plan.slurm_lines(units)
    assert len(lines) == 22
    assert lines[0].split("\t")[0] == "sbml-testsuite-core-roadrunner-copasi"
    split = next(line for line in lines if line.startswith("biomodels-amici-1\t"))
    unit = next(unit for unit in units if unit.key == "biomodels-amici-1")
    assert split.split("\t")[4:] == list(unit.run_arguments())
    assert "1/8" in split


def test_an_unknown_scope_is_refused() -> None:
    with pytest.raises(ValueError, match="nosuch"):
        plan.plan("nosuch")


def test_shards_are_parsed_from_the_command_line() -> None:
    assert plan.parse_shards(["biomodels:amici=4"]) == {("biomodels", "amici"): 4}
    assert plan.parse_shards([]) == {}


@pytest.mark.parametrize(
    "wrong",
    ["biomodels=4", "biomodels:amici", "biomodels:amici=0", "biomodels:amici=x"],
)
def test_a_shard_which_is_no_pair_of_a_group_and_a_count_is_refused(wrong: str) -> None:
    with pytest.raises(ValueError, match="biomodels"):
        plan.parse_shards([wrong])


def test_the_command_line_prints_the_units() -> None:
    from sbmlsim_compare import cli

    assert cli.main(["plan", "full", "--format", "slurm"]) == 0
    assert cli.main(["plan", "full", "--format", "github"]) == 0
    assert cli.main(["plan", "full"]) == 0


def test_a_line_of_the_plan_carries_what_a_collection_needs() -> None:
    # the collection reads the plan of the run and never computes it again: a
    # run planned with other shards is collected as it was measured
    units = plan.plan("full", shards={("biomodels", "amici"): 4})
    lines = plan.slurm_lines(units)
    assert len(lines) == len(units)
    for line, unit in zip(lines, units, strict=True):
        key, corpus, checked, shard, *arguments = line.split("\t")
        assert key == unit.key
        assert corpus == unit.corpus
        assert checked == unit.checked
        assert shard == (unit.shard or "")
        assert tuple(arguments) == unit.run_arguments()
    sharded = [line.split("\t") for line in lines if "biomodels-amici" in line]
    assert len(sharded) == 4
    assert [row[3] for row in sharded] == ["1/4", "2/4", "3/4", "4/4"]


def test_a_shard_of_a_group_the_scope_does_not_split_is_refused() -> None:
    # `--shards complex-models:runner-smoke=4` was accepted and dropped, so a
    # run split nothing and said nothing
    with pytest.raises(ValueError, match="runner-smoke"):
        plan.plan("runner-smoke", shards={("complex-models", "runner-smoke"): 4})

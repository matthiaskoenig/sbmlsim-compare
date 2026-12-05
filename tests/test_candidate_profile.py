"""Non-timing controls for admitted same-binary readout comparisons."""

import hashlib
import json
import runpy
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1] / "scripts/benchmark/candidate"
ADMIT = runpy.run_path(str(HERE / "admit.py"))
MEASURE = runpy.run_path(str(HERE / "measure.py"))
PIN = json.loads((HERE / "admission.json").read_text())


def test_admission_checks_input_remote_and_artifact_immutability():
    repo = {"full_name": PIN["repository"]}
    pull = {
        "number": PIN["pr"],
        "state": "open",
        "base": {"repo": repo, "ref": "develop"},
        "head": {"repo": repo, "sha": PIN["commit"]},
    }
    artifact = {
        "name": "native-profile",
        "expired": False,
        "id": PIN["input_artifact"],
        "digest": PIN["input_digest"],
        "workflow_run": {"id": PIN["input_run"], "head_sha": PIN["input_commit"]},
    }
    inputs = ("native-profile", str(PIN["pr"]), PIN["commit"])
    validate = ADMIT["validate"]
    validate(inputs, PIN, pull, artifact)
    for invalid in [
        ("full", inputs[1], inputs[2]),
        ("native-profile", "", inputs[2]),
        ("native-profile", inputs[1], "develop"),
    ]:
        with pytest.raises(ValueError):
            validate(invalid, PIN, pull, artifact)
    for head in (
        {"repo": {"full_name": "another/fork"}, "sha": PIN["commit"]},
        {**pull["head"], "sha": "a" * 40},
    ):
        with pytest.raises(ValueError):
            validate(inputs, PIN, {**pull, "head": head}, artifact)
    with pytest.raises(ValueError):
        validate(inputs, PIN, pull, {**artifact, "digest": "bad"})
    for name in ("control", "trace"):
        assert (
            hashlib.sha256((HERE / f"readout-{name}.patch").read_bytes()).hexdigest()
            == PIN[f"{name}_sha256"]
        )


def test_trace_counts_only_phase_outputs_and_accepts_inactive_controls():
    log = 'profile-batch-rows 32\nprofile-batch-rows 3\nprofile-stats {"phase":"timed"}\nprofile-stats {"phase":"agreement"}\nprofile-batch-rows 90'
    assert MEASURE["trace_rows"](log) == {
        "timed": {"calls": 2, "rows": 35},
        "agreement": {"calls": 0, "rows": 0},
    }
    with pytest.raises(ValueError):
        MEASURE["trace_rows"]("profile-batch-rows 1")


def test_distribution_free_confidence_and_holm_family():
    assert MEASURE["summarize"] is MEASURE["PROFILE"]["summarize"]
    assert MEASURE["adjust"] is MEASURE["PROFILE"]["adjust"]
    result = MEASURE["summarize"](list(range(2, 14)))
    assert result["ci"] == [4, 11] and result["median"] == 7.5
    assert result["sign_p"] == 2 / 2**12
    tied = MEASURE["summarize"]([1.0] * 12)
    results = {"active": result, "control": tied}
    MEASURE["adjust"](results)
    assert result["holm_p"] == 4 / 2**12 and tied["holm_p"] == 1.0

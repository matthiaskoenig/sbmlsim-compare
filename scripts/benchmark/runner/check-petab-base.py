"""Admit the reviewed full HU run and its immutable inputs for PEtab replay."""

import json
import sys
from pathlib import Path

BASE_RUN = 47606099410
BASE_SHA = "eb5bb97891ae243839ebfe9a090fa17988f5483e"
BASE_REPOSITORY = "matthiaskoenig/sbmlsim-compare"
# The input and failing artifacts were inspected for completeness and the exact
# reported numerical differences. A replacement upload must be reviewed again.
REVIEWED_DIGESTS = {
    "corpora-inputs": "88827f1e8aae7b9a249072a8fe0679b6b280f64a64b042dbff669cd13dad9d27",
    "measurements-biomodels-core-roadrunner-copasi": "6f7e75e1b332883cef544c2f6908e29f5a1ea8f973ad504491fee10e90679219",
    "measurements-biomodels-amici-3": "1fa9722c1938864554cbcf54482732e27ef825ba9899a22536cc3144a23e404b",
    "measurements-biomodels-opencor": "b7fa4a58a8ee2ab0355e0b900f659cea746f075a395205c087ca44bc6a4959b5",
}
REPORT = "Report and compare with the baselines"
DIFFERENCES = {
    "biomodels (core roadrunner copasi)": REPORT,
    "biomodels (amici 3/8)": REPORT,
    "biomodels (opencor)": REPORT,
    "biomodels (amici, every shard)": "Compare every entry with the baseline",
}


def check(run: dict, jobs: list[dict], artifacts: list[dict]) -> None:
    """Require the reviewed source, baseline differences and complete raw artifacts."""
    expected = {
        "id": BASE_RUN,
        "head_sha": BASE_SHA,
        "head_branch": "develop",
        "event": "workflow_dispatch",
        "path": ".github/workflows/corpora.yml",
        "status": "completed",
        "conclusion": "failure",
        "run_attempt": 1,
    }
    if run["head_repository"]["full_name"] != BASE_REPOSITORY or any(
        run[key] != value for key, value in expected.items()
    ):
        raise ValueError("Unrecognized base run or revision")
    successful = {job["name"] for job in jobs if job["conclusion"] == "success"}
    if not {"fetch", "publish"} <= successful:
        raise ValueError("Base input preparation and publication must succeed")
    failed = {}
    for job in jobs:
        if job["conclusion"] == "success":
            continue
        if job["conclusion"] != "failure":
            raise ValueError(f"Incomplete base job {job['name']}")
        steps = job["steps"]
        if job["name"] in DIFFERENCES and DIFFERENCES[job["name"]] == REPORT:
            passed = {step["name"] for step in steps if step["conclusion"] == "success"}
            if not {"Run the corpus", "Upload the measurements"} <= passed:
                raise ValueError("Missing complete measurement or artifact")
        failed[job["name"]] = [
            step["name"] for step in steps if step["conclusion"] == "failure"
        ]
    if failed != {name: [step] for name, step in DIFFERENCES.items()}:
        raise ValueError(f"Unreviewed base failure: {failed}")
    expected_artifacts = {"corpora-inputs"}
    for corpus in (
        "sbml-testsuite",
        "petab-testsuite",
        "petab-benchmark",
        "biomodels",
        "complex-models",
    ):
        groups = ["core-roadrunner-copasi", "opencor"]
        groups += (
            [f"amici-{i}" for i in range(1, 9)] if corpus == "biomodels" else ["amici"]
        )
        expected_artifacts.update(f"measurements-{corpus}-{group}" for group in groups)
    expected_artifacts.update(
        f"measurements-native-{corpus}"
        for corpus in ("benchmark", "dosing", "complex-models", "biomodels")
    )
    available = {
        item["name"]
        for item in artifacts
        if not item["expired"]
        and item["digest"].startswith("sha256:")
        and item["size_in_bytes"] > 0
    }
    digests = {item["name"]: item["digest"] for item in artifacts}
    if any(
        digests.get(name) != f"sha256:{digest}"
        for name, digest in REVIEWED_DIGESTS.items()
    ):
        raise ValueError("Reviewed input or baseline-difference artifact was replaced")
    if not expected_artifacts <= available:
        raise ValueError(
            f"Missing immutable artifacts: {sorted(expected_artifacts - available)}"
        )


if __name__ == "__main__":
    run, jobs, artifacts = (
        json.loads(Path(arg).read_text("utf-8")) for arg in sys.argv[1:]
    )
    check(run, jobs["jobs"], artifacts["artifacts"])

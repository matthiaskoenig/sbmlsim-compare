"""Verify caller inputs and upstream records against the checked-in candidate admission."""

import json
import os
from pathlib import Path
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
CORE = "matthiaskoenig/sbmlsim-core"
COMPARE = "matthiaskoenig/sbmlsim-compare"


def validate(inputs, pin, pull, artifact):
    """Admit only the reviewed upstream PR head and exact baseline archive."""
    if inputs != ("native-profile", str(pin["pr"]), pin["commit"]):
        raise ValueError("Unapproved candidate inputs")
    if (
        pin["repository"] != CORE
        or pull["number"] != pin["pr"]
        or pull["state"] != "open"
        or pull["head"]["repo"]["full_name"] != CORE
        or pull["head"]["sha"] != pin["commit"]
        or pull["base"]["repo"]["full_name"] != CORE
        or pull["base"]["ref"] != "develop"
    ):
        raise ValueError("Core pull request no longer matches the admission")
    if (
        artifact["id"] != pin["input_artifact"]
        or artifact["expired"]
        or artifact["name"] != "native-profile"
        or artifact["digest"] != pin["input_digest"]
        or artifact["workflow_run"]["id"] != pin["input_run"]
        or artifact["workflow_run"]["head_sha"] != pin["input_commit"]
    ):
        raise ValueError("Unexpected baseline artifact")


def get(route):
    """Retrieve a read-only record from the fixed GitHub API origin."""
    request = Request(
        f"https://api.github.com/repos/{route}",
        headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"]},
    )
    with urlopen(request, timeout=60) as response:
        return json.load(response)


if __name__ == "__main__":
    pin = json.loads((HERE / "admission.json").read_text())
    inputs = tuple(os.environ[k] for k in ("SCOPE", "CORE_PR", "CORE_SHA"))
    validate(
        inputs,
        pin,
        get(f"{CORE}/pulls/{pin['pr']}"),
        get(f"{COMPARE}/actions/artifacts/{pin['input_artifact']}"),
    )

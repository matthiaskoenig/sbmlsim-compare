"""Derive the native 0.70.0 time-course panel from its immutable archived tasks."""

import argparse
import json
from pathlib import Path

from sbmlsim_compare.native import tasks

HERE = Path(__file__).resolve().parent


def manifest(directory: Path) -> dict[str, str]:
    """Verify the original panel and hash the same tasks without parameter derivatives."""
    previous = json.loads((HERE / "native-profile-tasks.json").read_text())
    selected = {}
    for model, original in previous.items():
        task = tasks.read_task(directory / model / tasks.TASK_FILE)
        if (
            task["sha256"] != original
            or task["compile"]["parameter_jacobian"] is not True
        ):
            raise ValueError(
                f"{model}: expected the archived task with parameter derivatives"
            )
        task["compile"]["parameter_jacobian"] = False
        selected[model] = tasks.task_sha256(task)
    return selected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "archive", type=Path, help="directory containing the archived BioModels tasks"
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.write_text(json.dumps(manifest(args.archive), indent=2) + "\n")

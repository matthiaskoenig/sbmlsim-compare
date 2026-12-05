"""Build the admitted candidate and a separate untimed activation tracer."""

import hashlib
import json
import os
import runpy
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = "matthiaskoenig/sbmlsim-core"


def git(root, *args):
    """Run one Git operation and require success."""
    return subprocess.check_output(["git", "-C", root, *args], text=True).strip()


def build(out, scratch):
    """Verify the tree and patches before Cargo executes candidate source."""
    admission = json.loads((HERE / "admission.json").read_text())
    source = scratch / "core"
    source.mkdir()
    git(source, "init", "-q")
    git(
        source,
        "fetch",
        "--no-tags",
        f"https://github.com/{REPO}.git",
        f"refs/pull/{admission['pr']}/head",
    )
    git(source, "checkout", "--detach", "FETCH_HEAD")
    if (
        git(source, "rev-parse", "HEAD") != admission["commit"]
        or git(source, "rev-parse", "HEAD^{tree}") != admission["tree"]
    ):
        raise ValueError("Core candidate changed after admission")
    git(source, "merge-base", "--is-ancestor", admission["baseline"], "HEAD")
    records = {}
    for phase in ("control", "trace"):
        patch = HERE / f"readout-{phase}.patch"
        if (
            hashlib.sha256(patch.read_bytes()).hexdigest()
            != admission[f"{phase}_sha256"]
        ):
            raise ValueError("Benchmark patch differs from its admitted digest")
        git(source, "apply", "--check", str(patch))
        git(source, "apply", "--index", str(patch))
        env = {
            **os.environ,
            "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
            "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z",
        }
        subprocess.run(
            [
                "git",
                "-C",
                source,
                "-c",
                "user.name=Benchmark",
                "-c",
                "user.email=benchmark@localhost",
                "commit",
                "-m",
                f"Local benchmark {phase}",
            ],
            env=env,
            check=True,
        )
        revision = git(source, "rev-parse", "HEAD")
        harness = scratch / phase
        shutil.copytree("native/rust", harness, ignore=shutil.ignore_patterns("target"))
        pin = runpy.run_path("native/rust/pin.py")["pin"]
        checkout = pin(harness, revision, repository=source.as_uri())
        if phase == "control":
            # Git checks out only the core tree. Cargo populates its pinned submodules.
            shutil.copy(
                checkout / "third_party/sundials/CMakeLists.txt",
                out / "candidate-sundials.cmake",
            )
        subprocess.run(
            ["cargo", "build", "--release", "--locked"], cwd=harness, check=True
        )
        binary = Path(os.environ["CARGO_TARGET_DIR"]) / "release/sbmlsim-compare-native"
        shutil.copy(binary, scratch / f"readout-{phase}")
        shutil.copy(harness / "Cargo.lock", out / f"{phase}.Cargo.lock")
        records[phase] = {
            "revision": revision,
            "tree": git(source, "rev-parse", "HEAD^{tree}"),
            "binary_sha256": hashlib.file_digest(
                binary.open("rb"), "sha256"
            ).hexdigest(),
        }
    (out / "build.json").write_text(
        json.dumps({"admission": admission, "builds": records}, indent=2)
    )


if __name__ == "__main__":
    build(Path(os.environ["PROFILE_OUT"]), Path(os.environ["PROFILE_SCRATCH"]))

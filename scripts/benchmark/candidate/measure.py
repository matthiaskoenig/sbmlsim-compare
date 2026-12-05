"""Measure the same admitted binary in alternating scalar and batch processes."""

import json
import os
import platform
import runpy
import statistics
import subprocess
import tempfile
from pathlib import Path

from sbmlsim_compare import measurement
from sbmlsim_compare.native import tasks

HERE = Path(__file__).resolve().parent
PROFILE = runpy.run_path(str(HERE.parent / "native-profile.py"))
PAIRS = 12


summarize = PROFILE["summarize"]
adjust = PROFILE["adjust"]


def trace_rows(log):
    """Capture only the successful untimed call of each phase before timing rounds."""
    phases, pending = {}, []
    for line in log.splitlines():
        if line.startswith("profile-batch-rows "):
            pending.append(int(line.split()[-1]))
        elif line.startswith("profile-stats "):
            name = json.loads(line.removeprefix("profile-stats "))["phase"]
            if name in phases:
                raise ValueError(f"Duplicate trace phase {name}")
            phases[name] = {"calls": len(pending), "rows": sum(pending)}
            pending = []
            if len(phases) == 2:
                break
    if set(phases) != {"timed", "agreement"}:
        raise ValueError("Incomplete activation trace")
    return phases


def measure(out, scratch, reference):
    """Require full release and inter-arm output and counter parity before qualifying timing."""
    pin = json.loads((HERE / "admission.json").read_text())
    original = json.loads((reference / "conditions.json").read_text())
    if (
        str(original["run"]) != str(pin["input_run"])
        or original["commit"] != pin["input_commit"]
        or pin["baseline"] not in original["solvers"]["core"]["source"]
    ):
        raise ValueError("Unexpected baseline provenance")
    selected = json.loads(PROFILE["SELECTION"].read_text())
    files = {p.parent.name: p for p in tasks.task_files(reference / "tasks")}
    if set(files) != set(selected):
        raise ValueError("Incomplete task panel")
    prior_blocks = json.loads((reference / "blocks.json").read_text())
    baseline = {r["model"]: r["paths"]["core"] for r in prior_blocks if r["block"] == 1}
    slot = sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {slot[0]})
    save = PROFILE["save"]
    save(
        out / "conditions.json",
        {
            "run": os.environ["GITHUB_RUN_ID"],
            "commit": os.environ["GITHUB_SHA"],
            "runner": os.environ["RUNNER_NAME"],
            "platform": platform.platform(),
            "slot": slot,
            "measurement_cpu": slot[0],
            "parent": original,
        },
    )
    for name, command in {
        "cpu": ["lscpu"],
        "cc": ["cc", "--version"],
        "cxx": ["c++", "--version"],
        "rust": ["rustc", "-Vv"],
        "wasi": [str(Path(os.environ["WASI_SDK_PATH"]) / "bin/clang"), "--version"],
    }.items():
        PROFILE["diagnostic"](command, out / f"{name}.txt")
    records, hashes, ratios = [], {}, {model: [] for model in files}
    for block in range(PAIRS):
        for index, (model, path) in enumerate(files.items()):
            task = tasks.read_task(path)
            if task["sha256"] != selected[model]:
                raise ValueError(f"Changed request for {model}")
            arms = {}
            modes = (
                ("scalar", "batch") if (block + index) % 2 == 0 else ("batch", "scalar")
            )
            for mode in modes:
                with tempfile.TemporaryDirectory() as dest:
                    doc, stats, descriptor = PROFILE["core_measure"](
                        scratch / "readout-control",
                        path,
                        Path(dest),
                        {"SBMLSIM_PROFILE_READOUT": mode},
                    )
                sample = PROFILE["checked_sample"](doc, task, None, None, stats)
                # JSON encodes shape tuples as lists, so normalize before comparing.
                if (
                    json.loads(json.dumps(sample["outputs"]))
                    != baseline[model]["outputs"]
                    or stats != baseline[model]["stats"]
                ):
                    raise ValueError(
                        f"{model} {mode} differs from released outputs or counters"
                    )
                wasm = descriptor["wasm_sha256"]
                if hashes.setdefault(model, wasm) != wasm:
                    raise ValueError(f"Different module in paired arms of {model}")
                if block == 0:
                    measurement.write(doc, out / "raw" / mode)
                arms[mode] = sample
            ratio = (
                arms["scalar"]["timing"]["median"] / arms["batch"]["timing"]["median"]
            )
            ratios[model].append(ratio)
            records.append(
                {
                    "block": block + 1,
                    "model": model,
                    "order": modes,
                    "task_sha256": task["sha256"],
                    "module_sha256": wasm,
                    "arms": arms,
                    "scalar_over_batch": ratio,
                }
            )
        save(out / "pairs.json", records)
    results = {model: summarize(series) for model, series in ratios.items()}
    for model, path in files.items():
        prior = [row for row in prior_blocks if row["model"] == model]
        if sorted(row["block"] for row in prior) != list(range(1, 10)):
            raise ValueError(f"Incomplete released comparison blocks for {model}")
        prior_ratios = [row["opencor_over_core"] for row in prior]
        results[model]["released_opencor_over_core"] = {
            "run": pin["input_run"],
            "pairs": prior_ratios,
            "median": statistics.median(prior_ratios),
        }
        activation = {}
        for mode in ("scalar", "batch"):
            with tempfile.TemporaryDirectory() as dest:
                run = subprocess.run(
                    [scratch / "readout-trace", "--out", dest, path],
                    capture_output=True,
                    check=True,
                    text=True,
                    env={
                        **os.environ,
                        "SBMLSIM_PROFILE_READOUT": mode,
                        "SBMLSIM_COMPARE_PROFILE_STATS": "1",
                    },
                )
                activation[mode] = trace_rows(run.stderr)
                (doc,) = Path(dest).rglob("*.json")
                trajectory = PROFILE["fingerprints"](json.loads(doc.read_bytes()))
                if json.loads(json.dumps(trajectory)) != baseline[model]["outputs"]:
                    raise ValueError("Trace binary output changed")
        if any(v["rows"] for v in activation["scalar"].values()):
            raise ValueError("Scalar control activated batch readouts")
        results[model]["activation"] = activation
    adjust(results)
    save(out / "results.json", results)


if __name__ == "__main__":
    measure(
        Path(os.environ["PROFILE_OUT"]),
        Path(os.environ["PROFILE_SCRATCH"]),
        Path(os.environ["PROFILE_BASE"]) / "profile",
    )

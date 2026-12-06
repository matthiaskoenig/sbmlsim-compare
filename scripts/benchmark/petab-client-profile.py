"""Measure the two PEtab clients in fresh counterbalanced HU processes."""

import hashlib
import json
import os
import re
import runpy
import struct
import subprocess
import sys
import time
from importlib.metadata import version
from pathlib import Path

from sbmlsim.fit.petab_v2 import core

from sbmlsim_compare.corpora import petab

MODELS = (
    "sbml/0001",
    "sbml/0002",
    "sbml/0003",
    "sbml/0004",
    "Armistead_CellDeathDis2024",
    "Beer_MolBioSystems2014",
    "Bachmann_MSB2011",
    "Alkan_SciSignal2018",
    "Crauste_CellSystems2017",
)
ARMS = ("table", "numeric")
PHASES = ("first", "warm")
BASE = "eb5bb97891ae243839ebfe9a090fa17988f5483e"
LOCK = "cc5a8dcae2d01c7094f3688d9e8a901081eba0d18ff1fbff5386b28776ee7a06"
BLOCKS = 12


def guard() -> None:
    """Require the trusted corpus workflow, its fixed host and published environment."""
    expected = {
        "GITHUB_ACTIONS": "true",
        "RUNNER_OS": "Linux",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REF": "refs/heads/develop",
        "GITHUB_JOB": "corpus",
        "GITHUB_WORKFLOW_REF": "matthiaskoenig/sbmlsim-compare/.github/workflows/corpora.yml@refs/heads/develop",
    }
    if any(os.getenv(k) != v for k, v in expected.items()) or not re.fullmatch(
        r"hu-gpu-corpora-[0-7]", os.getenv("RUNNER_NAME", "")
    ):
        raise RuntimeError("Run only on the trusted HU corpus slot")
    if (
        version("sbmlsim-core") != "0.70.2"
        or version("sbmlsim") != "0.70.0"
        or hashlib.sha256(Path("uv.lock").read_bytes()).hexdigest() != LOCK
    ):
        raise ValueError("Unexpected released PEtab environment")


def observed(read, arm, curves):
    """Materialize the same values through the frozen eb5 client or the production client."""
    if arm == "numeric":
        result = petab._nominal_numeric(read, curves, {}, 0.0)
        return result.simulations, result.curves, result.llh, result.chi2
    if arm != "table":
        raise ValueError(arm)
    result = core.evaluate(read)
    if result.failures:
        raise ValueError("; ".join(result.failures))
    table = result.simulations
    return (
        table["simulation"].to_numpy(dtype=float),
        list(
            zip(
                petab._ids(table, "observableId"),
                petab._ids(table, "experimentId"),
                strict=True,
            )
        ),
        result.llh,
        result.chi2,
    )


def fingerprint(result):
    """Digest every returned value, ordered curve key and scalar without timing the digest."""
    values, curves, llh, chi2 = result
    if values.shape != (len(curves),):
        raise ValueError("Unexpected curve shape")
    return {
        "rows": len(curves),
        "values": hashlib.sha256(values.tobytes()).hexdigest(),
        "curves": hashlib.sha256(
            json.dumps(curves, separators=(",", ":")).encode()
        ).hexdigest(),
        "llh_chi2_bits": struct.pack(">dd", llh, chi2).hex(),
    }


def sample(model, arm):
    """Measure the first nominal call, then a warm call after that single warmup."""
    if model not in MODELS or arm not in ARMS:
        raise ValueError("Unknown panel entry")
    problem = (
        petab.testsuite_problem(petab.testsuite_path(), model)
        if model.startswith("sbml/")
        else petab.benchmark_problem(petab.benchmark_path(), model)
    )
    if problem.yaml_file is None:
        raise ValueError(problem.error)
    read = core.read_problem(problem.yaml_file, problem.settings, backend="native-c")
    provenance = read.model_provenance
    if not provenance or any(m["backend"] != "native-c" for m in provenance.values()):
        raise ValueError("Expected verified native C for every model")
    start = time.perf_counter_ns()
    curves = []
    if arm == "numeric":
        metadata = read.simulation_metadata
        curves = list(
            zip(metadata["observableId"], metadata["experimentId"], strict=True)
        )
    setup_ns = time.perf_counter_ns() - start

    def measure():
        start = time.perf_counter_ns()
        output = observed(read, arm, curves)
        elapsed = time.perf_counter_ns() - start
        return {"elapsed_ns": elapsed, "output": fingerprint(output)}

    first = measure()
    return {
        "first": first,
        "warm": measure(),
        "projection_setup_ns": setup_ns,
        "request": {
            "corpus_commit": problem.version,
            "nominal_requests_sha256": hashlib.sha256(
                json.dumps(
                    read.requests(), sort_keys=True, separators=(",", ":")
                ).encode()
            ).hexdigest(),
            "yaml_sha256": hashlib.sha256(problem.yaml_file.read_bytes()).hexdigest(),
            "rtol": problem.settings.relative_tolerance,
            "atol": problem.settings.absolute_tolerance,
            "simulations": read.n_simulations,
            "libraries": {
                k: v["native_c"]["library_sha256"] for k, v in provenance.items()
            },
        },
    }


def analyze(records):
    """Require every balanced pair and identical canonical outputs before inference."""
    stats = runpy.run_path(str(Path(__file__).with_name("native-profile.py")))
    results = {}
    for index, model in enumerate(MODELS):
        subset = [r for r in records if r["model"] == model]
        if len(subset) != BLOCKS:
            raise ValueError(f"Incomplete panel for {model}")
        expected = subset[0]["samples"]["table"]
        for block, row in enumerate(subset):
            order = ARMS[::-1] if (index + block) % 2 else ARMS
            if row["block"] != block or tuple(row["samples"]) != order:
                raise ValueError(f"Unbalanced {model} block {block}")
            for item in row["samples"].values():
                if item["request"] != expected["request"] or any(
                    item[p]["output"] != expected["first"]["output"]
                    or item[p]["elapsed_ns"] <= 0
                    for p in PHASES
                ):
                    raise ValueError(f"Different request or result for {model}")
        for phase in PHASES:
            results[f"{model}/{phase}"] = stats["summarize"](
                [
                    r["samples"]["table"][phase]["elapsed_ns"]
                    / r["samples"]["numeric"][phase]["elapsed_ns"]
                    for r in subset
                ]
            )
    stats["adjust"](results)
    return results


def profile(directory):
    """Persist each arm before launching the next process and save qualified paired results."""
    directory.mkdir()
    allowed = sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {allowed[0]})
    metadata = {
        "baseline": BASE,
        "producer": os.environ["GITHUB_SHA"],
        "runner": os.environ["RUNNER_NAME"],
        "run": os.environ["GITHUB_RUN_ID"],
        "attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "core": version("sbmlsim-core"),
        "sbmlsim": version("sbmlsim"),
        "lock": LOCK,
        "cpu": allowed[0],
    }
    (directory / "environment.json").write_text(json.dumps(metadata, indent=2))
    records = []
    for block in range(BLOCKS):
        for index, model in enumerate(MODELS):
            samples = {}
            row = {"block": block, "model": model, "samples": samples}
            path = directory / f"{block:02}-{model.replace('/', '_')}.json"
            for arm in ARMS[::-1] if (index + block) % 2 else ARMS:
                samples[arm] = json.loads(
                    subprocess.check_output(
                        [sys.executable, __file__, model, arm], timeout=300
                    )
                )
                path.write_text(json.dumps(row, indent=2))
            records.append(row)
    (directory / "summary.json").write_text(json.dumps(analyze(records), indent=2))


if __name__ == "__main__":
    guard()
    if len(sys.argv) == 3:
        print(json.dumps(sample(*sys.argv[1:])))
    else:
        profile(Path(sys.argv[1]))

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
import tomllib
from importlib.metadata import version
from pathlib import Path

from sbmlsim.fit.petab_v2 import core

from sbmlsim_compare.corpora import petab
from sbmlsim_compare.corpora.petab import Evaluation, _ids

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
BASE_FUNCTION_SHA256 = (
    "0a6df0f2ee0a173a4e8bab135f149aeb5a0b5e2ba9a87b0f3cf641864e03caad"
)
BASE_NOMINAL_SHA256 = "1ec675e1d4846503cb930eea694c097fb26c42f7b0fb9f5f9a9b1bdc0ded0d75"
MAIN_SHA = "82190f95d81776c7b77557f94e1278e8cf767924"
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
    verify_environment(Path("uv.lock"))


def verify_environment(path):
    """Check actual installed versions and the trusted sources in this job's resolved lock."""
    packages = {p["name"]: p for p in tomllib.loads(path.read_text())["package"]}
    main = packages["sbmlsim"]
    native = packages["sbmlsim-core"]
    source = f"https://github.com/matthiaskoenig/sbmlsim?rev={MAIN_SHA}#{MAIN_SHA}"
    if not (
        main["version"] == version("sbmlsim") == "0.70.0"
        and main["source"] == {"git": source}
        and native["version"] == version("sbmlsim-core") == "0.70.2"
        and native["source"] == {"registry": "https://pypi.org/simple"}
    ):
        raise ValueError("Unexpected released PEtab environment")


def baseline_nominal(read, builds, load):
    """Frozen nominal portion of evaluate_core at BASE, including its original timer."""
    started = time.perf_counter()
    evaluation = core.evaluate(read)
    simulate = time.perf_counter() - started
    if evaluation.failures:
        raise ValueError("; ".join(evaluation.failures))
    table = evaluation.simulations
    return Evaluation(
        simulations=table["simulation"].to_numpy(dtype=float),
        curves=list(
            zip(_ids(table, "observableId"), _ids(table, "experimentId"), strict=True)
        ),
        llh=float(evaluation.llh),
        chi2=float(evaluation.chi2),
        native_models=builds,
        timings={"load": load, "simulate": simulate},
    )


def observed(read, arm, curves):
    """Use each corpus client's own timer. Project and hash the returned values afterward."""
    if arm == "numeric":
        result = petab._nominal_numeric(read, curves, {}, 0.0)
    elif arm == "table":
        result = baseline_nominal(read, {}, 0.0)
    else:
        raise ValueError(arm)
    return {
        "elapsed_ns": round(result.timings["simulate"] * 1e9),
        "output": fingerprint(
            (result.simulations, result.curves, result.llh, result.chi2)
        ),
    }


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


def problem_for(model):
    """Resolve the fixed corpus input."""
    problem = (
        petab.testsuite_problem(petab.testsuite_path(), model)
        if model.startswith("sbml/")
        else petab.benchmark_problem(petab.benchmark_path(), model)
    )
    if problem.yaml_file is None:
        raise ValueError(problem.error)
    return problem


def request_evidence(problem, read):
    """Fingerprint actual nominal requests using the native solver's JSON representation."""
    requests = read.requests()
    provenance = read.model_provenance
    if not provenance or any(m["backend"] != "native-c" for m in provenance.values()):
        raise ValueError("Expected verified native C for every model")
    return {
        "corpus_commit": problem.version,
        "nominal_requests_sha256": hashlib.sha256(
            json.dumps(requests, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        "yaml_sha256": hashlib.sha256(problem.yaml_file.read_bytes()).hexdigest(),
        "solver_tolerances": [
            {
                "relative": r["settings"]["relative_tolerance"],
                "absolute": r["settings"]["absolute_tolerance"],
            }
            for r in requests
        ],
        "simulations": read.n_simulations,
        "libraries": {
            k: v["native_c"]["library_sha256"] for k, v in provenance.items()
        },
    }


def preflight():
    """Serialize every real panel request before the first timed subprocess."""
    evidence = {}
    for model in MODELS:
        problem = problem_for(model)
        read = core.read_problem(
            problem.yaml_file, problem.settings, backend="native-c"
        )
        evidence[model] = request_evidence(problem, read)
    return json.dumps(evidence, allow_nan=False, sort_keys=True, indent=2)


def sample(model, arm):
    """Measure the first nominal call, then a warm call after that single warmup."""
    if model not in MODELS or arm not in ARMS:
        raise ValueError("Unknown panel entry")
    problem = problem_for(model)
    start = time.perf_counter_ns()
    read = core.read_problem(problem.yaml_file, problem.settings, backend="native-c")
    read_ns = time.perf_counter_ns() - start
    start = time.perf_counter_ns()
    curves = []
    if arm == "numeric":
        metadata = read.simulation_metadata
        curves = list(
            zip(metadata["observableId"], metadata["experimentId"], strict=True)
        )
    setup_ns = time.perf_counter_ns() - start

    first = observed(read, arm, curves)
    return {
        "first": first,
        "warm": observed(read, arm, curves),
        "read_problem_ns": read_ns,
        "projection_setup_ns": setup_ns,
        "request": request_evidence(problem, read),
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
        "lock_sha256": hashlib.sha256(Path("uv.lock").read_bytes()).hexdigest(),
        "baseline_evaluate_core_sha256": BASE_FUNCTION_SHA256,
        "baseline_nominal_source_sha256": BASE_NOMINAL_SHA256,
        "simulation_timer": {
            "table": "core.evaluate(read)",
            "numeric": "read.evaluate(simulation_table=False)",
        },
        "cpu": allowed[0],
    }
    (directory / "environment.json").write_text(json.dumps(metadata, indent=2))
    checked = preflight()
    (directory / "requests.json").write_text(checked)
    requests = json.loads(checked)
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
                if samples[arm]["request"] != requests[model]:
                    raise ValueError(
                        f"Child request differs from preflight for {model}"
                    )
            records.append(row)
    (directory / "summary.json").write_text(json.dumps(analyze(records), indent=2))


if __name__ == "__main__":
    guard()
    if len(sys.argv) == 3:
        print(json.dumps(sample(*sys.argv[1:])))
    else:
        profile(Path(sys.argv[1]))

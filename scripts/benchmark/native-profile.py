"""Profile matched native simulations on the trusted HU-GPU corpus runner."""

import copy
import hashlib
import json
import math
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import tomllib
from importlib.metadata import version
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from sbmlsim_compare import measurement
from sbmlsim_compare.native import check, opencor_path, outputs, python_path, tasks

HERE = Path(__file__).resolve().parent
SELECTION = HERE / "native-profile-tasks.json"
BLOCKS = 9


def save(path, data):
    """Write the complete evidence of a finished block immediately."""
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def order(block, model_index):
    """Counterbalance order across adjacent blocks and models."""
    return (
        ("core", "opencor") if (block + model_index) % 2 == 0 else ("opencor", "core")
    )


def fingerprints(document):
    """Hash every binary64 output value and its requested column order by phase."""
    result = {}
    for phase in ("timed", "agreement"):
        names, array = outputs.decode(document["outputs"][phase])
        result[phase] = {
            "columns": names,
            "shape": array.shape,
            "sha256": hashlib.sha256(
                array.astype("<f8", copy=False).tobytes()
            ).hexdigest(),
        }
    return result


def equivalent(document):
    """Require a verified physical match in both independently integrated phases."""
    for phase in ("timed", "agreement"):
        flags = [
            report["weights"].get("equivalent")
            for report in document["simulation"]["absolute_tolerances"][phase]
            if not report["weights"].get("initial_sample")
        ]
        if not flags or not all(flag is True for flag in flags):
            return False
    return True


def core_measure(binary, path, dest, env=None):
    """Run the release Rust harness in a fresh process, collecting untimed counters."""
    completed = subprocess.run(
        [binary, "--out", dest, path],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {}), "SBMLSIM_COMPARE_PROFILE_STATS": "1"},
    )
    counters = {}
    jacobian = None
    for line in completed.stderr.splitlines():
        if line.startswith("profile-jacobian "):
            jacobian = json.loads(line.removeprefix("profile-jacobian "))
        if line.startswith("profile-stats "):
            data = json.loads(line.removeprefix("profile-stats "))
            counters[data["phase"]] = data["stats"]
    (file,) = dest.glob("biomodels/core/rust/*.json")
    doc = json.loads(file.read_text())
    if doc["status"]["code"] == "ok" and (
        set(counters) != {"timed", "agreement"} or jacobian is None
    ):
        raise RuntimeError(f"Missing native integrator counters for {path}")
    return doc, counters, jacobian


def native_model_identity(doc):
    """Return stable evidence that this process used the same native model library."""
    engine = doc["engine"]
    if (engine.get("integrator_backend"), engine.get("model_backend")) != (
        "native",
        "native-c",
    ):
        raise ValueError(
            "Released comparison requires a native integrator and native C model"
        )
    model = doc["environment"]["native_model"]
    if not all(
        re.fullmatch(r"[a-f0-9]{64}", model[key])
        for key in ("source_sha256", "library_sha256")
    ):
        raise ValueError("Invalid native C model identity")
    if (
        not model["compiler"]
        or not model["compiler_flags"]
        or not model["library_path"]
    ):
        raise ValueError("Incomplete native C model build evidence")
    return {
        key: model[key]
        for key in ("compiler", "compiler_flags", "source_sha256", "library_sha256")
    }


def checked_sample(document, task, expected_bits, expected_stats, counters):
    """Validate path identity, reproducibility and actual task call counts."""
    if (
        document["status"]["code"] != "ok"
        or document["task"]["sha256"] != task["sha256"]
    ):
        raise ValueError(f"Failed or mismatched task {task['model']['id']}")
    timing = document["timings"]["simulate"]
    config = task["measure"]
    if (timing["calls"], timing["warmups"], len(timing["rounds"])) != (
        config["repetitions"],
        config["warmups"],
        config["rounds"],
    ):
        raise ValueError("Harness timing settings differ from the task")
    bits = fingerprints(document)
    if expected_bits is not None and (
        bits != expected_bits or counters != expected_stats
    ):
        raise ValueError(
            f"Unstable outputs or solver counters for {task['model']['id']}"
        )
    return {"timing": timing, "outputs": bits, "stats": counters}


# The first two arms use identical compiler options; only the solver
# request differs. The third arm measures the cost of a different build.
MODES = {
    "analytic": ("analytic", "analytic"),
    "runtime_fd": ("analytic", "difference_quotient"),
    "compiled_fd": ("difference_quotient", "difference_quotient"),
}


def variant(task, mode):
    """Change only the controlled compiler/solver choices and refresh the digest."""
    result = copy.deepcopy(task)
    compile_mode, runtime_mode = MODES[mode]
    result["compile"]["jacobian"] = compile_mode
    for phase in result["simulations"].values():
        for settings in (phase["settings"], phase["request"]["settings"]):
            settings.update(jacobian=runtime_mode, linear_solver="dense")
    result["sha256"] = tasks.task_sha256(result)
    return result


def mode_order(block, index):
    """Balance each arm's position over nine blocks and reverse pair orders."""
    modes = list(MODES)
    offset = (block + index) % 3
    modes = modes[offset:] + modes[:offset]
    return modes if (block // 3 + index) % 2 == 0 else modes[::-1]


def write_variant(path, task, mode, directory):
    """Write the modified request and retain every immutable model input byte."""
    changed = variant(task, mode)
    target = directory / changed["file"]
    target.parent.mkdir(parents=True, exist_ok=True)
    for model in (task["sbml"], (task.get("roadrunner") or {}).get("sbml")):
        if model:
            shutil.copyfile(path.parent / model["file"], target.parent / model["file"])
    save(target, changed)
    tasks.read_task(target)
    return target


def jacobian_profile(out, paths, reference, core):
    """Compare solver requests against the canonical outputs in both phases."""
    inputs, refs = {}, {}
    for model, path in paths.items():
        task = tasks.read_task(path)
        refs[model] = json.loads(
            (reference / "biomodels/core/rust" / f"{model}.json").read_text()
        )
        for mode in MODES:
            inputs[model, mode] = write_variant(
                path, task, mode, out / "jacobian-tasks" / mode
            )
    first, rows = {}, []
    for block in range(BLOCKS):
        for index, model in enumerate(paths):
            samples: dict[str, dict[str, Any]] = {}
            for mode in mode_order(block, index):
                path = inputs[model, mode]
                task = tasks.read_task(path)
                with tempfile.TemporaryDirectory() as tmp:
                    doc, stats, descriptor = core_measure(core, path, Path(tmp))
                entry = {
                    "task": task["sha256"],
                    "status": doc["status"],
                    "timings": doc["timings"],
                }
                samples[mode] = entry
                if doc["status"]["code"] != "ok":
                    continue
                prior = first.get((model, mode))
                sample = checked_sample(
                    doc,
                    task,
                    prior["outputs"] if prior else None,
                    prior["stats"] if prior else None,
                    stats,
                )
                if prior is None:
                    first[model, mode] = sample
                    sample["descriptor"] = descriptor
                    save(out / f"{model}-{mode}-jacobian.json", descriptor)
                    measurement.write(doc, out / "jacobian-raw" / mode)
                entry.update(outputs=sample["outputs"], stats=stats)
                entry["agreement_with_baseline"] = {
                    phase: check._compare_outputs(refs[model], doc, (phase,), False)
                    for phase in ("timed", "agreement")
                }
            analytic = first.get((model, "analytic"))
            runtime_fd = first.get((model, "runtime_fd"))
            if (
                analytic
                and runtime_fd
                and analytic["descriptor"] != runtime_fd["descriptor"]
            ):
                raise ValueError(
                    f"Different compiled modules in the solver comparison for {model}"
                )
            ratios = {}
            arms = [samples[k] for k in ("analytic", "runtime_fd")]
            if all(
                a["status"]["code"] == "ok"
                and all(why is None for _, why in a["agreement_with_baseline"].values())
                for a in arms
            ):
                ratios["solve_analytic_over_fd"] = (
                    arms[0]["timings"]["simulate"]["median"]
                    / arms[1]["timings"]["simulate"]["median"]
                )
            if all(
                "compile" in samples[k]["timings"] for k in ("analytic", "compiled_fd")
            ):
                ratios["compile_analytic_over_fd"] = (
                    samples["analytic"]["timings"]["compile"]["median"]
                    / samples["compiled_fd"]["timings"]["compile"]["median"]
                )
            rows.append(
                {
                    "model": model,
                    "block": block + 1,
                    "order": list(samples),
                    "arms": samples,
                    "ratios": ratios,
                }
            )
        save(out / "jacobian-blocks.json", rows)


def diagnostic(command, log):
    """Keep the real diagnostic or the reason the local tool cannot provide it."""
    if not shutil.which(str(command[0])):
        log.write_text(f"{command[0]} unavailable\n")
        return False
    with log.open("w") as stream:
        return (
            subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT).returncode
            == 0
        )


def build_value(pattern, text):
    """Read exactly one value from a build manifest or dynamic linkage record."""
    values = re.findall(pattern, text, re.IGNORECASE)
    if len(values) != 1:
        raise ValueError(f"Expected exactly one {pattern!r} in the build metadata")
    return values[0]


def solver_builds(cpp, out, opencor_version):
    """Record the build inputs of the exact native libraries, including SUNDIALS."""
    graph = json.loads(
        subprocess.check_output(
            ["cargo", "metadata", "--locked", "--format-version", "1"],
            cwd="native/rust",
            text=True,
        )
    )
    (solver,) = [p for p in graph["packages"] if p["name"] == "sbmlsim-csolvers"]
    source = (
        Path(solver["manifest_path"]).parents[2] / "third_party/sundials/CMakeLists.txt"
    )
    text = source.read_text()
    ver = ".".join(
        build_value(rf'set\(PACKAGE_VERSION_{part} "(\d+)"\)', text)
        for part in ("MAJOR", "MINOR", "PATCH")
    )
    upstream = f"https://raw.githubusercontent.com/opencor/libopencor/v{opencor_version}/src/3rdparty/SUNDIALS/CMakeLists.txt"
    with urlopen(upstream, timeout=60) as response:
        pinned = response.read().decode()
    (out / "opencor-sundials.cmake").write_text(pinned)
    linked = subprocess.check_output(["ldd", str(cpp)], text=True)
    lib = Path(build_value(r"libOpenCOR[^ ]* => (\S+)", linked))
    return {
        "core": {"method": "CVODES", "sundials": ver, "source": solver["source"]},
        "opencor": {
            "method": "CVODE",
            "sundials": build_value(r"set\(PACKAGE_VERSION v([^)]*)\)", pinned),
            "manifest": upstream,
            "library_sha256": hashlib.sha256(lib.read_bytes()).hexdigest(),
        },
    }


def summarize(ratios):
    """Report a distribution-free paired median interval and exact two-sided sign test."""
    ordered = sorted(ratios)
    n = len(ordered)
    k = max(
        i
        for i in range(1, n // 2 + 1)
        if 2 * sum(math.comb(n, j) for j in range(i)) / 2**n <= 0.05
    )
    wins = sum(r > 1 for r in ratios)
    non_ties = wins + sum(r < 1 for r in ratios)
    p = min(
        1.0,
        2
        * sum(math.comb(non_ties, i) for i in range(min(wins, non_ties - wins) + 1))
        / 2**non_ties,
    )
    return {
        "median": statistics.median(ratios),
        "ci": [ordered[k - 1], ordered[-k]],
        "wins": wins,
        "pairs": n,
        "sign_p": p,
    }


def adjust(results):
    """Adjust two-sided sign probabilities over every admitted model."""
    ranked = sorted(results.values(), key=lambda r: r["sign_p"])
    previous = 0.0
    for i, row in enumerate(ranked):
        previous = max(previous, min(1.0, (len(ranked) - i) * row["sign_p"]))
        row["holm_p"] = previous


def native_pair_agreement(core, opencor):
    """Check timed output coordinates and strict trajectories of the two measured backends."""
    for phase in ("timed", "agreement"):
        names, left = outputs.decode(core["outputs"][phase])
        cols, right = outputs.decode(opencor["outputs"][phase])
        if names != cols or left.shape != right.shape or "time" not in names:
            raise ValueError(f"Different native {phase} output columns or shape")
        time = names.index("time")
        if not (left[:, time] == right[:, time]).all():
            raise ValueError(f"Different native {phase} output times")
    agreement, reason = check._compare_outputs(core, opencor, ("agreement",), False)
    if reason or not agreement or not agreement["passed"]:
        raise ValueError(f"Strict native Core/OpenCOR agreement failed: {reason}")
    return agreement


def strict_panel(checks, models):
    """Require each canonical cross-engine comparison to actually pass."""
    rows = [
        row
        for row in checks.rows
        if (row.engine, row.path, row.against) == ("opencor", "cpp", "core python")
    ]
    if (
        len(rows) != len(models)
        or {row.model for row in rows} != set(models)
        or any(row.core_outcome != "pass" for row in rows)
    ):
        raise ValueError("Missing or failed strict Core/OpenCOR agreement")


def released_summary(records, paths):
    """Require the full counterbalanced panel before reporting within-model paired ratios."""
    results = {}
    if len(records) != 12 * len(paths):
        raise ValueError("Incomplete released comparison")
    for index, model in enumerate(paths):
        rows = [r for r in records if r["model"] == model]
        if [(r["block"], tuple(r["order"])) for r in rows] != [
            (i + 1, order(i, index)) for i in range(12)
        ]:
            raise ValueError(f"Incomplete or unbalanced comparison for {model}")
        ratios = [r["opencor_over_core"] for r in rows]
        if not all(math.isfinite(r) and r > 0 for r in ratios):
            raise ValueError(f"Invalid paired timing for {model}")
        results[model] = summarize(ratios)
    adjust(results)
    return results


def main(out):
    """Prepare canonical tasks and replays, compare fresh processes, then profile separately."""
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RUNNER_OS") != "Linux"
    ):
        raise RuntimeError("Run through the trusted native-profile workflow")
    if os.environ.get("RELEASED_COMPARISON") != "true":
        raise ValueError("Only released native-C comparisons can run")
    out.mkdir()
    selected = json.loads(SELECTION.read_text())
    archived = {
        "sbmlsim-core": "0.69.4",
        "sbmlsim": "0.69.8",
        "libopencor": "2.20261205.0",
        "libroadrunner": "2.12.0.dev780",
        "sbml2cellml": "0.6.2",
    }
    versions = {p: version(p) for p in archived}
    if versions != archived:
        raise ValueError(f"Expected released baseline packages: {versions}")
    core = Path(os.environ["CARGO_TARGET_DIR"]) / "release/sbmlsim-compare-native"
    core_version = subprocess.check_output([core, "--version"], text=True).strip()
    lock = tomllib.loads(Path("native/rust/Cargo.lock").read_text())
    (engine_package,) = [p for p in lock["package"] if p["name"] == "sbmlsim-engine"]
    release = archived["sbmlsim-core"]
    source, _, commit = engine_package["source"].partition("#")
    if (
        engine_package["version"] != release
        or not source.endswith(f"?tag=v{release}")
        or not re.fullmatch(r"[a-f0-9]{40}", commit)
        or not core_version.endswith(f"on sbmlsim-core {release} (v{release} {commit})")
    ):
        raise ValueError(core_version)
    cpp = opencor_path.prepare_harness(
        Path(os.environ["XDG_CACHE_HOME"]) / "libopencor-cpp",
        Path(os.environ["RUNNER_TEMP"]) / "opencor-build",
    )
    task_dir, reference = out / "tasks", out / "reference"
    tasks.write_tasks("biomodels", task_dir, list(selected))
    paths = {p.parent.name: p for p in tasks.task_files(task_dir)}
    if set(paths) != set(selected):
        raise ValueError("The fixed input panel was not fully generated")
    for model, path in paths.items():
        if tasks.read_task(path)["sha256"] != selected[model]:
            raise ValueError(f"The archived request or model changed for {model}")
    slot = sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {slot[0]})
    generated = python_path.run(task_dir, reference)
    if generated.failed:
        raise ValueError(str(generated.failed))
    save(
        out / "conditions.json",
        {
            "profile": "released-comparison",
            "commit": os.environ["GITHUB_SHA"],
            "run": os.environ["GITHUB_RUN_ID"],
            "runner": os.environ["RUNNER_NAME"],
            "solvers": solver_builds(cpp, out, versions["libopencor"]),
            "platform": platform.platform(),
            "slot_affinity": slot,
            "measurement_affinity": sorted(os.sched_getaffinity(0)),
            "versions": versions,
            "core": core_version,
            "binaries": {
                str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (core, cpp)
            },
        },
    )
    for name, args in {
        "cpu": ["lscpu"],
        "cc": ["cc", "--version"],
        "cxx": ["c++", "--version"],
        "rust": ["rustc", "-Vv"],
        "opencor-linkage": ["ldd", str(cpp)],
    }.items():
        diagnostic(args, out / f"{name}.txt")
    records, initial = [], {}
    for block in range(12):
        for model_index, (model, path) in enumerate(paths.items()):
            task = tasks.read_task(path)
            engines = order(block, model_index)
            row = {
                "block": block + 1,
                "model": model,
                "order": engines,
                "task": task["sha256"],
                "paths": {},
            }
            first_docs = {}
            for engine in engines:
                if engine == "core":
                    with tempfile.TemporaryDirectory() as tmp:
                        doc, counters, _ = core_measure(core, path, Path(tmp))
                else:
                    doc = opencor_path.measure_cpp(path, reference, cpp)
                    if not equivalent(doc):
                        raise ValueError(
                            f"Different OpenCOR physical settings for {model}"
                        )
                    counters = None
                prior = initial.get((model, engine))
                sample = checked_sample(
                    doc,
                    task,
                    prior["outputs"] if prior else None,
                    prior["stats"] if prior else None,
                    counters,
                )
                if engine == "core":
                    sample["native_model"] = native_model_identity(doc)
                    if prior and sample["native_model"] != prior["native_model"]:
                        raise ValueError(f"Native C model identity changed for {model}")
                if prior is None:
                    first_docs[engine] = doc
                    initial[model, engine] = sample
                    measurement.write(doc, reference)
                row["paths"][engine] = sample
            if block == 0:
                row["strict_native_agreement"] = native_pair_agreement(
                    first_docs["core"], first_docs["opencor"]
                )
            row["opencor_over_core"] = (
                row["paths"]["opencor"]["timing"]["median"]
                / row["paths"]["core"]["timing"]["median"]
            )
            records.append(row)
        save(out / "blocks.json", records)
        if block == 0:
            checks = check.check_directory(
                reference, tasks_directory=task_dir, engines=("core", "opencor")
            )
            (out / "native-check.json").write_text(check.to_json(checks))
            strict_panel(checks, paths)
            if not checks.passed:
                raise ValueError(
                    "Native paths did not pass the canonical reference checks"
                )
    save(
        out / "ratios.json",
        {
            model: statistics.median(
                r["opencor_over_core"] for r in records if r["model"] == model
            )
            for model in paths
        },
    )
    save(out / "paired-comparison.json", released_summary(records, paths))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())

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
SELECTION = HERE / "native-profile-tasks-0.70.0.json"
BLOCKS = 12


def save(path, data):
    """Write the complete evidence of a finished block immediately."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def order(block, model_index):
    """Counterbalance order across adjacent blocks and models."""
    return pair_order(block, model_index, ("core", "opencor"))


def pair_order(block, model_index, arms):
    """Alternate each matched pair across adjacent blocks and models."""
    return arms if (block + model_index) % 2 == 0 else arms[::-1]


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


def core_measure(binary, path, dest, env=None, native_source=None):
    """Run the release Rust harness in a fresh process, collecting untimed counters."""
    completed = subprocess.run(
        [
            binary,
            "--out",
            dest,
            *(["--native-source", native_source] if native_source else []),
            path,
        ],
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
    """Balance each arm's position over twelve blocks and reverse pair orders."""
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
                identity = native_model_identity(doc)
                prior = first.get((model, mode))
                sample = checked_sample(
                    doc,
                    task,
                    prior["outputs"] if prior else None,
                    prior["stats"] if prior else None,
                    stats,
                )
                if prior and identity != prior["native_model"]:
                    raise ValueError(
                        f"Native C model identity changed for {model}/{mode}"
                    )
                sample["native_model"] = identity
                if prior is None:
                    first[model, mode] = sample
                    sample["descriptor"] = descriptor
                    save(out / f"{model}-{mode}-jacobian.json", descriptor)
                    measurement.write(doc, out / "jacobian-raw" / mode)
                entry.update(
                    outputs=sample["outputs"], stats=stats, native_model=identity
                )
                entry["agreement_with_baseline"] = {
                    phase: check._compare_outputs(refs[model], doc, (phase,), False)
                    for phase in ("timed", "agreement")
                }
            analytic = first.get((model, "analytic"))
            runtime_fd = first.get((model, "runtime_fd"))
            if (
                analytic
                and runtime_fd
                and (
                    analytic["descriptor"] != runtime_fd["descriptor"]
                    or analytic["native_model"] != runtime_fd["native_model"]
                )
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
    save(out / "jacobian-comparison.json", jacobian_summary(rows, paths))


def jacobian_summary(records, paths):
    """Require complete native pairs and keep quality exclusions visible."""
    if len(records) != BLOCKS * len(paths):
        raise ValueError("Incomplete native Jacobian comparison")
    result = {}
    for metric in ("solve_analytic_over_fd", "compile_analytic_over_fd"):
        admitted, excluded = {}, {}
        for index, model in enumerate(paths):
            rows = [r for r in records if r["model"] == model]
            if [(r["block"], r["order"]) for r in rows] != [
                (block + 1, mode_order(block, index)) for block in range(BLOCKS)
            ]:
                raise ValueError(f"Incomplete or unbalanced Jacobian pairs for {model}")
            ratios = [r["ratios"].get(metric) for r in rows]
            if any(r is None for r in ratios):
                excluded[model] = {
                    "reason": "A paired arm failed or did not match canonical outputs",
                    "valid_pairs": sum(r is not None for r in ratios),
                }
                continue
            if not all(math.isfinite(r) and r > 0 for r in ratios):
                raise ValueError(f"Invalid native Jacobian timing for {model}")
            admitted[model] = summarize(ratios)
        adjust(admitted)
        result[metric] = {"models": admitted, "excluded": excluded}
    return result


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


def adjust(results, family_size=None):
    """Apply Holm to the family, counting untested hypotheses as p=1."""
    ranked = sorted(results.values(), key=lambda r: r["sign_p"])
    size = len(ranked) if family_size is None else family_size
    previous = 0.0
    for i, row in enumerate(ranked):
        previous = max(previous, min(1.0, (size - i) * row["sign_p"]))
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
    if agreement is None:
        raise ValueError("Missing strict native agreement")
    return {**agreement, "reason": reason}


def strict_panel(checks, measured):
    """Only a reproduced numerical cross-engine difference may be excluded."""
    seen = set()
    for row in checks.rows:
        if (row.engine, row.path, row.against) != ("opencor", "cpp", "core python"):
            if row.outcome in check.FAILING:
                raise ValueError(
                    f"Canonical path check failed for {row.model}: {row.message}"
                )
            continue
        if row.model in seen or row.model not in measured:
            raise ValueError("Unexpected strict Core/OpenCOR comparison")
        seen.add(row.model)
        accuracy = measured[row.model]
        expected = "pass" if accuracy["passed"] else "differs"
        if row.core_outcome != expected or not row.agreement:
            raise ValueError(
                f"Inconsistent strict Core/OpenCOR comparison for {row.model}"
            )
        if (row.agreement["worst"], row.agreement["max_rel"]) != (
            accuracy["worst"],
            accuracy["max_rel"],
        ):
            raise ValueError(f"Different canonical accuracy evidence for {row.model}")
    if seen != set(measured) or not checks.compared:
        raise ValueError("Missing strict Core/OpenCOR comparison")


# Only an immutable revision reviewed with this controller can run on HU.
CANDIDATE_COMMIT = "25358a2b8eafdb557a26656c2e869c5632f35dc0"
BASELINE_COMMIT = "2fbed8901d120e494a8b98877ce87b66e5fc71aa"


def candidate_locks(released, candidate):
    """Require identical Cargo packages, feature dependencies and checksums outside the pin."""

    def source(lock):
        (engine,) = [
            p for p in tomllib.loads(lock)["package"] if p["name"] == "sbmlsim-engine"
        ]
        return engine["source"]

    old, new = source(released), source(candidate)
    repository = "git+https://github.com/matthiaskoenig/sbmlsim-core?"
    if (
        old != f"{repository}tag=v0.70.1#{BASELINE_COMMIT}"
        or new != f"{repository}rev={CANDIDATE_COMMIT}#{CANDIDATE_COMMIT}"
    ):
        raise ValueError("Unexpected Core candidate or release pin")
    if tomllib.loads(candidate.replace(new, old)) != tomllib.loads(released):
        raise ValueError(
            "The candidate Cargo dependency graph differs from the release"
        )


def candidate_build(out, scratch):
    """Build the same checked-out harness with its sole change of Core revision."""
    release = Path("native/rust").resolve()
    harness = scratch / "rust"
    shutil.copytree(
        release, harness, ignore=shutil.ignore_patterns("target", "__pycache__")
    )
    subprocess.run([sys.executable, harness / "pin.py", CANDIDATE_COMMIT], check=True)
    release_lock = (release / "Cargo.lock").read_text()
    candidate_lock = (harness / "Cargo.lock").read_text()
    candidate_locks(release_lock, candidate_lock)
    for name in ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml"):
        for arm, directory in (("release", release), ("candidate", harness)):
            shutil.copyfile(directory / name, out / f"{arm}-{name}")
    env = {**os.environ, "CARGO_TARGET_DIR": str(scratch / "target")}
    subprocess.run(
        ["cargo", "build", "--release", "--locked"], cwd=harness, env=env, check=True
    )
    binary = scratch / "target/release/sbmlsim-compare-native"
    identity = subprocess.check_output([binary, "--version"], text=True).strip()
    if not identity.endswith(
        f"on sbmlsim-core 0.70.1 ({CANDIDATE_COMMIT} {CANDIDATE_COMMIT})"
    ):
        raise ValueError(f"Unexpected candidate executable: {identity}")
    return binary


def native_sources(out, path, task, binaries):
    """Export the two reviewed C kernels and prove both receive the same model representation."""
    sources = {}
    descriptor = None
    for arm, binary in binaries.items():
        dest = out / "sources" / arm / f"{task['model']['id']}.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [binary, "--export-native-source", "--out", dest, path], check=True
        )
        payload = json.loads(dest.read_bytes())
        expected = BASELINE_COMMIT if arm == "release" else CANDIDATE_COMMIT
        if (
            payload["task_sha256"] != task["sha256"]
            or payload["producer_commit"] != expected
            or hashlib.sha256(payload["code"].encode()).hexdigest()
            != payload["source_sha256"]
        ):
            raise ValueError(f"Unverified native source for {path}/{arm}")
        current = json.dumps(payload["description"], sort_keys=True, allow_nan=False)
        if descriptor is not None and current != descriptor:
            raise ValueError(
                f"Candidate changed the native model description for {path}"
            )
        descriptor = current
        sources[arm] = (dest, payload["source_sha256"])
    return sources


def candidate_profile(out, paths, release, candidate):
    """Replay both generated C kernels in fresh processes of the same native engine."""
    binaries = {"release": release, "candidate": candidate}
    sources = {
        model: native_sources(out, path, tasks.read_task(path), binaries)
        for model, path in paths.items()
    }
    initial, records = {}, []
    for block in range(BLOCKS):
        for index, (model, path) in enumerate(paths.items()):
            task = tasks.read_task(path)
            arms = pair_order(block, index, ("release", "candidate"))
            samples = {}
            for arm in arms:
                with tempfile.TemporaryDirectory() as tmp:
                    doc, counters, jacobian = core_measure(
                        release, path, Path(tmp), native_source=sources[model][arm][0]
                    )
                if not counters or task["compile"]["parameter_jacobian"] is not False:
                    raise ValueError(f"Unmatched native task in {model}")
                if (
                    doc["environment"]["sources"]["sbmlsim-core"]["commit"]
                    != BASELINE_COMMIT
                    or "compile" in doc["timings"]
                ):
                    raise ValueError(
                        f"Unexpected replay engine or compilation timing for {model}/{arm}"
                    )
                previous = initial.get((model, arm))
                sample = checked_sample(
                    doc,
                    task,
                    previous["outputs"] if previous else None,
                    previous["stats"] if previous else None,
                    counters,
                )
                sample["native_model"] = native_model_identity(doc)
                if (
                    sample["native_model"]["source_sha256"] != sources[model][arm][1]
                    or jacobian["source_sha256"] != sources[model][arm][1]
                ):
                    raise ValueError(
                        f"Replay compiled different native source for {model}/{arm}"
                    )
                sample["jacobian"] = {
                    k: v for k, v in jacobian.items() if k != "source_sha256"
                }
                if previous is not None and (
                    sample["native_model"] != previous["native_model"]
                    or sample["jacobian"] != previous["jacobian"]
                ):
                    raise ValueError(
                        f"Native build or Jacobian changed within {model}/{arm}"
                    )
                if previous is None:
                    initial[model, arm] = sample
                    measurement.write(doc, out / arm)
                samples[arm] = sample
            ratio = candidate_ratio(samples["release"], samples["candidate"])
            records.append(
                {
                    "block": block + 1,
                    "model": model,
                    "order": arms,
                    "task": task["sha256"],
                    "paths": samples,
                    "release_over_candidate": ratio,
                }
            )
        save(out / "candidate-blocks.json", records)
    save(
        out / "candidate-comparison.json",
        paired_summary(
            records, paths, ("release", "candidate"), "release_over_candidate"
        ),
    )


def candidate_ratio(release, candidate):
    """Refuse different trajectories, solver work, compiler environments or invalid timings."""
    for key in ("outputs", "stats", "jacobian"):
        if release[key] != candidate[key]:
            raise ValueError(f"Candidate differs from the release in {key}")
    for key in ("compiler", "compiler_flags"):
        if release["native_model"][key] != candidate["native_model"][key]:
            raise ValueError(f"Candidate differs from the release in {key}")
    values = [sample["timing"]["median"] for sample in (release, candidate)]
    if not all(math.isfinite(value) and value > 0 for value in values):
        raise ValueError("Invalid candidate timing")
    return values[0] / values[1]


def released_summary(records, paths):
    """Summarize paired released OpenCOR and Core processes."""
    excluded = {}
    for model in paths:
        failed = [
            r
            for r in records
            if r["model"] == model and not r["strict_native_agreement"]["passed"]
        ]
        if failed:
            excluded[model] = {
                "reason": failed[0]["strict_native_agreement"]["reason"],
                "failed_blocks": [r["block"] for r in failed],
            }
    admitted = paired_summary(
        records, paths, ("core", "opencor"), "opencor_over_core", excluded
    )
    return {"models": admitted, "excluded": excluded}


def paired_summary(records, paths, arms, ratio, excluded=()):
    """Require the full counterbalanced panel before reporting within-model paired ratios."""
    results = {}
    if len(records) != BLOCKS * len(paths):
        raise ValueError("Incomplete released comparison")
    for index, model in enumerate(paths):
        rows = [r for r in records if r["model"] == model]
        if [(r["block"], tuple(r["order"])) for r in rows] != [
            (i + 1, pair_order(i, index, arms)) for i in range(BLOCKS)
        ]:
            raise ValueError(f"Incomplete or unbalanced comparison for {model}")
        ratios = [r[ratio] for r in rows]
        if not all(math.isfinite(r) and r > 0 for r in ratios):
            raise ValueError(f"Invalid paired timing for {model}")
        if model not in excluded:
            results[model] = summarize(ratios)
    adjust(results, len(paths))
    return results


def main(out):
    """Compare released native models in counterbalanced fresh processes on HU."""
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
        "sbmlsim-core": "0.70.1",
        "sbmlsim": "0.70.0",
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
    task_dir, reference = out / "tasks", out / "reference"
    tasks.write_tasks("biomodels", task_dir, list(selected))
    paths = {p.parent.name: p for p in tasks.task_files(task_dir)}
    if set(paths) != set(selected):
        raise ValueError("The fixed input panel was not fully generated")
    for model, path in paths.items():
        if tasks.read_task(path)["sha256"] != selected[model]:
            raise ValueError(f"The archived request or model changed for {model}")
    slot = sorted(os.sched_getaffinity(0))
    if os.environ.get("CANDIDATE_COMPARISON") == "true":
        if os.environ.get("JACOBIAN_COMPARISON") == "true" or commit != BASELINE_COMMIT:
            raise ValueError(
                "The native candidate requires its exact release baseline alone"
            )
        with tempfile.TemporaryDirectory() as tmp:
            candidate = candidate_build(out, Path(tmp))
            os.sched_setaffinity(0, {slot[0]})
            save(
                out / "conditions.json",
                {
                    "profile": "native-candidate",
                    "commit": os.environ["GITHUB_SHA"],
                    "run": os.environ["GITHUB_RUN_ID"],
                    "runner": os.environ["RUNNER_NAME"],
                    "platform": platform.platform(),
                    "slot_affinity": slot,
                    "measurement_affinity": sorted(os.sched_getaffinity(0)),
                    "versions": versions,
                    "core_revisions": {
                        "release": commit,
                        "candidate": CANDIDATE_COMMIT,
                    },
                    "integrator_executable_sha256": hashlib.sha256(
                        core.read_bytes()
                    ).hexdigest(),
                    "generator_binaries": {
                        arm: hashlib.sha256(binary.read_bytes()).hexdigest()
                        for arm, binary in (("release", core), ("candidate", candidate))
                    },
                },
            )
            for name, args in {
                "cpu": ["lscpu"],
                "cc": ["cc", "--version"],
                "rust": ["rustc", "-Vv"],
            }.items():
                diagnostic(args, out / f"{name}.txt")
            candidate_profile(out, paths, core, candidate)
        return
    cpp = opencor_path.prepare_harness(
        Path(os.environ["XDG_CACHE_HOME"]) / "libopencor-cpp",
        Path(os.environ["RUNNER_TEMP"]) / "opencor-build",
    )
    os.sched_setaffinity(0, {slot[0]})
    generated = python_path.run(task_dir, reference)
    if generated.failed:
        raise ValueError(str(generated.failed))
    save(
        out / "conditions.json",
        {
            "profile": (
                "native-jacobian"
                if os.environ.get("JACOBIAN_COMPARISON") == "true"
                else "released-comparison"
            ),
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
    if os.environ.get("JACOBIAN_COMPARISON") == "true":
        # Generate the canonical Rust/native baseline independently of the
        # controlled solver variants. Both paths must agree with Python/native.
        for path in paths.values():
            with tempfile.TemporaryDirectory() as tmp:
                doc, _, _ = core_measure(core, path, Path(tmp))
            native_model_identity(doc)
            measurement.write(doc, reference)
        baseline = check.check_directory(
            reference, tasks_directory=task_dir, engines=("core",)
        )
        (out / "native-check.json").write_text(check.to_json(baseline))
        if not baseline.passed:
            raise ValueError("Native Rust/Python baseline comparison failed")
        jacobian_profile(out, paths, reference, core)
        return
    released_profile(out, paths, reference, task_dir, core, cpp)


def released_profile(out, paths, reference, task_dir, core, cpp):
    """Checkpoint both arms and retain numerical exclusions across the full panel."""
    records, initial, accuracy = [], {}, {}
    pairs = out / "pairs"
    pairs.mkdir()
    for block in range(BLOCKS):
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
            checkpoint = pairs / f"{block + 1:02d}-{model}.json"
            first_docs = {}
            for engine in engines:
                if engine == "core":
                    with tempfile.TemporaryDirectory() as tmp:
                        doc, counters, _ = core_measure(core, path, Path(tmp))
                else:
                    doc = opencor_path.measure_cpp(path, reference, cpp)
                    counters = None
                row["paths"][engine] = {
                    "status": doc["status"],
                    "task": doc["task"],
                    "timings": doc["timings"],
                    "stats": counters,
                }
                save(checkpoint, row)
                if engine == "opencor" and not equivalent(doc):
                    raise ValueError(f"Different OpenCOR physical settings for {model}")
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
                row["paths"][engine].update(sample)
                save(checkpoint, row)
            if block == 0:
                accuracy[model] = native_pair_agreement(
                    first_docs["core"], first_docs["opencor"]
                )
            # checked_sample verifies identical phase fingerprints on every repeat.
            row["strict_native_agreement"] = accuracy[model]
            row["opencor_over_core"] = (
                row["paths"]["opencor"]["timing"]["median"]
                / row["paths"]["core"]["timing"]["median"]
            )
            save(checkpoint, row)
            records.append(row)
        save(out / "blocks.json", records)
        if block == 0:
            checks = check.check_directory(
                reference, tasks_directory=task_dir, engines=("core", "opencor")
            )
            (out / "native-check.json").write_text(check.to_json(checks))
            strict_panel(checks, accuracy)
    summary = released_summary(records, paths)
    save(
        out / "ratios.json",
        {m: result["median"] for m, result in summary["models"].items()},
    )
    save(out / "paired-comparison.json", summary)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())

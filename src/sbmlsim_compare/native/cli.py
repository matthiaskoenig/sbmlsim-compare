"""The command line of the native benchmark: `python -m sbmlsim_compare native`.

```bash
# the tasks of a model set: benchmark, dosing, complex-models, biomodels
python -m sbmlsim_compare native tasks benchmark --out tasks [--models demo hctz]

# the Python path of every task
python -m sbmlsim_compare native python tasks --out results

# the Rust and the C++ path (native/rust, native/cpp)
native/rust/target/release/sbmlsim-compare-native --out results tasks
native/cpp/build/sbmlsim-compare-cpp --out results tasks

# the C++ path of AMICI (native/amici), a harness per model, on the replays the
# Python path of AMICI wrote beside the tasks
python -m sbmlsim_compare native amici tasks --out results [--build DIR]

# the C++ path of OpenCOR (native/opencor), on the C++ library of the release of
# libOpenCOR the Python path runs, on the replays its Python path wrote
python -m sbmlsim_compare native opencor tasks --out results [--libraries DIR] [--build DIR]

# the WebAssembly paths of the engine core: the npm package of the release of
# the bindings in headless Chromium (Playwright) and in Node
python -m sbmlsim_compare native wasm tasks --out results --runtime chromium
python -m sbmlsim_compare native wasm tasks --out results --runtime node
# the equivalence check, which records the agreements into the measurements,
# against the baselines of the agreement of the C++ path with the core
python -m sbmlsim_compare native check results --tasks tasks [--paths python rust]
python -m sbmlsim_compare native check results --tasks tasks --engines core roadrunner amici opencor
python -m sbmlsim_compare native check results --tasks tasks --write-baselines

# the commit of sys-bio/roadrunner the installed libroadrunner was built from
python -m sbmlsim_compare native copasi <tasks> --out <measurements>
python -m sbmlsim_compare native roadrunner-commit
python -m sbmlsim_compare native copasi-version
```

The exit code is 0, 1 for a check which fails, a model set without any task
or a task the Python path could not measure, and 2 for a bad command line.
"""

from __future__ import annotations

import argparse
import sys
from functools import cache
from pathlib import Path

from sbmlsim_compare.native import check as native_check
from sbmlsim_compare.native import python_path, tasks


def _parser() -> argparse.ArgumentParser:
    """Get the parser of the command line."""
    parser = argparse.ArgumentParser(
        prog="python -m sbmlsim_compare native",
        description="The native benchmark: one simulation on the Python, Rust and C++ path.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    write = commands.add_parser("tasks", help="write the tasks of a model set")
    write.add_argument("corpus", choices=list(tasks.MODEL_SETS))
    write.add_argument("--out", type=Path, required=True)
    write.add_argument(
        "--min-rounds", type=int, default=1, help="minimum warm rounds per model"
    )
    write.add_argument("--models", nargs="+", help="the ids of the models, all without")
    run = commands.add_parser("python", help="measure the tasks on the Python path")
    run.add_argument("tasks", type=Path)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--models", nargs="+", help="the ids of the models, all without")
    amici = commands.add_parser(
        "amici", help="measure the tasks on the C++ path of AMICI"
    )
    amici.add_argument("tasks", type=Path)
    amici.add_argument("--out", type=Path, required=True)
    amici.add_argument(
        "--build",
        type=Path,
        default=Path("native") / "amici" / "build",
        help="the directory of the builds of the harness, one per model",
    )
    amici.add_argument("--models", nargs="+", help="the ids of the models, all without")
    amici.add_argument(
        "--build-only",
        action="store_true",
        help="build the harness of every task with a replay and measure nothing",
    )
    opencor = commands.add_parser(
        "opencor", help="measure the tasks on the C++ path of OpenCOR"
    )
    opencor.add_argument("tasks", type=Path)
    opencor.add_argument("--out", type=Path, required=True)
    opencor.add_argument(
        "--libraries",
        type=Path,
        default=Path("native") / "opencor" / "libraries",
        help="the directory of the C++ libraries of libOpenCOR, one per release",
    )
    opencor.add_argument(
        "--library",
        type=Path,
        help="a C++ library of libOpenCOR built from source (native/opencor/build_libopencor.sh) "
        "instead of the one of the installed release",
    )
    opencor.add_argument(
        "--build",
        type=Path,
        default=Path("native") / "opencor" / "build",
        help="the directory of the builds of the harness, one per library",
    )
    opencor.add_argument(
        "--models", nargs="+", help="the ids of the models, all without"
    )
    opencor.add_argument(
        "--build-only",
        action="store_true",
        help="download the library and build the harness and measure nothing",
    )
    copasi = commands.add_parser(
        "copasi", help="measure the tasks on the C++ path of COPASI"
    )
    copasi.add_argument("tasks", type=Path)
    copasi.add_argument("--out", type=Path, required=True)
    copasi.add_argument(
        "--workspace",
        type=Path,
        help="the workspace of the build of COPASI (native/copasi/build_copasi.sh), "
        "its default for the installed python-copasi without",
    )
    copasi.add_argument(
        "--build",
        type=Path,
        default=Path("native") / "copasi" / "build",
        help="the directory of the builds of the harness, one per build of COPASI",
    )
    copasi.add_argument(
        "--models", nargs="+", help="the ids of the models, all without"
    )
    copasi.add_argument(
        "--build-only",
        action="store_true",
        help="build the harness and measure nothing",
    )
    wasm = commands.add_parser(
        "wasm", help="measure the tasks on a WebAssembly path of the engine core"
    )
    wasm.add_argument("tasks", type=Path)
    wasm.add_argument("--out", type=Path, required=True)
    wasm.add_argument(
        "--runtime",
        choices=["chromium", "node"],
        required=True,
        help="headless Chromium of Playwright (wasm-chromium) or Node (wasm-node)",
    )
    wasm.add_argument("--models", nargs="+", help="the ids of the models, all without")
    wasm.add_argument(
        "--cache",
        type=Path,
        help="the cache of the releases of the npm package of sbmlsim-core",
    )
    verify = commands.add_parser("check", help="check that the paths agree")
    verify.add_argument("measurements", type=Path)
    verify.add_argument("--tasks", type=Path, help="the directory of the tasks")
    verify.add_argument(
        "--paths",
        nargs="+",
        choices=list(native_check.PATH_ENGINES),
        default=list(native_check.DEFAULT_PATHS),
        help="the paths which must have measured every task, python rust cpp without "
        "(the WebAssembly paths are named when a run measured them)",
    )
    verify.add_argument(
        "--engines",
        nargs="+",
        choices=list(native_check.CHECK_ENGINES),
        default=list(native_check.DEFAULT_ENGINES),
        help="the engines whose native paths are checked, the core and roadrunner without",
    )
    verify.add_argument("--out", type=Path, help="write the table into a file")
    verify.add_argument("--json", type=Path, help="write the check as JSON")
    verify.add_argument(
        "--no-record",
        action="store_true",
        help="do not write the agreements into the measurements",
    )
    verify.add_argument(
        "--baselines",
        type=Path,
        default=native_check.BASELINES,
        help="the baselines of the agreement of the C++ path with the core",
    )
    verify.add_argument(
        "--write-baselines",
        action="store_true",
        help="merge the agreements of the C++ path with the core into the baselines",
    )
    verify.add_argument(
        "--allow-other-build",
        action="store_true",
        help="compare a Rust path of another build of the engine than the bindings "
        "by the mixed criterion instead of reporting it (a pin to another revision)",
    )
    commands.add_parser(
        "roadrunner-commit",
        help="the commit of sys-bio/roadrunner of the installed libroadrunner",
    )
    commands.add_parser(
        "copasi-version",
        help="the version of the installed python-copasi, which the C++ path builds",
    )
    return parser


def main(argv: list[str]) -> int:
    """Run the command line.

    Args:
        argv: the arguments after `native`.

    Returns:
        The exit code.
    """
    arguments = _parser().parse_args(argv)
    if arguments.command == "tasks":
        index = tasks.write_tasks(
            arguments.corpus,
            arguments.out,
            arguments.models,
            min_rounds=arguments.min_rounds,
        )
        for entry in index["tasks"]:
            print(arguments.out / entry["file"])
        for entry in index["skipped"]:
            print(f"no task of {entry['id']}: {entry['message']}")
        return 0 if index["tasks"] else 1
    if arguments.command == "python":
        measured = python_path.run(arguments.tasks, arguments.out, arguments.models)
        for path in measured.written:
            print(path)
        for path, message in measured.failed:
            print(f"{path} not measured: {message}")
        return 1 if measured.failed else 0
    if arguments.command == "amici":
        from sbmlsim_compare.native import amici_path

        for path in amici_path.run_cpp(
            arguments.tasks,
            arguments.out,
            arguments.build,
            arguments.models,
            build_only=arguments.build_only,
        ):
            print(path)
        return 0
    if arguments.command == "opencor":
        from sbmlsim_compare.native import opencor_path

        @cache
        def harness() -> Path:
            if arguments.library is not None:
                return opencor_path.build_harness(arguments.library, arguments.build)
            return opencor_path.prepare_harness(arguments.libraries, arguments.build)

        if arguments.build_only:
            print(harness())
            return 0
        for path in opencor_path.run_cpp(
            arguments.tasks, arguments.out, harness, arguments.models
        ):
            print(path)
        return 0
    if arguments.command == "copasi":
        from sbmlsim_compare.native import copasi_path

        if arguments.build_only:
            print(copasi_path.build_harness(arguments.build, arguments.workspace))
            return 0
        for path in copasi_path.run_cpp(
            arguments.tasks,
            arguments.out,
            arguments.build,
            arguments.models,
            root=arguments.workspace,
        ):
            print(path)
        return 0
    if arguments.command == "wasm":
        from sbmlsim_compare.native import wasm_path

        try:
            written = wasm_path.run(
                arguments.tasks,
                arguments.out,
                arguments.runtime,
                arguments.models,
                cache=arguments.cache,
            )
        except wasm_path.WasmError as err:
            print(f"error: {err}", file=sys.stderr)
            return 1
        for path in written:
            print(path)
        return 0 if written else 1
    if arguments.command == "roadrunner-commit":
        from sbmlsim_compare.native import roadrunner_build

        print(roadrunner_build.commit_of())
        return 0
    if arguments.command == "copasi-version":
        from sbmlsim_compare.native import copasi_build

        print(copasi_build.installed_version())
        return 0

    result = native_check.check_directory(
        arguments.measurements,
        arguments.paths,
        arguments.tasks,
        arguments.baselines,
        allow_other_build=arguments.allow_other_build,
        engines=arguments.engines,
    )
    if not arguments.no_record:
        native_check.record_agreements(result, arguments.measurements)
    table = native_check.markdown(result)
    print(table, end="")
    # the directory of the results is missing when every path failed before
    # it wrote one, which is a check of nothing compared and not a crash
    if arguments.out:
        arguments.out.parent.mkdir(parents=True, exist_ok=True)
        arguments.out.write_text(table, encoding="utf-8")
    if arguments.json:
        arguments.json.parent.mkdir(parents=True, exist_ok=True)
        arguments.json.write_text(native_check.to_json(result) + "\n", encoding="utf-8")
    if arguments.write_baselines:
        try:
            written = native_check.write_baselines(result, arguments.baselines)
        except native_check.BaselineRefused as err:
            print(f"error: {err}", file=sys.stderr)
            return 1
        for path in written:
            print(path)
        # the outcomes of the run are the baseline now
        return 0
    return 0 if result.passed else 1

"""The WebAssembly paths of the engine core: the tasks in a browser and in Node.

sbmlsim-core runs in a browser as WebAssembly: its npm package carries the
engine (`engine.wasm`, the Rust engine with CVODE of SUNDIALS built for
`wasm32`), its math library (`mathlib.wasm`) and its compiler
(`compiler.wasm`, which compiles the SBML of a model into `model.wasm` in the
host), with the JavaScript which drives them. The WebAssembly paths measure the
tasks of the native benchmark (`sbmlsim_compare.native.tasks`) on that
package, the release of the Python bindings the Python path runs
(`sbmlsim_compare.native.npm`), with the harness of `native/wasm`
(`harness.mjs`), as the Rust path measures them: `compile` (the SBML into
`model.wasm` and its compilation by the WebAssembly engine of the host, once),
`instantiate` and `simulate` (the request of the timed simulation of the task),
and the output of every simulation of the task.

Two runtimes, each a path of its own (`RUNTIMES`):

- `wasm-chromium`: headless Chromium of Playwright (its new headless mode, the
  browser itself without a window), a page served from `127.0.0.1` with the
  headers which isolate it from other origins (the clock of a page isolated so
  is coarsened to 5 µs rather than 100 µs), the tasks in a dedicated worker of
  the page, as a page runs its simulations;
- `wasm-node`: Node, the binary of the package `nodejs-wheel-binaries` of the
  extra `wasm` (or `SBMLSIM_COMPARE_NODE`), on the same harness.

Both run the WebAssembly engine V8 and record the stack they ran on in the
measurement (`environment.wasm`): the runtime with its version, the version of
V8, the user agent, the cores the runtime reports, the resolution of its clock,
the features of WebAssembly it supports and the ones the modules were built
with, the release of the package with the integrity of its tarball and the
sha256 of its modules and of the compiled model.

The engine is the Rust engine of the native paths and the model the functions
of the model compiled to WebAssembly instead of C: the check compares a
WebAssembly path with the Python path of the engine core as another model
backend, by the scaled criterion on the simulation `agreement` (it records
whether the values were equal bit for bit, which they are where the math
functions of the two libms round alike), and the two runtimes with each other
bit for bit, since they run the same modules (`sbmlsim_compare.native.check`).
"""

from __future__ import annotations

import base64
import contextlib
import http
import http.server
import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import urllib.parse
from collections.abc import Generator, Sequence
from pathlib import Path
from typing import Any, ClassVar, Final

import numpy as np

from sbmlsim_compare import measurement as m
from sbmlsim_compare.native import npm, outputs, tasks

logger = logging.getLogger(__name__)

#: the harness of the paths, `native/wasm` of the repository
HARNESS: Final = Path(__file__).resolve().parents[3] / "native" / "wasm"

#: the path of a runtime
RUNTIMES: Final[dict[str, str]] = {"chromium": "wasm-chromium", "node": "wasm-node"}

#: the paths of WebAssembly
WASM_PATHS: Final[tuple[str, ...]] = tuple(RUNTIMES.values())

#: the integrator and the model backend of a measurement of a WebAssembly path
#: (`engine.integrator_backend`, `engine.model_backend`)
WASM_BACKEND: Final = "wasm"

#: the version of the result of the harness
RESULT_SCHEMA: Final = "wasmresult/1"

#: the version of the run of the harness
RUN_SCHEMA: Final = "wasmrun/1"

#: the variable which names the Node of the path `wasm-node`
NODE_VARIABLE: Final = "SBMLSIM_COMPARE_NODE"

#: the file of a directory of `LD_LIBRARY_PATH` which names the package of each of its
#: libraries, `{"<file>": "<package>"}`, which the measurement records with them
PACKAGES_FILE: Final = "packages.json"

#: the headers of every file of the server: a page isolated from other origins
#: (`crossOriginIsolated`), whose clock is the finer one of the browser, and
#: no cache
HEADERS: Final[dict[str, str]] = {
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Embedder-Policy": "require-corp",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}


#: the types of the files of the server by their suffix, the modules of
#: JavaScript and WebAssembly as a browser requires them
MIME_TYPES: Final[dict[str, str]] = {
    ".mjs": "text/javascript",
    ".js": "text/javascript",
    ".wasm": "application/wasm",
    ".json": "application/json",
    ".xml": "application/xml",
    ".html": "text/html",
}


class WasmError(RuntimeError):
    """A WebAssembly path which cannot run: no release of npm, no runtime, a harness which failed."""


def core_release() -> str:
    """Get the version of the release of npm the WebAssembly paths run, the one of the Python bindings.

    Raises:
        WasmError: without the bindings, or for bindings built from a commit of
            the repository (the benchmark on the heads of the engines), of
            which npm has no release.
    """
    version = m.version_of("sbmlsim-core")
    if version is None:
        raise WasmError("sbmlsim-core is not installed")
    source = m.source_of("sbmlsim-core") or {}
    if source.get("commit"):
        raise WasmError(
            f"sbmlsim-core {version} is a build of the commit {source['commit'][:8]}, "
            "of which npm has no release: the WebAssembly paths run releases only"
        )
    return version


def node_executable() -> str:
    """Get the Node of the path `wasm-node`: `SBMLSIM_COMPARE_NODE`, else the one of `nodejs-wheel-binaries`.

    Raises:
        WasmError: without one.
    """
    if named := os.environ.get(NODE_VARIABLE):
        return named
    try:
        from nodejs_wheel import executable
    except ImportError:
        found = shutil.which("node")
        if found is None:
            raise WasmError(
                "no Node: install the extra `wasm` or name one with SBMLSIM_COMPARE_NODE"
            ) from None
        return found
    return str(Path(executable.ROOT_DIR) / "bin" / "node")


class _Handler(http.server.SimpleHTTPRequestHandler):
    """The files of the harness, of the package and of the tasks, under `/wasm/`, `/package/` and `/tasks/`."""

    roots: ClassVar[dict[str, Path]] = {}

    def guess_type(self, path: str | os.PathLike[str]) -> str:
        return MIME_TYPES.get(Path(path).suffix) or super().guess_type(path)

    def translate_path(self, path: str) -> str:
        """Get the file of a path, `""` for a path outside of the roots."""
        parts = path.split("?", 1)[0].split("#", 1)[0].lstrip("/").split("/", 1)
        root = self.roots.get(parts[0])
        if root is None or len(parts) < 2:
            return ""
        target = (root / urllib.parse.unquote(parts[1])).resolve()
        if not target.is_relative_to(root.resolve()):
            return ""
        return str(target)

    def send_head(self) -> Any:
        if not self.translate_path(self.path):
            self.send_error(http.HTTPStatus.NOT_FOUND)
            return None
        return super().send_head()

    def end_headers(self) -> None:
        for name, value in HEADERS.items():
            self.send_header(name, value)
        super().end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        logger.debug(format, *args)


@contextlib.contextmanager
def serve(roots: dict[str, Path]) -> Generator[str]:
    """Serve directories on `127.0.0.1`, each under its name; yields the URL of the server."""
    handler = type("Handler", (_Handler,), {"roots": dict(roots)})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def extra_libraries(executable: Path) -> list[dict[str, Any]]:
    """Get the shared libraries an executable loads from a directory of `LD_LIBRARY_PATH`.

    A machine which lacks a library of Chromium can be given one in a directory
    of its own; the stack of a measurement names every such library, its file,
    its sha256 and its package (`PACKAGES_FILE` of the directory, `None`
    without it), and not only the system the run reports.
    """
    directories = [
        Path(d).resolve() for d in os.environ.get("LD_LIBRARY_PATH", "").split(":") if d
    ]
    if not directories or shutil.which("ldd") is None:
        return []
    done = subprocess.run(
        ["ldd", str(executable)], capture_output=True, text=True, check=False
    )
    found: list[dict[str, Any]] = []
    for line in done.stdout.splitlines():
        _, arrow, rest = line.partition("=>")
        target = rest.strip().split(" (")[0].strip() if arrow else ""
        if not target.startswith("/"):
            continue
        directory = Path(target).parent.resolve()
        if directory not in directories:
            continue
        resolved = Path(target).resolve()
        manifest = directory / PACKAGES_FILE
        packages = (
            json.loads(manifest.read_text(encoding="utf-8"))
            if manifest.is_file()
            else {}
        )
        found.append(
            {
                "file": resolved.name,
                "sha256": m.file_sha256(resolved),
                "package": packages.get(resolved.name),
            }
        )
    return found


def _cause(err: Exception) -> str:
    """Get the lines of an error of Playwright which tell why Chromium failed: its own errors, else the tail."""
    lines = str(err).splitlines()
    told = [
        line
        for line in lines
        if any(word in line for word in ("FATAL", "sandbox", "Sandbox", "error while"))
    ]
    return "\n".join(told[:20]) if told else "\n".join(lines[-20:])


def run_chromium(
    package: Path, directory: Path, files: Sequence[Path]
) -> dict[str, Any]:
    """Run the harness on tasks in headless Chromium: the run of `worker.mjs` with the version of the browser.

    Chromium runs in its sandbox, always: a machine whose kernel refuses it the
    namespaces it needs (Ubuntu 24.04 restricts them to an unprivileged user by
    AppArmor) fails the run. The run records the libraries the browser loaded
    from `LD_LIBRARY_PATH` (`extra_libraries`).

    Raises:
        WasmError: without Playwright or its Chromium, or for a run which failed.
    """
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise WasmError("no Playwright: install the extra `wasm`") from None
    root = Path(directory).resolve()
    urls = [f"/tasks/{Path(f).resolve().relative_to(root).as_posix()}" for f in files]
    with serve({"wasm": HARNESS, "package": package, "tasks": root}) as url:
        try:
            with sync_playwright() as playwright:
                # the channel `chromium` is the browser in its new headless mode, the
                # browser itself, not the separate headless shell
                browser = playwright.chromium.launch(
                    channel="chromium", headless=True, chromium_sandbox=True
                )
                executable = Path(playwright.chromium.executable_path)
                try:
                    session = browser.new_browser_cdp_session()
                    version = session.send("Browser.getVersion")
                    browser_version = browser.version
                    page = browser.new_page()
                    page.on("console", lambda message: logger.info("%s", message.text))
                    page.goto(f"{url}/wasm/page.html")
                    page.wait_for_function("window.runWasm !== undefined")
                    run = page.evaluate(
                        "config => window.runWasm(config)",
                        {"package": "/package/", "tasks": urls},
                    )
                finally:
                    browser.close()
        except PlaywrightError as err:
            raise WasmError(
                f"Chromium, which runs in its sandbox only: {_cause(err)}"
            ) from err
    runtime = run["runtime"]
    runtime["name"] = "chromium"
    runtime["version"] = browser_version
    runtime["v8"] = version.get("jsVersion")
    runtime["product"] = version.get("product")
    runtime["sandbox"] = True
    libraries = extra_libraries(executable)
    if libraries:
        runtime["libraries"] = libraries
    return run


def run_node(package: Path, files: Sequence[Path]) -> dict[str, Any]:
    """Run the harness on tasks in Node: the run of `node.mjs`.

    Raises:
        WasmError: for a run which failed.
    """
    with tempfile.TemporaryDirectory(prefix="sbmlsim-compare-wasm-") as scratch:
        out = Path(scratch) / "run.json"
        command = [
            node_executable(),
            str(HARNESS / "node.mjs"),
            "--package",
            str(package),
            "--out",
            str(out),
            *[str(f) for f in files],
        ]
        done = subprocess.run(command, capture_output=True, text=True, check=False)
        for line in done.stderr.splitlines():
            logger.info("%s", line)
        if done.returncode != 0:
            raise WasmError(
                f"Node exited with {done.returncode}: {done.stderr.strip()[-2000:]}"
            )
        return json.loads(out.read_text(encoding="utf-8"))


def _output(result: dict[str, Any]) -> dict[str, Any]:
    """Get an output of the harness as a measurement writes it."""
    columns = [str(c) for c in result["columns"]]
    values = np.frombuffer(base64.b64decode(result["values"]), dtype="<f8")
    return outputs.encode(columns, values.reshape(int(result["n_rows"]), len(columns)))


def _size(task_path: Path, task: dict[str, Any]) -> dict[str, int] | None:
    """Get the size of the model of a task: of its source, as the Python path records it, else of its SBML."""
    source = Path(task["model"]["source"])
    return m.model_size(
        source if source.is_file() else task_path.parent / task["sbml"]["file"]
    )


def document_of(
    task_path: Path,
    result: dict[str, Any],
    runtime: dict[str, Any],
    path: str,
    integrity: str,
) -> dict[str, Any]:
    """Get the measurement of a task from its result of the harness.

    Args:
        task_path: the file of the task.
        result: the result of the task (`wasmresult/1`).
        runtime: the runtime of the run (`wasmrun/1`).
        path: the path of the runtime, `RUNTIMES`.
        integrity: the integrity of the tarball of the package.

    Raises:
        TaskError: for a result of another task.
    """
    if result.get("schema") != RESULT_SCHEMA:
        raise tasks.TaskError(f"the result of the harness is not {RESULT_SCHEMA}")
    task = tasks.read_task(task_path)
    if result["task"]["sha256"] != task["sha256"]:
        raise tasks.TaskError(
            f"the result is of the task {result['task']['sha256']}, not {task['sha256']}"
        )
    status = result["status"]
    document = m.measurement(
        corpus=task["corpus"]["name"],
        corpus_version=task["corpus"]["version"],
        model_id=task["model"]["id"],
        source=task["model"]["source"],
        sha256=task["model"]["sha256"],
        # the counters of the solver of every simulation, of a model which simulated
        simulation={
            **task["simulation"],
            **({"core_stats": dict(result["stats"])} if result["stats"] else {}),
        },
        engine="core",
        engine_version=str(runtime["package"]["version"]),
        path=path,
        status=m.status(status["code"], status.get("message"), status.get("outcome")),
        timings={
            phase: m.timing(t["rounds"], calls=t["calls"], warmups=t["warmups"])
            for phase, t in result["timings"].items()
        },
        values={key: float(value) for key, value in task["measure"].items()},
        tags=task["model"]["tags"],
        size=_size(task_path, task),
    )
    document["engine"].update(
        integrator_backend=WASM_BACKEND, model_backend=WASM_BACKEND
    )
    document["task"] = {"file": task["file"], "sha256": task["sha256"]}
    if result["outputs"]:
        document["outputs"] = {
            name: _output(output) for name, output in result["outputs"].items()
        }
    environment = document["environment"]
    # the harness runs no python, the process which drove it does
    environment["python"] = None
    environment["wasm"] = {
        "runtime": {
            key: runtime.get(key)
            for key in (
                "name",
                "version",
                "v8",
                "product",
                "user_agent",
                "hardware_concurrency",
                "device_memory_gib",
                "isolated",
                "clock_resolution_s",
                "sandbox",
                "libraries",
            )
            if runtime.get(key) is not None
        },
        "supported_features": list(runtime["supported_features"]),
        "package": {
            "name": runtime["package"]["name"],
            "version": runtime["package"]["version"],
            "integrity": integrity,
        },
        "modules": {
            name: {
                "sha256": runtime["modules"]["sha256"][name],
                "features": runtime["modules"]["features"][name],
            }
            for name in ("engine", "mathlib", "compiler")
        },
    }
    if result.get("model"):
        environment["wasm"]["model"] = dict(result["model"])
    return document


def run(
    directory: Path,
    out: Path,
    runtime: str,
    ids: Sequence[str] | None = None,
    cache: Path | None = None,
) -> list[Path]:
    """Measure every task of a directory on the WebAssembly path of a runtime into measurements.

    Args:
        directory: the directory of the tasks.
        out: the directory of the measurements.
        runtime: `chromium` or `node`.
        ids: the models, every task without.
        cache: the cache of the npm releases, see `npm.package_dir`.

    Returns:
        The measurements written.

    Raises:
        WasmError: when the path cannot run.
    """
    if runtime not in RUNTIMES:
        raise ValueError(f"the runtimes are {list(RUNTIMES)}, not {runtime}")
    files = []
    for file in tasks.task_files(directory):
        task = tasks.read_task(file)
        if ids and task["model"]["id"] not in ids:
            continue
        files.append(file)
    if not files:
        return []
    package, integrity = npm.package_dir(core_release(), cache)
    if runtime == "chromium":
        measured = run_chromium(package, directory, files)
    else:
        measured = run_node(package, files)
    if measured.get("schema") != RUN_SCHEMA or len(measured["results"]) != len(files):
        raise WasmError(f"the run of the harness is not a {RUN_SCHEMA} of every task")
    return [
        m.write(
            document_of(
                file, result, measured["runtime"], RUNTIMES[runtime], integrity
            ),
            out,
        )
        for file, result in zip(files, measured["results"], strict=True)
    ]

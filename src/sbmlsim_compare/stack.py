"""The stack a run was measured on, read from its measurements: the machine, the software of every path.

A measurement records what it ran on (`environment` of `measurement/1`): the
machine, its CPU, the CPUs the process was pinned to and the load, the version
of Python and of every package, the build of a native model with its compiler
and flags, the commit of the crates of the Rust path, and for a WebAssembly
path the browser or Node with its version of V8, the features of WebAssembly
and the npm release of sbmlsim-core. `stack` gathers them over the
measurements of a run, every value as the measurements recorded it and a value
which differs between them as all of its values, and `markdown` writes it as
the table of the page of the benchmark (`scripts/benchmark/page.py`) between
the markers `START` and `END`; the dashboard shows the same block of a
published run (`sbmlsim_compare.publish`), so the stack is never typed by hand.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from sbmlsim_compare import measurement as m

#: the start of the stack on the page of the benchmark
START: Final = "<!-- the stack of this page, written by `scripts/benchmark/page.py` -->"

#: the end of the stack on the page of the benchmark
END: Final = "<!-- the end of the stack of this page -->"

#: the version of the block of a published run
SCHEMA: Final = "stack/1"

#: the packages of the Python paths the stack names, in this order
PYTHON_PACKAGES: Final[tuple[str, ...]] = (
    "sbmlsim",
    "sbmlsim-core",
    "libroadrunner",
    "python-copasi",
    "amici",
    "libopencor",
    "sbml2cellml",
    "python-libsbml",
    "numpy",
    "scipy",
)

#: the name of a path in the stack
PATH_LABELS: Final[dict[str, str]] = {
    "python": "Python",
    "python-jit": "Python, JIT",
    "rust": "Rust",
    "rust-jit": "Rust, JIT",
    "cpp": "C++",
    "wasm-chromium": "WebAssembly, Chromium",
    "wasm-node": "WebAssembly, Node",
}

#: the name of an engine in the stack
ENGINE_LABELS: Final[dict[str, str]] = {
    "core": "sbmlsim-core",
    "roadrunner": "roadrunner",
    "copasi": "COPASI",
    "amici": "AMICI",
    "opencor": "OpenCOR",
}


def _values(found: Iterable[Any]) -> list[Any]:
    """Get the distinct values which are not `None`, in the order of their first appearance."""
    values: list[Any] = []
    for value in found:
        if value is not None and value not in values:
            values.append(value)
    return values


def _one(found: Iterable[Any]) -> str | None:
    """Get one value, or every distinct value joined, `None` without one."""
    values = [str(v) for v in _values(found)]
    return ", ".join(values) if values else None


def _gib(value: Any) -> str | None:
    """Get bytes as GiB."""
    return None if value is None else f"{float(value) / 2**30:.0f} GiB"


def machine(
    documents: Sequence[Mapping[str, Any]],
    conditions: Mapping[str, Any] | None,
    loads: Sequence[float] = (),
) -> dict[str, Any]:
    """Get the machine of a run: its CPU, the CPUs a measurement ran on, its memory, system and load.

    The load is the one of the measurements, else `loads`, the ones of
    measurements whose machine left it out (`Collector`).
    """
    machines = [d["environment"]["machine"] for d in documents]
    python = [d for d in documents if d["environment"].get("python")]
    cpus = [m.get("cpu") or {} for m in machines]
    loads = [
        *loads,
        *(float(m["load"]) for m in machines if m.get("load") is not None),
    ]
    found: dict[str, Any] = {
        "cpu": _one(c.get("model") for c in cpus),
        "features": _one(" ".join(c.get("features") or []) or None for c in cpus),
        # the threads of the machine as Python counts them: the Rust path counts the ones it
        # may run on (available_parallelism), the CPUs it was pinned to
        "cpus": _one(
            d["environment"]["machine"].get("cpus") for d in (python or documents)
        ),
        "affinity": _one(m.get("affinity") for m in machines),
        "memory": _one(_gib(m.get("memory")) for m in machines),
        "os": _one(m.get("os") for m in machines),
        "kernel": _one(
            f"{m['system']} {m['release']}" if m.get("release") else m.get("system")
            for m in machines
        ),
        "libc": _one(m.get("libc") for m in machines),
        "runner": _one(m.get("runner") for m in machines),
        "load": [min(loads), max(loads)] if loads else None,
    }
    if conditions:
        found["governor"] = conditions.get("governor")
        found["siblings"] = conditions.get("siblings")
        start = conditions.get("load") or []
        found["load_start"] = start[0] if start else None
    return {k: v for k, v in found.items() if v is not None}


def _path_entry(documents: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Get the stack of the measurements of one engine and path."""
    first = documents[0]
    engine = first["engine"]
    environments = [d["environment"] for d in documents]
    entry: dict[str, Any] = {
        "engine": engine["name"],
        "path": m.row_path(first),
        "version": _one(d["engine"].get("version") for d in documents),
        "integrator_backend": engine.get("integrator_backend"),
        "model_backend": engine.get("model_backend"),
        "python": _one(e.get("python") for e in environments),
    }
    # the options every measurement shares, e.g. the optimization level of the JIT of
    # roadrunner, and not the ones of a model (the library of a model of AMICI)
    options: dict[str, Any] = {}
    for key in sorted({k for d in documents for k in d["engine"].get("options") or {}}):
        values = _values((d["engine"].get("options") or {}).get(key) for d in documents)
        if len(values) == 1 and str(values[0]) != str(entry["version"]):
            options[key] = values[0]
    if options:
        entry["options"] = ", ".join(f"{k} {v}" for k, v in options.items())
    builds = [e.get("native_model") for e in environments if e.get("native_model")]
    if builds:
        entry["compiler"] = _one(b.get("compiler") for b in builds)
        entry["compiler_flags"] = _one(
            " ".join(b.get("compiler_flags") or []) for b in builds
        )
    rust = [e.get("rust") for e in environments if e.get("rust")]
    if rust:
        entry["rust"] = _one(r.get("rustc") for r in rust)
        entry["rust_profile"] = _one(r.get("profile") for r in rust)
    sources = [(e.get("sources") or {}).get("sbmlsim-core") for e in environments]
    commits = _values((s or {}).get("commit") for s in sources)
    if commits and entry["path"] != "python":
        entry["commit"] = ", ".join(c[:8] for c in commits)
    wasm = [e.get("wasm") for e in environments if e.get("wasm")]
    if wasm:
        runtimes = [w.get("runtime") or {} for w in wasm]
        package = wasm[0].get("package") or {}
        modules = wasm[0].get("modules") or {}
        entry["wasm"] = {
            "runtime": _one(r.get("name") for r in runtimes),
            "runtime_version": _one(r.get("version") for r in runtimes),
            "v8": _one(r.get("v8") for r in runtimes),
            "user_agent": _one(r.get("user_agent") for r in runtimes),
            "hardware_concurrency": _one(
                r.get("hardware_concurrency") for r in runtimes
            ),
            "isolated": _one(r.get("isolated") for r in runtimes),
            "sandbox": _one(r.get("sandbox") for r in runtimes),
            "libraries": _one(
                ", ".join(
                    f"{lib['file']} ({lib['package'] or 'no package recorded'}, "
                    f"sha256 {lib['sha256'][:12]})"
                    for lib in r.get("libraries") or []
                )
                or None
                for r in runtimes
            ),
            "clock_resolution_s": _one(r.get("clock_resolution_s") for r in runtimes),
            "package": f"{package.get('name')} {package.get('version')}",
            "integrity": package.get("integrity"),
            "engine_features": (modules.get("engine") or {}).get("features"),
            "supported_features": wasm[0].get("supported_features"),
        }
        entry["wasm"] = {k: v for k, v in entry["wasm"].items() if v is not None}
    return {k: v for k, v in entry.items() if v is not None}


def stack(
    documents: Iterable[Mapping[str, Any]],
    conditions: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Get the stack of the measurements of a run (`SCHEMA`).

    Args:
        documents: the measurements, of the engine benchmark and of the native benchmark.
        conditions: the conditions of the machine before the run (`conditions.json`).

    Returns:
        The machine, Python with its packages and every engine and path with
        the build it ran, `{}` without a measurement.
    """
    collector = Collector()
    for document in documents:
        collector.add(document)
    return collector.stack(conditions)


def _stack(
    found: Sequence[Mapping[str, Any]],
    conditions: Mapping[str, Any] | None,
    loads: Sequence[float],
) -> dict[str, Any]:
    """Get the stack of the distinct measurements of `Collector`."""
    if not found:
        return {}
    by_path: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for document in found:
        key = (str(document["engine"]["name"]), m.row_path(document))
        by_path.setdefault(key, []).append(document)
    engines = list(ENGINE_LABELS)
    paths = list(PATH_LABELS)
    order = sorted(
        by_path,
        key=lambda k: (
            engines.index(k[0]) if k[0] in engines else len(engines),
            paths.index(k[1]) if k[1] in paths else len(paths),
            k,
        ),
    )
    pythons = [d for d in found if d["environment"].get("python")]
    packages = {
        name: _one(d["environment"]["packages"].get(name) for d in pythons)
        for name in PYTHON_PACKAGES
    }
    return {
        "schema": SCHEMA,
        "machine": machine(found, conditions, loads),
        "python": {
            "version": _one(d["environment"]["python"] for d in pythons),
            "packages": {k: v for k, v in packages.items() if v is not None},
        },
        "paths": [_path_entry(by_path[key]) for key in order],
    }


class Collector:
    """The stack of measurements read one at a time, which holds what differs of them only.

    A run of a corpus writes a measurement per model, engine and path, more
    than fit into memory at once; of each one the collector keeps the part
    the stack reads (`_projection`), once for every distinct one, and the
    load of its machine as the range of all of them.
    """

    def __init__(self) -> None:
        """Start without a measurement."""
        self._found: dict[str, dict[str, Any]] = {}
        self._loads: list[float] = []

    def add(self, document: Mapping[str, Any]) -> None:
        """Add a measurement; one without an environment is left out."""
        if not document.get("environment"):
            return
        load = document["environment"]["machine"].get("load")
        if load is not None:
            value = float(load)
            self._loads = [min([value, *self._loads]), max([value, *self._loads])]
        projection = _projection(document)
        self._found.setdefault(json.dumps(projection, sort_keys=True), projection)

    def stack(self, conditions: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Get the stack of the measurements added (`stack`)."""
        return _stack(list(self._found.values()), conditions, self._loads)


def _projection(document: Mapping[str, Any]) -> dict[str, Any]:
    """Get the part of a measurement the stack reads, without the load of its machine."""
    environment = document["environment"]
    engine = document["engine"]
    found: dict[str, Any] = {
        "path": document["path"],
        "engine": {
            k: engine[k]
            for k in (
                "name",
                "version",
                "integrator_backend",
                "model_backend",
                "options",
            )
            if k in engine
        },
        "environment": {
            "python": environment.get("python"),
            "machine": {k: v for k, v in environment["machine"].items() if k != "load"},
            "packages": {
                name: environment.get("packages", {}).get(name)
                for name in PYTHON_PACKAGES
            },
        },
    }
    native = environment.get("native_model")
    if native:
        found["environment"]["native_model"] = {
            k: native.get(k) for k in ("compiler", "compiler_flags")
        }
    if environment.get("rust"):
        found["environment"]["rust"] = environment["rust"]
    source = (environment.get("sources") or {}).get("sbmlsim-core")
    if source:
        found["environment"]["sources"] = {
            "sbmlsim-core": {"commit": source.get("commit")}
        }
    wasm = environment.get("wasm")
    if wasm:
        found["environment"]["wasm"] = {k: v for k, v in wasm.items() if k != "model"}
    return found


def _cell(text: Any) -> str:
    """Get a cell of a table of markdown."""
    return str(text).replace("|", "\\|").replace("\n", " ")


def _seconds(value: str) -> str:
    """Get a resolution of a clock in µs."""
    try:
        return f"{float(value) * 1e6:.3g} µs"
    except ValueError:
        return value


def path_label(entry: Mapping[str, Any]) -> str:
    """Get the label of an engine and path of the stack."""
    engine = ENGINE_LABELS.get(entry["engine"], entry["engine"])
    return f"{engine}, {PATH_LABELS.get(entry['path'], entry['path'])}"


def path_details(entry: Mapping[str, Any]) -> str:
    """Get what an engine and path ran on, as one cell."""
    parts = [str(entry.get("version") or "")]
    if entry.get("model_backend"):
        parts.append(f"model backend {entry['model_backend']}")
    if entry.get("options"):
        parts.append(entry["options"])
    if entry.get("compiler"):
        parts.append(
            f"C compiler {entry['compiler']}, flags {entry.get('compiler_flags', '')}"
        )
    if entry.get("rust"):
        profile = (
            f", profile {entry['rust_profile']}" if entry.get("rust_profile") else ""
        )
        parts.append(f"{entry['rust']}{profile}")
    if entry.get("commit"):
        parts.append(f"sbmlsim-core commit {entry['commit']}")
    wasm = entry.get("wasm")
    if wasm:
        runtime = wasm.get("runtime", "")
        name = {"chromium": "Chromium", "node": "Node"}.get(runtime, runtime)
        parts.append(
            f"npm {wasm.get('package', '')}, {name} {wasm.get('runtime_version', '')} "
            f"(V8 {wasm.get('v8', '')})"
        )
        if wasm.get("engine_features"):
            parts.append(
                f"WebAssembly features of engine.wasm: {', '.join(wasm['engine_features'])}"
            )
        if wasm.get("clock_resolution_s"):
            isolated = (
                ", cross-origin isolated" if wasm.get("isolated") == "True" else ""
            )
            parts.append(f"clock {_seconds(wasm['clock_resolution_s'])}{isolated}")
        if wasm.get("sandbox") is not None:
            parts.append(
                "in the sandbox of Chromium"
                if wasm["sandbox"] == "True"
                else "without the sandbox of Chromium"
            )
        if wasm.get("libraries"):
            parts.append(f"libraries from LD_LIBRARY_PATH: {wasm['libraries']}")
    return "; ".join(p for p in parts if p)


def rows(found: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Get the stack as rows of a label and a value, plain text, the rows of the page and of the dashboard."""
    result: list[tuple[str, str]] = []
    machine_ = found.get("machine", {})
    for key, label in (
        ("cpu", "CPU"),
        ("features", "vector extensions"),
        ("cpus", "hardware threads"),
        ("affinity", "pinned to the CPUs"),
        ("siblings", "idle before the run, with their siblings"),
        ("governor", "frequency governor"),
        ("memory", "memory"),
        ("os", "operating system"),
        ("kernel", "kernel"),
        ("libc", "C library"),
        ("runner", "runner"),
    ):
        if machine_.get(key) is not None:
            result.append((label, str(machine_[key])))
    if machine_.get("load"):
        low, high = machine_["load"]
        start = (
            f", {machine_['load_start']} before the run"
            if machine_.get("load_start") is not None
            else ""
        )
        result.append(
            (
                "load average of the last minute",
                f"{low:g} to {high:g} during the measurements{start}",
            )
        )
    python = found.get("python", {})
    if python.get("version"):
        result.append(("Python", python["version"]))
    for name, version in python.get("packages", {}).items():
        result.append((f"{name} (PyPI)", version))
    for entry in found.get("paths", []):
        result.append((path_label(entry), path_details(entry)))
    return result


def user_agents(found: Mapping[str, Any]) -> list[str]:
    """Get the user agents of the WebAssembly paths of the stack."""
    return [
        str(agent)
        for agent in _values(
            (entry.get("wasm") or {}).get("user_agent")
            for entry in found.get("paths", [])
        )
    ]


def published(found: Mapping[str, Any]) -> dict[str, Any] | None:
    """Get the stack as a published run carries it for the dashboard, `None` without one."""
    if not found:
        return None
    return {
        "schema": SCHEMA,
        "rows": [list(row) for row in rows(found)],
        "user_agents": user_agents(found),
    }


def markdown(found: Mapping[str, Any]) -> str:
    """Get the stack as the table of the page of the benchmark."""
    if not found:
        return "No measurement records its stack.\n"
    lines = ["| | |", "|---|---|"]
    lines += [f"| {_cell(label)} | {_cell(value)} |" for label, value in rows(found)]
    notes = [f"- user agent: `{agent}`" for agent in user_agents(found)]
    return "\n".join([*lines, *([""] if notes else []), *notes]) + "\n"


def write_page(found: Mapping[str, Any], page: Path) -> None:
    """Write the stack between the markers `START` and `END` of a page.

    Raises:
        ValueError: when the page has not both markers.
    """
    text = page.read_text(encoding="utf-8")
    if START not in text or END not in text:
        raise ValueError(f"{page} has no markers of the stack")
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    body = (
        f'\n\n<div class="benchmark-tables" markdown>\n\n{markdown(found)}\n</div>\n\n'
    )
    page.write_text(head + START + body + END + tail, encoding="utf-8")

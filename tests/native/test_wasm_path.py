"""The WebAssembly paths of the engine core: the result of the harness, its server, the runs in Node and Chromium.

The runs read the npm package of sbmlsim-core from the registry (`-m network`)
and Chromium of Playwright (`playwright install chromium`), without which the
run in the browser is skipped.
"""

import base64
import json
import math
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from sbmlsim_compare import measurement as m
from sbmlsim_compare.native import check, npm, outputs, tasks, wasm_path

DATA = Path(__file__).resolve().parents[1] / "data" / "native"

TASK = DATA / "tasks" / "benchmark" / "repressilator" / "task.json"

RUNTIME: dict[str, Any] = {
    "name": "node",
    "version": "24.19.0",
    "v8": "13.6.233.17-node.53",
    "user_agent": "Node.js/24",
    "hardware_concurrency": 8,
    "isolated": None,
    "clock_resolution_s": 4e-8,
    "supported_features": ["simd128", "bulk_memory"],
    "package": {"name": "sbmlsim-core", "version": "0.93.0"},
    "modules": {
        "features": {"engine": ["simd128"], "mathlib": [], "compiler": None},
        "sha256": dict.fromkeys(("engine", "mathlib", "compiler"), "0" * 64),
    },
}


def _doubles(values: np.ndarray) -> str:
    return base64.b64encode(
        np.ascontiguousarray(values, dtype="<f8").tobytes()
    ).decode()


def _result(task: dict[str, Any], values: np.ndarray) -> dict[str, Any]:
    columns = task["selections"]
    output = {"columns": columns, "n_rows": values.shape[0], "values": _doubles(values)}
    rounds = {"rounds": [1e-3, 2e-3, 3e-3], "calls": 20, "warmups": 3}
    return {
        "schema": wasm_path.RESULT_SCHEMA,
        "task": {"file": task["file"], "sha256": task["sha256"]},
        "status": {"code": "ok", "message": None, "outcome": "ok"},
        "timings": {
            "compile": {"rounds": [0.03], "calls": 1, "warmups": 0},
            "instantiate": {**rounds, "warmups": 0},
            "simulate": rounds,
        },
        "outputs": {tasks.TIMED: output, tasks.AGREEMENT: output},
        "stats": {tasks.TIMED: {"steps": 10}, tasks.AGREEMENT: {"steps": 12}},
        "model": {
            "wasm_sha256": "1" * 64,
            "wasm_bytes": 3201,
            "description_sha256": "2" * 64,
            "states": 6,
            "features": None,
        },
    }


def test_a_result_of_the_harness_is_a_measurement_of_its_path_with_every_double_exactly() -> (
    None
):
    task = tasks.read_task(TASK)
    rows = len(task["times"])
    values = np.zeros((rows, len(task["selections"])))
    values[:, 0] = task["times"]
    values[0, 1], values[0, 2], values[1, 1] = -0.0, math.nan, math.inf
    values[2, 1] = 0.1 + 0.2
    document = wasm_path.document_of(
        TASK, _result(task, values), RUNTIME, "wasm-node", "sha512-x"
    )
    m.validate(document)
    assert document["path"] == "wasm-node"
    assert document["engine"] == {
        "name": "core",
        "version": "0.93.0",
        "integrator_backend": "wasm",
        "model_backend": "wasm",
    }
    assert document["timings"]["simulate"]["median"] == 2e-3
    assert document["task"]["sha256"] == task["sha256"]
    assert document["simulation"]["core_stats"][tasks.AGREEMENT] == {"steps": 12}
    names, decoded = outputs.decode(document["outputs"][tasks.TIMED])
    assert list(names) == task["selections"]
    assert decoded.view("u8").tobytes() == values.view("u8").tobytes()
    environment = document["environment"]
    assert environment["python"] is None
    assert environment["wasm"]["runtime"]["v8"] == "13.6.233.17-node.53"
    assert environment["wasm"]["package"] == {
        "name": "sbmlsim-core",
        "version": "0.93.0",
        "integrity": "sha512-x",
    }
    assert environment["wasm"]["modules"]["engine"]["features"] == ["simd128"]
    assert environment["wasm"]["model"]["wasm_bytes"] == 3201
    assert m.file_of(document, Path("out")) == Path(
        "out/benchmark/core/wasm-node/repressilator.json"
    )


def test_a_result_of_another_task_is_refused() -> None:
    task = tasks.read_task(TASK)
    result = _result(task, np.zeros((len(task["times"]), len(task["selections"]))))
    result["task"]["sha256"] = "f" * 64
    with pytest.raises(tasks.TaskError, match="the result is of the task"):
        wasm_path.document_of(TASK, result, RUNTIME, "wasm-node", "sha512-x")


def test_a_model_the_compiler_refuses_is_an_unsupported_measurement_without_output() -> (
    None
):
    task = tasks.read_task(TASK)
    result = _result(task, np.zeros((1, len(task["selections"]))))
    result.update(
        status={"code": "unsupported", "message": "no", "outcome": "unsupported"},
        timings={},
        outputs={},
        stats={},
        model=None,
    )
    document = wasm_path.document_of(TASK, result, RUNTIME, "wasm-chromium", "sha512-x")
    m.validate(document)
    assert document["status"]["code"] == m.UNSUPPORTED
    assert "outputs" not in document
    assert "model" not in document["environment"]["wasm"]


def test_the_paths_run_a_release_of_npm_and_not_a_build_of_a_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(m, "version_of", lambda name: "0.93.0")
    monkeypatch.setattr(m, "source_of", lambda name: None)
    assert wasm_path.core_release() == "0.93.0"
    monkeypatch.setattr(m, "source_of", lambda name: {"commit": "abcdef0123456789"})
    with pytest.raises(wasm_path.WasmError, match="no release"):
        wasm_path.core_release()


def test_the_server_isolates_the_page_and_serves_nothing_outside_of_its_roots(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.mjs").write_text("export {};\n", encoding="utf-8")
    (root / "m.wasm").write_bytes(b"\0asm")
    (tmp_path / "secret").write_text("no", encoding="utf-8")
    with wasm_path.serve({"wasm": root}) as url:
        with urllib.request.urlopen(f"{url}/wasm/a.mjs") as response:
            assert response.headers["Content-Type"] == "text/javascript"
            assert response.headers["Cross-Origin-Opener-Policy"] == "same-origin"
            assert response.headers["Cross-Origin-Embedder-Policy"] == "require-corp"
        with urllib.request.urlopen(f"{url}/wasm/m.wasm") as response:
            assert response.headers["Content-Type"] == "application/wasm"
        for path in ("/wasm/../secret", "/wasm/%2e%2e/secret", "/other/a.mjs"):
            with pytest.raises(urllib.error.HTTPError) as raised:
                urllib.request.urlopen(f"{url}{path}")
            assert raised.value.code == 404
            raised.value.close()


def _reference(corpus: str, model: str) -> dict[str, Any]:
    file = DATA / "measurements" / corpus / "core" / "python" / f"{model}.json"
    return json.loads(file.read_text(encoding="utf-8"))


def _measure(runtime: str, out: Path) -> list[dict[str, Any]]:
    try:
        written = wasm_path.run(DATA / "tasks", out, runtime)
    except wasm_path.WasmError as err:
        if runtime == "chromium" and "Executable doesn't exist" in str(err):
            pytest.skip("Chromium of Playwright is not installed")
        raise
    return [json.loads(p.read_text(encoding="utf-8")) for p in written]


@pytest.mark.network
@pytest.mark.parametrize("runtime", list(wasm_path.RUNTIMES))
def test_a_runtime_measures_the_tasks_and_agrees_with_the_python_path(
    runtime: str, tmp_path: Path
) -> None:
    documents = _measure(runtime, tmp_path)
    assert len(documents) == 2
    for document in documents:
        m.validate(document)
        assert document["path"] == wasm_path.RUNTIMES[runtime]
        assert document["status"]["code"] == m.OK
        assert set(document["timings"]) == {"compile", "instantiate", "simulate"}
        assert document["environment"]["wasm"]["runtime"]["name"] == runtime
        assert (
            "simd128"
            in document["environment"]["wasm"]["modules"]["engine"]["features"]
        )
        reference = _reference(document["corpus"]["name"], document["model"]["id"])
        for name in (tasks.TIMED, tasks.AGREEMENT):
            ref_names, ref_values = outputs.decode(reference["outputs"][name])
            names, values = outputs.decode(document["outputs"][name])
            assert names == ref_names
            assert np.array_equal(values[:, 0], ref_values[:, 0])
            agreement = m.scaled_agreement(
                dict(zip(ref_names, ref_values.T, strict=True)),
                dict(zip(names, values.T, strict=True)),
                absolute=m.AGREEMENT_ATOL,
            )
            assert agreement["passed"], agreement
    if runtime == "chromium":
        runtime_info = documents[0]["environment"]["wasm"]["runtime"]
        assert runtime_info["isolated"] is True
        assert runtime_info["clock_resolution_s"] <= 1e-5
        assert runtime_info["v8"]


@pytest.mark.network
def test_the_package_is_the_tarball_of_the_integrity_of_npm(tmp_path: Path) -> None:
    directory, integrity = npm.package_dir("0.93.0", tmp_path)
    assert json.loads((directory / "package.json").read_text())["version"] == "0.93.0"
    assert (directory / "runtime" / "engine.wasm").is_file()
    assert integrity.startswith("sha512-")
    # a second call takes the unpacked release
    assert npm.package_dir("0.93.0", tmp_path) == (directory, integrity)


def test_the_check_knows_the_wasm_paths() -> None:
    for path in wasm_path.WASM_PATHS:
        assert check.NATIVE_PAIRS["core", path] == ("core", "python")


def _wasm_of_python(path: str, scale: float = 1.0) -> dict[str, Any]:
    """Get a measurement of a WebAssembly path with the outputs of the Python path of the repressilator."""
    reference = _reference("benchmark", "repressilator")
    task = tasks.read_task(TASK)
    result = _result(task, np.zeros((1, 1)))
    for name in (tasks.TIMED, tasks.AGREEMENT):
        columns, values = outputs.decode(reference["outputs"][name])
        values = values.copy()
        values[:, 1:] *= scale
        result["outputs"][name] = {
            "columns": list(columns),
            "n_rows": values.shape[0],
            "values": _doubles(values),
        }
    runtime = {
        **RUNTIME,
        "name": path.removeprefix("wasm-"),
        "package": {**RUNTIME["package"], "version": reference["engine"]["version"]},
    }
    return wasm_path.document_of(TASK, result, runtime, path, "sha512-x")


def _check(*documents: dict[str, Any]) -> check.CheckResult:
    """Check measurements of the repressilator with its Python path and the JIT on it."""
    jit = (
        DATA
        / "measurements"
        / "benchmark"
        / "core"
        / "python-jit"
        / "repressilator.json"
    )
    return check.check(
        [
            _reference("benchmark", "repressilator"),
            json.loads(jit.read_text(encoding="utf-8")),
            *documents,
        ],
        paths=["python", *check.WASM_PATHS],
        tasks_directory=DATA / "tasks",
        engines=["core"],
    )


def _row(result: check.CheckResult, path: str, against: str) -> check.Row:
    [row] = [
        r
        for r in result.rows
        if (r.model, r.path, r.against) == ("repressilator", path, against)
    ]
    return row


def _passed(result: check.CheckResult) -> bool:
    """Get whether every row of the repressilator passed (the other tasks have no measurement)."""
    return all(r.outcome == "pass" for r in result.rows if r.model == "repressilator")


def test_the_wasm_paths_agree_with_the_python_path_and_with_each_other_bit_for_bit() -> (
    None
):
    result = _check(_wasm_of_python("wasm-chromium"), _wasm_of_python("wasm-node"))
    for path in check.WASM_PATHS:
        row = _row(result, path, "core python")
        assert row.outcome == "pass", row.message
        assert row.other_backend
        assert (row.agreement or {})["criterion"]["kind"] == "mixed"
    between = _row(result, "wasm-node", "core wasm-chromium")
    assert between.outcome == "pass", between.message
    assert (between.agreement or {})["max_rel"] == 0
    assert _passed(result)
    text = check.markdown(result)
    simulate = _reference("benchmark", "repressilator")["timings"]["simulate"]["median"]
    assert f"The wasm-chromium path takes {2e-3 / simulate:.3g} times" in text


def test_node_and_chromium_differ_by_one_bit() -> None:
    node = _wasm_of_python("wasm-node", scale=1 + 2**-52)
    result = _check(_wasm_of_python("wasm-chromium"), node)
    # within the criterion of two model backends against the Python path
    assert _row(result, "wasm-node", "core python").outcome == "pass"
    between = _row(result, "wasm-node", "core wasm-chromium")
    assert between.outcome == "differs"
    assert not _passed(result)


def test_a_wasm_path_outside_of_the_criterion_differs() -> None:
    result = _check(
        _wasm_of_python("wasm-chromium", scale=1 + 1e-5),
        _wasm_of_python("wasm-node", scale=1 + 1e-5),
    )
    assert _row(result, "wasm-chromium", "core python").outcome == "differs"
    assert not _passed(result)


def test_a_wasm_path_of_another_release_than_the_bindings_differs() -> None:
    chromium = _wasm_of_python("wasm-chromium")
    chromium["engine"]["version"] = "0.92.1"
    chromium["environment"]["wasm"]["package"]["version"] = "0.92.1"
    result = _check(chromium)
    row = _row(result, "wasm-chromium", "core python")
    assert row.outcome == "differs"
    assert "--allow-other-build" in str(row.message)


def test_the_libraries_of_ld_library_path_are_named_with_their_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = tmp_path / "libextra.so.1.0.0"
    library.write_bytes(b"not a real library")
    (tmp_path / "libextra.so.1").symlink_to(library.name)
    (tmp_path / wasm_path.PACKAGES_FILE).write_text(
        json.dumps({library.name: "libextra1-1.0-1.x86_64"}), encoding="utf-8"
    )
    monkeypatch.setenv("LD_LIBRARY_PATH", str(tmp_path))
    ldd = (
        "\tlinux-vdso.so.1 (0x00007ffd)\n"
        f"\tlibextra.so.1 => {tmp_path / 'libextra.so.1'} (0x00007f00)\n"
        "\tlibc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007f01)\n"
    )
    monkeypatch.setattr(wasm_path.shutil, "which", lambda name: "/usr/bin/ldd")
    monkeypatch.setattr(
        wasm_path.subprocess,
        "run",
        lambda *args, **kwargs: wasm_path.subprocess.CompletedProcess(
            args, 0, stdout=ldd, stderr=""
        ),
    )
    assert wasm_path.extra_libraries(Path("/opt/chrome")) == [
        {
            "file": library.name,
            "sha256": m.file_sha256(library),
            "package": "libextra1-1.0-1.x86_64",
        }
    ]
    monkeypatch.delenv("LD_LIBRARY_PATH")
    assert wasm_path.extra_libraries(Path("/opt/chrome")) == []


def test_an_error_of_chromium_is_told_by_its_own_lines() -> None:
    lines = [f"  - [pid=1][err] line {i}" for i in range(100)]
    lines.insert(
        40, "  - [pid=1][err] FATAL:zygote_host_impl_linux.cc No usable sandbox!"
    )
    cause = wasm_path._cause(Exception("\n".join(lines)))
    assert (
        cause == "  - [pid=1][err] FATAL:zygote_host_impl_linux.cc No usable sandbox!"
    )
    assert wasm_path._cause(Exception("a\nb")) == "a\nb"

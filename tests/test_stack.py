"""The stack of a run: the machine and the software of every path, read from the measurements."""

import copy
import json
from importlib.metadata import version
from pathlib import Path
from typing import Any

import pytest

from sbmlsim_compare import stack

DATA = Path(__file__).resolve().parent / "data" / "native" / "measurements"


def _measurement(path: str) -> dict[str, Any]:
    file = DATA / "benchmark" / "core" / path / "repressilator.json"
    return json.loads(file.read_text(encoding="utf-8"))


def _wasm(runtime: str, load: float) -> dict[str, Any]:
    document = copy.deepcopy(_measurement("rust"))
    document["path"] = f"wasm-{runtime}"
    document["engine"] = {
        "name": "core",
        "version": version("sbmlsim-core"),
        "integrator_backend": "wasm",
        "model_backend": "wasm",
    }
    environment = document["environment"]
    environment.pop("native_model")
    environment["machine"]["load"] = load
    environment["wasm"] = {
        "runtime": {
            "name": runtime,
            "version": "160.0.8195.19" if runtime == "chromium" else "24.19.0",
            "v8": "16.0.141.13",
            "user_agent": "HeadlessChrome/160"
            if runtime == "chromium"
            else "Node.js/24",
            "isolated": runtime == "chromium",
            "clock_resolution_s": 5e-6,
            **(
                {
                    "sandbox": True,
                    "libraries": [
                        {
                            "file": "libatspi.so.0.0.1",
                            "sha256": "3" * 64,
                            "package": "libatspi0-2.42.0-150400.2.7.x86_64",
                        }
                    ],
                }
                if runtime == "chromium"
                else {}
            ),
        },
        "supported_features": ["simd128"],
        "package": {
            "name": "sbmlsim-core",
            "version": version("sbmlsim-core"),
            "integrity": "sha512-x",
        },
        "modules": {
            "engine": {"sha256": "0" * 64, "features": ["simd128", "bulk-memory"]},
            "mathlib": {"sha256": "1" * 64, "features": []},
            "compiler": {"sha256": "2" * 64, "features": None},
        },
    }
    return document


def test_the_stack_names_the_machine_python_and_the_build_of_every_path() -> None:
    python = _measurement("python")
    python["environment"]["machine"]["load"] = 1.5
    rust = _measurement("rust")
    rust["environment"]["machine"]["load"] = 2.5
    documents = [
        python,
        rust,
        _wasm("chromium", 3.0),
        _wasm("node", 2.0),
    ]
    for document in documents:
        document["environment"]["machine"].update(
            affinity="120-127", memory=2**41, os="Ubuntu 24.04.5 LTS"
        )
    found = stack.stack(documents, {"governor": "schedutil", "load": [0.5, 1, 1]})
    assert found["schema"] == stack.SCHEMA
    machine = found["machine"]
    assert machine["memory"] == "2048 GiB"
    assert machine["os"] == "Ubuntu 24.04.5 LTS"
    assert machine["load"] == [1.5, 3.0]
    assert machine["governor"] == "schedutil"
    assert machine["load_start"] == 0.5
    assert found["python"]["version"] == python["environment"]["python"]
    assert found["python"]["packages"]["sbmlsim-core"] == version("sbmlsim-core")
    paths = {entry["path"]: entry for entry in found["paths"]}
    assert list(paths) == ["python", "rust", "wasm-chromium", "wasm-node"]
    assert "-ffp-contract=off" in paths["rust"]["compiler_flags"]
    chromium = paths["wasm-chromium"]["wasm"]
    assert chromium["runtime_version"] == "160.0.8195.19"
    assert chromium["v8"] == "16.0.141.13"
    assert chromium["engine_features"] == ["simd128", "bulk-memory"]
    table = stack.markdown(found)
    assert "| sbmlsim-core, WebAssembly, Chromium |" in table
    published = stack.published(found)
    assert published is not None
    assert published["rows"][0] == ["CPU", found["machine"]["cpu"]]
    assert "Chromium 160.0.8195.19 (V8 16.0.141.13)" in table
    assert "clock 5 µs, cross-origin isolated; in the sandbox of Chromium" in table
    assert (
        "libraries from LD_LIBRARY_PATH: libatspi.so.0.0.1 "
        "(libatspi0-2.42.0-150400.2.7.x86_64, sha256 333333333333)"
    ) in table
    assert "| memory | 2048 GiB |" in table
    assert "1.5 to 3 during the measurements, 0.5 before the run" in table
    assert "- user agent: `HeadlessChrome/160`" in table


def test_a_value_which_differs_between_measurements_is_every_value() -> None:
    first, second = _measurement("python"), _measurement("python")
    second["environment"]["machine"]["cpu"]["model"] = "Another CPU"
    found = stack.stack([first, second])
    assert (
        found["machine"]["cpu"]
        == f"{first['environment']['machine']['cpu']['model']}, Another CPU"
    )


def test_the_stack_is_written_between_its_markers(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    page.write_text(
        f"# A\n\n{stack.START}\nSTALE-CONTENT\n{stack.END}\n\nafter\n", encoding="utf-8"
    )
    stack.write_page(stack.stack([_measurement("python")]), page)
    text = page.read_text(encoding="utf-8")
    assert "STALE-CONTENT" not in text
    assert "| Python |" in text
    assert text.endswith(f"{stack.END}\n\nafter\n")
    page.write_text("# no markers\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no markers"):
        stack.write_page({}, page)
    assert stack.stack([]) == {}
    assert stack.markdown({}) == "No measurement records its stack.\n"

"""The source of a native build of COPASI: the sdist of the python-copasi it runs."""

import json
import platform
import subprocess
from pathlib import Path

import pytest

from sbmlsim_compare.native import copasi_build

URL = "https://files.pythonhosted.org/packages/13/0f/03cc/python_copasi-4.49.313.tar.gz"
SHA256 = "c42ac752352a277ffe51a17f8053996ca175247b27c29e5b0cd5b9c8ac2e3101"


def _release(*files: dict[str, object]) -> str:
    return json.dumps({"urls": list(files)})


def test_the_sdist_of_a_version_is_read_from_pypi() -> None:
    asked: list[str] = []

    def get(url: str) -> str:
        asked.append(url)
        return _release(
            {
                "packagetype": "bdist_wheel",
                "filename": "python_copasi-4.49.313-cp314-cp314-manylinux_2_28_x86_64.whl",
                "url": "https://files.pythonhosted.org/wheel.whl",
                "digests": {"sha256": "0" * 64},
            },
            {
                "packagetype": "sdist",
                "filename": "python_copasi-4.49.313.tar.gz",
                "url": URL,
                "digests": {"sha256": SHA256},
            },
        )

    sdist = copasi_build.sdist_of("4.49.313", get)
    assert asked == [copasi_build.PYPI.format(version="4.49.313")]
    assert sdist.version == "4.49.313"
    assert sdist.url == URL
    assert sdist.sha256 == SHA256
    assert sdist.filename == "python_copasi-4.49.313.tar.gz"


def test_a_version_without_an_sdist_is_refused() -> None:
    """A native build needs the source, which only the sdist carries."""
    body = _release(
        {
            "packagetype": "bdist_wheel",
            "filename": "python_copasi-4.49.313-cp314-cp314-win_amd64.whl",
            "url": "https://files.pythonhosted.org/wheel.whl",
            "digests": {"sha256": "0" * 64},
        }
    )
    with pytest.raises(ValueError, match="no source distribution"):
        copasi_build.sdist_of("4.49.313", lambda url: body)


def test_an_sdist_without_a_checksum_is_refused() -> None:
    """The sdist is the source of the build, so it is checked before it is unpacked."""
    body = _release(
        {
            "packagetype": "sdist",
            "filename": "python_copasi-4.49.313.tar.gz",
            "url": URL,
            "digests": {},
        }
    )
    with pytest.raises(ValueError, match="no sha256"):
        copasi_build.sdist_of("4.49.313", lambda url: body)


def test_the_installed_version_is_the_one_of_the_python_path() -> None:
    """The build takes the version the Python path of COPASI runs."""
    pytest.importorskip("COPASI")
    import importlib.metadata

    assert copasi_build.installed_version() == importlib.metadata.version(
        "python-copasi"
    )


def test_the_version_of_a_missing_python_copasi_is_refused() -> None:
    """A run without python-copasi has no version to build, and says so."""
    with pytest.raises(ValueError, match="python-copasi is not installed"):
        copasi_build.installed_version(
            lambda name: (_ for _ in ()).throw(
                __import__("importlib.metadata", fromlist=["x"]).PackageNotFoundError(
                    name
                )
            )
        )


SCRIPT = Path(__file__).resolve().parents[2] / "native" / "copasi" / "build_copasi.sh"


def _dry_run(*arguments: str) -> str:
    """Run the build script without building anything."""
    result = subprocess.run(
        [str(SCRIPT), "-n", *arguments],
        capture_output=True,
        text=True,
        check=False,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_the_build_records_the_version_the_source_and_the_flags() -> None:
    """A dry run names the version, the sdist it takes the source from and the flags."""
    pytest.importorskip("COPASI")
    out = _dry_run("-w", "/datam2/tmp/does-not-exist")
    version = copasi_build.installed_version()
    assert f"python-copasi {version}" in out
    assert f"python_copasi-{version}.tar.gz" in out
    assert "-ffp-contract=off" in out


def test_the_build_leaves_the_packages_of_the_user_interface_out() -> None:
    """The wheel builds no UI dependency, no crossguid and no uuid, and neither does the harness.

    `createLinux.sh` of copasi-dependencies builds crossguid, which needs a
    libuuid the wheel does not build at all; the build takes the recipe of
    the wheel through the top level CMakeLists instead.
    """
    pytest.importorskip("COPASI")
    out = _dry_run("-w", "/datam2/tmp/does-not-exist")
    assert "-DBUILD_UI_DEPS=OFF" in out
    assert "-DBUILD_crossguid=OFF" in out
    assert "-DBUILD_uuid=OFF" in out
    assert "-DBUILD_zlib=ON" in out
    assert "-DBUILD_clapack=ON" in out
    assert "createLinux.sh" not in out


def test_the_build_matches_the_jit_of_the_wheel() -> None:
    """The wheel enables the JIT on linux x86_64, and so must the C++ path.

    A harness built without it would run another compiler than the Python
    path, and the comparison of the two paths would measure that.
    """
    pytest.importorskip("COPASI")
    out = _dry_run("-w", "/datam2/tmp/does-not-exist")
    jit = "ON" if platform.machine() in ("x86_64", "AMD64") else "OFF"
    assert f"-DENABLE_JIT={jit}" in out
    assert f"-DBUILD_NativeJIT={jit}" in out


def test_the_build_refuses_an_interpreter_which_has_no_sbmlsim_compare() -> None:
    """The lookup of the source distribution runs in the package, so its interpreter must have it.

    A job which calls the script outside the environment resolved `python3`
    of the host and failed in the middle of the build with an import error.
    """
    result = subprocess.run(
        [str(SCRIPT), "-n", "-p", "/bin/false", "-w", "/datam2/tmp/does-not-exist"],
        capture_output=True,
        text=True,
        check=False,
        encoding="utf-8",
    )
    assert result.returncode == 1
    assert "cannot import sbmlsim_compare" in result.stderr

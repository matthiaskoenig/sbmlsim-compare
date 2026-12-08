"""The check of the installed libroadrunner at `import sbmlsim_compare`.

The executor of roadrunner simulates with libroadrunner 2.12.0 or newer, the
first release which carries the fixes it relies on, so an environment with an
earlier release gives wrong results rather than an error. The check reports it
at the import, with the command which installs the release it needs.
"""

import subprocess
import sys

import pytest

from sbmlsim_compare import engine
from sbmlsim_compare.engine import (
    INSTALLATION_DOCS,
    SKIP_ROADRUNNER_CHECK,
    check_roadrunner,
    installed_roadrunner,
    roadrunner_problem,
    roadrunner_requirement,
    satisfies_requirement,
)

#: the requirement of the package, as `pyproject.toml` has it
REQUIREMENT = "libroadrunner>=2.12.0"


def test_an_earlier_release_is_reported() -> None:
    problem = roadrunner_problem("2.11.0", REQUIREMENT)
    assert problem is not None
    assert "2.11.0" in problem
    assert REQUIREMENT in problem
    assert INSTALLATION_DOCS in problem
    assert "pip install" in problem


@pytest.mark.parametrize("version", ["2.12.0", "2.12.1", "2.13.0", "3.0.0"])
def test_the_release_it_needs_is_no_problem(version: str) -> None:
    """The floor and every later release satisfy it."""
    assert roadrunner_problem(version, REQUIREMENT) is None


@pytest.mark.parametrize("version", ["2.11.0", "2.12.0.dev790", "2.12.0rc1"])
def test_a_version_below_the_floor_is_reported(version: str) -> None:
    """A development build and a candidate of 2.12.0 come before its release."""
    assert roadrunner_problem(version, REQUIREMENT) is not None


def test_a_missing_libroadrunner_is_reported() -> None:
    problem = roadrunner_problem(None, REQUIREMENT)
    assert problem is not None
    assert "not installed" in problem
    assert INSTALLATION_DOCS in problem


def test_the_environment_of_the_tests_satisfies_the_requirement() -> None:
    """The environment is installed from the lock, which pins the release it needs."""
    requirement = roadrunner_requirement()
    assert requirement is not None
    assert requirement.replace(" ", "") == REQUIREMENT
    assert installed_roadrunner() is not None
    check_roadrunner()


def test_the_check_raises_for_an_earlier_release(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(engine, "installed_roadrunner", lambda: "2.11.0")
    monkeypatch.setattr(engine, "roadrunner_requirement", lambda: REQUIREMENT)
    with pytest.raises(ImportError, match="libroadrunner"):
        check_roadrunner()


def test_the_variable_skips_the_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine, "installed_roadrunner", lambda: None)
    monkeypatch.setattr(engine, "roadrunner_requirement", lambda: REQUIREMENT)
    monkeypatch.setenv(SKIP_ROADRUNNER_CHECK, "1")
    check_roadrunner()


#: an import of the package with an earlier libroadrunner in the metadata
IMPORT_WITH_THE_RELEASE = (
    "import importlib.metadata as metadata\n"
    "version = metadata.version\n"
    "metadata.version = lambda name: "
    "'2.11.0' if name == 'libroadrunner' else version(name)\n"
    "import sbmlsim_compare\n"
)


def test_an_import_with_an_earlier_release_names_the_install() -> None:
    """The import fails with the command which installs the release on the console."""
    result = subprocess.run(
        [sys.executable, "-c", IMPORT_WITH_THE_RELEASE],
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert result.returncode != 0, result.stdout
    assert "libroadrunner 2.11.0" in result.stderr
    assert REQUIREMENT in result.stderr
    assert INSTALLATION_DOCS in result.stderr
    assert "pip install" in result.stderr


def test_an_import_with_the_variable_set_does_not_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(SKIP_ROADRUNNER_CHECK, "1")
    result = subprocess.run(
        [sys.executable, "-c", IMPORT_WITH_THE_RELEASE],
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("installed", "requirement", "satisfied"),
    [
        ("2.12.0", REQUIREMENT, True),
        ("2.12.1", REQUIREMENT, True),
        ("2.12.0.dev790", REQUIREMENT, False),
        ("2.11.0", REQUIREMENT, False),
        # a requirement of another form, parsed with `packaging.requirements`
        ("2.12.0", "libroadrunner>=2.12.0,<3", True),
        ("3.0.0", "libroadrunner>=2.12.0,<3", False),
        ("2.12.0", "libroadrunner==2.12.0", True),
        ("2.12.0.dev790", "libroadrunner==2.12.0", False),
    ],
)
def test_the_comparison_of_a_requirement(
    installed: str, requirement: str, satisfied: bool
) -> None:
    assert satisfies_requirement(installed, requirement) is satisfied


def test_the_import_does_not_pull_the_requirements_of_packaging() -> None:
    """The check of the install compares with `packaging.version`, 2 ms.

    `packaging.requirements` imports `packaging.tags` and costs 30 ms of every
    import of the package, which the comparison of the floor of the
    requirement does not pay.
    """
    code = (
        "import sys, sbmlsim_compare; "
        "print(sorted(m for m in ('packaging.requirements', 'packaging.specifiers',"
        " 'packaging.tags') if m in sys.modules))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "[]"


def test_the_requirement_of_the_package_is_found_in_its_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A distribution whose name begins with it and a requirement of an extra are not it."""
    monkeypatch.setattr(
        engine.metadata,
        "requires",
        lambda name: [
            "libroadrunner-plugins>=1.0",
            'libroadrunner>=9.9; extra == "dev"',
            REQUIREMENT,
        ],
    )
    assert roadrunner_requirement() == REQUIREMENT

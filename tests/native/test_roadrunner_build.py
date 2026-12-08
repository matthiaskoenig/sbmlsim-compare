"""The commit of sys-bio/roadrunner of a build of libroadrunner, from its tag or release."""

import json

import pytest

from sbmlsim_compare.native import roadrunner_build

COMMIT = "f35126ec5e8b94828d710af1e82e04895d29c761"


def test_the_commit_of_a_release_is_read_from_its_tag() -> None:
    asked: list[str] = []

    def get(url: str) -> str:
        asked.append(url)
        return json.dumps({"sha": COMMIT})

    assert roadrunner_build.commit_of("2.12.0", get) == COMMIT
    assert asked == [roadrunner_build.TAG.format(version="2.12.0")]


def test_a_tag_without_a_commit_is_refused() -> None:
    with pytest.raises(ValueError, match="names no commit"):
        roadrunner_build.commit_of("2.12.0", lambda url: json.dumps({}))


def test_the_commit_is_read_from_the_release_of_the_wheel() -> None:
    asked: list[str] = []

    def get(url: str) -> str:
        asked.append(url)
        body = (
            f"The wheels of [sys-bio/roadrunner@f35126ec5e](https://github.com/"
            f"sys-bio/roadrunner/commit/{COMMIT}) on `develop`."
        )
        return json.dumps({"body": body})

    assert roadrunner_build.commit_of("2.12.0.dev742", get) == COMMIT
    assert asked == [roadrunner_build.RELEASES.format(version="2.12.0.dev742")]


def test_a_release_of_the_wheels_without_a_commit_is_refused() -> None:
    with pytest.raises(ValueError, match="names no commit"):
        roadrunner_build.commit_of("1.0.dev1", lambda url: json.dumps({"body": "no"}))


@pytest.mark.parametrize(
    ("version", "development"),
    [
        ("2.12.0", False),
        ("2.12.1", False),
        ("2.12.0.dev790", True),
        ("2.12.0.post0.dev12", True),
    ],
)
def test_a_build_of_develop_is_told_from_a_release(
    version: str, development: bool
) -> None:
    assert roadrunner_build.is_development(version) is development

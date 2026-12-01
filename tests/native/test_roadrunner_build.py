"""The commit of sys-bio/roadrunner of a build of libroadrunner, from its release."""

import json

import pytest

from sbmlsim_compare.native import roadrunner_build

COMMIT = "f35126ec5e8b94828d710af1e82e04895d29c761"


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


def test_a_release_without_a_commit_is_refused() -> None:
    with pytest.raises(ValueError, match="names no commit"):
        roadrunner_build.commit_of("1.0", lambda url: json.dumps({"body": "no"}))

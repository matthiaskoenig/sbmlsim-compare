from importlib import metadata

import sbmlsim_compare


def test_version_is_the_one_of_the_metadata() -> None:
    assert sbmlsim_compare.__version__ == metadata.version("sbmlsim-compare")

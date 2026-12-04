# Installation

`sbmlsim-compare` needs python 3.14 or newer. It depends on [sbmlsim](https://github.com/matthiaskoenig/sbmlsim) and [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), and on a build of the `develop` branch of [libroadrunner](https://github.com/sys-bio/roadrunner), which is not on PyPI: the executor of roadrunner relies on fixes of libroadrunner which are not released yet. The builds are served by the package index of [matthiaskoenig/roadrunner-wheels](https://github.com/matthiaskoenig/roadrunner-wheels), so an install names that index.

## sbmlsim without engines

The package runs on sbmlsim without engines, whose one engine is sbmlsim-core: the branch `feat/engine-removal` of sbmlsim, which is released as sbmlsim 0.61.0. Until then `pyproject.toml` takes sbmlsim from that branch as a git source pinned to a commit (`tool.uv.sources`), which the lock records, and an install from a checkout gets it from there; the weekly run of the corpora follows the head of the branch (`.github/workflows/corpora.yml`). Once sbmlsim 0.61.0 is released, the source goes, the requirement becomes `sbmlsim>=0.61.0` and the weekly run follows `develop` of sbmlsim.

## With pip

Install the build of libroadrunner from the index first and then the package, whose requirement the installed build satisfies:

```bash
pip install --no-deps --index-url https://matthiaskoenig.github.io/roadrunner-wheels/simple/ "libroadrunner>=2.12.0.dev714"
pip install "sbmlsim @ git+https://github.com/matthiaskoenig/sbmlsim@feat/engine-removal"
pip install sbmlsim-compare
```

`import sbmlsim_compare` compares the installed libroadrunner with the requirement of the package and raises an `ImportError` with these commands when it does not satisfy it, since another libroadrunner simulates and gives other results instead of an error. The variable `SBMLSIM_COMPARE_SKIP_ROADRUNNER_CHECK=1` skips the check, e.g. for a libroadrunner built from source.

## From a checkout with uv

The lock `uv.lock` pins every package, libroadrunner from the index of the builds (`tool.uv.sources` of `pyproject.toml`):

```bash
git clone https://github.com/matthiaskoenig/sbmlsim-compare
cd sbmlsim-compare
uv sync --extra dev
uv run pre-commit install
```

## The extras

| Extra | What it adds |
|---|---|
| `copasi` | [python-copasi](https://pypi.org/project/python-copasi/), the engine `copasi`; `dev` installs it |
| `amici` | [AMICI](https://github.com/AMICI-dev/AMICI) and ninja, the engine `amici` |
| `opencor` | [libOpenCOR](https://pypi.org/project/libopencor/) and [sbml2cellml](https://pypi.org/project/sbml2cellml/), the engine `opencor`, both wheels; `dev` installs it |
| `dev` | the tests, the linters, the type checker and the documentation, and the extras `copasi` and `opencor` |

AMICI is built from source on installation: a C++ compiler, a BLAS library with `cblas.h` and the headers of HDF5 come from the system (e.g. `apt install build-essential libopenblas-dev libhdf5-dev`), CMake and SWIG from PyPI. It is not part of `dev`; a checkout adds it with `uv sync --extra dev --extra amici`, and a command which uses it afterwards is `uv run --no-sync`, so uv does not sync the environment back to `dev` alone. An engine whose extra is not installed raises an `ImportError` naming the extra when its simulator is created, and its tests are skipped.

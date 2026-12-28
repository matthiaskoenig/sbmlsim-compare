# Installation

`sbmlsim-compare` needs python 3.14 or newer. It depends on [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), the engine every other engine is compared with and the planner of every simulation, and on [libroadrunner](https://github.com/sys-bio/roadrunner) 2.12.0 or newer, the first release which carries the fixes the executor of roadrunner relies on (roadrunner #1381, #1382, #1383, #1384, #1420, #1430, #1445, #1446, #1460) and the sparse linear solver KLU the benchmark measures (#1450). sbmlsim-core is the only simulation dependency besides the engines it is compared with: the package does not depend on sbmlsim, sbmlutils or pkpdutils, and the engine core runs through the Python bindings of sbmlsim-core alone. Every package comes from PyPI, so an install names no other index. The lock of the repository (`uv sync`) takes libroadrunner from the package index of [matthiaskoenig/roadrunner-wheels](https://github.com/matthiaskoenig/roadrunner-wheels) instead, the newest build of its branch `develop` (`tool.uv.sources` of `pyproject.toml`), so the corpora and the benchmarks compare with the roadrunner of today; `uv lock --upgrade-package libroadrunner` moves the lock to the latest build.

## With pip

```bash
pip install sbmlsim-compare
```

`import sbmlsim_compare` compares the installed libroadrunner with the requirement of the package and raises an `ImportError` with the command which installs the release it needs when it does not satisfy it, since an earlier release simulates and gives other results instead of an error. The variable `SBMLSIM_COMPARE_SKIP_ROADRUNNER_CHECK=1` skips the check, e.g. for a libroadrunner built from source.

## From a checkout with uv

The lock `uv.lock` pins every package:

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

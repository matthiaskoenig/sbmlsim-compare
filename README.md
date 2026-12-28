# sbmlsim-compare

[![ci](https://github.com/matthiaskoenig/sbmlsim-compare/actions/workflows/ci.yml/badge.svg)](https://github.com/matthiaskoenig/sbmlsim-compare/actions/workflows/ci.yml)
[![lint](https://github.com/matthiaskoenig/sbmlsim-compare/actions/workflows/lint.yml/badge.svg)](https://github.com/matthiaskoenig/sbmlsim-compare/actions/workflows/lint.yml)
[![docs](https://github.com/matthiaskoenig/sbmlsim-compare/actions/workflows/docs.yml/badge.svg)](https://matthiaskoenig.github.io/sbmlsim-compare/)
[![documentation](https://img.shields.io/badge/docs-sbmlsim--compare-3f51b5.svg)](https://matthiaskoenig.github.io/sbmlsim-compare/)
[![dashboard](https://img.shields.io/badge/results-dashboard-1a7f37.svg)](https://matthiaskoenig.github.io/sbmlsim-compare/dashboard/)
[![python](https://img.shields.io/badge/python-3.14%2B-blue.svg)](https://www.python.org/)
[![MIT License](https://img.shields.io/badge/license-MIT-blue.svg)](https://opensource.org/licenses/MIT)

Comparison of simulators of models in the [Systems Biology Markup Language](https://sbml.org) (SBML) in two things: the **numerical results** they compute and the **speed of their integration**. It runs the Rust engine of [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), through its Python bindings and natively, against [libroadrunner](https://libroadrunner.org), [COPASI](https://copasi.org), [AMICI](https://github.com/AMICI-dev/AMICI) and [OpenCOR](https://opencor.ws), each through Python and, where it has one, through its native API.

Every engine runs the plans which the planner of sbmlsim-core compiles, so every engine simulates exactly the same simulation and a difference between two engines is a difference of their integrators. sbmlsim-core is the only simulation dependency of the package besides the engines it is compared with: its engine is measured through its bindings alone, with no layer in between.

## → [Open the results dashboard](https://matthiaskoenig.github.io/sbmlsim-compare/dashboard/)

The dashboard is the result of this project: the run times of every engine on every corpus, the agreement of their results with sbmlsim-core, and the native paths beside the Python ones. Every run of the workflows `corpora` and `benchmark` is published to it.

## Documentation

**[matthiaskoenig.github.io/sbmlsim-compare](https://matthiaskoenig.github.io/sbmlsim-compare/)**

| | |
|---|---|
| [Installation](https://matthiaskoenig.github.io/sbmlsim-compare/installation/) | the versions of the engines it runs on |
| [The engines](https://matthiaskoenig.github.io/sbmlsim-compare/engines/) | how each simulator is driven, with the code of every one |
| [Corpora](https://matthiaskoenig.github.io/sbmlsim-compare/corpora/) | the SBML Test Suite, BioModels and the benchmark models |
| [Benchmarks](https://matthiaskoenig.github.io/sbmlsim-compare/benchmarks/) | the speed of the engines, and **[what this benchmark is and is not](https://matthiaskoenig.github.io/sbmlsim-compare/benchmarks/#how-fair-is-this-benchmark)** |
| [Native benchmarks](https://matthiaskoenig.github.io/sbmlsim-compare/native/) | one simulation through Python and through the native API of its engine |
| [Measurements](https://matthiaskoenig.github.io/sbmlsim-compare/measurement/) | the JSON every run writes |
| [Published results](https://matthiaskoenig.github.io/sbmlsim-compare/published-results/) | how a run reaches the dashboard |
| [Runs on an HPC cluster](https://matthiaskoenig.github.io/sbmlsim-compare/hpc/) | the slurm harness |
| [Development](https://matthiaskoenig.github.io/sbmlsim-compare/development/) | the environment, the tests and the documentation |

## Install

```bash
pip install sbmlsim-compare
```

The engines COPASI, AMICI and OpenCOR are extras, see [Installation](https://matthiaskoenig.github.io/sbmlsim-compare/installation/).

## Run

```bash
python -m sbmlsim_compare run sbml-testsuite --out results   # a corpus on every installed engine
python -m sbmlsim_compare run benchmark --out results        # the speed benchmark of the engines
python -m sbmlsim_compare report results                     # the summary of a run
```

## Disclaimer

This benchmark is run as fairly as we can, and it is not neutral: sbmlsim-core is our own simulator and we improve it against these measurements, so it is the engine this benchmark is optimised for. Every engine is given the same simulation and the same tolerances and is driven as its own documentation describes, but another setting may well be faster for another tool. Read [How fair is this benchmark?](https://matthiaskoenig.github.io/sbmlsim-compare/benchmarks/#how-fair-is-this-benchmark) before you quote a number, and [open an issue](https://github.com/matthiaskoenig/sbmlsim-compare/issues) if an engine is driven in a way its authors would not recommend.

## License

[MIT](LICENSE) © 2026 [Matthias König](https://livermetabolism.com). The corpora, the models and the simulators it runs carry their own licenses.

## How to cite

If you use these results, cite the repository and the version of the engines a run records (`docs/data/engines.json` of a published run):

> König, M. (2026). *sbmlsim-compare: comparison and benchmarking of SBML simulators* [Computer software]. https://github.com/matthiaskoenig/sbmlsim-compare

and cite the simulators themselves, each as its own authors ask.

## Funding

Matthias König is supported by the German Research Foundation (DFG) within the Research Unit Programme FOR 5151 "QuaLiPerF (Quantifying Liver Perfusion-Function Relationship in Complex Resection - A Systems Medicine Approach)" by grant number 436883643 and by grant number 465194077 (Priority Programme SPP 2311, Subproject SimLivA).

Matthias König was supported by the Federal Ministry of Education and Research (BMBF, Germany) within the research network Systems Medicine of the Liver (LiSyM, grant number 031L0054). Matthias König has received funding from the EOSCsecretariat.eu which has received funding from the European Union's Horizon Programme call H2020-INFRAEOSC-05-2018-2019, grant Agreement number 831644.

© 2026 Matthias König, [https://livermetabolism.com](https://livermetabolism.com)

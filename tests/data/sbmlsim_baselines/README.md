# The baseline of sbmlsim's own runner

The baseline of the engine core in the runner of sbmlsim of the SBML Test Suite, `testsuite_baseline.json`, copied from `tests/data` of sbmlsim at b31b9a00452522ad320a88c2a72479fb7d86f113 (branch `feat/engine-removal`). `tests/test_committed_baselines.py` checks that the baseline of the engine core of this package (`baselines/sbml-testsuite/core.json`) has the outcomes this baseline states: an independent record, since the package runs sbmlsim-core through its bindings and not through sbmlsim.

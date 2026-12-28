# Examples

The examples are modules of the package `examples` at the root of the repository and no part of `sbmlsim_compare`; run them from the root, e.g. `python -m examples.engines`. An example writes into the current working directory and never opens a window. `tests/examples/test_example_scripts.py` runs every one of them.

| Example | What it shows |
|---|---|
| `examples/engines.py` | one simulation of the repressilator on every installed engine through `Simulator`: the time of the simulation and the agreement of its result with sbmlsim-core, the first row. An engine whose extra is not installed is skipped |

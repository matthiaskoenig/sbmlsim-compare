"""The native benchmark: one simulation measured through Python, Rust and C++.

The engine core of sbmlsim is driven through its Python bindings by sbmlsim,
and the same engine is a set of Rust crates of sbmlsim-core; libroadrunner is
a C++ library. The native benchmark measures the same simulation on three
paths, so the difference of two paths is what the layer between them costs:

- `python`: the engine core through sbmlsim (`Simulator.simulate`), the path
  of the Python benchmark (`sbmlsim_compare.benchmark`);
- `rust`: the binary `sbmlsim-compare-native` of `native/rust`, which
  compiles, instantiates and simulates with the crates of sbmlsim-core the
  Python bindings are built from (the same compile, the same instantiation
  and the same request of `simulation/1`), so python minus rust is the
  overhead of the Python layer;
- `cpp`: the harness `sbmlsim-compare-cpp` of `native/cpp` on the C++ API of
  libroadrunner, which loads the same SBML and simulates the same output
  times with the same tolerances.

A simulation is a task (`tasks`), written by Python and read by both native
paths, whose sha256 every measurement records; the equivalence check
(`check`) proves from the measurements that the three paths simulated the
same model, times, tolerances and selections and that their outputs agree.
See `docs/native.md`.
"""

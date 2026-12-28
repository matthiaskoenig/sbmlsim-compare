"""The native benchmark: one simulation measured through Python and natively.

The engine core is driven through the Python bindings of sbmlsim-core by
sbmlsim-compare, and the same engine is a set of Rust crates; libroadrunner is
a C++ library which sbmlsim-compare drives through its Python bindings, and
so are AMICI, libOpenCOR and COPASI. The native benchmark measures the same
simulation on the paths of these engines, so the difference of two paths of
an engine is what its Python layer costs:

- `core`, `python`: the engine core through its Python bindings (`Simulator.simulate`),
  the path of the Python benchmark (`sbmlsim_compare.benchmark`);
- `core`, `rust`: the binary `sbmlsim-compare-native` of `native/rust`, which
  compiles, instantiates and simulates with the crates of sbmlsim-core the
  Python bindings are built from (the same compile, the same instantiation
  and the same request of `simulation/1`);
- `roadrunner`, `python`: roadrunner through the simulator of sbmlsim-compare
  and its executor;
- `roadrunner`, `cpp`: the harness `sbmlsim-compare-cpp` of `native/cpp` on
  the C++ API of the same build of libroadrunner, which loads the SBML the
  Python path compiles, sets its settings of CVODE and executes the segment
  plan of the simulation as that path does (`segments`).

- `amici`, `python` and `amici`, `cpp`: AMICI through the simulator of
  sbmlsim-compare, whose calls the harness of `native/amici` replays on the
  C++ API of the same build (`amici_path`), of the timed simulation and of
  the simulation of the agreement with the engine core;
- `opencor`, `python` and `opencor`, `cpp`: libOpenCOR likewise, the harness
  of `native/opencor` (`opencor_path`);
- `copasi`, `python` and `copasi`, `cpp`: COPASI through the simulator of
  sbmlsim-compare, whose timed simulation the harness of `native/copasi`
  replays on the C++ API of a build of COPASI from the source of the wheel
  that path runs (`copasi_path`, `copasi_build`,
  `native/copasi/build_copasi.sh`), of the timed simulation and of the
  simulation of the agreement with the engine core.

Every native path replays or executes two simulations: the timed one, which
it measures, and the one of the agreement with the engine core at the tight
tolerances of `tasks.SETTINGS`, which it runs once. A path without the second
has nothing for the check to compare with the core, and the dashboard draws
no row for it.

A simulation is a task (`tasks`), written by Python and read by both native
paths, whose sha256 every measurement records; the equivalence check
(`check`) proves from the measurements that every native path simulated what
the Python path of its engine simulated, bit for bit, and holds the agreement
of the C++ path with the engine core to its baselines. See `docs/native.md`.
"""

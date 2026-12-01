# The reference of the engine core of the spt scripts of pkdb_models

An addition next to the frozen records of `records/before-switch`, which it does not change. The traces of the four spt scripts of `pkdb_models/tpm` (`spt_liver_core`, `spt_liver_perfusion`, `spt_liver_substrate_scan`, `spt_liver_zonation_patterns`) have no reference of the core in `records/before-switch/pkdb_models/tpm`: their liver model draws its random zonation pattern with `uniform()` of distrib, which the compiler of sbmlsim-core refuses (matthiaskoenig/sbmlsim-core#251), so the frozen record holds them to roadrunner at its rtol 1e-6, whose own integration error (1e-4 of a quantity against a tight run) and difference quotients (`uec`, 1e-5) exceed the rule of the traces.

Since the switch (pkdb_models#616), pkdb_models draws a draw of distrib in an initial assignment on the host, with numpy's generator of a seed (`DRAW_SEED`, 2026, or the one a script gives, 42 for the zonation patterns), and runs the scripts on the engine core. `pkdb_models/manifest.json` and `pkdb_models/tpm/<script>/01.json.gz` are the frozen calls of each script, every field of roadrunner kept, each with:

- `core`, `core_settings`: the engine core at the tolerances the scripts run at (relative 1e-10, absolute 1e-12 of an amount, the tolerance of every state with its `state_ids`, the seed of the draws in `seed`);
- `tight`, `tight_settings`: the same calls at the relative tolerance 1e-12, the absolute tolerances scaled by the same factor.

The `getReducedJacobian` of `spt_liver_core`, which the script no longer prints, has no value of the core (`core_error`, `tight_error`). The rule is the rule of the traces (`texts.TRACE_RULE`): the native rule against `core` while sbmlsim-core and the settings are the recorded ones, otherwise within max(2 x |core - tight|, 2.7e-7 x the largest magnitude, the floor) of `tight`. A later run of the scripts (the current results of the traces, `traces.CURRENT_FORMAT`) is held to it with

```bash
uv run --no-sync python -m sbmlsim_compare records check pkdb_models --records records/core-reference --current DIR
```

Recorded by `scripts/record_core_reference_pkdb_models.py` in the environment of pkdb_models at feat/core-only d0e91f288 (pkdb_models#616) with sbmlsim at feat/engine-removal cfcdb51c (0.60.1), sbmlsim-core 0.54.1, pkpdsim 0.52.0, python 3.14.10 on Linux x86_64 (glibc); the provenance of every record names the versions.

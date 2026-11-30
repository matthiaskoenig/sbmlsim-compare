"""The recording of results of libroadrunner before the switch to the engine core.

The scripts `scripts/record_sbmlsim.py`, `scripts/record_pkpdsim.py` and
`scripts/record_pkdb_models.py` run in the environment of the package they
record and import this package from the directory `scripts` (their own
directory is put on `sys.path`); `recording.common` holds the encoding of the
values, the versions and the comparison of a record with a run again,
`recording.capture` is the pytest plugin which records the values the tests
compare with `pytest.approx` and the comparisons of numpy, and
`recording.trace` records what libroadrunner answers a script.
"""

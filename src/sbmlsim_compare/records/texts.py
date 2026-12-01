"""The texts of the three rules of the records before the switch, as their manifests state them.

Every entry of a manifest of `records/before-switch` states one of these
texts as its `rule`; the evaluator (`sbmlsim_compare.records`) applies the
rule an entry states by its text, and a text which is none of these is
refused, so a rule which changes is a change of the evaluator as well.
"""

from typing import Final

#: the rule of a record which is no test and no trace: the results of a
#: helper of a package with the reference of the core beside them
RESULT_RULE: Final[str] = (
    "After the switch the result of the engine core equals the reference of the "
    "core of this record (`core`) within the native rule of sbmlsim (the same "
    "double where the C library is glibc, 1e-7 relative elsewhere) as long as "
    "sbmlsim-core is unchanged, that is the version of sbmlsim-core in the "
    "provenance of the record is the installed one; otherwise every value lies "
    "within max(2 x the recorded difference of roadrunner and the core of that "
    "value, 2.7e-7 x the largest magnitude of its quantity in roadrunner (the "
    "criterion of docs/benchmarks.md of sbmlsim at atol 1e-12 and rtol 1e-10; for a "
    "scalar record the magnitude of the value itself), the absolute tolerance the "
    "record ran with (of the state of the value where the tolerance is one per "
    "state)) of the value of roadrunner. A value beyond is a finding, never a new "
    "record."
)

#: the rule of a record of the tests of a package
TEST_RULE: Final[str] = (
    "After the switch the actual value of a test on the engine core lies within the "
    "tolerance the test compares it with, as captured (rel and abs of "
    "pytest.approx, rtol and atol of numpy, by keyword or by position, rel_tol and "
    "abs_tol of math.isclose), with the absolute tolerance of the simulator of the "
    "test as its floor (the settings the test gives its simulator, else the "
    "defaults of sbmlsim), and equals the recorded value exactly for an exact "
    "comparison; a re-baselined expectation keeps the recorded value of roadrunner "
    "as its reference. A value beyond is a finding, never a new record."
)

#: the rule of a trace of the tissue models of pkdb_models
TRACE_RULE: Final[str] = (
    "After the switch the result of the engine core equals the reference of the "
    "core of this trace (`core`) within the native rule of sbmlsim (the same double "
    "where the C library is glibc, 1e-7 relative elsewhere) as long as sbmlsim-core "
    "is unchanged, that is the version of sbmlsim-core in the provenance of the "
    "record is the installed one, and the core runs with the settings of "
    "`core_settings` (maximum_num_steps 1e7 per advance included); otherwise every "
    "value lies within max(2 x the recorded difference of the core and the tight "
    "reference of that value, 2.7e-7 x the largest magnitude of its quantity, the "
    "floor of the value) of the tight reference (`tight`: the same calls on the "
    "engine core at the relative tolerance 1e-12 and the absolute tolerances scaled "
    "by the same factor, `tight_settings`). The largest magnitude of a quantity is "
    "the largest absolute value of its column over every recorded row of every call "
    "of the whole trace in the tight reference (the rows as recorded, thinned), of "
    "a state of a oneStep the largest absolute value of that state over the trace, "
    "and for a scalar record the magnitude of the value itself (a getValue). The "
    "floor of a value is the absolute tolerance the record ran with: for a column "
    "which is a state (the amount `S` of a species or the variable of a rate rule) "
    "its entry of `per_state` (whose states are `state_ids` of the settings, in the "
    "same order); for a concentration `[S]` the entry of `S` divided by the size of "
    "the compartment of `S` (`species_compartments`) at that row (`tight_volumes`); "
    "for every other column (time, a reaction rate, a parameter, a rate of change "
    "`X'`, an elasticity `uec`) the smallest entry of `per_state` (the scalar where "
    "the settings give a scalar). A call of a trace without settings of a mirror "
    "(every call of the scripts of spt, whose model the core does not compile) "
    "takes as the floor of every column the scalar `absolute_tolerance` of the "
    "settings of the integrator of roadrunner (`integrator`) the trace recorded "
    "last before it. The settings, `state_ids`, `species_compartments` and "
    "`integrator` hold for the calls after the call which records them until a "
    "later call records them anew, across the pieces of a trace: a piece after `01` "
    "inherits the ones its trace recorded last in the pieces before it, they are "
    "not written again. A call with `core_error` and without `tight_error` is a "
    "known failure of the core at the recorded settings: a core which still fails "
    "after the switch is no finding (the migration changes the settings or the "
    "stepping); a core which now succeeds lies within max(2.7e-7 x the largest "
    "magnitude, the floor) of the tight reference. A call with `core_error` and "
    "`tight_error` (the scripts of spt, whose model draws with distrib) has no "
    "reference of the core: its values after the switch, where the migration makes "
    "them computable, lie within max(10 x the relative tolerance of the run x the "
    "largest magnitude of the quantity in roadrunner, the floor) of the values of "
    "roadrunner. Both mirrors repeat roadrunner like for like on a stepper of "
    "sbmlsim-core (recording.trace.CoreMirror): a simulate, one continuous run of "
    "CVODE in roadrunner, is one continuous integration over its output times "
    "(`core_mode` continuous), a oneStep one advance (`core_mode` step). Otherwise "
    "the values of roadrunner stay recorded for information: on the exchange rates "
    "of the cell models they carry roadrunner's own error at its tolerances. A "
    "value beyond is a finding, never a new record."
)

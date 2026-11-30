"""The arithmetic of the rules: the native rule, the bounds and the values of a record."""

import numpy as np

from sbmlsim_compare.records import rules as r


def test_the_native_rule_is_bitwise_on_glibc_and_relative_elsewhere() -> None:
    a = np.array([1.0, 0.0, np.nan])
    assert not r.native(a, a.copy(), glibc=True).any()
    assert r.native(np.array([0.0]), np.array([-0.0]), glibc=True).all()
    near = np.nextafter(1.0, 2.0)
    assert r.native(np.array([near]), np.array([1.0]), glibc=True).all()
    assert not r.native(np.array([near]), np.array([1.0]), glibc=False).any()
    assert r.native(np.array([1.0 + 1e-6]), np.array([1.0]), glibc=False).all()
    assert r.native(np.array([1.0, 2.0]), np.array([1.0]), glibc=True).all()


def test_a_value_within_the_largest_term_holds() -> None:
    terms = {"a": np.array([1e-3, 1e-9]), "b": 1e-6}
    assert r.bounded(np.array([1.0005, 2.0]), np.array([1.0, 2.0]), terms) is None
    found = r.bounded(np.array([1.0, 2.00001]), np.array([1.0, 2.0]), terms)
    assert found is not None
    count, value, reference, bound, term = found
    assert (count, value, reference, bound, term) == (1, 2.00001, 2.0, 1e-6, "b")


def test_nan_and_the_same_infinity_hold_and_another_shape_does_not() -> None:
    v = np.array([np.nan, np.inf])
    assert r.bounded(v, v.copy(), {"a": 0.0}) is None
    assert r.bounded(np.array([np.nan]), np.array([1.0]), {"a": 1.0}) is not None
    found = r.bounded(np.zeros(2), np.zeros(3), {"a": 1.0})
    assert found is not None and found[4] == "shape"


def test_the_values_of_a_record_are_decoded() -> None:
    array = r.decode({"__ndarray__": [[1, 2], [3, 4]], "dtype": "float64"})
    assert isinstance(array, np.ndarray) and array.shape == (2, 2)
    summary = {
        "__summary__": {"shape": [3000, 10], "samples": [1.0, 2.0], "stride": 15000}
    }
    assert r.decode(summary).tolist() == [1.0, 2.0]
    assert r.decode({"__repr__": "AbsoluteTolerance()"}) == "AbsoluteTolerance()"
    assert r.numeric(True) is None
    numbers = r.numeric([1, 2.5])
    assert numbers is not None and numbers.tolist() == [1.0, 2.5]
    assert r.column_magnitude(np.array([[1.0, -5.0], [-3.0, 2.0]])).tolist() == [
        3.0,
        5.0,
    ]


def test_a_finding_names_its_bound_and_its_term() -> None:
    finding = r.Finding("pkg", "rec.json", "a/b", 2.0, 1.0, 0.5, r.RECORDED, 3)
    text = str(finding)
    assert "pkg rec.json a/b" in text and "> bound 0.5" in text and r.RECORDED in text
    assert "3 elements" in text
    assert finding.to_dict()["term"] == r.RECORDED

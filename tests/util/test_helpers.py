"""The helpers copied from sbmlsim: the times of a scan, its failed points, timing and progress."""

import logging

import numpy as np
import pytest
from sbmlsim.units import ureg

from sbmlsim_compare.util.progress import scan_progress
from sbmlsim_compare.util.scan import time_magnitudes, warn_failed
from sbmlsim_compare.util.timing import timeit


def test_times_are_numbers_or_quantities_in_the_unit_of_time() -> None:
    np.testing.assert_array_equal(time_magnitudes([0, 1], "min"), [0.0, 1.0])
    np.testing.assert_array_equal(
        time_magnitudes(ureg.Quantity([0, 2], "hr"), "min"), [0.0, 120.0]
    )
    np.testing.assert_array_equal(
        time_magnitudes(ureg.Quantity([1.0], "dimensionless"), None), [1.0]
    )


def test_a_quantity_of_time_needs_a_unit_of_time() -> None:
    with pytest.raises(ValueError, match="has no unit of time"):
        time_magnitudes(ureg.Quantity([1.0], "s"), None)
    with pytest.raises(ValueError, match="cannot be converted"):
        time_magnitudes(ureg.Quantity([1.0], "mg"), "min", owner="The result")


def test_failed_points_are_logged_once(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        warn_failed(np.array([0, 0]), "", None, 2)
        assert not caplog.records
        warn_failed(np.array([0, 1, 1]), "boom", (3, 6), 10)
    [record] = caplog.records
    assert "2 of the points 3-6 of the 10 points of the scan failed" in record.message
    assert "boom" in record.message


def test_a_timed_function_records_its_milliseconds() -> None:
    @timeit
    def twice(x: int, **kwargs: object) -> int:
        return 2 * x

    times: dict[str, int] = {}
    assert twice(2, log_time=times) == 4
    assert set(times) == {"TWICE"}
    assert twice(3) == 6


def test_a_bar_inside_a_bar_shows_nothing() -> None:
    with scan_progress(3, 1, show=True) as outer:
        outer.advance()
        with scan_progress(2, 1, show=True) as inner:
            assert inner._progress is None
            inner.advance(2)
    with scan_progress(3, 1, show=False) as hidden:
        assert hidden._progress is None

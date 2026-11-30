"""Helpers of the assembly of the result of a scan."""

import logging

import numpy as np
from numpy.typing import ArrayLike
from pint.errors import DimensionalityError
from sbmlsim.units import Quantity

logger = logging.getLogger(__name__)


def warn_failed(
    status: np.ndarray, first: str, block: tuple[int, int] | None, size: int
) -> None:
    """Log how many points of a run of `on_error="flag"` failed, and the first.

    Args:
        status: the variable `status` of the result, 1 for a failed point.
        first: the message of the first failed point.
        block: the first and the end of the block of the run, `None` for the
            whole scan.
        size: the points of the scan.
    """
    failed = int(np.sum(status))
    if not failed:
        return
    points = (
        f"{np.size(status)} points of the scan"
        if block is None
        else f"the points {block[0]}-{block[1]} of the {size} points of the scan"
    )
    logger.warning(
        "%s of %s failed, their values are NaN, see the variable 'status': %s",
        failed,
        points,
        first,
    )


def time_magnitudes(
    times: ArrayLike | Quantity, unit: str | None, owner: str = "The model"
) -> np.ndarray:
    """Get times as numbers in a unit of time.

    Args:
        times: numbers in the unit or a quantity.
        unit: the unit of time of a model or a result; `None`, empty or
            `dimensionless` if it has none.
        owner: what has the unit, for a message.

    Returns:
        The times, one dimensional.

    Raises:
        ValueError: if the times are a quantity and the owner has no unit of
            time, or one the quantity cannot be converted to.
    """
    if not isinstance(times, Quantity):
        return np.asarray(times, dtype=float).ravel()
    if not unit or unit == "dimensionless":
        if times.dimensionless:
            return np.asarray(times.to("dimensionless").magnitude, dtype=float).ravel()
        raise ValueError(
            f"{owner} has no unit of time, give the times as numbers, not in "
            f"'{times.units}'."
        )
    try:
        return np.asarray(times.to(unit).magnitude, dtype=float).ravel()
    except DimensionalityError as err:
        raise ValueError(
            f"The times in '{times.units}' cannot be converted to the unit of "
            f"time '{unit}' of {owner[0].lower()}{owner[1:]}."
        ) from err

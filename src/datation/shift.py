"""
A date expression moved by a fixed duration, as a wrong clock is corrected.

A camera whose clock ran two hours ahead stamped every photo two hours late;
moving each date back by the same duration puts them right. The duration moves
the wall-clock fields of each component — the timezone, when one is written,
stays as it is, as the clock that was wrong was a wall clock.

Only a Gregorian date of granularity ``date`` written at least to the unit the
duration is counted in moves: a duration is a count of seconds, which a season,
a qualifier or another calendar's day would have to be converted to first.

Spec reference: #dating-shift
"""

from dataclasses import replace
from datetime import timedelta

from datation.errors import DatingError
from datation.model import CalendarType, DateComponent, DateDetails, DateGranularity, Era
from datation.moment import Moment

#: The fields a date is written to, coarsest first; the last one written is its precision.
_PRECISIONS = ("year", "month", "day", "hour", "minute", "second")

#: The units a duration is counted in, longest first, with their length in seconds.
_UNITS = (("day", 86_400), ("hour", 3_600), ("minute", 60), ("second", 1))


def shift_date_details(details: DateDetails, seconds: int) -> DateDetails:
    """``details`` with every component moved by ``seconds``, later when positive.

    Every component moves, or none: a single one that cannot refuses the whole
    expression. The fraction of a second a component carries is kept.

    Raises:
        DatingError: ``dating.shift.unsupported`` for a component that is not a
            Gregorian date of granularity ``date`` (another calendar, a
            qualifier, a double year, a season, a relative date…);
            ``dating.shift.too_coarse`` for one written less precisely than the
            duration, a date known to the day moved by hours;
            ``dating.shift.out_of_range`` when the result leaves the years a
            date may hold.
    """
    if seconds == 0:
        return details
    unit = _duration_unit(seconds)
    return replace(details, dates=[_shift_component(component, seconds, unit) for component in details.dates])


def _duration_unit(seconds: int) -> str:
    """The longest unit ``seconds`` is a whole number of."""
    for name, length in _UNITS:
        if seconds % length == 0:
            return name
    raise AssertionError("every whole number of seconds is counted in seconds")


def _contiguous(component: DateComponent) -> bool:
    """Whether the fields written run from the year down, none skipped."""
    written = [getattr(component, name) is not None for name in _PRECISIONS]
    return written == sorted(written, reverse=True)


def _shift_component(component: DateComponent, seconds: int, unit: str) -> DateComponent:
    """One component moved by ``seconds``, its precision and timezone kept."""
    if (
        component.granularity != DateGranularity.DATE
        or component.calendar != CalendarType.GREGORIAN
        or component.qualifier is not None
        or component.new_year_begin is not None
        or component.has_dual_year()
        or component.year is None
        or not _contiguous(component)
    ):
        raise DatingError(
            "dating.shift.unsupported",
            {},
            "only a Gregorian date of granularity 'date', without qualifier or double year, can be shifted",
        )
    written = [name for name in _PRECISIONS if getattr(component, name) is not None]
    precision = written[-1]
    if _PRECISIONS.index(precision) < _PRECISIONS.index(unit):
        raise DatingError(
            "dating.shift.too_coarse",
            {},
            f"a date written to the {precision} cannot be moved by a duration counted in {unit}s",
        )

    year = component.astronomical_years()[0]
    whole = int(component.second or 0)
    fraction = (component.second or 0) - whole
    try:
        moved = Moment(
            year,
            component.month or 1,
            component.day or 1,
            component.hour or 0,
            component.minute or 0,
            whole,
        ) + timedelta(seconds=seconds)
    except ValueError as exc:
        raise DatingError(
            "dating.shift.out_of_range", {}, f"the shifted date leaves the years a date may hold: {exc}"
        ) from exc

    def kept(name: str, value: int | float) -> int | float | None:
        return value if getattr(component, name) is not None else None

    second: int | float = moved.second
    if fraction:
        second = round(moved.second + fraction, 6)
    try:
        return replace(
            component,
            year=str(moved.year if moved.year > 0 else 1 - moved.year),
            era=None if moved.year > 0 else Era.BCE.value,
            month=kept("month", moved.month),
            day=kept("day", moved.day),
            hour=kept("hour", moved.hour),
            minute=kept("minute", moved.minute),
            second=kept("second", second),
        )
    except DatingError as exc:
        raise DatingError("dating.shift.out_of_range", {}, f"the shifted date cannot be written: {exc}") from exc


__all__ = ["shift_date_details"]

"""
A point of the proleptic Gregorian calendar, at any year.

``datetime`` stops at year 1, and the history of a place or an object does not.
``Moment`` is the value the service computes bounds with, and ``epoch_micros``
the integer they are stored as.

Years are **astronomical**: year 0 is 1 BC, year -43 is 44 BC. That is the
numbering ISO 8601, the Julian-day algorithms and the astronomy libraries share;
the historical numbering with an era, which is how a person writes a date, is
the model's concern and stops at the service's door (#dating-fields).

A ``Moment`` is either a wall-clock value (``utc=False``), read in no zone yet,
or an instant in UTC (``utc=True``), the way ``datetime`` is naive or aware. Two
moments of different kinds do not compare.

Spec reference: #dating-bounds
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

#: The furthest year either side of year 0 a moment may hold. Bounds are stored
#: as microseconds since 1970 in a 64-bit integer, which runs out near 292,000
#: years; JavaScript dates, near 271,800. This leaves room under both.
MAX_ABS_YEAR = 100_000

_US_PER_SECOND = 1_000_000
_US_PER_DAY = 86_400 * _US_PER_SECOND

#: Julian day of 1970-01-01T00:00 UTC.
_UNIX_EPOCH_JD = 2_440_587.5

_ISO = re.compile(
    r"^(?P<year>[+-]\d{6}|\d{4})-(?P<month>\d{2})-(?P<day>\d{2})"
    r"(?:[T ](?P<hour>\d{2}):(?P<minute>\d{2})(?::(?P<second>\d{2})(?:\.(?P<fraction>\d{1,6}))?)?)?"
    r"(?P<zone>Z|[+-]\d{2}:?\d{2})?$"
)


def is_leap_year(year: int) -> bool:
    """Whether an astronomical year is a leap year of the proleptic Gregorian calendar."""
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def days_in_month(year: int, month: int) -> int:
    """Length of a month of the proleptic Gregorian calendar, at any year."""
    if month == 2:
        return 29 if is_leap_year(year) else 28
    return 30 if month in (4, 6, 9, 11) else 31


def days_from_civil(year: int, month: int, day: int) -> int:
    """Days from 1970-01-01 to a proleptic Gregorian date (H. Hinnant's algorithm).

    Exact for every integer year: the 400-year cycle is taken with floor
    division, which Python applies the same way either side of zero.
    """
    y = year - (1 if month <= 2 else 0)
    era = y // 400
    yoe = y - era * 400
    doy = (153 * (month + (-3 if month > 2 else 9)) + 2) // 5 + day - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146_097 + doe - 719_468


def civil_from_days(days: int) -> tuple[int, int, int]:
    """Proleptic Gregorian date of a day count from 1970-01-01."""
    z = days + 719_468
    era = z // 146_097
    doe = z - era * 146_097
    yoe = (doe - doe // 1460 + doe // 36_524 - doe // 146_096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    day = doy - (153 * mp + 2) // 5 + 1
    month = mp + (3 if mp < 10 else -9)
    return yoe + era * 400 + (1 if month <= 2 else 0), month, day


@dataclass(frozen=True)
class Moment:
    """A proleptic Gregorian date and time, to the microsecond, at any year."""

    year: int
    month: int
    day: int
    hour: int = 0
    minute: int = 0
    second: int = 0
    microsecond: int = 0
    utc: bool = False

    def __post_init__(self) -> None:
        if not -MAX_ABS_YEAR <= self.year <= MAX_ABS_YEAR:
            raise ValueError(f"year {self.year} is outside ±{MAX_ABS_YEAR}")
        if not 1 <= self.month <= 12:
            raise ValueError(f"month {self.month} is out of range")
        if not 1 <= self.day <= days_in_month(self.year, self.month):
            raise ValueError(f"day {self.day} is out of range for {self.year}-{self.month:02d}")
        if not 0 <= self.hour <= 23 or not 0 <= self.minute <= 59 or not 0 <= self.second <= 59:
            raise ValueError(f"time {self.hour}:{self.minute}:{self.second} is out of range")
        if not 0 <= self.microsecond < _US_PER_SECOND:
            raise ValueError(f"microsecond {self.microsecond} is out of range")

    # ── Arithmetic ────────────────────────────────────────────────────

    @property
    def _ticks(self) -> int:
        """Microseconds from 1970-01-01T00:00 of the same kind (wall-clock or UTC)."""
        seconds = self.hour * 3600 + self.minute * 60 + self.second
        return (
            days_from_civil(self.year, self.month, self.day) * _US_PER_DAY + seconds * _US_PER_SECOND + self.microsecond
        )

    @classmethod
    def _from_ticks(cls, ticks: int, *, utc: bool) -> Moment:
        days, rest = divmod(ticks, _US_PER_DAY)
        seconds, micro = divmod(rest, _US_PER_SECOND)
        year, month, day = civil_from_days(days)
        return cls(year, month, day, seconds // 3600, seconds % 3600 // 60, seconds % 60, micro, utc)

    def replace(self, **changes: Any) -> Moment:
        """A copy with some fields changed, as ``datetime.replace``."""
        return replace(self, **changes)

    def __add__(self, other: timedelta) -> Moment:
        if not isinstance(other, timedelta):
            return NotImplemented
        return Moment._from_ticks(self._ticks + _micros(other), utc=self.utc)

    __radd__ = __add__

    def __sub__(self, other: timedelta | Moment) -> Any:
        if isinstance(other, timedelta):
            return Moment._from_ticks(self._ticks - _micros(other), utc=self.utc)
        if isinstance(other, Moment):
            self._check_kind(other)
            return timedelta(microseconds=self._ticks - other._ticks)
        return NotImplemented

    # ── Ordering ──────────────────────────────────────────────────────

    def _check_kind(self, other: Moment) -> None:
        if self.utc != other.utc:
            raise TypeError("cannot compare a wall-clock moment with a UTC one")

    def __lt__(self, other: Moment) -> bool:
        if not isinstance(other, Moment):
            return NotImplemented
        self._check_kind(other)
        return self._ticks < other._ticks

    def __le__(self, other: Moment) -> bool:
        if not isinstance(other, Moment):
            return NotImplemented
        self._check_kind(other)
        return self._ticks <= other._ticks

    def __gt__(self, other: Moment) -> bool:
        if not isinstance(other, Moment):
            return NotImplemented
        self._check_kind(other)
        return self._ticks > other._ticks

    def __ge__(self, other: Moment) -> bool:
        if not isinstance(other, Moment):
            return NotImplemented
        self._check_kind(other)
        return self._ticks >= other._ticks

    # ── Conversions ───────────────────────────────────────────────────

    def as_utc(self, offset: timedelta) -> Moment:
        """The UTC instant of this wall-clock value read at ``offset`` from UTC."""
        if self.utc:
            return self
        return Moment._from_ticks(self._ticks - _micros(offset), utc=True)

    def epoch_micros(self) -> int:
        """Microseconds since 1970-01-01T00:00 UTC: how a bound is stored."""
        if not self.utc:
            raise ValueError("a wall-clock moment has no position in time until it is read in a zone")
        return self._ticks

    @classmethod
    def from_epoch_micros(cls, micros: int) -> Moment:
        """The UTC moment a stored bound stands for."""
        return cls._from_ticks(micros, utc=True)

    @classmethod
    def from_datetime(cls, value: datetime) -> Moment:
        """A naive ``datetime`` as a wall-clock moment; an aware one as its UTC instant."""
        if value.tzinfo is not None:
            value = value.astimezone(UTC)
        return cls(
            value.year,
            value.month,
            value.day,
            value.hour,
            value.minute,
            value.second,
            value.microsecond,
            utc=value.tzinfo is not None,
        )

    def to_datetime(self) -> datetime:
        """This moment as a ``datetime``, which holds years 1 to 9999 only."""
        return datetime(
            self.year,
            self.month,
            self.day,
            self.hour,
            self.minute,
            self.second,
            self.microsecond,
            tzinfo=UTC if self.utc else None,
        )

    @classmethod
    def from_julian_day(cls, jd: float, *, utc: bool = True) -> Moment:
        """The moment of a Julian day, to the microsecond float arithmetic allows."""
        return cls._from_ticks(round((jd - _UNIX_EPOCH_JD) * _US_PER_DAY), utc=utc)

    def julian_day(self) -> float:
        """The Julian day of this moment, fractional."""
        return self._ticks / _US_PER_DAY + _UNIX_EPOCH_JD

    # ── ISO 8601 ──────────────────────────────────────────────────────

    def isoformat(self) -> str:
        """ISO 8601, in the expanded ``±YYYYYY`` form outside years 0 to 9999.

        The expanded form is the one ECMAScript reads, so a browser parses every
        bound the API sends. A UTC moment carries ``+00:00``.
        """
        if 0 <= self.year <= 9999:
            year = f"{self.year:04d}"
        else:
            year = f"{'+' if self.year > 0 else '-'}{abs(self.year):06d}"
        text = f"{year}-{self.month:02d}-{self.day:02d}T{self.hour:02d}:{self.minute:02d}:{self.second:02d}"
        if self.microsecond:
            text += f".{self.microsecond:06d}"
        return text + ("+00:00" if self.utc else "")

    @classmethod
    def parse_instant(cls, text: str) -> Moment:
        """Read an ISO 8601 date or date-time as a UTC instant.

        The expanded year form is accepted; an offset is applied; a value with
        none is read as UTC, the zone every stored bound is in.

        Raises:
            ValueError: the text is not such a value.
        """
        match = _ISO.match(text.strip())
        if match is None:
            raise ValueError(f"{text!r} is not an ISO 8601 date-time")
        raw_year = match["year"]
        if raw_year == "-000000":
            raise ValueError("year -000000 is not a valid expanded year")
        fraction = (match["fraction"] or "").ljust(6, "0")
        moment = cls(
            int(raw_year),
            int(match["month"]),
            int(match["day"]),
            int(match["hour"] or 0),
            int(match["minute"] or 0),
            int(match["second"] or 0),
            int(fraction or 0),
        )
        return moment.as_utc(_offset(match["zone"]))


def _micros(delta: timedelta) -> int:
    return (delta.days * 86_400 + delta.seconds) * _US_PER_SECOND + delta.microseconds


def _offset(zone: str | None) -> timedelta:
    if zone is None or zone == "Z":
        return timedelta(0)
    sign = -1 if zone[0] == "-" else 1
    digits = zone[1:].replace(":", "")
    return sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))


def format_instant(micros: int | None) -> str | None:
    """The ISO 8601 text of a stored bound, or ``None``."""
    return None if micros is None else Moment.from_epoch_micros(micros).isoformat()


def parse_instant_micros(text: str) -> int:
    """The stored form of an ISO 8601 instant, as an API caller supplies it."""
    return Moment.parse_instant(text).epoch_micros()


__all__ = [
    "MAX_ABS_YEAR",
    "Moment",
    "civil_from_days",
    "days_from_civil",
    "days_in_month",
    "format_instant",
    "is_leap_year",
    "parse_instant_micros",
]

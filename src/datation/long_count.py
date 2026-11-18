"""
The Maya long count.

A long count is a count of days from a fixed creation date, written in five
places — baktun, katun, tun, uinal, kin — each a count of the units of the next
place up: 20 kins make a uinal, 18 uinals a tun (360 days), 20 tuns a katun,
20 katuns a baktun (144,000 days). 13.0.0.0.0 fell on 21 December 2012.

A count may stop before the kin: ``9.12.11`` names a tun, the 360 days from
9.12.11.0.0 to 9.12.11.17.19. Its precision is the last place written.

Which day 0.0.0.0.0 was is a scholarly correlation, given as the Julian Day
Number of that day. The Goodman-Martinez-Thompson correlation, 584283, is the
default (11 August 3114 BC, proleptic Gregorian); 584285 is the other one in
use. Every conversion takes the correlation as a parameter.

The two cycles that run alongside the long count are given for any day: the
260-day Tzolk'in and the 365-day Haab'. Day 0.0.0.0.0 was 4 Ajaw 8 Kumk'u.

The module depends on nothing but the proleptic Gregorian arithmetic of
``Moment``.

Spec reference: #dating-fields
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from datation.errors import DatingError
from datation.moment import Moment, civil_from_days, days_from_civil

#: The places, most significant first.
PLACES: tuple[str, ...] = ("baktun", "katun", "tun", "uinal", "kin")

#: Days in one unit of each place.
UNIT_DAYS: tuple[int, ...] = (144_000, 7_200, 360, 20, 1)

#: Highest value of each place: a uinal counts 18 to the tun, the others 20.
PLACE_MAX: tuple[int, ...] = (19, 19, 19, 17, 19)

#: Julian Day Number of 0.0.0.0.0 in the Goodman-Martinez-Thompson correlation.
GMT_CORRELATION = 584_283

#: Julian Day Number of 1 January 1970, the origin of ``days_from_civil``.
_JDN_UNIX_EPOCH = 2_440_588

TZOLKIN_NAMES: tuple[str, ...] = (
    "Imix",
    "Ik'",
    "Ak'b'al",
    "K'an",
    "Chikchan",
    "Kimi",
    "Manik'",
    "Lamat",
    "Muluk",
    "Ok",
    "Chuwen",
    "Eb'",
    "B'en",
    "Ix",
    "Men",
    "K'ib'",
    "Kab'an",
    "Etz'nab'",
    "Kawak",
    "Ajaw",
)

HAAB_MONTHS: tuple[str, ...] = (
    "Pop",
    "Wo'",
    "Sip",
    "Sotz'",
    "Sek",
    "Xul",
    "Yaxk'in",
    "Mol",
    "Ch'en",
    "Yax",
    "Sak'",
    "Keh",
    "Mak",
    "K'ank'in",
    "Muwan",
    "Pax",
    "K'ayab",
    "Kumk'u",
    "Wayeb'",
)

#: Day 0.0.0.0.0 in the two cycles: 4 Ajaw (number 4, name index 19) and
#: 8 Kumk'u (day 348 of the Haab').
_TZOLKIN_EPOCH_NUMBER = 4
_TZOLKIN_EPOCH_NAME = 19
_HAAB_EPOCH_DAY = 17 * 20 + 8

_FORM = re.compile(r"^\d{1,2}(\.\d{1,2})*$")


@dataclass(frozen=True)
class LongCount:
    """A long count of one to five places, the leading ones of B.K.T.U.K."""

    places: tuple[int, ...]

    def __post_init__(self) -> None:
        if not 1 <= len(self.places) <= len(PLACES):
            raise _invalid(self._text())
        for value, highest in zip(self.places, PLACE_MAX, strict=False):
            if not 0 <= value <= highest:
                raise _invalid(self._text())

    @classmethod
    def parse(cls, text: str) -> LongCount:
        """Read a dotted count such as ``"13.0.8.3.2"`` or ``"9.12"``.

        Raises:
            DatingError: ``dating.long_count.invalid`` — not one to five dotted
                numbers, or a place outside its range (a uinal runs 0-17, the
                others 0-19).
        """
        stripped = text.strip()
        if not _FORM.match(stripped):
            raise _invalid(text)
        return cls(tuple(int(part) for part in stripped.split(".")))

    @classmethod
    def from_moment(cls, moment: Moment, correlation: int = GMT_CORRELATION) -> LongCount:
        """The full count of the day ``moment`` falls on.

        Raises:
            DatingError: ``dating.long_count.invalid`` — the day precedes
                0.0.0.0.0 or follows 19.19.19.17.19.
        """
        days = days_from_civil(moment.year, moment.month, moment.day) + _JDN_UNIX_EPOCH - correlation
        if not 0 <= days < 20 * UNIT_DAYS[0]:
            raise _invalid(f"{moment.year}-{moment.month:02d}-{moment.day:02d}")
        places = []
        for unit in UNIT_DAYS:
            places.append(days // unit)
            days %= unit
        return cls(tuple(places))

    @property
    def precision(self) -> str:
        """The last place written: ``"baktun"`` to ``"kin"``."""
        return PLACES[len(self.places) - 1]

    @property
    def is_complete(self) -> bool:
        """Whether the count names a single day."""
        return len(self.places) == len(PLACES)

    def first_day(self) -> int:
        """Days from 0.0.0.0.0 to the first day the count covers."""
        return sum(value * unit for value, unit in zip(self.places, UNIT_DAYS, strict=False))

    def length_in_days(self) -> int:
        """Days the count covers: one unit of its last place."""
        return UNIT_DAYS[len(self.places) - 1]

    def bounds(self, correlation: int = GMT_CORRELATION) -> tuple[Moment, Moment]:
        """First and last second of the span the count covers, proleptic Gregorian."""
        first = self.first_day()
        last = first + self.length_in_days() - 1
        start = Moment(*_civil_from_count(first, correlation))
        end = Moment(*_civil_from_count(last, correlation), 23, 59, 59)
        return start, end

    def tzolkin(self) -> tuple[int, str]:
        """The Tzolk'in of the count's first day: its number (1-13) and day name."""
        days = self.first_day()
        number = (_TZOLKIN_EPOCH_NUMBER - 1 + days) % 13 + 1
        return number, TZOLKIN_NAMES[(_TZOLKIN_EPOCH_NAME + days) % 20]

    def haab(self) -> tuple[int, str]:
        """The Haab' of the count's first day: its day (0-19, 0-4 in Wayeb') and month."""
        day_of_year = (_HAAB_EPOCH_DAY + self.first_day()) % 365
        return day_of_year % 20, HAAB_MONTHS[day_of_year // 20]

    def __str__(self) -> str:
        return self._text()

    def _text(self) -> str:
        return ".".join(str(value) for value in self.places)


def _civil_from_count(days: int, correlation: int) -> tuple[int, int, int]:
    return civil_from_days(days + correlation - _JDN_UNIX_EPOCH)


def _invalid(value: str) -> DatingError:
    return DatingError(
        "dating.long_count.invalid",
        {"value": value},
        f"{value!r} is not a Maya long count: one to five dotted places, "
        "baktun.katun.tun.uinal.kin, a uinal 0-17 and the others 0-19",
    )

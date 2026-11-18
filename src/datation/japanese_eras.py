"""
The eras of the Japanese calendar.

A Japanese year is counted from the start of an era (nengō): Shōwa 20 is 1945.
The calendar is otherwise the Gregorian one — ICU builds it that way — so an era
is all a date needs besides its fields: where it starts, and where the next one
does. ICU holds the table, from Taika (645) to the current era; this module
reads it once.

An era is addressed by a stable code: its romanized name and the Gregorian
year it began, ``showa_1926``. The name alone is not unique across thirteen
centuries, and ICU's index is not readable in a stored expression or an export.

Before 1873 Japan reckoned in a lunisolar calendar, whose months are not the
Gregorian ones ICU applies: the era tables for those centuries carry the
lunisolar dates as if they were Gregorian. A date of that period is therefore
right to the year at best, which is all the service accepts there.

Spec reference: #dating-fields, #dating-bounds
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import timedelta
from functools import cache, lru_cache

from datation.moment import Moment

#: ICU's earliest date, in seconds (PyICU's unit), which makes a Gregorian-based
#: calendar proleptic when set as its change date.
_ICU_PROLEPTIC_SECONDS = -8.64e12

_SECONDS_PER_DAY = 86_400
_ONE_SECOND = timedelta(seconds=1)

#: The first day of the Gregorian calendar in Japan, which took effect on what
#: had been Meiji 5, 12th month, 3rd day.
GREGORIAN_ADOPTION = Moment(1873, 1, 1)


@dataclass(frozen=True)
class JapaneseEra:
    """One era: its code, its English name, the day it began and its last day."""

    index: int
    code: str
    name: str
    start: Moment
    end: Moment | None  # last second of the era; None for the current one

    def year_one(self) -> int:
        """The Gregorian year holding the era's first day, its year 1."""
        return self.start.year


def _slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name)
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")


def _bare_name(formatted: str) -> str:
    """ICU writes the oldest eras with their span, "Taika (645–650)"."""
    return formatted.split(" (")[0].strip()


def _icu_calendar(locale: str):
    import icu

    cal = icu.Calendar.createInstance(icu.Locale(f"{locale}@calendar=japanese"))
    cal.setGregorianChange(_ICU_PROLEPTIC_SECONDS)
    return cal


@lru_cache(maxsize=1)
def japanese_eras() -> tuple[JapaneseEra, ...]:
    """Every era ICU knows, in order; empty when PyICU is absent."""
    try:
        import icu
    except ImportError:
        return ()

    cal = _icu_calendar("en")
    greg = icu.GregorianCalendar(icu.Locale("en"))
    greg.setGregorianChange(_ICU_PROLEPTIC_SECONDS)
    fmt = icu.SimpleDateFormat("GGGG", icu.Locale("en@calendar=japanese"))
    count = cal.getMaximum(icu.Calendar.ERA) + 1

    def era_at(seconds: float) -> int:
        cal.setTime(seconds)
        return cal.get(icu.Calendar.ERA)

    starts: list[tuple[Moment, str]] = []
    for index in range(count):
        # Year 1 of an era is the Gregorian year it began in; its first day is
        # the first one of that year the calendar places in the era.
        cal.clear()
        cal.set(icu.Calendar.ERA, index)
        cal.set(icu.Calendar.YEAR, 1)
        cal.set(icu.Calendar.MONTH, 0)
        cal.set(icu.Calendar.DATE, 1)
        january = cal.getTime()
        low, high = 0, 366
        while low < high:
            middle = (low + high) // 2
            if era_at(january + middle * _SECONDS_PER_DAY) >= index:
                high = middle
            else:
                low = middle + 1
        first = january + low * _SECONDS_PER_DAY
        greg.setTime(first)
        cal.setTime(first)
        start = Moment(greg.get(19), greg.get(icu.Calendar.MONTH) + 1, greg.get(icu.Calendar.DATE))
        starts.append((start, _bare_name(fmt.format(cal))))

    eras: list[JapaneseEra] = []
    for index, (start, name) in enumerate(starts):
        following = starts[index + 1][0] if index + 1 < len(starts) else None
        end = None if following is None else following.replace(hour=0) - _ONE_SECOND
        eras.append(JapaneseEra(index, f"{_slug(name)}_{start.year}", name, start, end))
    return tuple(eras)


@cache
def _by_code() -> dict[str, JapaneseEra]:
    return {era.code: era for era in japanese_eras()}


def japanese_era(code: str) -> JapaneseEra | None:
    """The era a code names, or None."""
    return _by_code().get(code)


def japanese_era_label(era: JapaneseEra, lang: str) -> str:
    """The era's name in a language, as ICU writes it (昭和, Shōwa)."""
    try:
        import icu
    except ImportError:
        return era.name
    cal = _icu_calendar(lang)
    cal.clear()
    cal.set(icu.Calendar.ERA, era.index)
    cal.set(icu.Calendar.YEAR, 1)
    cal.set(icu.Calendar.MONTH, era.start.month - 1)
    cal.set(icu.Calendar.DATE, era.start.day)
    return _bare_name(icu.SimpleDateFormat("GGGG", icu.Locale(f"{lang}@calendar=japanese")).format(cal))


__all__ = ["GREGORIAN_ADOPTION", "JapaneseEra", "japanese_era", "japanese_era_label", "japanese_eras"]

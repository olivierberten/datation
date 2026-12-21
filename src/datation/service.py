"""
Resolution of date expressions into bounds, and the calendar conversions behind it.

Covers every granularity, season system, calendar and holiday of the format
(specification: #dating-system).
"""

import logging
import math
from dataclasses import replace
from datetime import datetime, timedelta
from functools import cache
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dateutil.easter import EASTER_ORTHODOX, EASTER_WESTERN, easter

from datation.errors import UNRESOLVABLE, DatingError
from datation.japanese_eras import GREGORIAN_ADOPTION, japanese_era
from datation.model import (
    CalendarType,
    DateComponent,
    DateDetails,
    DateGranularity,
    DateQualifier,
    DateRelation,
    DateRelationship,
    Era,
    Hemisphere,
    OffsetDirection,
    SeasonSystem,
)
from datation.moment import Moment, civil_from_days, days_from_civil, days_in_month
from datation.seasons import (
    CHINESE_24_ORDER,
    CHINESE_24_TERMS,
    CROSS_YEAR_SEASONS,
    INDIAN_6,
    KAKADU_6,
    OJIBWE_6,
    SAMI_8,
    TROPICAL_2,
    TROPICAL_3,
)

logger = logging.getLogger(__name__)


# ── Calendar conversion ───────────────────────────────────────────────────
#
# EXTENSION GUIDE — Adding a new calendar:
#
# 1. Add the calendar code to ``CalendarType`` in ``model.py``.
#    The field is a free string in the stored form, so nothing stored changes.
#
# 2. Add a conversion branch below. Four strategies are available:
#
#    a) **convertdate** (preferred for well-supported calendars):
#       Add an ``if cal == CalendarType.MY_CAL`` block in ``_convertdate_to_gregorian``.
#       convertdate provides: julian, hebrew, islamic, persian, french_republican,
#       coptic, mayan. Hebrew and Islamic are left to ICU (see c); the Maya long
#       count is read and converted by ``long_count.py``.
#       pip install convertdate
#
#    b) **lunar-python** (Chinese lunar calendar):
#       Handles CalendarType.CHINESE with full cultural metadata (Gan-Zhi,
#       zodiac, festivals, leap months). Priority over PyICU for Chinese.
#       pip install lunar-python
#
#    c) **PyICU** (preferred for calendars with complex rules or localized formatting):
#       Add the ICU calendar name to ``_ICU_CALENDAR_NAMES``.
#       ICU provides: buddhist, chinese (fallback), coptic, dangi, ethiopic,
#       hebrew, indian, islamic, japanese, persian, and more.
#       pip install PyICU  (requires libicu-dev system package)
#
#    d) **Custom function** for calendars with no library support:
#       Add an ``if cal == CalendarType.MY_CAL`` block in ``_convert_to_gregorian``
#       before the library fallbacks.
#
# 3. The conversion is used automatically by ``DateService._resolve_non_gregorian``
#    whenever a ``DateComponent`` has a non-Gregorian ``calendar`` field.
#
# Resolution order: convertdate → lunar-python → PyICU → Buddhist offset fallback.
#
# Note on the Buddhist calendar:
#   The Buddhist (BE) calendar is handled by PyICU (``calendar=buddhist``),
#   which implements the Thai Solar Calendar (Gregorian months, BE year).
#   If PyICU is absent, a simple year offset (year − 543) is used as a
#   last resort. This offset assumes January 1 new year (Thai convention
#   since 1941). It does NOT handle traditional Buddhist lunar months or
#   the April new year used before 1941 in Thailand and still used in
#   some religious contexts.
#
# Note on the Khmer Buddhist calendar:
#   No Python library currently provides Khmer Buddhist ↔ Gregorian day-level
#   conversion. The standard Buddhist era offset (year − 543) applies, but the
#   traditional Khmer lunar months (Chaul Chet, Pisak, etc.) lack an open-source
#   converter. PyICU provides Khmer *localized formatting* of Buddhist-era dates
#   via locale ``km@calendar=buddhist``, but this uses Gregorian months in Khmer
#   script, not traditional Khmer lunar months. A dedicated ``khmer-calendar``
#   library would be needed; if one becomes available, add it as strategy (d) above.


# Map CalendarType → ICU calendar keyword (for calendars handled via PyICU).
# Chinese is kept here as fallback if lunar-python is not installed.
#: Relations that leave the begin open: the date lies before, or up to, the
#: one written.
_OPEN_BEGIN = frozenset({DateRelation.BEFORE, DateRelation.TO})
#: Relations that leave the end open: the date lies after, or from, the one
#: written.
_OPEN_END = frozenset({DateRelation.AFTER, DateRelation.FROM})
#: The step bounds are counted in: an end is the last second of its period.
_ONE_SECOND = timedelta(seconds=1)

_ICU_CALENDAR_NAMES: dict[CalendarType, str] = {
    CalendarType.BUDDHIST: "buddhist",
    CalendarType.INDIAN: "indian",
    CalendarType.JAPANESE: "japanese",
    CalendarType.DANGI: "dangi",
    CalendarType.COPTIC: "coptic",
    CalendarType.CHINESE: "chinese",
    # Converted by convertdate first; ICU is its fallback.
    CalendarType.PERSIAN: "persian",
    # ICU is the only converter for the following: their months are listed with
    # ICU, so converting them elsewhere would number the months differently.
    CalendarType.HEBREW: "hebrew",
    CalendarType.ISLAMIC_CIVIL: "islamic-civil",
    CalendarType.ISLAMIC_UMALQURA: "islamic-umalqura",
    CalendarType.ISLAMIC_ASTRONOMICAL: "islamic",
    CalendarType.ISLAMIC_TBLA: "islamic-tbla",
    CalendarType.ISLAMIC_RGSA: "islamic-rgsa",
    CalendarType.ETHIOPIAN: "ethiopic",
}

#: ICU's lunisolar calendars expose their year count as the extended year;
#: their ``YEAR`` field is only a place in the current sixty-year cycle. A date
#: is written here with the Gregorian year the lunar year begins in, as Korean
#: and Chinese usage does, so the extended year is that year plus the offset
#: :func:`_icu_year_offset` reads from ICU.
_ICU_LUNISOLAR: frozenset[CalendarType] = frozenset({CalendarType.DANGI, CalendarType.CHINESE})

#: ICU field numbers used for the lunisolar calendars, absent from PyICU's
#: ``Calendar`` attributes: UCAL_EXTENDED_YEAR and UCAL_IS_LEAP_MONTH.
_ICU_EXTENDED_YEAR = 19
_ICU_IS_LEAP_MONTH = 22


@cache
def _icu_year_offset(icu_name: str) -> int:
    """How far ICU's extended year of a lunisolar calendar runs ahead of the Gregorian year its lunar year begins in.

    ICU long counted it from the calendar's own epoch — 2333 BC for the Korean
    calendar, 2637 BC for the Chinese one —, and newer releases count the
    Gregorian year itself. The offset is read from the ICU in use, on a date
    well inside the lunar year begun in 2000, rather than assumed.
    """
    import icu

    gregorian = icu.GregorianCalendar(icu.Locale("en"))
    gregorian.clear()
    gregorian.set(2000, 6, 1)  # 1 July 2000
    lunisolar = icu.Calendar.createInstance(icu.Locale(f"en@calendar={icu_name}"))
    lunisolar.setTime(gregorian.getTime())
    return lunisolar.get(_ICU_EXTENDED_YEAR) - 2000


#: ICU's earliest date, in milliseconds. Set as a Gregorian calendar's change
#: date, it makes the calendar proleptic: ICU otherwise switches to the Julian
#: calendar before 15 October 1582, and the dates this service computes are
#: proleptic Gregorian throughout.
_ICU_PROLEPTIC = -8.64e15


def _convert_to_gregorian(
    cal: CalendarType,
    year: int,
    month: int | None = None,
    day: int | None = None,
) -> tuple[int, int, int]:
    """Convert a non-Gregorian date to Gregorian (year, month, day).

    Resolution order:
    1. ``convertdate`` for julian, persian, french_republican and coptic.
    2. ``lunar-python`` for the Chinese calendar.
    3. ``PyICU`` for every calendar in ``_ICU_CALENDAR_NAMES`` that the two
       above did not convert: the only converter for hebrew, ethiopian and the
       Islamic variants (the library their months are listed with), and the
       Chinese fallback when lunar-python is absent.
    4. Buddhist year offset (year - 543) as last resort if PyICU absent.
       This assumes Thai Solar Calendar (January 1 new year) and does not
       handle traditional Buddhist lunar months.

    All imports are lazy so the application starts without optional packages.

    Args:
        cal: Calendar type.
        year: Year in the source calendar.
        month: Month in the source calendar (defaults to 1).
        day: Day in the source calendar (defaults to 1).

    Returns:
        Tuple of (gregorian_year, gregorian_month, gregorian_day).

    Raises:
        ValueError: If the calendar type is not supported or conversion fails.
    """
    m = month or 1
    d = day or 1

    if cal == CalendarType.GREGORIAN:
        return (year, m, d)

    # ── convertdate (preferred for supported calendars) ──
    result = _convertdate_to_gregorian(cal, year, m, d)
    if result is not None:
        return result

    # ── lunar-python (Chinese lunar calendar) ──
    result = _lunar_python_to_gregorian(cal, year, m, d)
    if result is not None:
        return result

    # ── PyICU fallback ──
    result = _icu_to_gregorian(cal, year, m, d)
    if result is not None:
        return result

    # ── Buddhist year offset (last resort if PyICU absent) ──
    if cal == CalendarType.BUDDHIST:
        logger.warning(
            "Using simple BE offset (year - 543) for Buddhist calendar. "
            "This assumes Thai Solar Calendar (January 1 new year). "
            "For traditional Buddhist lunar months, install PyICU."
        )
        return (year - 543, m, d)

    raise DatingError(
        "dating.conversion.failed",
        {"calendar": cal.value, "date": f"{year}/{m}/{d}"},
        # Reached only when the library this calendar needs is absent: every
        # member of CalendarType has a converter (test_every_calendar_converts).
        f"No available converter handles calendar '{cal.value}': it needs convertdate, "
        f"lunar-python or PyICU, depending on the calendar, and none of those present could convert it.",
    )


def _convertdate_to_gregorian(
    cal: CalendarType,
    year: int,
    month: int,
    day: int,
) -> tuple[int, int, int] | None:
    """Try converting via convertdate. Returns None if calendar not handled or not installed."""
    try:
        if cal == CalendarType.JULIAN:
            from convertdate import julian

            return julian.to_gregorian(year, month, day)

        if cal == CalendarType.PERSIAN:
            from convertdate import persian

            return persian.to_gregorian(year, month, day)

        if cal == CalendarType.FRENCH_REPUBLICAN:
            from convertdate import french_republican

            return french_republican.to_gregorian(year, month, day)

        # Coptic only. Ethiopian used to share this branch and was converted
        # as Coptic — the Era of Martyrs (AD 284) against Amete Mihret (AD 8),
        # which put every Ethiopian date 276 years late. It goes to ICU now.
        if cal == CalendarType.COPTIC:
            from convertdate import coptic

            return coptic.to_gregorian(year, month, day)

    except ImportError:
        return None  # Fall through to ICU
    except Exception as exc:
        raise DatingError(
            "dating.conversion.failed",
            {"calendar": cal.value, "date": f"{year}/{month}/{day}"},
            f"convertdate failed for {cal} {year}/{month}/{day}: {exc}",
        ) from exc

    return None  # Calendar not handled by convertdate


def _lunar_python_to_gregorian(
    cal: CalendarType,
    year: int,
    month: int,
    day: int,
) -> tuple[int, int, int] | None:
    """Convert Chinese lunar date to Gregorian via lunar-python.

    Only handles CalendarType.CHINESE. Returns None for other calendars
    or if lunar-python is not installed.

    Negative month values indicate a leap month (e.g. month=-4 is the
    leap 4th month).
    """
    if cal != CalendarType.CHINESE:
        return None

    try:
        from lunar_python import Lunar
    except ImportError:
        return None  # Fall through to ICU

    try:
        lunar = Lunar.fromYmd(year, month, day)
        solar = lunar.getSolar()
        return (solar.getYear(), solar.getMonth(), solar.getDay())
    except Exception as exc:
        raise DatingError(
            "dating.conversion.failed",
            {"calendar": cal.value, "date": f"{year}/{month}/{day}"},
            f"lunar-python failed for Chinese {year}/{month}/{day}: {exc}",
        ) from exc


def _icu_to_gregorian(
    cal: CalendarType,
    year: int,
    month: int,
    day: int,
) -> tuple[int, int, int] | None:
    """Convert via PyICU. Returns None if ICU is not installed or calendar unknown.

    ICU months are 0-indexed internally. This function accepts 1-indexed months
    (matching the convention used everywhere else in this module).
    """
    icu_name = _ICU_CALENDAR_NAMES.get(cal)
    if icu_name is None:
        return None

    try:
        import icu
    except ImportError:
        return None  # Fall through to next strategy or final fallback

    try:
        loc = icu.Locale(f"en@calendar={icu_name}")
        source_cal = icu.Calendar.createInstance(loc)
        # The calendars ICU builds on the Gregorian one (Buddhist, Japanese)
        # keep its Julian switch too; their months are Gregorian months.
        if isinstance(source_cal, icu.GregorianCalendar):
            source_cal.setGregorianChange(_ICU_PROLEPTIC)
        offset = _icu_year_offset(icu_name) if cal in _ICU_LUNISOLAR else None
        if offset is None:
            source_cal.set(year, month - 1, day)  # ICU months are 0-indexed
        else:
            # A lunisolar year is addressed by its extended year, and a leap
            # month by its flag: a negative month number is the leap month of
            # that number, as lunar-python numbers them.
            source_cal.clear()
            source_cal.set(_ICU_EXTENDED_YEAR, year + offset)
            source_cal.set(icu.Calendar.MONTH, abs(month) - 1)
            source_cal.set(_ICU_IS_LEAP_MONTH, 1 if month < 0 else 0)
            source_cal.set(icu.Calendar.DATE, day)

        greg_cal = icu.GregorianCalendar(icu.Locale("en"))
        greg_cal.setGregorianChange(_ICU_PROLEPTIC)
        greg_cal.setTime(source_cal.getTime())

        # The extended year is astronomical (0 is 1 BC); YEAR restarts at 1
        # in each era.
        return (
            greg_cal.get(_ICU_EXTENDED_YEAR),
            greg_cal.get(icu.Calendar.MONTH) + 1,  # Back to 1-indexed
            greg_cal.get(icu.Calendar.DATE),
        )
    except Exception as exc:
        raise DatingError(
            "dating.conversion.failed",
            {"calendar": cal.value, "date": f"{year}/{month}/{day}"},
            f"ICU conversion failed for {cal} {year}/{month}/{day}: {exc}",
        ) from exc


def format_date_localized(
    year: int,
    month: int,
    day: int,
    calendar_type: str,
    locale: str,
    pattern: str = "d MMMM yyyy",
) -> str | None:
    """Format a date using ICU localized formatting.

    Useful for displaying dates with proper month names in their native script.
    Examples:
        format_date_localized(1445, 9, 10, "islamic", "ar") → "١٠ رمضان ١٤٤٥"
        format_date_localized(2567, 3, 20, "buddhist", "km") → "20 មីនា 2567"
        format_date_localized(1403, 1, 1, "persian", "fa") → "۱ فروردین ۱۴۰۳"

    Args:
        year: Year in the target calendar.
        month: Month in the target calendar (1-indexed).
        day: Day in the target calendar.
        calendar_type: ICU calendar keyword (e.g. "islamic", "buddhist", "persian").
        locale: ICU locale code (e.g. "ar", "km", "fa", "he", "th").
        pattern: ICU SimpleDateFormat pattern (default: "d MMMM yyyy").

    Returns:
        Formatted date string, or None if PyICU is not installed.
    """
    try:
        import icu
    except ImportError:
        logger.info("PyICU not available for localized date formatting")
        return None

    try:
        loc = icu.Locale(f"{locale}@calendar={calendar_type}")
        cal = icu.Calendar.createInstance(loc)
        cal.set(year, month - 1, day)
        fmt = icu.SimpleDateFormat(pattern, loc)
        return fmt.format(cal)
    except Exception as exc:
        logger.warning("ICU formatting failed: %s", exc)
        return None


# ── Holiday calculation ───────────────────────────────────────────────────
#
# EXTENSION GUIDE — Adding a new holiday:
#
# Add an ``if holiday == "my_holiday"`` block in ``_calculate_holiday_range``.
# The function receives the year in the relevant calendar system (Gregorian
# for Christmas/Easter, Hijri for Ramadan, Hebrew for Passover, etc.).
# Return a (start_datetime, end_datetime) tuple.
#
# Supported libraries:
# - ``dateutil`` for Easter (Western + Orthodox)
# - ``convertdate`` for Jewish holidays (Passover, Rosh Hashanah, etc.) and Islamic (Ramadan, Eid)
# - ``uposatha`` for Theravada Buddhist observances (Vesak, Asalha Puja)
# - ``lunar-python`` for Chinese lunar festivals (9 festivals)

# ── Easter-offset table ──────────────────────────────────────────────────
# Days relative to Easter Sunday. Used for both Western and Orthodox Easter.

_EASTER_OFFSETS: dict[str, int] = {
    "shrove_tuesday": -47,
    "ash_wednesday": -46,
    "laetare_sunday": -21,
    "palm_sunday": -7,
    "holy_thursday": -3,
    "good_friday": -2,
    "holy_saturday": -1,
    "easter": 0,
    "easter_monday": 1,
    "ascension": 39,
    "pentecost": 49,
    "whit_monday": 50,
}

# Orthodox-specific offsets (relative to Orthodox Easter)
_ORTHODOX_OFFSETS: dict[str, int] = {
    "clean_monday": -48,
}

# ── Jewish holidays (Hebrew calendar month/day via convertdate) ──────────

_JEWISH_HOLIDAYS: dict[str, tuple[int, int] | tuple[int, int, int, int]] = {
    # (month, day) for single-day, or (month, day, end_month, end_day) for multi-day
    "passover": (1, 15, 1, 22),  # Nisan 15-22
    "rosh_hashanah": (7, 1, 7, 2),  # Tishrei 1-2
    "yom_kippur": (7, 10),  # Tishrei 10
    "sukkot": (7, 15, 7, 21),  # Tishrei 15-21
    "shavuot": (3, 6),  # Sivan 6
    "hanukkah": (9, 25),  # Kislev 25 (8 days, but first day suffices for dating)
    "purim": (12, 14),  # Adar 14
}

# ── Islamic holidays (Hijri calendar month/day via convertdate) ──────────

_ISLAMIC_HOLIDAYS: dict[str, tuple[int, int] | tuple[int, int, int, int]] = {
    "ramadan_begin": (9, 1, 9, 30),  # Ramadan 1-30
    "eid_al_fitr": (10, 1, 10, 3),  # Shawwal 1-3
    "eid_al_adha": (12, 10, 12, 13),  # Dhul Hijjah 10-13
    "mawlid": (3, 12),  # Rabi al-Awwal 12
    "isra_miraj": (7, 27),  # Rajab 27
}


#: The calendar in which each named holiday's year is given.
#:
#: A holiday's year is read in the holiday's own calendar, never in the
#: Gregorian one: a lunar holiday does not occur once per Gregorian year — the
#: Hijri year is eleven days shorter, so a Gregorian year sometimes holds two
#: Eid al-Fitr and the next holds none — so a Gregorian year does not identify
#: an occurrence. The entry's ``calendar`` must therefore be this one, and the
#: resolver refuses anything else rather than read a year in a calendar the
#: expression does not name (#dating-fields). The catalog publishes it as ``year_calendar``.
HOLIDAY_YEAR_CALENDAR: dict[str, CalendarType] = {
    "epiphany": CalendarType.GREGORIAN,
    "candlemas": CalendarType.GREGORIAN,
    "shrove_tuesday": CalendarType.GREGORIAN,
    "ash_wednesday": CalendarType.GREGORIAN,
    "laetare_sunday": CalendarType.GREGORIAN,
    "palm_sunday": CalendarType.GREGORIAN,
    "holy_thursday": CalendarType.GREGORIAN,
    "good_friday": CalendarType.GREGORIAN,
    "holy_saturday": CalendarType.GREGORIAN,
    "easter": CalendarType.GREGORIAN,
    "easter_monday": CalendarType.GREGORIAN,
    "ascension": CalendarType.GREGORIAN,
    "pentecost": CalendarType.GREGORIAN,
    "whit_monday": CalendarType.GREGORIAN,
    "assumption": CalendarType.GREGORIAN,
    "all_saints": CalendarType.GREGORIAN,
    "all_souls": CalendarType.GREGORIAN,
    "christmas": CalendarType.GREGORIAN,
    "christmas_orthodox": CalendarType.GREGORIAN,
    "theophany": CalendarType.GREGORIAN,
    "clean_monday": CalendarType.GREGORIAN,
    "palm_sunday_orthodox": CalendarType.GREGORIAN,
    "good_friday_orthodox": CalendarType.GREGORIAN,
    "easter_orthodox": CalendarType.GREGORIAN,
    "easter_monday_orthodox": CalendarType.GREGORIAN,
    "ascension_orthodox": CalendarType.GREGORIAN,
    "pentecost_orthodox": CalendarType.GREGORIAN,
    "rosh_hashanah": CalendarType.HEBREW,
    "yom_kippur": CalendarType.HEBREW,
    "sukkot": CalendarType.HEBREW,
    "hanukkah": CalendarType.HEBREW,
    "purim": CalendarType.HEBREW,
    "passover": CalendarType.HEBREW,
    "shavuot": CalendarType.HEBREW,
    "ramadan_begin": CalendarType.ISLAMIC_CIVIL,
    "eid_al_fitr": CalendarType.ISLAMIC_CIVIL,
    "eid_al_adha": CalendarType.ISLAMIC_CIVIL,
    "mawlid": CalendarType.ISLAMIC_CIVIL,
    "isra_miraj": CalendarType.ISLAMIC_CIVIL,
    "nowruz": CalendarType.PERSIAN,
    "vesak": CalendarType.GREGORIAN,
    "asalha_puja": CalendarType.GREGORIAN,
    "chinese_new_year": CalendarType.CHINESE,
    "chinese_new_year_eve": CalendarType.CHINESE,
    "lantern_festival": CalendarType.CHINESE,
    "dragon_boat": CalendarType.CHINESE,
    "mid_autumn": CalendarType.CHINESE,
    "qixi": CalendarType.CHINESE,
    "chongyang": CalendarType.CHINESE,
    "dragon_head": CalendarType.CHINESE,
    "laba": CalendarType.CHINESE,
}


def _calculate_holiday_range(
    holiday: str,
    year: int,
) -> tuple[Moment, Moment] | None:
    """Calculate the date range for a named holiday in a given year.

    Args:
        holiday: Holiday code (e.g. "easter_catholic", "rosh_hashanah",
                 "chinese_new_year").
        year: Year in the appropriate calendar (Gregorian for Easter/Christmas,
              Hijri for Islamic holidays, Hebrew for Jewish, Chinese lunar
              for Chinese festivals).

    Returns:
        Tuple of (start, end) datetimes, or None if not calculable.
    """
    if holiday == "christmas":
        return _single_day(year, 12, 25)

    # ── Fixed-date holidays ──
    fixed_holidays: dict[str, tuple[int, int]] = {
        "epiphany": (1, 6),
        "candlemas": (2, 2),
        "assumption": (8, 15),
        "all_saints": (11, 1),
        "all_souls": (11, 2),
        "christmas_orthodox": (1, 7),  # Dec 25 Julian = Jan 7 Gregorian
        "theophany": (1, 19),  # Jan 6 Julian = Jan 19 Gregorian
    }
    if holiday in fixed_holidays:
        m, d = fixed_holidays[holiday]
        return _single_day(year, m, d)

    # ── Easter-based (Western/Catholic/Protestant) ──
    if holiday in _EASTER_OFFSETS or holiday.endswith("_catholic"):
        base_code = holiday.removesuffix("_catholic")
        offset = _EASTER_OFFSETS.get(base_code)
        if offset is not None:
            return _easter_offset(year, offset, orthodox=False)

    # ── Easter-based (Orthodox) ──
    if holiday.endswith("_orthodox"):
        base_code = holiday.removesuffix("_orthodox")
        offset = _EASTER_OFFSETS.get(base_code)
        if offset is None:
            offset = _ORTHODOX_OFFSETS.get(base_code)
        if offset is not None:
            return _easter_offset(year, offset, orthodox=True)

    # Orthodox-specific holidays
    if holiday in _ORTHODOX_OFFSETS:
        return _easter_offset(year, _ORTHODOX_OFFSETS[holiday], orthodox=True)

    # ── Nowruz ──
    if holiday == "nowruz":
        try:
            from convertdate import persian

            gy, gm, gd = persian.to_gregorian(year, 1, 1)
            return _single_day(gy, gm, gd)
        except (ImportError, Exception) as exc:
            logger.warning("Nowruz calculation failed: %s", exc)
            return None

    # ── Jewish holidays ──
    if holiday in _JEWISH_HOLIDAYS:
        return _convertdate_holiday(holiday, _JEWISH_HOLIDAYS, year, "hebrew")

    # ── Islamic holidays ──
    if holiday in _ISLAMIC_HOLIDAYS:
        return _convertdate_holiday(holiday, _ISLAMIC_HOLIDAYS, year, "islamic")

    # ── Buddhist Theravada ──
    if holiday in ("vesak", "asalha_puja"):
        return _uposatha_holiday(holiday, year)

    # ── Chinese lunar festivals ──
    chinese_result = _lunar_python_holiday(holiday, year)
    if chinese_result is not None:
        return chinese_result

    if holiday == "diwali":
        logger.info("Diwali precise calculation not yet implemented (requires Hindu lunar calendar)")
        return None

    logger.warning("Unknown holiday: %s", holiday)
    return None


def _single_day(year: int, month: int, day: int) -> tuple[Moment, Moment]:
    """Return a (start, end) range for a single day."""
    return (Moment(year, month, day, 0, 0, 0), Moment(year, month, day, 23, 59, 59))


def _easter_offset(year: int, offset: int, *, orthodox: bool) -> tuple[Moment, Moment] | None:
    """Calculate a date offset from Easter Sunday."""
    try:
        method = EASTER_ORTHODOX if orthodox else EASTER_WESTERN
        e = easter(year, method)
        d = e + timedelta(days=offset)
        return _single_day(d.year, d.month, d.day)
    except ImportError:
        logger.warning("dateutil not available for Easter calculation")
        return None


def _convertdate_holiday(
    holiday: str,
    table: dict[str, tuple],
    year: int,
    calendar: str,
) -> tuple[Moment, Moment] | None:
    """Calculate a holiday from convertdate using a month/day lookup table."""
    try:
        if calendar == "hebrew":
            from convertdate import hebrew as cal_mod
        elif calendar == "islamic":
            from convertdate import islamic as cal_mod
        else:
            return None
    except ImportError:
        logger.warning("convertdate not available for %s holiday %s", calendar, holiday)
        return None

    entry = table[holiday]
    try:
        start_m, start_d = entry[0], entry[1]
        gy, gm, gd = cal_mod.to_gregorian(year, start_m, start_d)

        if len(entry) == 4:
            end_m, end_d = entry[2], entry[3]
            end_gy, end_gm, end_gd = cal_mod.to_gregorian(year, end_m, end_d)
            return (
                Moment(gy, gm, gd, 0, 0, 0),
                Moment(end_gy, end_gm, end_gd, 23, 59, 59),
            )
        return _single_day(gy, gm, gd)
    except Exception as exc:
        logger.warning("%s holiday %s calculation failed for year %d: %s", calendar, holiday, year, exc)
        return None


def _uposatha_holiday(holiday: str, year: int) -> tuple[Moment, Moment] | None:
    """Look up a Theravada Buddhist holiday via the uposatha library.

    uposatha provides Vesak, Asalha Puja, Magha Puja, and Pavarana Day
    for years 2010–2030. The ``year`` parameter is Gregorian.

    Args:
        holiday: "vesak" or "asalha_puja".
        year: Gregorian year.

    Returns:
        Tuple of (start, end) datetimes for a single-day holiday, or None.
    """
    try:
        from uposatha.calendar import Calendar as UposathaCalendar
        from uposatha.elements import HolidayName
    except ImportError:
        logger.info(
            "uposatha not available for '%s' calculation. Install it with: pip install uposatha",
            holiday,
        )
        return None

    name_map = {
        "vesak": HolidayName.VESAK,
        "asalha_puja": HolidayName.ASALHA,
    }
    target = name_map.get(holiday)
    if target is None:
        return None

    try:
        cal = UposathaCalendar()
        for season in cal.seasons:
            for hol in season.holidays:
                if hol.name == target:
                    d = hol.uposatha.falls_on
                    if d.year == year:
                        return (
                            Moment(d.year, d.month, d.day, 0, 0, 0),
                            Moment(d.year, d.month, d.day, 23, 59, 59),
                        )
    except Exception as exc:
        logger.warning("uposatha calculation failed for %s %d: %s", holiday, year, exc)

    return None


# ── Chinese lunar calendar helpers (lunar-python) ────────────────────────


# Chinese festivals defined by their lunar month and day.
_CHINESE_LUNAR_FESTIVALS: dict[str, tuple[int, int]] = {
    "chinese_new_year": (1, 1),
    "lantern_festival": (1, 15),
    "dragon_head": (2, 2),
    "dragon_boat": (5, 5),
    "qixi": (7, 7),
    "mid_autumn": (8, 15),
    "chongyang": (9, 9),
    "laba": (12, 8),
}


def _lunar_python_holiday(
    holiday: str,
    year: int,
) -> tuple[Moment, Moment] | None:
    """Calculate a Chinese lunar festival date via lunar-python.

    The ``year`` parameter is the **Chinese lunar year** (numerically equal
    to the Gregorian year in which the festival falls for most festivals).

    Returns the single-day range in Gregorian, or None if the holiday is
    not Chinese or lunar-python is not installed.
    """
    lunar_date = _CHINESE_LUNAR_FESTIVALS.get(holiday)
    if lunar_date is None and holiday != "chinese_new_year_eve":
        return None

    try:
        from lunar_python import Lunar
    except ImportError:
        logger.warning("lunar-python not available for Chinese festival %s", holiday)
        return None

    try:
        if holiday == "chinese_new_year_eve":
            # Last day before 1/1 of next year
            ny = Lunar.fromYmd(year, 1, 1)
            solar_ny = ny.getSolar()

            eve = Moment(solar_ny.getYear(), solar_ny.getMonth(), solar_ny.getDay()) - timedelta(days=1)
            return (
                Moment(eve.year, eve.month, eve.day, 0, 0, 0),
                Moment(eve.year, eve.month, eve.day, 23, 59, 59),
            )

        m, d = lunar_date  # type: ignore[misc]
        lunar = Lunar.fromYmd(year, m, d)
        solar = lunar.getSolar()
        return (
            Moment(solar.getYear(), solar.getMonth(), solar.getDay(), 0, 0, 0),
            Moment(solar.getYear(), solar.getMonth(), solar.getDay(), 23, 59, 59),
        )
    except Exception as exc:
        logger.warning("lunar-python festival calculation failed for %s %d: %s", holiday, year, exc)
        return None


def get_chinese_year_metadata(year: int) -> dict | None:
    """Return cultural metadata for a Chinese lunar year.

    Provides the traditional year designation (Gan-Zhi 干支) and zodiac
    animal (生肖) that are culturally meaningful when dating photos and
    documents of Chinese families.

    Args:
        year: Chinese lunar year number (numerically same as Gregorian).

    Returns:
        Dict with ``gan_zhi``, ``zodiac``, ``zodiac_pinyin``, and
        ``is_leap_year`` keys, or None if lunar-python is not installed.

    Raises:
        DatingError: the library is present but refused the year.
    """
    try:
        from lunar_python import Lunar
    except ImportError:
        return None

    try:
        lunar = Lunar.fromYmd(year, 1, 1)

        # Zodiac animals in pinyin, for display in non-Chinese locales
        zodiac_pinyin_map = {
            "鼠": "Rat",
            "牛": "Ox",
            "虎": "Tiger",
            "兔": "Rabbit",
            "龙": "Dragon",
            "蛇": "Snake",
            "马": "Horse",
            "羊": "Goat",
            "猴": "Monkey",
            "鸡": "Rooster",
            "狗": "Dog",
            "猪": "Pig",
        }
        zodiac_cn = lunar.getYearShengXiao()

        # An embolismic year carries a thirteenth, negative-numbered month.
        months = chinese_lunar_months(year) or []
        leap_month = next((number for number, _ in months if number < 0), None)

        return {
            "year": year,
            "gan_zhi": lunar.getYearInGanZhi(),
            "zodiac": zodiac_cn,
            "zodiac_pinyin": zodiac_pinyin_map.get(zodiac_cn, zodiac_cn),
            "is_leap_year": leap_month is not None,
            "leap_month": leap_month,
            "month_count": len(months),
        }
    except Exception as exc:
        logger.warning("Chinese year metadata failed for %d: %s", year, exc)
        raise DatingError(
            "dating.conversion.failed",
            {"calendar": "chinese", "date": str(year)},
            f"lunar-python failed for Chinese year {year}: {exc}",
        ) from exc


# ── Season Calculator ─────────────────────────────────────────────────────


class SeasonCalculator:
    """Calculate date ranges for seasons across cultural systems.

    Supports 8 season systems (spec #dating-season-systems):
    temperate_4, tropical_2, tropical_3, indian_6,
    kakadu_6, sami_8, ojibwe_6, chinese_24.
    """

    TEMPERATE_4_NORTH = {
        "spring": (3, 20, 6, 20),
        "summer": (6, 21, 9, 22),
        "autumn": (9, 23, 12, 20),
        "winter": (12, 21, 3, 19),
    }
    TEMPERATE_4_SOUTH = {
        "spring": (9, 23, 12, 20),
        "summer": (12, 21, 3, 19),
        "autumn": (3, 20, 6, 20),
        "winter": (6, 21, 9, 22),
    }

    REGIONAL_SYSTEMS: dict[SeasonSystem, dict[str, tuple[int, int, int, int]]] = {
        SeasonSystem.TROPICAL_2: TROPICAL_2,
        SeasonSystem.TROPICAL_3: TROPICAL_3,
        SeasonSystem.INDIAN_6: INDIAN_6,
        SeasonSystem.KAKADU_6: KAKADU_6,
        SeasonSystem.SAMI_8: SAMI_8,
        SeasonSystem.OJIBWE_6: OJIBWE_6,
    }

    @staticmethod
    def calculate_season_range(
        year: str,
        season_system: SeasonSystem,
        season: str,
        hemisphere: Hemisphere | None = None,
    ) -> tuple[Moment, Moment]:
        """Calculate start and end dates for a season.

        Args:
            year: Year string ("YYYY" or "YYYY/YYYY" for cross-year seasons).
            season_system: Season system identifier.
            season: Season code within the system.
            hemisphere: Required for temperate_4.

        Returns:
            Tuple of (start_datetime, end_datetime).

        Raises:
            ValueError: Invalid season/system combination or missing hemisphere.
        """
        year1, year2 = _parse_year_range(year)

        if season_system == SeasonSystem.TEMPERATE_4:
            return SeasonCalculator._temperate_4(year1, year2, season, hemisphere)

        if season_system == SeasonSystem.CHINESE_24:
            return SeasonCalculator._chinese_24(year1, season)

        if season_system in SeasonCalculator.REGIONAL_SYSTEMS:
            ranges = SeasonCalculator.REGIONAL_SYSTEMS[season_system]
            if season not in ranges:
                raise DatingError(
                    "dating.season.unknown",
                    {"season": season, "system": season_system.value},
                    f"Unknown season '{season}' for {season_system.value}. Valid: {', '.join(ranges.keys())}",
                )
            start_m, start_d, end_m, end_d = ranges[season]
            cross_year = CROSS_YEAR_SEASONS.get(season_system.value, set())
            return _build_range(year1, year2, start_m, start_d, end_m, end_d, season in cross_year)

        raise DatingError(
            "dating.season_system.unsupported",
            {"system": season_system.value},
            f"Unsupported season system: {season_system.value}",
        )

    @staticmethod
    def _temperate_4(
        year1: int,
        year2: int,
        season: str,
        hemisphere: Hemisphere | None,
    ) -> tuple[Moment, Moment]:
        """Calculate temperate season range; astronomical via ephem, fallback to fixed."""
        if hemisphere is None:
            raise DatingError(
                "dating.hemisphere.required",
                {"system": SeasonSystem.TEMPERATE_4.value},
                "hemisphere required for temperate_4 system",
            )

        ranges = (
            SeasonCalculator.TEMPERATE_4_NORTH if hemisphere == Hemisphere.NORTH else SeasonCalculator.TEMPERATE_4_SOUTH
        )
        if season not in ranges:
            raise DatingError(
                "dating.season.unknown",
                {"season": season, "system": SeasonSystem.TEMPERATE_4.value},
                f"Unknown season '{season}' for temperate_4. Valid: {', '.join(ranges.keys())}",
            )

        try:
            return SeasonCalculator._temperate_4_astronomical(year1, year2, season, hemisphere)
        except (ImportError, Exception):
            pass

        start_m, start_d, end_m, end_d = ranges[season]
        is_cross = (season == "winter") if hemisphere == Hemisphere.NORTH else (season == "summer")
        return _build_range(year1, year2, start_m, start_d, end_m, end_d, is_cross)

    @staticmethod
    def _temperate_4_astronomical(
        year1: int,
        year2: int,
        season: str,
        hemisphere: Hemisphere,
    ) -> tuple[Moment, Moment]:
        """Astronomical season boundaries using ephem equinoxes/solstices.

        A season begins on the day of its equinox or solstice and ends the day
        before the next one. A season that crosses the new year and is given a
        single year begins in that year and ends in the next, as the regional
        systems do.
        """
        import ephem

        def _astro(yr: int) -> dict[str, Moment]:
            """Return vernal equinox, summer solstice, autumnal equinox, winter solstice moments for a year."""
            start = _ephem_date(Moment(yr, 1, 1))
            return {
                "ve": _moment_from_ephem(ephem.next_vernal_equinox(start)),
                "ss": _moment_from_ephem(ephem.next_summer_solstice(start)),
                "ae": _moment_from_ephem(ephem.next_autumnal_equinox(start)),
                "ws": _moment_from_ephem(ephem.next_winter_solstice(start)),
            }

        a1 = _astro(year1)
        a2 = _astro(year2 if year2 != year1 else year1 + 1)

        if hemisphere == Hemisphere.NORTH:
            mapping = {
                "spring": (a1["ve"], a1["ss"]),
                "summer": (a1["ss"], a1["ae"]),
                "autumn": (a1["ae"], a1["ws"]),
                "winter": (a1["ws"], a2["ve"]),
            }
        else:
            mapping = {
                "spring": (a1["ae"], a1["ws"]),
                "summer": (a1["ws"], a2["ve"]),
                "autumn": (a1["ve"], a1["ss"]),
                "winter": (a1["ss"], a1["ae"]),
            }

        raw_start, next_start = mapping[season]
        start = Moment(raw_start.year, raw_start.month, raw_start.day, 0, 0, 0)
        last_day = next_start - timedelta(days=1)
        end = Moment(last_day.year, last_day.month, last_day.day, 23, 59, 59)
        return start, end

    @staticmethod
    def _chinese_24(year: int, term: str) -> tuple[Moment, Moment]:
        """Date range for a Chinese solar term computed via ecliptic longitude."""
        if term not in CHINESE_24_TERMS:
            raise DatingError(
                "dating.season.unknown",
                {"season": term, "system": SeasonSystem.CHINESE_24.value},
                f"Unknown Chinese solar term '{term}'. Valid: {', '.join(CHINESE_24_ORDER)}",
            )

        target_lon = CHINESE_24_TERMS[term]
        idx = CHINESE_24_ORDER.index(term)
        next_lon = CHINESE_24_TERMS[CHINESE_24_ORDER[(idx + 1) % 24]]

        # The year is the Gregorian year the term begins in. The next term
        # falls in the following year only when the Gregorian year turns
        # between the two, which the term order (starting at lichun) does not
        # tell: look for it in the same year first.
        start_dt = _find_solar_longitude_date(year, target_lon)
        end_dt = _find_solar_longitude_date(year, next_lon)
        if end_dt <= start_dt:
            end_dt = _find_solar_longitude_date(year + 1, next_lon)

        start = Moment(start_dt.year, start_dt.month, start_dt.day, 0, 0, 0)
        end_day = end_dt - timedelta(days=1)
        end = Moment(end_day.year, end_day.month, end_day.day, 23, 59, 59)
        return start, end


# ── Date Service ──────────────────────────────────────────────────────────


class DateService:
    """Service for date parsing, conversion, and timestamp calculation.

    Spec: #dating-system
    """

    @staticmethod
    def parse_date_details(data: dict[str, Any] | None) -> DateDetails | None:
        """Parse a stored ``date_details`` object, or ``None`` when it cannot be read."""
        if not data:
            return None
        try:
            return DateDetails.from_dict(data)
        except (ValueError, KeyError, TypeError) as e:
            logger.warning("Invalid date_details: %s", e)
            return None

    @staticmethod
    def to_date_details_json(details: DateDetails) -> dict[str, Any]:
        """The stored JSON form of an expression."""
        return details.to_dict()

    @staticmethod
    def _holiday_bound(
        component: DateComponent,
        base_year: int,
        is_begin: bool,
        errors: list[DatingError] | None,
    ) -> Moment | None:
        """One bound of a holiday's date range, or None with the reason recorded.

        Both resolution paths — Gregorian and not — reach a holiday here, so the
        calendar check below applies to every entry. A holiday's year is read in
        the holiday's own calendar; an entry declaring another is refused rather
        than reinterpreted, since reading the year in a calendar the row does
        not name is how "2024" typed for Eid al-Fitr became 13 January 2586.
        """
        expected = HOLIDAY_YEAR_CALENDAR.get(component.holiday)
        if expected is not None and component.calendar != expected:
            DateService._record(
                errors,
                f"holiday {component.holiday!r} takes its year in {expected.value}, not {component.calendar.value}",
                {"holiday": component.holiday, "expected": expected.value, "given": component.calendar.value},
                code="dating.holiday.calendar_mismatch",
            )
            return None
        # A holiday's year is at least 1 in every calendar a holiday is given
        # in; a Gregorian one before the common era names no occurrence.
        result = _calculate_holiday_range(component.holiday, base_year) if base_year >= 1 else None
        if not result:
            DateService._record(
                errors,
                f"holiday {component.holiday!r} has no known date",
                {"holiday": component.holiday},
                code="dating.holiday.unknown",
            )
            return None
        return result[0] if is_begin else result[1]

    @staticmethod
    def _record(
        errors: list[DatingError] | None,
        message: str,
        params: dict[str, Any] | None = None,
        exc: BaseException | None = None,
        code: str = UNRESOLVABLE,
    ) -> None:
        """Note why a component could not be resolved, if anyone is collecting.

        An exception that already carries a code keeps it. A site that raises
        nothing names its own; the generic code is the fallback for a failure
        no one has characterised.
        """
        if errors is None:
            return
        errors.append(exc if isinstance(exc, DatingError) else DatingError(code, params or {}, message))

    @staticmethod
    def resolve_with_reasons(
        details: DateDetails,
        default_timezone: str | None = None,
    ) -> tuple[Moment | None, Moment | None, list[DatingError]]:
        """Resolve both bounds and report every reason one could not be computed.

        The bounds computation answers ``None`` for a component it cannot
        resolve, which callers that must not block a write read as "no sortable
        date". A caller that is *asking whether the expression holds* needs the
        reason instead, and this is where it is collected.

        A pair of null bounds that no reason explains is itself reported: only
        the open-ended relations (``before``, ``after``, ``from`` and ``to``
        alone) legitimately leave one end open, and none leaves both.
        """
        collected: list[DatingError] = []
        begin = DateService.calculate_date_begin(details, default_timezone, collected)
        end = DateService.calculate_date_end(details, default_timezone, collected)

        if begin is None and end is None and not collected:
            collected.append(DatingError(UNRESOLVABLE, {}, "the expression resolves to no bounds"))

        # Both bounds traverse the same components, so a single cause is seen
        # twice; the caller is told once.
        seen: set[tuple[str, str]] = set()
        reasons: list[DatingError] = []
        for error in collected:
            key = (error.code, repr(sorted(error.params.items())))
            if key not in seen:
                seen.add(key)
                reasons.append(error)
        return begin, end, reasons

    @staticmethod
    def calculate_date_begin(
        details: DateDetails,
        default_timezone: str | None = None,
        errors: list[DatingError] | None = None,
    ) -> Moment | None:
        """Calculate date_begin timestamp from DateDetails (spec #dating-bounds).

        Args:
            details: The parsed date expression.
            default_timezone: IANA timezone applied to components that leave
                ``timezone`` null. When omitted the result stays naive, which
                suits callers that only compare wall-clock components.
            errors: when given, every reason a component could not be resolved
                is appended to it. Omitted, the failures stay silent, which is
                what a caller writing a row wants.
        """
        if not details.dates:
            return None

        first = details.dates[0]
        if first.relation in _OPEN_BEGIN:
            return None

        rel = details.dates_relationship
        if rel in (DateRelationship.FROM_TO, DateRelationship.BETWEEN):
            return DateService._resolve(details.dates[0], True, default_timezone, errors)

        if rel in (DateRelationship.EITHER_OR, DateRelationship.AND):
            results = [DateService._resolve(c, True, default_timezone, errors) for c in details.dates]
            valid = [r for r in results if r is not None]
            return min(valid) if valid else None

        return DateService._resolve(first, True, default_timezone, errors)

    @staticmethod
    def calculate_date_end(
        details: DateDetails,
        default_timezone: str | None = None,
        errors: list[DatingError] | None = None,
    ) -> Moment | None:
        """Calculate date_end timestamp from DateDetails (spec #dating-bounds).

        Args:
            details: The parsed date expression.
            default_timezone: IANA timezone applied to components that leave
                ``timezone`` null.
            errors: when given, every reason a component could not be resolved
                is appended to it.
        """
        if not details.dates:
            return None

        last = details.dates[-1]
        if last.relation in _OPEN_END:
            return None

        rel = details.dates_relationship
        if rel in (DateRelationship.FROM_TO, DateRelationship.BETWEEN):
            target = details.dates[1] if len(details.dates) >= 2 else last
            return DateService._resolve(target, False, default_timezone, errors)

        if rel in (DateRelationship.EITHER_OR, DateRelationship.AND):
            results = [DateService._resolve(c, False, default_timezone, errors) for c in details.dates]
            valid = [r for r in results if r is not None]
            return max(valid) if valid else None

        return DateService._resolve(last, False, default_timezone, errors)

    @staticmethod
    def _resolve(
        component: DateComponent,
        is_begin: bool,
        default_timezone: str | None = None,
        errors: list[DatingError] | None = None,
    ) -> Moment | None:
        """Resolve a DateComponent to a proleptic Gregorian moment.

        The open-ended relations leave one end unresolved by design, so they
        record nothing there. ``from`` and ``to`` include the period they name;
        ``after`` and ``before`` exclude it, so their bound is the second just
        past the period's far edge: "after 1970" begins on 1 January 1971.
        """
        if component.relation == DateRelation.AS_OF:
            is_begin = True
        if component.relation in _OPEN_BEGIN and is_begin:
            return None
        if component.relation in _OPEN_END and not is_begin:
            return None

        if component.relation == DateRelation.AFTER:
            edge = DateService._resolve_edge(component, False, default_timezone, errors)
            return edge + _ONE_SECOND if edge is not None else None
        if component.relation == DateRelation.BEFORE:
            edge = DateService._resolve_edge(component, True, default_timezone, errors)
            return edge - _ONE_SECOND if edge is not None else None
        return DateService._resolve_edge(component, is_begin, default_timezone, errors)

    @staticmethod
    def _resolve_edge(
        component: DateComponent,
        is_begin: bool,
        default_timezone: str | None = None,
        errors: list[DatingError] | None = None,
    ) -> Moment | None:
        """The first or last second of the period a component names, in UTC."""
        if component.granularity == DateGranularity.RELATIVE:
            return DateService._resolve_relative(component, is_begin, default_timezone, errors)

        resolved = DateService._resolve_qualified(component, is_begin, errors)
        return _to_utc(resolved, component.timezone or default_timezone)

    @staticmethod
    def _resolve_relative(
        component: DateComponent,
        is_begin: bool,
        default_timezone: str | None = None,
        errors: list[DatingError] | None = None,
    ) -> Moment | None:
        """One bound of a date counted from its reference (spec #dating-bounds).

        The offset is in completed units, as an age is, and counted between
        calendar days — or clock hours, for an offset in hours —, not between
        instants: "24 years before" 12 May 1890 runs from 13 May 1865 to 12 May
        1866, "3 days after" it is 15 May. The earliest bound is counted from
        the reference's earliest, the latest from its latest, so an uncertain
        reference widens the date. Days are those of the date's zone; years and
        months those of the component's calendar.
        """
        offset, reference = component.offset, component.reference
        if offset is None or reference is None:  # refused by the model; kept for type narrowing
            return None
        bound = DateService.calculate_date_begin if is_begin else DateService.calculate_date_end
        anchor = bound(reference, default_timezone, errors)
        if anchor is None:
            # The reference is open on this side, or did not resolve: its own
            # reasons are already recorded.
            return None

        before = offset.direction == OffsetDirection.BEFORE
        # The bound one unit further than the offset — the earliest of a date
        # before its reference, the latest of a date after it — stops a slot
        # (a day, or an hour) short of that unit.
        widened = is_begin == before
        amounts = offset.amounts(1 if widened else 0)
        sign = -1 if before else 1
        slot = timedelta(hours=1) if offset.unit == "hours" else timedelta(days=1)
        zone = component.timezone or default_timezone
        try:
            wall = _wall_clock(anchor, zone)
            start = wall.replace(minute=0, second=0, microsecond=0)
            if offset.unit != "hours":
                start = start.replace(hour=0)
            moved = _shift(component.calendar, start, amounts, sign)
            if widened:
                moved += slot if is_begin else -slot
            if not is_begin:
                moved += slot - timedelta(seconds=1)
        except (DatingError, ValueError) as exc:
            DateService._record(errors, str(exc), {}, exc=exc)
            return None
        if zone:
            return _to_utc(moved, zone)
        return moved.as_utc(timedelta(0)) if anchor.utc else moved

    @staticmethod
    def _resolve_qualified(
        component: DateComponent,
        is_begin: bool,
        errors: list[DatingError] | None = None,
    ) -> Moment | None:
        """One wall-clock bound of a component, its qualifier applied.

        A period qualifier is a share of the unqualified interval, whatever the
        granularity or the calendar: thirds for early/mid/late, 15 % for
        beginning/end (``_PERIOD_SHARES``). A cut that falls inside a day moves
        to the start of that day when the interval spans more than a day, so a
        month or a century splits on whole days; below that it falls on the
        second. The earlier share ends one second before the later begins.

        A part-of-day qualifier needs a date known to the day: it sets the hours
        of that day, and yields to a time the component states itself.
        """
        qual = component.qualifier
        if qual is None:
            return DateService._resolve_bare(component, is_begin, errors)

        bare = replace(component, qualifier=None)
        if qual in _DAY_PARTS:
            precision = _effective_precision(component) if component.granularity == DateGranularity.DATE else None
            if precision not in ("day", "hour", "minute", "second"):
                DateService._record(
                    errors,
                    f"the qualifier {qual.value!r} needs a date known to the day",
                    {"granularity": component.granularity.value},
                    code="dating.component.incomplete",
                )
                return None
            if precision != "day":
                return DateService._resolve_bare(bare, is_begin, errors)
            day = DateService._resolve_bare(bare, True, errors)
            if day is None:
                return None
            return _apply_day_qualifier(day.year, day.month, day.day, qual, is_begin)

        start = DateService._resolve_bare(bare, True, errors)
        end = DateService._resolve_bare(bare, False, errors)
        if start is None or end is None:
            return None
        return _qualified_bound(start, end, qual, is_begin)

    @staticmethod
    def _resolve_bare(
        component: DateComponent,
        is_begin: bool,
        errors: list[DatingError] | None = None,
    ) -> Moment | None:
        """One wall-clock bound of a component, qualifier ignored."""
        if component.calendar != CalendarType.GREGORIAN:
            return DateService._resolve_non_gregorian(component, is_begin, errors)
        return DateService._calc(component, is_begin, errors)

    @staticmethod
    def _resolve_non_gregorian(
        component: DateComponent,
        is_begin: bool,
        errors: list[DatingError] | None = None,
    ) -> Moment | None:
        """Convert a non-Gregorian component to a proleptic Gregorian moment."""
        cal = component.calendar.value
        if component.year is None:
            DateService._record(
                errors, "a non-Gregorian component needs a year", {"calendar": cal}, code="dating.year.missing"
            )
            return None

        if component.calendar == CalendarType.MAYA_LONG_COUNT:
            return DateService._resolve_long_count(component, is_begin, errors)

        try:
            first_written = int(component.year.split("/")[0])
            base_year = component.astronomical_years()[0]
        except ValueError:
            DateService._record(
                errors,
                f"year {component.year!r} is not a number",
                {"calendar": cal, "year": component.year},
                code="dating.year.invalid",
            )
            return None
        bce = component.era == Era.BCE

        gran = component.granularity

        if component.calendar == CalendarType.JAPANESE and gran == DateGranularity.DATE:
            return DateService._resolve_japanese(component, is_begin, errors)

        if gran == DateGranularity.HOLIDAY and component.holiday:
            return DateService._holiday_bound(component, base_year, is_begin, errors)

        # The lunisolar calendars need their own bounds: a lunar month
        # straddles two Gregorian months and a lunar year may hold thirteen.
        if component.calendar in _LUNISOLAR_CALENDARS and gran == DateGranularity.DATE:
            precision = _effective_precision(component)
            bounds = _lunisolar_bounds(
                component.calendar,
                base_year,
                component.month if precision != "year" else None,
                component.day if precision not in ("year", "month") else None,
            )
            if bounds is None:
                DateService._record(
                    errors,
                    f"the {cal} calendar has no bounds for {base_year}",
                    {"calendar": cal, "date": str(base_year)},
                    code="dating.conversion.failed",
                )
                return None
            if precision in ("year", "month", "day"):
                return bounds[0] if is_begin else bounds[1]
            # Hour or finer: keep the resolved day and apply the wall-clock time.
            base = bounds[0]
            h = component.hour if component.hour is not None else (0 if is_begin else 23)
            mi = component.minute if component.minute is not None else (0 if is_begin else 59)
            raw = component.second if component.second is not None else (0 if is_begin else 59)
            sec, micro = _split_seconds(raw)
            return base.replace(hour=h, minute=mi, second=sec, microsecond=micro)

        if gran in (DateGranularity.DECADE, DateGranularity.CENTURY, DateGranularity.MILLENNIUM):
            # A period is counted in the calendar's own years. An era year
            # (japanese) has no decade.
            if component.calendar in _NO_SUPRA_ANNUAL_PERIODS:
                DateService._record(
                    errors,
                    f"the {cal} calendar has no {gran.value}",
                    {"calendar": cal, "granularity": gran.value},
                    code="dating.granularity.unsupported",
                )
                return None
            first, last = _period_years(gran, first_written, bce=bce)
            try:
                bounds = _source_year_bounds(component.calendar, first if is_begin else last)
            except (ValueError, Exception) as exc:
                logger.warning("Non-Gregorian conversion failed: %s", exc)
                DateService._record(errors, str(exc), {"calendar": cal, "date": str(base_year)}, exc=exc)
                return None
            return bounds[0] if is_begin else bounds[1]

        # DATE granularity: infer precision, convert the date components
        if gran == DateGranularity.DATE:
            precision = _effective_precision(component)
            if precision in ("year", "month"):
                try:
                    if precision == "year":
                        bounds = _source_year_bounds(component.calendar, base_year)
                    else:
                        bounds = _source_month_bounds(component.calendar, base_year, component.month)
                except (ValueError, Exception) as exc:
                    logger.warning("Non-Gregorian conversion failed: %s", exc)
                    date = str(base_year) if precision == "year" else f"{base_year}/{component.month}"
                    DateService._record(errors, str(exc), {"calendar": cal, "date": date}, exc=exc)
                    return None
                return bounds[0] if is_begin else bounds[1]

            try:
                gy, gm, gd = _convert_to_gregorian(
                    component.calendar,
                    base_year,
                    component.month,
                    component.day,
                )
            except (ValueError, Exception) as exc:
                logger.warning("Non-Gregorian conversion failed: %s", exc)
                DateService._record(
                    errors,
                    str(exc),
                    {"calendar": cal, "date": f"{base_year}/{component.month}/{component.day}"},
                    exc=exc,
                )
                return None

            h = component.hour if component.hour is not None else (0 if is_begin else 23)
            mi = component.minute if component.minute is not None else (0 if is_begin else 59)
            s = component.second if component.second is not None else (0 if is_begin else 59)
            return Moment(gy, gm, gd, h, mi, s)

        DateService._record(
            errors,
            f"granularity {gran} is not handled for a non-Gregorian calendar",
            {"calendar": cal, "granularity": str(gran)},
            code="dating.granularity.unsupported",
        )
        return None

    @staticmethod
    def _resolve_long_count(
        component: DateComponent,
        is_begin: bool,
        errors: list[DatingError] | None = None,
    ) -> Moment | None:
        """One bound of a Maya long count: the span its last written place covers.

        ``9.12.11`` is the tun from 9.12.11.0.0 to 9.12.11.17.19; a count of
        five places is a day, and may carry a time. A long count has no
        season, half, quarter, holiday or period of years.
        """
        if component.granularity != DateGranularity.DATE:
            DateService._record(
                errors,
                f"the maya_long_count calendar has no {component.granularity.value}",
                {"calendar": component.calendar.value, "granularity": component.granularity.value},
                code="dating.granularity.unsupported",
            )
            return None
        start, end = component.long_count().bounds()
        if not is_begin and component.hour is None:
            return end
        h = component.hour if component.hour is not None else (0 if is_begin else 23)
        mi = component.minute if component.minute is not None else (0 if is_begin else 59)
        raw = component.second if component.second is not None else (0 if is_begin else 59)
        sec, micro = _split_seconds(raw)
        return start.replace(hour=h, minute=mi, second=sec, microsecond=micro)

    @staticmethod
    def _resolve_japanese(
        component: DateComponent,
        is_begin: bool,
        errors: list[DatingError] | None = None,
    ) -> Moment | None:
        """One bound of a Japanese date: a Gregorian date whose year counts from an era.

        Year N of an era is the Gregorian year it began in, plus N - 1, and the
        era bounds what the date may cover: Shōwa 1 runs from 25 to 31 December
        1926, Taishō 15 stops on the 24th, and Shōwa 64, 10 January — three days
        after Shōwa ended — is no date at all. Before 1873 Japan reckoned in a
        lunisolar calendar, whose months are not the Gregorian ones: such a
        date is accepted to the year only.
        """
        era = japanese_era(str(component.era))
        if era is None:
            DateService._record(
                errors,
                f"{component.era!r} is not an era of the japanese calendar",
                {"era": str(component.era), "calendar": CalendarType.JAPANESE.value},
                code="dating.era.invalid",
            )
            return None
        gregorian_year = era.year_one() + int(component.year.split("/")[0]) - 1
        precision = _effective_precision(component)
        if precision != "year" and Moment(gregorian_year, 12, 31) < GREGORIAN_ADOPTION:
            DateService._record(
                errors,
                "a Japanese date before 1873 is known to the year only",
                {"calendar": CalendarType.JAPANESE.value, "precision": precision, "year": GREGORIAN_ADOPTION.year},
                code="dating.precision.unsupported",
            )
            return None

        gregorian = replace(component, calendar=CalendarType.GREGORIAN, era=None, year=str(gregorian_year))
        try:
            start = DateService._calc(gregorian, True, errors)
            end = DateService._calc(gregorian, False, errors)
        except ValueError as exc:
            DateService._record(errors, str(exc), {"value": component.day}, exc=exc, code="dating.day.invalid")
            return None
        if start is None or end is None:
            return None
        start = max(start, era.start)
        if era.end is not None:
            end = min(end, era.end)
        if start > end:
            DateService._record(
                errors,
                f"year {component.year} of {era.name} falls outside the era",
                {"era": era.code, "year": component.year},
                code="dating.date.outside_era",
            )
            return None
        return start if is_begin else end

    @staticmethod
    def _calc(
        component: DateComponent,
        is_begin: bool,
        errors: list[DatingError] | None = None,
    ) -> Moment | None:
        """Calculate a moment from a Gregorian component (spec #dating-bounds)."""
        if not component.year:
            DateService._record(errors, "the component carries no year", code="dating.year.missing")
            return None
        # A dual year gives the begin bound its first year and the end bound
        # its second; the bounds are computed in astronomical years.
        written = [int(part) for part in component.year.split("/")]
        written_year = written[0] if is_begin else written[-1]
        first_year, second_year = component.astronomical_years()
        base_year = first_year if is_begin else second_year

        gran = component.granularity

        if gran in (DateGranularity.MILLENNIUM, DateGranularity.CENTURY, DateGranularity.DECADE):
            first, last = _period_years(gran, written_year, bce=component.era == Era.BCE)
            return _dt(first if is_begin else last, is_begin)

        if gran == DateGranularity.DATE:
            return _calc_date_granularity(component, base_year, is_begin)

        if gran == DateGranularity.SEASON:
            if not component.season_system or not component.season:
                DateService._record(
                    errors,
                    "a seasonal component needs both a system and a season",
                    {"granularity": DateGranularity.SEASON.value},
                    code="dating.component.incomplete",
                )
                return None
            try:
                year_text = str(first_year) if first_year == second_year else f"{first_year}/{second_year}"
                start, end = SeasonCalculator.calculate_season_range(
                    year_text,
                    component.season_system,
                    component.season,
                    component.hemisphere,
                )
                return start if is_begin else end
            except (ValueError, NotImplementedError) as exc:
                logger.warning("Season calculation failed: %s", exc)
                DateService._record(
                    errors,
                    str(exc),
                    {"season": component.season, "system": component.season_system.value},
                    exc=exc,
                )
                return None

        if gran == DateGranularity.SEMESTER:
            sem = component.semester or (1 if is_begin else 2)
            ms, me = (1, 6) if sem == 1 else (7, 12)
            m = ms if is_begin else me
            d = 1 if is_begin else days_in_month(base_year, me)
            return Moment(base_year, m, d, 0 if is_begin else 23, 0 if is_begin else 59, 0 if is_begin else 59)

        if gran == DateGranularity.TRIMESTER:
            tri = component.trimester or (1 if is_begin else 4)
            quarters = {1: (1, 3), 2: (4, 6), 3: (7, 9), 4: (10, 12)}
            ms, me = quarters[tri]
            m = ms if is_begin else me
            d = 1 if is_begin else days_in_month(base_year, me)
            return Moment(base_year, m, d, 0 if is_begin else 23, 0 if is_begin else 59, 0 if is_begin else 59)

        if gran == DateGranularity.HOLIDAY:
            if not component.holiday:
                DateService._record(
                    errors,
                    "a holiday component needs a holiday code",
                    {"granularity": DateGranularity.HOLIDAY.value},
                    code="dating.component.incomplete",
                )
                return None
            return DateService._holiday_bound(component, base_year, is_begin, errors)

        DateService._record(
            errors,
            f"granularity {gran} is not handled",
            {"granularity": str(gran)},
            code="dating.granularity.unsupported",
        )
        return None


# ── Relative dates ────────────────────────────────────────────────────────

#: Calendars whose years and months are the Gregorian ones, or are reckoned as
#: such: the Buddhist and Japanese calendars number Gregorian years their own
#: way, and an age in a French Republican record is counted in solar years.
_GREGORIAN_RECKONED = frozenset(
    {CalendarType.GREGORIAN, CalendarType.BUDDHIST, CalendarType.JAPANESE, CalendarType.FRENCH_REPUBLICAN}
)

#: Day 0 of ``days_from_civil`` (1970-01-01) as a Julian Day Number.
_EPOCH_JDN = 2_440_588


def _shift(cal: CalendarType, value: Moment, amounts: dict[str, int], sign: int) -> Moment:
    """``value`` moved by the amounts of an offset, forward (+1) or back (-1).

    Years and months are counted in ``cal``, a day past the end of the month
    reached falling back to its last day; weeks, days and hours are the same
    length in every calendar. Years are added first, then months, then the rest.
    """
    year, month, day = _shift_calendar(
        cal, value.year, value.month, value.day, sign * amounts["years"], sign * amounts["months"]
    )
    moved = value.replace(year=year, month=month, day=day)
    return moved + timedelta(days=sign * (7 * amounts["weeks"] + amounts["days"]), hours=sign * amounts["hours"])


def _shift_calendar(
    cal: CalendarType, year: int, month: int, day: int, years: int, months: int
) -> tuple[int, int, int]:
    """A proleptic Gregorian day moved by whole years and months of ``cal``."""
    if years == 0 and months == 0:
        return year, month, day
    if cal in _GREGORIAN_RECKONED:
        return _add_months(year, month, day, 12 * years + months, days_in_month)
    if cal == CalendarType.JULIAN:
        julian = _julian_from_days(days_from_civil(year, month, day))
        moved = _add_months(*julian, 12 * years + months, _julian_month_length)
        return civil_from_days(_days_from_julian(*moved))
    icu_name = _ICU_CALENDAR_NAMES.get(cal)
    if icu_name is None:
        raise DatingError(
            "dating.relative.calendar_unsupported",
            {"calendar": cal.value},
            f"an offset cannot be counted in the {cal.value} calendar",
        )
    return _icu_shift(cal, icu_name, year, month, day, years, months)


def _add_months(year: int, month: int, day: int, months: int, month_length: Any) -> tuple[int, int, int]:
    """A date of a twelve-month calendar moved by ``months``, the day kept within the month."""
    new_year, index = divmod(12 * year + month - 1 + months, 12)
    return new_year, index + 1, min(day, month_length(new_year, index + 1))


def _julian_month_length(year: int, month: int) -> int:
    """Length of a month of the Julian calendar, every fourth year a leap year."""
    if month == 2:
        return 29 if year % 4 == 0 else 28
    return 30 if month in (4, 6, 9, 11) else 31


def _julian_from_days(days: int) -> tuple[int, int, int]:
    """The Julian date, astronomical year, of a day count from 1970-01-01.

    The arithmetic of the Julian Day Number, with floor division, which keeps
    it exact before the Julian period began in 4713 BC.
    """
    c = days + _EPOCH_JDN + 32082
    d = (4 * c + 3) // 1461
    e = c - 1461 * d // 4
    m = (5 * e + 2) // 153
    return d - 4800 + m // 10, m + 3 - 12 * (m // 10), e - (153 * m + 2) // 5 + 1


def _days_from_julian(year: int, month: int, day: int) -> int:
    """The day count from 1970-01-01 of a Julian date, astronomical year."""
    a = (14 - month) // 12
    y = year + 4800 - a
    m = month + 12 * a - 3
    return day + (153 * m + 2) // 5 + 365 * y + y // 4 - 32083 - _EPOCH_JDN


def _icu_shift(
    cal: CalendarType, icu_name: str, year: int, month: int, day: int, years: int, months: int
) -> tuple[int, int, int]:
    """A proleptic Gregorian day moved by years and months of an ICU calendar.

    The day is taken at noon, so no zone ICU applies moves it across midnight.
    """
    try:
        import icu
    except ImportError as exc:
        raise DatingError(
            "dating.conversion.failed",
            {"calendar": cal.value, "date": f"{year}/{month}/{day}"},
            "PyICU is needed to count years and months of this calendar",
        ) from exc
    try:
        gregorian = icu.GregorianCalendar(icu.Locale("en"))
        gregorian.setGregorianChange(_ICU_PROLEPTIC)
        gregorian.clear()
        gregorian.set(_ICU_EXTENDED_YEAR, year)
        gregorian.set(icu.Calendar.MONTH, month - 1)
        gregorian.set(icu.Calendar.DATE, day)
        gregorian.set(icu.Calendar.HOUR_OF_DAY, 12)
        target = icu.Calendar.createInstance(icu.Locale(f"en@calendar={icu_name}"))
        target.setTime(gregorian.getTime())
        if years:
            target.add(icu.Calendar.YEAR, years)
        if months:
            target.add(icu.Calendar.MONTH, months)
        gregorian.setTime(target.getTime())
        return (
            gregorian.get(_ICU_EXTENDED_YEAR),
            gregorian.get(icu.Calendar.MONTH) + 1,
            gregorian.get(icu.Calendar.DATE),
        )
    except Exception as exc:
        raise DatingError(
            "dating.conversion.failed",
            {"calendar": cal.value, "date": f"{year}/{month}/{day}"},
            f"ICU could not count {years} years and {months} months from {year}/{month}/{day}: {exc}",
        ) from exc


def _wall_clock(value: Moment, timezone_name: str | None) -> Moment:
    """The wall-clock moment of ``value`` in ``timezone_name`` (UTC without one).

    A moment that is already a wall-clock value is returned as it is: it was
    resolved without a zone, as the rest of its expression. Outside the years
    ``datetime`` reaches, the zone's earliest offset applies (``_zone_offset``).
    """
    if not value.utc:
        return value
    try:
        zone = ZoneInfo(timezone_name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    if 2 <= value.year <= 9998:
        return Moment.from_datetime(value.to_datetime().astimezone(zone).replace(tzinfo=None))
    naive = value.replace(utc=False)
    return naive + _zone_offset(naive, zone)


# ── Helper functions ──────────────────────────────────────────────────────


def chinese_lunar_months(year: int) -> list[tuple[int, int]] | None:
    """Lunar months of a Chinese year as ``(month, day_count)`` pairs.

    A leap month carries a negative number, e.g. ``-2`` is the leap 2nd month,
    which is how lunar-python identifies it. Returns None when lunar-python is
    absent, so callers can fall through to a coarser strategy.
    """
    try:
        from lunar_python import LunarYear
    except ImportError:
        return None

    try:
        # getMonths() spans the neighbouring years, so keep only this one.
        return [
            (month.getMonth(), month.getDayCount())
            for month in LunarYear.fromYear(year).getMonths()
            if month.getYear() == year
        ]
    except Exception as exc:
        logger.warning("lunar-python month listing failed for %d: %s", year, exc)
        return None


def dangi_lunar_months(year: int) -> list[tuple[int, int]] | None:
    """Lunar months of a Korean year as ``(month, day_count)`` pairs.

    The year is the Gregorian year the lunar year begins in, and a leap month
    carries a negative number, both as for the Chinese calendar. Returns None
    when PyICU is absent.
    """
    try:
        import icu
    except ImportError:
        return None

    try:
        extended = year + _icu_year_offset("dangi")
        source_cal = icu.Calendar.createInstance(icu.Locale("en@calendar=dangi"))
        source_cal.clear()
        source_cal.set(_ICU_EXTENDED_YEAR, extended)
        source_cal.set(icu.Calendar.MONTH, 0)
        source_cal.set(icu.Calendar.DATE, 1)

        months: list[tuple[int, int]] = []
        while source_cal.get(_ICU_EXTENDED_YEAR) == extended:
            number = source_cal.get(icu.Calendar.MONTH) + 1
            if source_cal.get(_ICU_IS_LEAP_MONTH):
                number = -number
            months.append((number, source_cal.getActualMaximum(icu.Calendar.DATE)))
            source_cal.add(icu.Calendar.MONTH, 1)
        return months
    except Exception as exc:
        logger.warning("ICU month listing failed for Dangi %d: %s", year, exc)
        return None


def _dangi_bounds(year: int, month: int | None, day: int | None) -> tuple[Moment, Moment] | None:
    """Exact Gregorian span of a Korean lunar year, month or day.

    Korean and Chinese lunar dates part ways when a new moon falls either side
    of midnight between the two meridians, so the span is read from ICU's dangi
    calendar rather than from the Chinese one.
    """
    months = dangi_lunar_months(year)
    if not months:
        return None

    def solar(m: int, d: int) -> Moment:
        return Moment(*_convert_to_gregorian(CalendarType.DANGI, year, m, d))

    try:
        if month is None:
            start = solar(months[0][0], 1)
            end = solar(*months[-1])
        else:
            day_count = next((count for number, count in months if number == month), None)
            if day_count is None:
                return None
            if day is None:
                start, end = solar(month, 1), solar(month, day_count)
            else:
                if day > day_count:
                    return None
                start = end = solar(month, day)
    except Exception as exc:
        logger.warning("ICU conversion failed for Dangi %d/%s/%s: %s", year, month, day, exc)
        return None

    return (
        start.replace(hour=0, minute=0, second=0),
        end.replace(hour=23, minute=59, second=59),
    )


def _chinese_bounds(year: int, month: int | None, day: int | None) -> tuple[Moment, Moment] | None:
    """Exact Gregorian span of a Chinese lunar year, month or day.

    A lunar month straddles two Gregorian months and a lunar year may hold
    thirteen months, so the span has to be read from the lunar calendar itself
    rather than approximated with Gregorian month lengths.
    """
    try:
        from lunar_python import Lunar
    except ImportError:
        return None

    months = chinese_lunar_months(year)
    if not months:
        return None

    def solar(m: int, d: int) -> Moment:
        s = Lunar.fromYmd(year, m, d).getSolar()
        return Moment(s.getYear(), s.getMonth(), s.getDay())

    try:
        if month is None:
            first_month = months[0][0]
            last_month, last_day = months[-1]
            start, end = solar(first_month, 1), solar(last_month, last_day)
        else:
            day_count = next((count for number, count in months if number == month), None)
            if day_count is None:
                return None
            if day is None:
                start, end = solar(month, 1), solar(month, day_count)
            else:
                if day > day_count:
                    return None
                start = end = solar(month, day)
    except Exception as exc:
        logger.warning("lunar-python conversion failed for Chinese %d/%s/%s: %s", year, month, day, exc)
        return None

    return (
        start.replace(hour=0, minute=0, second=0),
        end.replace(hour=23, minute=59, second=59),
    )


def _split_seconds(value: int | float) -> tuple[int, int]:
    """Split a possibly fractional second into whole seconds and microseconds.

    Sub-second precision is expressed as a decimal part of ``second`` rather
    than as a field of its own: it needs no new precision level, and a
    granularity of ``second`` already means "this instant".

    Rounding is guarded so a value such as 59.9999999 cannot carry into a
    sixtieth second, which ``datetime`` would reject: it saturates at the last
    representable instant of the minute instead.
    """
    whole = int(value)
    micro = round((value - whole) * 1_000_000)
    if micro >= 1_000_000:
        if whole >= 59:
            return 59, 999_999
        whole += 1
        micro -= 1_000_000
    return whole, micro


def _period_ordinal(year: int, size: int) -> int:
    """Ordinal of the supra-annual period a year belongs to, 1-based.

    Periods are counted from year 1, so the 19th century runs 1801-1900 and
    1900 belongs to it rather than to the 20th.
    """
    return (year - 1) // size + 1


def _to_utc(value: Moment | None, timezone_name: str | None) -> Moment | None:
    """Read a wall-clock moment in ``timezone_name`` and return its UTC instant.

    The stored bounds are instants, so a wall-clock value has to be placed in a
    zone first. Returns the value untouched when no zone is supplied or the
    value is already in UTC. An unknown identifier falls back to UTC rather than
    leaving the value unplaced, so every component of one expression yields
    comparable moments.
    """
    if value is None or not timezone_name or value.utc:
        return value
    try:
        zone = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError):
        logger.warning("Unknown timezone %r, falling back to UTC", timezone_name)
        return value.as_utc(timedelta(0))
    return value.as_utc(_zone_offset(value, zone))


def _zone_offset(value: Moment, zone: ZoneInfo) -> timedelta:
    """The offset of ``zone`` at a wall-clock moment.

    The time-zone database starts every zone on its local mean time, the
    offset of the meridian it stands on, and ``datetime`` reaches no further
    back than year 1. Before it, that same local mean time applies: the offset
    of year 1, which is also the one every year since has kept until the zone's
    first recorded change.
    """
    if 1 <= value.year <= 9999:
        reference = value.to_datetime()
    else:
        reference = datetime(1, 1, 2) if value.year < 1 else datetime(9999, 12, 30)
    offset = reference.replace(tzinfo=zone).utcoffset()
    return offset if offset is not None else timedelta(0)


def _parse_year_range(year: str) -> tuple[int, int]:
    """Parse "YYYY" or "YYYY/YYYY" into (year1, year2)."""
    if "/" in year:
        parts = year.split("/")
        return int(parts[0]), int(parts[1])
    y = int(year)
    return y, y


def _build_range(
    year1: int,
    year2: int,
    start_m: int,
    start_d: int,
    end_m: int,
    end_d: int,
    cross_year: bool,
) -> tuple[Moment, Moment]:
    """Build a range from month/day boundaries.

    A cross-year season given a single year begins in it and ends in the next.
    An end day past the length of its month is read as the month's last day.
    """
    start = Moment(year1, start_m, start_d, 0, 0, 0)
    ey = (year2 if year2 != year1 else year1 + 1) if cross_year else year1
    last_day = days_in_month(ey, end_m)
    end = Moment(ey, end_m, min(end_d, last_day), 23, 59, 59)
    return start, end


def _dt(year: int, is_begin: bool) -> Moment:
    """Full-year boundary moment."""
    return Moment(year, 1, 1, 0, 0, 0) if is_begin else Moment(year, 12, 31, 23, 59, 59)


#: Share of the unqualified interval each period qualifier keeps (spec #dating-fields).
_PERIOD_SHARES: dict[DateQualifier, tuple[float, float]] = {
    DateQualifier.EARLY: (0.0, 1 / 3),
    DateQualifier.MID: (1 / 3, 2 / 3),
    DateQualifier.LATE: (2 / 3, 1.0),
    DateQualifier.BEGINNING: (0.0, 0.15),
    DateQualifier.END: (0.85, 1.0),
}

#: Qualifiers that name a part of one day.
_DAY_PARTS = frozenset(
    {
        DateQualifier.MORNING,
        DateQualifier.AFTERNOON,
        DateQualifier.EVENING,
        DateQualifier.NIGHT,
        DateQualifier.DAWN,
        DateQualifier.DUSK,
    }
)

#: Calendars whose year cannot be grouped into decades, centuries or millennia:
#: a Japanese year counts from the start of an era. (A Maya long count has no
#: years at all: ``_resolve_long_count`` refuses every period.)
_NO_SUPRA_ANNUAL_PERIODS = frozenset({CalendarType.JAPANESE})

#: Months in a year of the calendars converted by convertdate. The others are
#: asked of ICU, which knows years of varying length.
_MONTHS_PER_YEAR: dict[CalendarType, int] = {
    CalendarType.JULIAN: 12,
    CalendarType.PERSIAN: 12,
    CalendarType.COPTIC: 13,
    CalendarType.FRENCH_REPUBLICAN: 13,
}


def _qualified_bound(start: Moment, end: Moment, qual: DateQualifier, is_begin: bool) -> Moment:
    """One bound of the share of ``[start, end]`` a period qualifier keeps.

    ``end`` is inclusive to the second, so the interval is one second longer
    than ``end - start``. A cut falls at the start of its day when the interval
    spans more than a day, on the second otherwise; the share before a cut
    ends one second before it.
    """
    low, high = _PERIOD_SHARES[qual]
    span = end - start + timedelta(seconds=1)

    def cut(share: float) -> Moment:
        point = start + span * share
        if span > timedelta(days=1):
            return Moment(point.year, point.month, point.day)
        return point.replace(microsecond=0)

    if is_begin:
        return start if low == 0 else cut(low)
    return end if high == 1 else cut(high) - timedelta(seconds=1)


def _period_years(gran: DateGranularity, year: int, *, bce: bool = False) -> tuple[int, int]:
    """First and last year of the decade, century or millennium holding ``year``.

    ``year`` is written as the sources write it, a positive number, and the
    result is astronomical (0 is 1 BC) and in chronological order. Centuries
    and millennia are counted from year 1; decades keep the common reading, the
    1930s being 1930 through 1939. There is no year 0, so the first decade of
    an era holds nine years.

    Before the common era the periods count backward from year 1 BC: the 1st
    century BC runs from 100 BC to 1 BC, the 40s BC from 49 BC to 40 BC.

    The years are those of whatever calendar ``year`` is expressed in.
    """
    if gran == DateGranularity.DECADE:
        tens = (year // 10) * 10
        low, high = max(1, tens), tens + 9
    else:
        size = 1000 if gran == DateGranularity.MILLENNIUM else 100
        ordinal = _period_ordinal(year, size)
        low, high = (ordinal - 1) * size + 1, ordinal * size
    if bce:
        return 1 - high, 1 - low
    return low, high


def _months_in_year(cal: CalendarType, year: int) -> int:
    """Number of months in a year of a non-Gregorian calendar, as the catalog numbers them.

    ICU keeps a slot for every month a year of the calendar may hold (Hebrew
    Adar I included), so its count is the highest slot of that year.
    """
    if cal in _MONTHS_PER_YEAR:
        return _MONTHS_PER_YEAR[cal]
    icu_name = _ICU_CALENDAR_NAMES.get(cal)
    if icu_name is not None:
        try:
            import icu
        except ImportError:
            return 12
        source_cal = icu.Calendar.createInstance(icu.Locale(f"en@calendar={icu_name}"))
        source_cal.set(year, 0, 1)
        return source_cal.getActualMaximum(icu.Calendar.MONTH) + 1
    return 12


#: Calendars whose months follow the moon: their bounds come from the lunar
#: calendar itself, not from a month number and a length.
_LUNISOLAR_CALENDARS = frozenset({CalendarType.CHINESE, CalendarType.DANGI})


def _lunisolar_bounds(cal: CalendarType, year: int, month: int | None, day: int | None) -> tuple[Moment, Moment] | None:
    """Gregorian span of a lunisolar year, month or day."""
    if cal == CalendarType.DANGI:
        return _dangi_bounds(year, month, day)
    return _chinese_bounds(year, month, day)


def _lunisolar_bounds_or_raise(cal: CalendarType, year: int, month: int | None) -> tuple[Moment, Moment]:
    """Gregorian span of a lunisolar year or month, or a conversion error."""
    bounds = _lunisolar_bounds(cal, year, month, None)
    if bounds is None:
        date = str(year) if month is None else f"{year}/{month}"
        raise DatingError(
            "dating.conversion.failed",
            {"calendar": cal.value, "date": date},
            f"the {cal.value} calendar has no bounds for {date}",
        )
    return bounds


def _day_before(cal: CalendarType, year: int, month: int) -> Moment:
    """The last second of the day before the first day of a source month."""
    gy, gm, gd = _convert_to_gregorian(cal, year, month, 1)
    last = Moment(gy, gm, gd) - timedelta(days=1)
    return last.replace(hour=23, minute=59, second=59)


def _source_year_bounds(cal: CalendarType, year: int) -> tuple[Moment, Moment]:
    """Gregorian span of a year of a non-Gregorian calendar.

    The year ends the day before the next one begins.
    """
    if cal in _LUNISOLAR_CALENDARS:
        return _lunisolar_bounds_or_raise(cal, year, None)
    gy, gm, gd = _convert_to_gregorian(cal, year, 1, 1)
    return Moment(gy, gm, gd), _day_before(cal, year + 1, 1)


def _source_month_bounds(cal: CalendarType, year: int, month: int) -> tuple[Moment, Moment]:
    """Gregorian span of a month of a non-Gregorian calendar.

    The month ends the day before the next one begins; the month after the last
    of the year is the first of the next year. A month the year does not hold is
    refused: the converters wrap it silently into the following year.
    """
    if cal in _LUNISOLAR_CALENDARS:
        return _lunisolar_bounds_or_raise(cal, year, month)

    count = _months_in_year(cal, year)
    if not 1 <= month <= count:
        raise DatingError(
            "dating.month.invalid",
            {"value": month},
            f"the {cal.value} year {year} has {count} months, not {month}",
        )
    gy, gm, gd = _convert_to_gregorian(cal, year, month, 1)
    following = (year + 1, 1) if month == count else (year, month + 1)
    return Moment(gy, gm, gd), _day_before(cal, *following)


def _apply_day_qualifier(
    year: int,
    month: int,
    day: int,
    qual: DateQualifier | None,
    is_begin: bool,
) -> Moment:
    """Apply time-of-day qualifiers to a specific date."""
    if qual == DateQualifier.MORNING:
        return Moment(year, month, day, 6 if is_begin else 12, 0, 0)
    if qual == DateQualifier.AFTERNOON:
        return Moment(year, month, day, 12 if is_begin else 18, 0, 0)
    if qual == DateQualifier.EVENING:
        return Moment(year, month, day, 18 if is_begin else 22, 0, 0)
    if qual == DateQualifier.NIGHT:
        if is_begin:
            return Moment(year, month, day, 22, 0, 0)

        nxt = Moment(year, month, day) + timedelta(days=1)
        return Moment(nxt.year, nxt.month, nxt.day, 6, 0, 0)
    if qual == DateQualifier.DAWN:
        return Moment(year, month, day, 5 if is_begin else 7, 0, 0)
    if qual == DateQualifier.DUSK:
        return Moment(year, month, day, 18 if is_begin else 20, 0, 0)
    return Moment(year, month, day, 0 if is_begin else 23, 0 if is_begin else 59, 0 if is_begin else 59)


def _effective_precision(component: DateComponent) -> str:
    """Infer the effective precision of a DATE-granularity component.

    The precision is determined by the most precise field that is populated:
    second > minute > hour > day > month > year.

    Args:
        component: A DateComponent with granularity=DATE.

    Returns:
        One of "second", "minute", "hour", "day", "month", "year".
    """
    if component.second is not None:
        return "second"
    if component.minute is not None:
        return "minute"
    if component.hour is not None:
        return "hour"
    if component.day is not None:
        return "day"
    if component.month is not None:
        return "month"
    return "year"


def _calc_date_granularity(
    component: DateComponent,
    base_year: int,
    is_begin: bool,
) -> Moment | None:
    """Calculate a moment for the unified DATE granularity, qualifier ignored.

    Infers precision from populated fields: the whole year, month or day, or
    the stated time filled out to the precision it reaches.

    Args:
        component: DateComponent with granularity=DATE.
        base_year: Resolved Gregorian year.
        is_begin: True for date_begin, False for date_end.

    Returns:
        Datetime or None.
    """
    precision = _effective_precision(component)

    if precision == "year":
        return _dt(base_year, is_begin)

    if precision == "month":
        month = component.month or (1 if is_begin else 12)
        d = 1 if is_begin else days_in_month(base_year, month)
        return Moment(base_year, month, d, 0 if is_begin else 23, 0 if is_begin else 59, 0 if is_begin else 59)

    if precision == "day":
        month = component.month or 1
        day = component.day or 1
        return _apply_day_qualifier(base_year, month, day, None, is_begin)

    # hour, minute, or second precision
    month = component.month or 1
    day = component.day or 1
    h = component.hour if component.hour is not None else (0 if is_begin else 23)
    mi = component.minute if component.minute is not None else (0 if is_begin else 59)
    raw = component.second if component.second is not None else (0 if is_begin else 59)
    s, micro = _split_seconds(raw)
    return Moment(base_year, month, day, h, mi, s, micro)


def _find_solar_longitude_date(year: int, target_longitude: float) -> Moment:
    """Find date when the sun reaches a target ecliptic longitude (binary search via ephem)."""
    import ephem  # noqa: F811

    def _sun_ecl_lon(when: float) -> float:
        """Return the Sun's ecliptic longitude of date, in degrees, at an ephem date.

        A solar term is defined on the ecliptic of its own date. ``Ecliptic``
        defaults to the J2000 equinox, which precession moves by a day every
        seventy years or so: a term in 1500 came out a week early.
        """
        sun = ephem.Sun()
        sun.compute(ephem.Date(when))
        ecl = ephem.Ecliptic(sun, epoch=ephem.Date(when))
        return math.degrees(float(ecl.lon))

    approx_month = int(((target_longitude + 80) % 360) / 30) + 1
    sm = max(1, approx_month - 1)
    em = min(12, approx_month + 2)

    start = _ephem_date(Moment(year, sm, 1))
    end = _ephem_date(Moment(year + 1, 2, 1)) if em >= 12 else _ephem_date(Moment(year, em, 28))

    for _ in range(60):
        mid = (start + end) / 2
        lon = _sun_ecl_lon(mid)
        diff = (lon - target_longitude + 180) % 360 - 180
        if abs(diff) < 0.01:
            break
        if diff > 0:
            end = mid
        else:
            start = mid

    return _moment_from_ephem(mid)


#: ephem counts days from 1899-12-31T12:00 UT (the Dublin Julian date).
_DUBLIN_JD = 2_415_020.0


def _ephem_date(moment: Moment) -> float:
    """The ephem date of a wall-clock moment read as UT.

    Dates are handed to ephem as numbers: it reads a date *string* in the
    Julian calendar before 1582.
    """
    return moment.julian_day() - _DUBLIN_JD


def _moment_from_ephem(value: float) -> Moment:
    """The proleptic Gregorian moment of an ephem date, as a UT wall-clock value.

    ``ephem.Date.datetime()`` returns the Julian calendar's fields before 1582,
    which ``datetime`` reads as Gregorian; the Julian day carries no calendar.
    """
    return Moment.from_julian_day(float(value) + _DUBLIN_JD, utc=False)


__all__ = [
    "DateService",
    "SeasonCalculator",
    "chinese_lunar_months",
    "dangi_lunar_months",
    "format_date_localized",
]

"""Bounds of seasons, qualified periods and non-Gregorian periods (spec #dating-bounds).

Every expected value is computed here from the libraries or from the stated
rule, never copied from the resolver's output: a season from ``ephem`` and a
day-by-day scan of the sun's longitude, a month or a year end from the last day
ICU or convertdate report for it.
"""

from __future__ import annotations

import calendar
import math
from datetime import timedelta

import pytest

from datation.model import (
    CalendarType,
    DateComponent,
    DateDetails,
    DateGranularity,
    DateQualifier,
    DateQuality,
    Hemisphere,
    SeasonSystem,
)
from datation.moment import Moment
from datation.seasons import CROSS_YEAR_SEASONS
from datation.service import DateService, SeasonCalculator, _icu_year_offset

ephem = pytest.importorskip("ephem")
icu = pytest.importorskip("icu")
convertdate = pytest.importorskip("convertdate")


# ── helpers ────────────────────────────────────────────────────────────────


def _bounds(**fields) -> tuple[Moment | None, Moment | None, list[str]]:
    """Resolve one component; return both bounds and the reason codes."""
    details = DateDetails(dates=[DateComponent(quality=DateQuality.SURE, **fields)])
    begin, end, reasons = DateService.resolve_with_reasons(details)
    return begin, end, [r.code for r in reasons]


def _day(value) -> Moment:
    return Moment(value.year, value.month, value.day)


def _last_second(day: Moment) -> Moment:
    return day.replace(hour=23, minute=59, second=59)


def _event_day(fn, year: int) -> Moment:
    """Day (UTC) of the first equinox or solstice ``fn`` finds in ``year``."""
    return _day(ephem.Date(fn(str(year))).datetime())


def _sun_longitude(moment: Moment) -> float:
    """The sun's longitude on the ecliptic of the date, which defines a solar term."""
    when = ephem.Date(moment.julian_day() - 2_415_020.0)
    sun = ephem.Sun()
    sun.compute(when)
    return math.degrees(float(ephem.Ecliptic(sun, epoch=when).lon))


def _term_day(year: int, longitude: float) -> Moment:
    """The day in ``year`` during which the sun reaches ``longitude``, by scanning days."""
    day = Moment(year, 1, 1)
    while day.year == year:
        before = _sun_longitude(day)
        after = _sun_longitude(day + timedelta(days=1))
        if (longitude - before) % 360 < (after - before) % 360:
            return day
        day += timedelta(days=1)
    raise AssertionError(f"longitude {longitude} not reached in {year}")


def _icu_to_gregorian(icu_name: str, year: int, month: int, day: int) -> Moment:
    source = icu.Calendar.createInstance(icu.Locale(f"en@calendar={icu_name}"))
    source.set(year, month - 1, day)
    greg = icu.GregorianCalendar(icu.Locale("en"))
    greg.setTime(source.getTime())
    return Moment(greg.get(icu.Calendar.YEAR), greg.get(icu.Calendar.MONTH) + 1, greg.get(icu.Calendar.DATE))


def _icu_month_last_day(icu_name: str, year: int, month: int) -> Moment:
    """Gregorian date of the last day ICU gives a month of a calendar."""
    source = icu.Calendar.createInstance(icu.Locale(f"en@calendar={icu_name}"))
    source.set(year, month - 1, 1)
    return _icu_to_gregorian(icu_name, year, month, source.getActualMaximum(icu.Calendar.DATE))


def _icu_last_month(icu_name: str, year: int) -> int:
    source = icu.Calendar.createInstance(icu.Locale(f"en@calendar={icu_name}"))
    source.set(year, 0, 1)
    return source.getActualMaximum(icu.Calendar.MONTH) + 1


def _share(start: Moment, end: Moment, low: float, high: float) -> tuple[Moment, Moment]:
    """The share ``[low, high]`` of an interval, cut as spec #dating-fields states."""
    span = end - start + timedelta(seconds=1)

    def cut(share: float) -> Moment:
        point = start + span * share
        return _day(point) if span > timedelta(days=1) else point.replace(microsecond=0)

    first = start if low == 0 else cut(low)
    last = end if high == 1 else cut(high) - timedelta(seconds=1)
    return first, last


_SHARES = {
    DateQualifier.EARLY: (0, 1 / 3),
    DateQualifier.MID: (1 / 3, 2 / 3),
    DateQualifier.LATE: (2 / 3, 1),
    DateQualifier.BEGINNING: (0, 0.15),
    DateQualifier.END: (0.85, 1),
}


# ── 135: a season that crosses the new year ────────────────────────────────


@pytest.mark.parametrize(
    ("hemisphere", "season", "starts", "ends"),
    [
        (Hemisphere.NORTH, "winter", ephem.next_winter_solstice, ephem.next_vernal_equinox),
        (Hemisphere.SOUTH, "summer", ephem.next_winter_solstice, ephem.next_vernal_equinox),
    ],
)
def test_a_single_year_is_the_year_the_season_begins_in(hemisphere, season, starts, ends):
    start, end = SeasonCalculator.calculate_season_range("2024", SeasonSystem.TEMPERATE_4, season, hemisphere)
    assert start == _event_day(starts, 2024)
    assert end == _last_second(_event_day(ends, 2025) - timedelta(days=1))


@pytest.mark.parametrize(
    ("hemisphere", "season", "starts", "ends"),
    [
        (Hemisphere.NORTH, "spring", ephem.next_vernal_equinox, ephem.next_summer_solstice),
        (Hemisphere.NORTH, "summer", ephem.next_summer_solstice, ephem.next_autumnal_equinox),
        (Hemisphere.NORTH, "autumn", ephem.next_autumnal_equinox, ephem.next_winter_solstice),
        (Hemisphere.SOUTH, "autumn", ephem.next_vernal_equinox, ephem.next_summer_solstice),
        (Hemisphere.SOUTH, "winter", ephem.next_summer_solstice, ephem.next_autumnal_equinox),
        (Hemisphere.SOUTH, "spring", ephem.next_autumnal_equinox, ephem.next_winter_solstice),
    ],
)
def test_an_astronomical_season_ends_the_day_before_the_next(hemisphere, season, starts, ends):
    """A3. A dual year does not move a season that stays within one year."""
    for year in ("2024", "2024/2025"):
        start, end = SeasonCalculator.calculate_season_range(year, SeasonSystem.TEMPERATE_4, season, hemisphere)
        assert start == _event_day(starts, 2024), year
        assert end == _last_second(_event_day(ends, 2024) - timedelta(days=1)), year


@pytest.mark.parametrize(("term", "longitude", "next_longitude"), [("dongzhi", 270, 285), ("dahan", 300, 315)])
def test_a_solar_term_ends_the_day_before_the_next_even_across_a_turn_of_order(term, longitude, next_longitude):
    """dongzhi crosses the Gregorian year; dahan is followed by lichun, the first of the order."""
    start, end = SeasonCalculator.calculate_season_range("2024", SeasonSystem.CHINESE_24, term)
    assert start == _term_day(2024, longitude)
    following = _term_day(2024, next_longitude)
    if following <= start:
        following = _term_day(2025, next_longitude)
    assert end == _last_second(following - timedelta(days=1))
    assert end - start < timedelta(days=17)


def test_shishira_lies_within_one_year():
    assert "shishira" not in CROSS_YEAR_SEASONS.get("indian_6", set())
    start, end = SeasonCalculator.calculate_season_range("2024", SeasonSystem.INDIAN_6, "shishira")
    assert (start.year, end.year) == (2024, 2024)


# ── 136: February ends on its last day ─────────────────────────────────────


@pytest.mark.parametrize(
    ("system", "season", "year", "february_of"),
    [
        (SeasonSystem.TROPICAL_3, "cool", "2023", 2024),
        (SeasonSystem.INDIAN_6, "shishira", "2024", 2024),
        (SeasonSystem.OJIBWE_6, "onaabani_giizis", "2024", 2024),
        (SeasonSystem.OJIBWE_6, "onaabani_giizis", "2023", 2023),
    ],
)
def test_a_season_ending_in_february_ends_on_its_last_day(system, season, year, february_of):
    _, end = SeasonCalculator.calculate_season_range(year, system, season)
    assert end == Moment(february_of, 2, calendar.monthrange(february_of, 2)[1], 23, 59, 59)


# ── 137: a qualifier applies to every granularity ──────────────────────────


_QUALIFIABLE = [
    pytest.param({"granularity": DateGranularity.DATE, "year": "1985"}, id="year"),
    pytest.param({"granularity": DateGranularity.MILLENNIUM, "year": "1985"}, id="millennium"),
    pytest.param({"granularity": DateGranularity.CENTURY, "year": "1850"}, id="century"),
    pytest.param({"granularity": DateGranularity.DECADE, "year": "1930"}, id="decade"),
    pytest.param({"granularity": DateGranularity.DATE, "year": "1940", "month": 5}, id="month"),
    pytest.param({"granularity": DateGranularity.DATE, "year": "1944", "month": 6, "day": 20}, id="day"),
    pytest.param({"granularity": DateGranularity.DATE, "year": "1944", "month": 6, "day": 20, "hour": 9}, id="hour"),
    pytest.param({"granularity": DateGranularity.SEMESTER, "year": "1985", "semester": 2}, id="semester"),
    pytest.param({"granularity": DateGranularity.TRIMESTER, "year": "1985", "trimester": 3}, id="trimester"),
    pytest.param(
        {
            "granularity": DateGranularity.SEASON,
            "year": "1944",
            "season_system": SeasonSystem.TEMPERATE_4,
            "season": "winter",
            "hemisphere": Hemisphere.NORTH,
        },
        id="season",
    ),
    pytest.param({"granularity": DateGranularity.HOLIDAY, "year": "1985", "holiday": "christmas"}, id="holiday"),
    pytest.param({"calendar": CalendarType.HEBREW, "granularity": DateGranularity.DATE, "year": "5784"}, id="hebrew"),
    pytest.param(
        {"calendar": CalendarType.JULIAN, "granularity": DateGranularity.CENTURY, "year": "1700"}, id="julian-century"
    ),
]


@pytest.mark.parametrize("qualifier", list(_SHARES))
@pytest.mark.parametrize("fields", _QUALIFIABLE)
def test_a_period_qualifier_keeps_its_share_of_the_unqualified_interval(fields, qualifier):
    """A1: thirds for early/mid/late, 15 % for beginning/end, everywhere."""
    start, end, _ = _bounds(**fields)
    assert start is not None and end is not None
    begin, finish, reasons = _bounds(**fields, qualifier=qualifier)
    assert reasons == []
    assert (begin, finish) == _share(start, end, *_SHARES[qualifier])


def test_beginning_of_a_month_is_fifteen_percent_not_three_days():
    """March has 31 days: 15 % reaches into the fifth day."""
    begin, end, _ = _bounds(granularity=DateGranularity.DATE, qualifier=DateQualifier.BEGINNING, year="1985", month=3)
    assert begin == Moment(1985, 3, 1)
    assert end == _last_second(_day(Moment(1985, 3, 1) + timedelta(days=31) * 0.15) - timedelta(days=1))


def test_the_thirds_of_a_day_fall_on_the_hour():
    fields = {"granularity": DateGranularity.DATE, "year": "1944", "month": 6, "day": 20}
    assert _bounds(**fields, qualifier=DateQualifier.MID)[:2] == (
        Moment(1944, 6, 20, 8),
        Moment(1944, 6, 20, 15, 59, 59),
    )


def test_a_part_of_the_day_applies_to_a_non_gregorian_day():
    begin, end, reasons = _bounds(
        calendar=CalendarType.HEBREW,
        granularity=DateGranularity.DATE,
        qualifier=DateQualifier.AFTERNOON,
        year="5784",
        month=8,
        day=15,
    )
    day = _icu_to_gregorian("hebrew", 5784, 8, 15)
    assert reasons == []
    assert (begin, end) == (day.replace(hour=12), day.replace(hour=18))


@pytest.mark.parametrize(
    "fields",
    [
        {"granularity": DateGranularity.DATE, "year": "1985", "month": 3},
        {"granularity": DateGranularity.DECADE, "year": "1930"},
    ],
)
def test_a_part_of_the_day_needs_a_date_known_to_the_day(fields):
    begin, end, reasons = _bounds(**fields, qualifier=DateQualifier.MORNING)
    assert (begin, end) == (None, None)
    assert reasons == ["dating.component.incomplete"]


def test_a_stated_time_prevails_over_a_part_of_the_day():
    fields = {"granularity": DateGranularity.DATE, "year": "1944", "month": 6, "day": 20, "hour": 9}
    assert _bounds(**fields, qualifier=DateQualifier.EVENING)[:2] == _bounds(**fields)[:2]


# ── 138: supra-annual periods in the source calendar's years ───────────────


def test_a_julian_century_is_counted_in_julian_years():
    from convertdate import julian

    begin, end, reasons = _bounds(calendar=CalendarType.JULIAN, granularity=DateGranularity.CENTURY, year="1700")
    assert reasons == []
    assert begin == Moment(*julian.to_gregorian(1601, 1, 1))
    assert end == _last_second(Moment(*julian.to_gregorian(1701, 1, 1)) - timedelta(days=1))


def test_a_hebrew_decade_is_counted_in_hebrew_years():
    begin, end, reasons = _bounds(calendar=CalendarType.HEBREW, granularity=DateGranularity.DECADE, year="5784")
    assert reasons == []
    assert begin == _icu_to_gregorian("hebrew", 5780, 1, 1)
    assert end == _last_second(_icu_month_last_day("hebrew", 5789, _icu_last_month("hebrew", 5789)))


@pytest.mark.parametrize("calendar_type", [CalendarType.JAPANESE, CalendarType.MAYA_LONG_COUNT])
@pytest.mark.parametrize("granularity", [DateGranularity.DECADE, DateGranularity.CENTURY, DateGranularity.MILLENNIUM])
def test_an_era_year_has_no_decade_century_or_millennium(calendar_type, granularity):
    # A Japanese year is counted from an era, which it must name (201).
    era = "showa_1926" if calendar_type == CalendarType.JAPANESE else None
    begin, end, reasons = _bounds(calendar=calendar_type, granularity=granularity, year="6", era=era)
    assert (begin, end) == (None, None)
    assert reasons == ["dating.granularity.unsupported"]


# ── 139: month and year ends in the source calendar ────────────────────────


@pytest.mark.parametrize(
    ("calendar_type", "icu_name", "year", "month"),
    [
        (CalendarType.ISLAMIC_CIVIL, "islamic-civil", 1445, 9),
        (CalendarType.ISLAMIC_UMALQURA, "islamic-umalqura", 1445, 12),
        (CalendarType.HEBREW, "hebrew", 5783, 5),  # Shevat, in a common year: slot 6 is absent
        (CalendarType.HEBREW, "hebrew", 5783, 13),  # Elul of a common year
        (CalendarType.HEBREW, "hebrew", 5784, 13),  # Elul of a leap year
        (CalendarType.ETHIOPIAN, "ethiopic", 2016, 13),
        (CalendarType.INDIAN, "indian", 1946, 12),
    ],
)
def test_an_icu_month_ends_on_its_last_day(calendar_type, icu_name, year, month):
    begin, end, reasons = _bounds(calendar=calendar_type, granularity=DateGranularity.DATE, year=str(year), month=month)
    assert reasons == []
    assert begin == _icu_to_gregorian(icu_name, year, month, 1)
    assert end == _last_second(_icu_month_last_day(icu_name, year, month))


@pytest.mark.parametrize(
    ("calendar_type", "icu_name", "year"),
    [
        (CalendarType.HEBREW, "hebrew", 5784),
        (CalendarType.HEBREW, "hebrew", 5783),
        (CalendarType.ETHIOPIAN, "ethiopic", 2016),
        (CalendarType.ISLAMIC_CIVIL, "islamic-civil", 1445),
    ],
)
def test_an_icu_year_ends_on_the_last_day_of_its_last_month(calendar_type, icu_name, year):
    _, end, reasons = _bounds(calendar=calendar_type, granularity=DateGranularity.DATE, year=str(year))
    assert reasons == []
    assert end == _last_second(_icu_month_last_day(icu_name, year, _icu_last_month(icu_name, year)))


def test_a_persian_year_and_month_end_on_their_last_day():
    from convertdate import persian

    _, year_end, _ = _bounds(calendar=CalendarType.PERSIAN, granularity=DateGranularity.DATE, year="1402")
    assert year_end == _last_second(Moment(*persian.to_gregorian(1402, 12, persian.month_length(1402, 12))))
    for month in (7, 12):  # month 13 does not exist: convertdate reads it a day late
        _, month_end, _ = _bounds(
            calendar=CalendarType.PERSIAN, granularity=DateGranularity.DATE, year="1402", month=month
        )
        assert month_end == _last_second(
            Moment(*persian.to_gregorian(1402, month, persian.month_length(1402, month)))
        ), month


def test_a_coptic_year_ends_after_its_thirteenth_month():
    from convertdate import coptic

    _, end, _ = _bounds(calendar=CalendarType.COPTIC, granularity=DateGranularity.DATE, year="1740")
    assert end == _last_second(Moment(*coptic.to_gregorian(1741, 1, 1)) - timedelta(days=1))


def test_a_month_the_year_does_not_hold_is_refused():
    """The converters wrap a thirteenth Hijri month silently into the next year."""
    begin, end, reasons = _bounds(
        calendar=CalendarType.ISLAMIC_CIVIL, granularity=DateGranularity.DATE, year="1445", month=13
    )
    assert (begin, end) == (None, None)
    assert reasons == ["dating.month.invalid"]


# ── 141: the Korean lunisolar calendar ─────────────────────────────────────


_ICU_EXTENDED_YEAR = 19
_ICU_IS_LEAP_MONTH = 22


def _dangi_day(year: int, month: int, day: int) -> Moment:
    """Gregorian date of a Korean lunar day, addressed by ICU's extended year."""
    source = icu.Calendar.createInstance(icu.Locale("en@calendar=dangi"))
    source.clear()
    source.set(_ICU_EXTENDED_YEAR, year + _icu_year_offset("dangi"))
    source.set(icu.Calendar.MONTH, abs(month) - 1)
    source.set(_ICU_IS_LEAP_MONTH, 1 if month < 0 else 0)
    source.set(icu.Calendar.DATE, day)
    greg = icu.GregorianCalendar(icu.Locale("en"))
    greg.setTime(source.getTime())
    return Moment(greg.get(icu.Calendar.YEAR), greg.get(icu.Calendar.MONTH) + 1, greg.get(icu.Calendar.DATE))


@pytest.mark.parametrize("year", [1997, 2024, 2025])
def test_a_dangi_year_is_the_gregorian_year_it_begins_in(year):
    begin, end, reasons = _bounds(calendar=CalendarType.DANGI, granularity=DateGranularity.DATE, year=str(year))
    assert reasons == []
    assert begin == _dangi_day(year, 1, 1)
    assert end == _last_second(_dangi_day(year + 1, 1, 1) - timedelta(days=1))


def test_a_dangi_day_follows_the_korean_moon_not_the_chinese_one():
    """Seollal 1997 falls a day after the Chinese new year."""
    korean, _, reasons = _bounds(
        calendar=CalendarType.DANGI, granularity=DateGranularity.DATE, year="1997", month=1, day=1
    )
    chinese, _, _ = _bounds(
        calendar=CalendarType.CHINESE, granularity=DateGranularity.DATE, year="1997", month=1, day=1
    )
    assert reasons == []
    assert korean == _dangi_day(1997, 1, 1)
    assert korean == chinese + timedelta(days=1)


def test_a_dangi_leap_month_is_numbered_negatively():
    begin, end, reasons = _bounds(
        calendar=CalendarType.DANGI, granularity=DateGranularity.DATE, year="2025", month=-6
    )
    assert reasons == []
    assert begin == _dangi_day(2025, -6, 1)
    assert end == _last_second(_dangi_day(2025, 7, 1) - timedelta(days=1))


def test_a_dangi_year_holds_twelve_or_thirteen_months():
    from datation.service import dangi_lunar_months

    assert [number for number, _ in dangi_lunar_months(2024)] == list(range(1, 13))
    assert [number for number, _ in dangi_lunar_months(2025)] == [1, 2, 3, 4, 5, 6, -6, 7, 8, 9, 10, 11, 12]
    for year in (1997, 2024, 2025):
        for number, day_count in dangi_lunar_months(year):
            assert day_count in (29, 30)
            assert _dangi_day(year, number, day_count) + timedelta(days=1) == _dangi_day(
                year, number, 1
            ) + timedelta(days=day_count)


def test_a_dangi_decade_is_counted_in_gregorian_aligned_years():
    begin, end, reasons = _bounds(calendar=CalendarType.DANGI, granularity=DateGranularity.DECADE, year="2024")
    assert reasons == []
    assert begin == _dangi_day(2020, 1, 1)
    assert end == _last_second(_dangi_day(2030, 1, 1) - timedelta(days=1))

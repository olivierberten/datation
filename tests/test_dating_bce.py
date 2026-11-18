"""Dates before the common era, and the three defects found on the way to them.

A year is written as the sources write it, with ``era: "bce"`` when it lies
before year 1; the bounds are computed in astronomical years, where 44 BC is
-43. Expected values are computed here from convertdate, zoneinfo and ephem's
own calendar, never read back from the service.

198, 199 and 200 sat on the path every date before 1582 takes: ICU and ephem
both answer in the Julian calendar before the reform, and the solar terms were
measured on the J2000 ecliptic.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from datation.errors import DatingError
from datation.model import (
    CalendarType,
    DateComponent,
    DateDetails,
    DateQuality,
    Era,
)
from datation.moment import MAX_ABS_YEAR, Moment
from datation.service import DateService

convertdate = pytest.importorskip("convertdate")
ephem = pytest.importorskip("ephem")
pytest.importorskip("icu")

from convertdate import gregorian, hebrew, julian  # noqa: E402


def _details(**fields) -> DateDetails:
    return DateDetails.from_dict({"dates": [{"quality": "sure", **fields}]})


def _bounds(zone: str = "UTC", **fields) -> tuple[Moment | None, Moment | None, list[str]]:
    begin, end, reasons = DateService.resolve_with_reasons(_details(**fields), zone)
    return begin, end, [reason.code for reason in reasons]


def _day(year: int, month: int, day: int) -> tuple[Moment, Moment]:
    return Moment(year, month, day, utc=True), Moment(year, month, day, 23, 59, 59, utc=True)


def _years(first: int, last: int) -> tuple[Moment, Moment]:
    return Moment(first, 1, 1, utc=True), Moment(last, 12, 31, 23, 59, 59, utc=True)


# ── Writing a year before the common era ───────────────────────────────


class TestTheEraIsWrittenNotSigned:
    def test_44_bc_is_astronomical_minus_43(self):
        begin, end, reasons = _bounds(year="44", era="bce", month=3, day=15)
        assert reasons == []
        assert (begin, end) == _day(1 - 44, 3, 15)

    def test_a_julian_date_before_the_common_era(self):
        """The Ides of March, 44 BC, in the calendar Caesar used."""
        begin, _, reasons = _bounds(year="44", era="bce", month=3, day=15, calendar="julian")
        assert reasons == []
        assert begin == Moment(*julian.to_gregorian(1 - 44, 3, 15), utc=True)

    def test_a_whole_year(self):
        begin, end, _ = _bounds(year="500", era="bce")
        assert (begin, end) == _years(1 - 500, 1 - 500)

    def test_the_era_round_trips(self):
        details = _details(year="44", era="bce")
        assert details.dates[0].era == Era.BCE
        assert DateDetails.from_dict(details.to_dict()) == details

    @pytest.mark.parametrize("year", ["-44", "0", "+44", "44 BC"])
    def test_a_signed_or_zero_year_is_refused(self, year):
        with pytest.raises(DatingError) as caught:
            _details(year=year)
        assert caught.value.code == "dating.year.invalid"

    def test_year_zero_is_refused_before_the_common_era_too(self):
        with pytest.raises(DatingError) as caught:
            _details(year="0", era="bce")
        assert caught.value.code == "dating.year.invalid"

    def test_a_year_beyond_the_stored_range_is_refused(self):
        with pytest.raises(DatingError) as caught:
            _details(year=str(MAX_ABS_YEAR + 1), era="bce")
        assert caught.value.code == "dating.year.invalid"

    def test_a_calendar_with_its_own_epoch_takes_no_era(self):
        with pytest.raises(DatingError) as caught:
            _details(year="3000", era="bce", calendar="hebrew")
        assert caught.value.code == "dating.era.unsupported"

    def test_a_maya_long_count_may_start_at_zero(self):
        """A long count counts from 0.0.0.0.0; every other calendar counts its years from 1."""
        component = DateComponent(quality=DateQuality.SURE, calendar=CalendarType.MAYA_LONG_COUNT, year="0.0.0.0.0")
        assert component.long_count().places == (0, 0, 0, 0, 0)

    def test_a_holiday_before_the_common_era_has_no_occurrence(self):
        _, _, reasons = _bounds(year="44", era="bce", granularity="holiday", holiday="easter")
        assert reasons == ["dating.holiday.unknown"]

    def test_a_calendar_whose_epoch_lies_before_ours(self):
        """Hebrew year 3000 began in 761 BC: no era written, a date before ours computed."""
        begin, _, reasons = _bounds(year="3000", calendar="hebrew")
        assert reasons == []
        assert begin == Moment(*hebrew.to_gregorian(3000, 7, 1), utc=True)


# ── Periods counted backward from 1 BC ────────────────────────────────


class TestPeriodsBeforeTheCommonEra:
    def test_the_first_century_bc_runs_from_100_bc_to_1_bc(self):
        begin, end, _ = _bounds(year="44", era="bce", granularity="century")
        assert (begin, end) == _years(1 - 100, 1 - 1)

    def test_the_40s_bc_run_from_49_bc_to_40_bc(self):
        begin, end, _ = _bounds(year="44", era="bce", granularity="decade")
        assert (begin, end) == _years(1 - 49, 1 - 40)

    def test_the_first_decade_bc_has_nine_years(self):
        begin, end, _ = _bounds(year="5", era="bce", granularity="decade")
        assert (begin, end) == _years(1 - 9, 1 - 1)

    def test_the_first_decade_ad_has_nine_years(self):
        """There is no year 0 to begin it; it used to resolve to nothing."""
        begin, end, reasons = _bounds(year="5", granularity="decade")
        assert reasons == []
        assert (begin, end) == _years(1, 9)

    def test_the_third_millennium_bc(self):
        begin, end, _ = _bounds(year="2500", era="bce", granularity="millennium")
        assert (begin, end) == _years(1 - 3000, 1 - 2001)

    def test_a_julian_century_bc(self):
        begin, end, _ = _bounds(year="44", era="bce", granularity="century", calendar="julian")
        assert begin == Moment(*julian.to_gregorian(1 - 100, 1, 1), utc=True)
        last = Moment(*julian.to_gregorian(1 - 1 + 1, 1, 1), utc=True) - timedelta(seconds=1)
        assert end == last

    def test_a_dual_year_before_the_common_era(self):
        """Winter 45/44 BC begins in 45 BC and ends in 44 BC."""
        begin, end, reasons = _bounds(
            year="45/44",
            era="bce",
            granularity="season",
            season_system="tropical_2",
            season="dry",
        )
        assert reasons == []
        assert begin.year == 1 - 45
        assert end.year == 1 - 44

    def test_a_half_year_bc(self):
        begin, end, _ = _bounds(year="44", era="bce", granularity="semester", semester=2)
        assert (begin, end) == (Moment(-43, 7, 1, utc=True), Moment(-43, 12, 31, 23, 59, 59, utc=True))


# ── Time zones before year 1 ───────────────────────────────────────────


class TestLocalMeanTimeBeforeYearOne:
    def test_the_zone_keeps_its_offset_of_year_1(self):
        offset = datetime(1, 1, 2, tzinfo=ZoneInfo("Europe/Brussels")).utcoffset()
        begin, _, _ = _bounds("Europe/Brussels", year="44", era="bce", month=3, day=15)
        assert begin == Moment(-43, 3, 15, utc=True) - offset


# ── 198: ICU before 1582 ───────────────────────────────────────────────


class TestIcuIsProleptic:
    def test_a_hebrew_date_before_1582_lands_on_its_gregorian_day(self):
        """1 Tishri 5000 is 8 September 1239; ICU's hybrid calendar said the 1st."""
        begin, _, reasons = _bounds(year="5000", month=1, day=1, calendar="hebrew")
        assert reasons == []
        assert begin == Moment(*hebrew.to_gregorian(5000, 7, 1), utc=True)

    def test_a_buddhist_date_keeps_its_gregorian_month_and_day(self):
        """The Buddhist year is the Gregorian one plus 543, month and day unchanged."""
        begin, _, _ = _bounds(year="2000", month=3, day=1, calendar="buddhist")
        assert begin == Moment(2000 - 543, 3, 1, utc=True)


# ── 199 and 200: ephem before 1582 ─────────────────────────────────────


def _vernal_equinox_day(year: int) -> Moment:
    """The equinox day, read in ephem's own calendar and converted by convertdate.

    ephem names a date before 1582 in the Julian calendar; ``tuple()`` returns
    those fields as they are.
    """
    y, m, d, *_ = ephem.Date(ephem.next_vernal_equinox(str(year))).tuple()
    if (y, m, d) < (1582, 10, 15):
        y, m, d = julian.to_gregorian(y, m, d)
    return Moment(y, m, d, utc=True)


class TestSeasonsBefore1582:
    def test_spring_1500_begins_on_the_equinox(self):
        """It began on 11 March: ephem's Julian date read as Gregorian."""
        begin, _, _ = _bounds(
            year="1500", granularity="season", season_system="temperate_4", season="spring", hemisphere="north"
        )
        assert begin == _vernal_equinox_day(1500)

    def test_spring_44_bc_begins_on_the_equinox(self):
        begin, _, reasons = _bounds(
            year="44",
            era="bce",
            granularity="season",
            season_system="temperate_4",
            season="spring",
            hemisphere="north",
        )
        assert reasons == []
        assert begin == _vernal_equinox_day(1 - 44)


class TestSolarTermsOnTheEclipticOfDate:
    @pytest.mark.parametrize("year", [1500, 1 - 44])
    def test_chunfen_begins_on_the_vernal_equinox(self, year):
        """Chunfen is the sun at 0° on the ecliptic of its date: the equinox itself.

        Measured on the J2000 ecliptic, it came a week early in 1500 and nearly
        a month early in 44 BC.
        """
        begin, _, reasons = _bounds(
            year=str(year) if year > 0 else str(1 - year),
            era=None if year > 0 else "bce",
            granularity="season",
            season_system="chinese_24",
            season="chunfen",
        )
        assert reasons == []
        assert begin == _vernal_equinox_day(year)


def test_gregorian_month_lengths_are_used_for_the_months_of_any_year():
    begin, end, _ = _bounds(year="45", era="bce", month=2)
    assert end == Moment(1 - 45, 2, gregorian.month_length(1 - 45, 2), 23, 59, 59, utc=True)
    assert begin == Moment(1 - 45, 2, 1, utc=True)

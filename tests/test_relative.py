"""Dates counted from another: "the groom is 24", "died aged 68 years 3 months 14 days".

An offset is in completed units, as an age is, and counted between calendar
days (clock hours for an offset in hours). Expected values are computed here
with dateutil's ``relativedelta`` and convertdate, never read back from the
service.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from dateutil.relativedelta import relativedelta

from datation.errors import DatingError
from datation.model import (
    MAX_RELATIVE_DEPTH,
    DateComponent,
    DateDetails,
    DateGranularity,
    DateQuality,
    OffsetDirection,
    RelativeOffset,
)
from datation.moment import Moment
from datation.service import DateService


def _day(value: date) -> tuple[Moment, Moment]:
    return Moment(value.year, value.month, value.day, utc=True), Moment(
        value.year, value.month, value.day, 23, 59, 59, utc=True
    )


def _relative(offset: dict, reference: dict | list, **fields) -> dict:
    dates = reference if isinstance(reference, list) else [reference]
    return {
        "dates": [
            {"quality": "sure", "granularity": "relative", "offset": offset, "reference": {"dates": dates}, **fields}
        ]
    }


def _bounds(data: dict, zone: str = "UTC") -> tuple[Moment | None, Moment | None, list[str]]:
    begin, end, reasons = DateService.resolve_with_reasons(DateDetails.from_dict(data), zone)
    return begin, end, [reason.code for reason in reasons]


WEDDING = {"quality": "sure", "year": "1890", "month": 5, "day": 12}


class TestAnAgeInYears:
    def test_the_groom_is_24(self):
        """Born between the day after his 25th-birthday-to-be and his 24th."""
        wedding = date(1890, 5, 12)
        begin, end, reasons = _bounds(_relative({"years": 24, "direction": "before"}, WEDDING))
        assert reasons == []
        assert begin == _day(wedding - relativedelta(years=25) + timedelta(days=1))[0]
        assert end == _day(wedding - relativedelta(years=24))[1]

    def test_an_offset_to_the_day_names_one_day(self):
        death = date(1890, 3, 3)
        data = _relative(
            {"years": 68, "months": 3, "days": 14, "direction": "before"}, {**WEDDING, "month": 3, "day": 3}
        )
        begin, end, reasons = _bounds(data)
        assert reasons == []
        assert (begin, end) == _day(death - relativedelta(years=68, months=3, days=14))

    def test_a_date_after_its_reference(self):
        """Dead in his 24th year after the wedding: from the 24th anniversary to the day before the 25th."""
        wedding = date(1890, 5, 12)
        begin, end, _ = _bounds(_relative({"years": 24, "direction": "after"}, WEDDING))
        assert begin == _day(wedding + relativedelta(years=24))[0]
        assert end == _day(wedding + relativedelta(years=25) - timedelta(days=1))[1]

    def test_the_day_past_the_end_of_the_month_falls_back(self):
        begin, end, _ = _bounds(
            _relative({"months": 1, "direction": "before"}, {"quality": "sure", "year": "1891", "month": 3, "day": 31})
        )
        assert end == _day(date(1891, 2, 28))[1]
        assert begin == _day(date(1891, 1, 31) + timedelta(days=1))[0]


class TestDaysAndHours:
    def test_three_days_after_is_one_day_in_the_dates_zone(self):
        begin, end, _ = _bounds(_relative({"days": 3, "direction": "after"}, WEDDING), "Europe/Brussels")
        # Brussels kept its local mean time, 17 min 30 s ahead of Greenwich, until 1892.
        lmt = timedelta(minutes=17, seconds=30)
        assert begin == Moment(1890, 5, 15, utc=True) - lmt
        assert end == Moment(1890, 5, 15, 23, 59, 59, utc=True) - lmt

    def test_the_reference_is_read_on_the_dates_own_clock(self):
        """A reference at 23:50 UTC is already the next day in Brussels, 17 min 30 s ahead."""
        late = {**WEDDING, "hour": 23, "minute": 50, "timezone": "UTC"}
        begin, end, _ = _bounds(_relative({"days": 0, "direction": "after"}, late, timezone="Europe/Brussels"))
        lmt = timedelta(minutes=17, seconds=30)
        assert begin == Moment(1890, 5, 13, utc=True) - lmt
        assert end == Moment(1890, 5, 13, 23, 59, 59, utc=True) - lmt

    def test_weeks_are_seven_days(self):
        begin, _, _ = _bounds(_relative({"weeks": 2, "direction": "after"}, WEDDING))
        assert begin == _day(date(1890, 5, 26))[0]

    def test_an_offset_in_hours_is_counted_on_the_clock(self):
        birth = {**WEDDING, "hour": 10}
        begin, end, _ = _bounds(_relative({"hours": 2, "direction": "after"}, birth))
        assert (begin, end) == (Moment(1890, 5, 12, 12, utc=True), Moment(1890, 5, 12, 12, 59, 59, utc=True))
        begin, end, _ = _bounds(_relative({"hours": 2, "direction": "before"}, birth))
        assert (begin, end) == (Moment(1890, 5, 12, 8, utc=True), Moment(1890, 5, 12, 8, 59, 59, utc=True))

    def test_zero_is_the_reference_itself(self):
        begin, end, _ = _bounds(_relative({"days": 0, "direction": "after"}, WEDDING))
        assert (begin, end) == _day(date(1890, 5, 12))


class TestTheReference:
    def test_an_uncertain_reference_widens_the_date(self):
        begin, end, _ = _bounds(_relative({"years": 24, "direction": "before"}, {"quality": "sure", "year": "1890"}))
        assert begin == _day(date(1865, 1, 2))[0]
        assert end == _day(date(1866, 12, 31))[1]

    def test_a_reference_open_on_one_side_leaves_the_date_open_there(self):
        before_1890 = {"quality": "sure", "relation": "before", "year": "1890"}
        begin, end, reasons = _bounds(_relative({"years": 24, "direction": "before"}, before_1890))
        assert begin is None and reasons == []
        # The reference ends on 31 December 1889, 1890 itself excluded.
        assert end == _day(date(1889, 12, 31) - relativedelta(years=24))[1]

    def test_a_reference_that_does_not_resolve_says_why(self):
        unknown = {
            "quality": "sure",
            "granularity": "season",
            "season_system": "tropical_2",
            "season": "x",
            "year": "1890",
        }
        begin, end, reasons = _bounds(_relative({"years": 1, "direction": "after"}, unknown))
        assert (begin, end) == (None, None)
        assert reasons == ["dating.season.unknown"]

    def test_a_reference_can_itself_be_relative(self):
        """Born 3 days before a baptism held 24 years before the wedding."""
        baptism = _relative({"years": 24, "direction": "before"}, WEDDING)["dates"][0]
        begin, end, _ = _bounds(_relative({"days": 3, "direction": "before"}, baptism))
        assert begin == _day(date(1865, 5, 13) - timedelta(days=3))[0]
        assert end == _day(date(1866, 5, 12) - timedelta(days=3))[1]


class TestTheCalendarOfTheOffset:
    def test_hijri_years_are_shorter(self):
        convertdate = pytest.importorskip("convertdate")
        pytest.importorskip("icu")
        reference = {"quality": "sure", "calendar": "islamic_civil", "year": "1445", "month": 9, "day": 10}
        data = _relative({"years": 60, "direction": "before"}, reference, calendar="islamic_civil")
        begin, end, reasons = _bounds(data)
        assert reasons == []
        assert begin == _day(date(*convertdate.islamic.to_gregorian(1384, 9, 10)) + timedelta(days=1))[0]
        assert end == _day(date(*convertdate.islamic.to_gregorian(1385, 9, 10)))[1]

    def test_julian_years_are_counted_in_the_julian_calendar(self):
        convertdate = pytest.importorskip("convertdate")
        reference = {"quality": "sure", "calendar": "julian", "year": "1700", "month": 3, "day": 10}
        begin, end, _ = _bounds(_relative({"years": 24, "direction": "before"}, reference, calendar="julian"))
        assert begin == _day(date(*convertdate.julian.to_gregorian(1675, 3, 11)))[0]
        assert end == _day(date(*convertdate.julian.to_gregorian(1676, 3, 10)))[1]

    def test_julian_years_before_the_common_era(self):
        """4,000 Julian years are exactly 1,000 four-year cycles of 1,461 days."""
        convertdate = pytest.importorskip("convertdate")
        ides = {"quality": "sure", "calendar": "julian", "year": "44", "era": "bce", "month": 3, "day": 15}
        _, end, _ = _bounds(_relative({"years": 4000, "direction": "before"}, ides, calendar="julian"))
        ides_day = Moment(*convertdate.julian.to_gregorian(1 - 44, 3, 15), utc=True)
        assert end == ides_day - timedelta(days=1000 * 1461) + timedelta(hours=23, minutes=59, seconds=59)

    def test_julian_years_before_the_julian_period(self):
        """Before 4713 BC the Julian day numbers are negative: 6,000 years are 1,500 cycles."""
        convertdate = pytest.importorskip("convertdate")
        ides = {"quality": "sure", "calendar": "julian", "year": "44", "era": "bce", "month": 3, "day": 15}
        begin, end, _ = _bounds(_relative({"years": 6000, "direction": "before"}, ides, calendar="julian"))
        ides_day = Moment(*convertdate.julian.to_gregorian(1 - 44, 3, 15), utc=True)
        assert end == ides_day - timedelta(days=1500 * 1461) + timedelta(hours=23, minutes=59, seconds=59)
        # 6,001 years before, the day after: 6,001 Julian years hold one leap day
        # fewer than four cycles' share, the year 6044 BC being no leap year.
        assert begin == ides_day - timedelta(days=1500 * 1461 + 365) + timedelta(days=1)

    def test_hijri_months(self):
        convertdate = pytest.importorskip("convertdate")
        pytest.importorskip("icu")
        reference = {"quality": "sure", "calendar": "islamic_civil", "year": "1445", "month": 9, "day": 10}
        data = _relative({"months": 2, "days": 0, "direction": "after"}, reference, calendar="islamic_civil")
        assert _bounds(data)[:2] == _day(date(*convertdate.islamic.to_gregorian(1445, 11, 10)))

    def test_a_japanese_offset_needs_no_era(self):
        data = _relative({"years": 24, "direction": "before"}, WEDDING, calendar="japanese")
        assert _bounds(data)[2] == []


class TestTheStructure:
    def test_it_round_trips(self):
        data = _relative({"years": 24, "months": 0, "direction": "before"}, WEDDING)
        assert (
            DateDetails.from_dict(DateDetails.from_dict(data).to_dict()).to_dict()
            == DateDetails.from_dict(data).to_dict()
        )
        assert DateDetails.from_dict(data).to_dict()["dates"][0]["offset"] == {
            "direction": "before",
            "years": 24,
            "months": 0,
        }

    def test_the_shortest_unit_written_is_the_precision(self):
        assert RelativeOffset(OffsetDirection.BEFORE, years=24, months=0).unit == "months"

    @pytest.mark.parametrize(
        ("offset", "code", "field"),
        [
            ({"direction": "before"}, "dating.relative.offset_missing", None),
            ({"years": -1, "direction": "before"}, "dating.relative.offset_invalid", "years"),
            ({"years": 1.5, "direction": "before"}, "dating.relative.offset_invalid", "years"),
            ({"days": True, "direction": "before"}, "dating.relative.offset_invalid", "days"),
            ({"years": 1, "direction": "around"}, "dating.relative.offset_invalid", "direction"),
            ("24 years", "dating.relative.offset_missing", None),
        ],
    )
    def test_an_offset_is_whole_amounts_and_a_side(self, offset, code, field):
        with pytest.raises(DatingError) as caught:
            DateDetails.from_dict(_relative(offset, WEDDING))
        assert caught.value.code == code
        assert caught.value.params.get("field") == field

    def test_a_relative_date_needs_its_offset_and_its_reference(self):
        with pytest.raises(DatingError) as caught:
            DateDetails.from_dict(
                {"dates": [{"quality": "sure", "granularity": "relative", "reference": {"dates": [WEDDING]}}]}
            )
        assert caught.value.code == "dating.relative.offset_missing"
        with pytest.raises(DatingError) as caught:
            DateDetails.from_dict(
                {
                    "dates": [
                        {"quality": "sure", "granularity": "relative", "offset": {"years": 1, "direction": "after"}}
                    ]
                }
            )
        assert caught.value.code == "dating.relative.reference_missing"

    @pytest.mark.parametrize("field", ["year", "qualifier", "era", "holiday"])
    def test_a_relative_date_is_placed_by_its_reference_alone(self, field):
        value = {"year": "1890", "qualifier": "early", "era": "bce", "holiday": "easter"}[field]
        with pytest.raises(DatingError) as caught:
            DateDetails.from_dict(_relative({"years": 1, "direction": "after"}, WEDDING, **{field: value}))
        assert (caught.value.code, caught.value.params) == ("dating.relative.field_unused", {"field": field})

    def test_only_a_relative_date_has_an_offset(self):
        with pytest.raises(DatingError) as caught:
            DateDetails.from_dict({"dates": [{**WEDDING, "offset": {"years": 1, "direction": "after"}}]})
        assert (caught.value.code, caught.value.params) == ("dating.relative.field_unused", {"field": "offset"})

    def test_the_long_count_counts_no_years(self):
        with pytest.raises(DatingError) as caught:
            DateDetails.from_dict(_relative({"years": 1, "direction": "after"}, WEDDING, calendar="maya_long_count"))
        assert caught.value.code == "dating.relative.calendar_unsupported"

    def test_nesting_stops_at_the_limit(self):
        nested: dict = WEDDING
        for _ in range(MAX_RELATIVE_DEPTH):
            nested = _relative({"days": 1, "direction": "after"}, nested)["dates"][0]
        DateDetails.from_dict({"dates": [nested]})
        deeper = _relative({"days": 1, "direction": "after"}, nested)
        with pytest.raises(DatingError) as caught:
            DateDetails.from_dict(deeper)
        assert caught.value.code == "dating.relative.too_deep"

    def test_nesting_built_in_code_stops_at_the_limit_too(self):
        nested = DateDetails.from_dict({"dates": [WEDDING]})
        offset = RelativeOffset(OffsetDirection.AFTER, days=1)
        for _ in range(MAX_RELATIVE_DEPTH):
            nested = DateDetails(
                dates=[
                    DateComponent(
                        quality=DateQuality.SURE, granularity=DateGranularity.RELATIVE, offset=offset, reference=nested
                    )
                ]
            )
        with pytest.raises(DatingError) as caught:
            DateComponent(
                quality=DateQuality.SURE, granularity=DateGranularity.RELATIVE, offset=offset, reference=nested
            )
        assert caught.value.code == "dating.relative.too_deep"

    def test_a_reference_is_an_expression(self):
        with pytest.raises(DatingError) as caught:
            DateDetails.from_dict(
                {
                    "dates": [
                        {
                            "quality": "sure",
                            "granularity": "relative",
                            "offset": {"years": 1, "direction": "after"},
                            "reference": "1890",
                        }
                    ]
                }
            )
        assert caught.value.code == "dating.relative.reference_missing"

    def test_a_nesting_too_deep_for_the_interpreter_is_refused_as_such(self):
        nested: dict = WEDDING
        for _ in range(5000):
            nested = {
                "quality": "sure",
                "granularity": "relative",
                "offset": {"days": 1, "direction": "after"},
                "reference": {"dates": [nested]},
            }
        with pytest.raises(DatingError) as caught:
            DateDetails.from_dict({"dates": [nested]})
        assert caught.value.code == "dating.relative.too_deep"

"""The open-ended relations: ``after`` and ``before`` exclude the date they name,
``from`` and ``to`` alone include it (spec #dating-bounds).

Expected values are computed here from the calendar rule, never read back from
the service.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from datation.model import DateDetails
from datation.moment import Moment
from datation.service import DateService

SECOND = timedelta(seconds=1)


def _start(value: date) -> Moment:
    return Moment(value.year, value.month, value.day, utc=True)


def _bounds(zone: str = "UTC", **fields) -> tuple[Moment | None, Moment | None, list[str]]:
    details = DateDetails.from_dict({"dates": [{"quality": "sure", **fields}]})
    begin, end, reasons = DateService.resolve_with_reasons(details, zone)
    return begin, end, [reason.code for reason in reasons]


class TestAfterExcludesTheDate:
    def test_after_a_year_begins_the_next_year(self):
        begin, end, reasons = _bounds(relation="after", year="1970")
        assert begin == _start(date(1971, 1, 1))
        assert end is None and reasons == []

    def test_after_a_month_begins_the_next_month(self):
        begin, _, _ = _bounds(relation="after", year="1970", month=5)
        assert begin == _start(date(1970, 6, 1))

    def test_after_a_day_begins_the_next_day(self):
        begin, _, _ = _bounds(relation="after", year="1970", month=12, day=31)
        assert begin == _start(date(1971, 1, 1))

    def test_after_a_minute_begins_the_next_minute(self):
        begin, _, _ = _bounds(relation="after", year="1970", month=5, day=12, hour=14, minute=30)
        assert begin == Moment(1970, 5, 12, 14, 31, utc=True)

    def test_after_a_qualified_period_begins_past_its_share(self):
        """After early 1970 begins once the first third of 1970 is over."""
        year_days = (date(1971, 1, 1) - date(1970, 1, 1)).days
        # The first third ends with the day the cut lands in (spec: a cut falls
        # at the start of the day it lands in).
        cut = date(1970, 1, 1) + timedelta(days=int(year_days / 3))
        begin, _, _ = _bounds(relation="after", year="1970", qualifier="early")
        assert begin == _start(cut)

    def test_after_is_read_in_the_zone(self):
        """The next year begins at local midnight, an hour earlier in UTC."""
        local = datetime(1971, 1, 1, tzinfo=ZoneInfo("Europe/Brussels"))
        utc = local.astimezone(ZoneInfo("UTC"))
        begin, _, _ = _bounds("Europe/Brussels", relation="after", year="1970")
        assert begin == Moment(utc.year, utc.month, utc.day, utc.hour, utc.minute, utc.second, utc=True)

    def test_after_a_hebrew_year_begins_on_the_next_new_year(self):
        convertdate = pytest.importorskip("convertdate")
        # Tishri, the seventh month, opens the year.
        begin, _, _ = _bounds(relation="after", calendar="hebrew", year="5730")
        assert begin == _start(date(*convertdate.hebrew.to_gregorian(5731, 7, 1)))


class TestBeforeExcludesTheDate:
    def test_before_a_year_ends_the_previous_year(self):
        begin, end, reasons = _bounds(relation="before", year="1970")
        assert begin is None and reasons == []
        assert end == _start(date(1970, 1, 1)) - SECOND

    def test_before_a_day_ends_the_previous_day(self):
        _, end, _ = _bounds(relation="before", year="1970", month=3, day=1)
        assert end == _start(date(1970, 3, 1)) - SECOND

    def test_before_a_relative_date_ends_before_it(self):
        """The rule holds for a date counted from another: "before 3 days after"."""
        reference = {"dates": [{"quality": "sure", "year": "1890", "month": 5, "day": 12}]}
        _, end, _ = _bounds(
            relation="before",
            granularity="relative",
            offset={"days": 3, "direction": "after"},
            reference=reference,
        )
        assert end == _start(date(1890, 5, 12) + timedelta(days=3)) - SECOND


class TestFromAndToAloneIncludeTheDate:
    def test_from_a_year_begins_with_it_and_stays_open(self):
        begin, end, reasons = _bounds(relation="from", year="1970")
        assert begin == _start(date(1970, 1, 1))
        assert end is None and reasons == []

    def test_to_a_year_ends_with_it_and_stays_open(self):
        begin, end, reasons = _bounds(relation="to", year="1970")
        assert begin is None and reasons == []
        assert end == _start(date(1971, 1, 1)) - SECOND

    def test_from_to_still_spans_both_dates(self):
        details = DateDetails.from_dict(
            {
                "dates": [
                    {"quality": "sure", "relation": "from", "year": "1970"},
                    {"quality": "sure", "relation": "to", "year": "1975"},
                ],
                "dates_relationship": "from_to",
            }
        )
        begin, end, reasons = DateService.resolve_with_reasons(details, "UTC")
        assert begin == _start(date(1970, 1, 1))
        assert end == _start(date(1976, 1, 1)) - SECOND
        assert reasons == []

"""A holiday's year is given in the holiday's own calendar, and the row says so.

The resolver read the year of a holiday in its `year_calendar` whatever
`calendar` the entry declared, and the widget never set that calendar. So Eid
al-Fitr picked in the default Gregorian calendar with "2024" typed was stored as
Gregorian, read as Hijri, and resolved to 13 January 2586 — silently, for fifteen
of the twenty-two non-Gregorian holidays. The year cannot simply be taken as
Gregorian instead: a Gregorian year can hold two Eid al-Fitr, or none.
"""

from __future__ import annotations

import pytest

from datation.catalog import NAMED_HOLIDAYS
from datation.model import CalendarType, DateDetails
from datation.service import HOLIDAY_YEAR_CALENDAR, DateService

#: A year in each calendar that falls in 2024 CE or near it.
_YEAR_IN = {
    CalendarType.GREGORIAN: "2024",
    CalendarType.HEBREW: "5784",
    CalendarType.ISLAMIC_CIVIL: "1445",
    CalendarType.PERSIAN: "1403",
    CalendarType.CHINESE: "2024",
}


def _resolve(code: str, calendar: str, year: str):
    errors: list = []
    details = DateDetails.from_dict(
        {"dates": [{"quality": "sure", "calendar": calendar, "granularity": "holiday", "holiday": code, "year": year}]}
    )
    return DateService.calculate_date_begin(details, errors=errors), errors


class TestTheYearCalendarIsEnforced:
    def test_eid_typed_in_the_gregorian_calendar_is_refused_not_reinterpreted(self):
        begin, errors = _resolve("eid_al_fitr", "gregorian", "2024")
        assert begin is None
        assert errors[0].code == "dating.holiday.calendar_mismatch"
        assert errors[0].params == {"holiday": "eid_al_fitr", "expected": "islamic_civil", "given": "gregorian"}

    def test_the_same_holiday_in_its_own_calendar_resolves(self):
        """Eid al-Fitr 1445 = 10 April 2024 in the civil reckoning."""
        begin, errors = _resolve("eid_al_fitr", "islamic_civil", "1445")
        assert errors == []
        assert (begin.year, begin.month, begin.day) == (2024, 4, 10)

    @pytest.mark.parametrize("code", sorted(HOLIDAY_YEAR_CALENDAR))
    def test_every_holiday_resolves_in_its_own_calendar(self, code):
        calendar = HOLIDAY_YEAR_CALENDAR[code]
        begin, errors = _resolve(code, calendar.value, _YEAR_IN[calendar])
        assert errors == [] and begin is not None, code


class TestOneSourceOfTruth:
    def test_the_catalog_publishes_the_table_the_resolver_enforces(self):
        """The holiday list once carried its own copy of each holiday's calendar."""
        published = {h["code"] for h in NAMED_HOLIDAYS}
        assert published == set(HOLIDAY_YEAR_CALENDAR)
        assert all("calendar" not in h for h in NAMED_HOLIDAYS)

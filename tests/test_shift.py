"""A date expression moved by a fixed duration: a camera clock two hours off, put right.

Expected values are computed here with ``datetime`` arithmetic, never read back
from the function under test.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from datation.errors import DatingError
from datation.model import DateDetails
from datation.shift import shift_date_details

#: A photo of the wedding as the camera stamped it, sub-second fraction included.
STAMPED = datetime(2015, 8, 29, 23, 5, 41, 250000)

#: The camera ran 2 h 7 min 13 s ahead.
AHEAD = timedelta(hours=2, minutes=7, seconds=13)


def _camera(moment: datetime, **fields) -> dict:
    return {
        "dates": [
            {
                "quality": "sure",
                "relation": "on",
                "calendar": "gregorian",
                "granularity": "date",
                "year": str(moment.year),
                "month": moment.month,
                "day": moment.day,
                "hour": moment.hour,
                "minute": moment.minute,
                "second": round(moment.second + moment.microsecond / 1_000_000, 6),
                **fields,
            }
        ],
        "dates_relationship": None,
        "comment": None,
    }


def _shift(data: dict, delta: timedelta) -> dict:
    return shift_date_details(DateDetails.from_dict(data), int(delta.total_seconds())).to_dict()


class TestAClockPutRight:
    def test_a_photo_moved_back_across_midnight(self):
        """23:05:41.25 two hours seven ahead is 20:58:28.25, the fraction kept."""
        expected = STAMPED - AHEAD
        shifted = _shift(_camera(STAMPED), -AHEAD)["dates"][0]
        assert (shifted["year"], shifted["month"], shifted["day"]) == (
            str(expected.year),
            expected.month,
            expected.day,
        )
        assert (shifted["hour"], shifted["minute"]) == (expected.hour, expected.minute)
        assert shifted["second"] == pytest.approx(expected.second + expected.microsecond / 1_000_000)

    def test_forward_across_a_month_and_a_leap_day(self):
        stamped = datetime(2024, 2, 28, 22, 30, 0)
        delta = timedelta(days=1, hours=3)
        expected = stamped + delta
        shifted = _shift(_camera(stamped), delta)["dates"][0]
        assert (shifted["month"], shifted["day"], shifted["hour"], shifted["second"]) == (
            expected.month,
            expected.day,
            expected.hour,
            expected.second,
        )

    def test_the_timezone_and_the_metadata_stay(self):
        data = _camera(STAMPED, timezone="Europe/Brussels", quality="about", relation="before")
        data["comment"] = "camera 2"
        shifted = _shift(data, -AHEAD)
        component = shifted["dates"][0]
        assert component["timezone"] == "Europe/Brussels"
        assert (component["quality"], component["relation"]) == ("about", "before")
        assert shifted["comment"] == "camera 2"

    def test_every_component_of_a_period_moves(self):
        begin, end = datetime(2015, 8, 29, 14, 0, 0), datetime(2015, 8, 29, 18, 30, 0)
        data = {
            "dates": [
                _camera(begin, relation="from")["dates"][0],
                _camera(end, relation="to")["dates"][0],
            ],
            "dates_relationship": "from_to",
        }
        shifted = _shift(data, -AHEAD)["dates"]
        assert [(c["hour"], c["minute"], c["second"]) for c in shifted] == [
            ((m - AHEAD).hour, (m - AHEAD).minute, (m - AHEAD).second) for m in (begin, end)
        ]

    def test_a_date_known_to_the_day_moves_by_days(self):
        data = {"dates": [{"quality": "sure", "year": "2000", "month": 1, "day": 1}]}
        expected = datetime(2000, 1, 1) + timedelta(days=5532)
        shifted = _shift(data, timedelta(days=5532))["dates"][0]
        assert (shifted["year"], shifted["month"], shifted["day"]) == (str(expected.year), expected.month, expected.day)
        assert "hour" not in shifted

    def test_a_year_before_the_common_era_is_written_with_its_era(self):
        """1 January AD 1 one day back is 31 December 1 BC."""
        data = {"dates": [{"quality": "sure", "year": "1", "month": 1, "day": 1}]}
        shifted = _shift(data, timedelta(days=-1))["dates"][0]
        assert (shifted["year"], shifted.get("era"), shifted["month"], shifted["day"]) == ("1", "bce", 12, 31)

    def test_no_duration_changes_nothing(self):
        details = DateDetails.from_dict(_camera(STAMPED))
        assert shift_date_details(details, 0) == details


class TestWhatCannotMove:
    @pytest.mark.parametrize(
        "component",
        [
            {"quality": "sure", "calendar": "julian", "year": "1750", "month": 2, "day": 10},
            {"quality": "sure", "year": "2015", "month": 8, "day": 29, "qualifier": "evening"},
            {"quality": "sure", "year": "1750/1751", "month": 2, "day": 10, "new_year_begin": "march_25"},
            {"quality": "sure", "granularity": "decade", "year": "1950"},
            {
                "quality": "sure",
                "granularity": "season",
                "year": "2015",
                "season_system": "temperate_4",
                "season": "summer",
                "hemisphere": "north",
            },
            {
                "quality": "sure",
                "granularity": "relative",
                "offset": {"direction": "after", "days": 3},
                "reference": {"dates": [{"quality": "sure", "year": "2015", "month": 8, "day": 29}]},
            },
            {"quality": "sure", "year": "2015", "day": 29, "hour": 3},
        ],
        ids=["julian", "qualifier", "double-year", "decade", "season", "relative", "month-skipped"],
    )
    def test_not_a_gregorian_date(self, component):
        with pytest.raises(DatingError) as caught:
            shift_date_details(DateDetails.from_dict({"dates": [component]}), 86_400)
        assert caught.value.code == "dating.shift.unsupported"

    @pytest.mark.parametrize(
        ("fields", "delta"),
        [
            ({"year": "2015", "month": 8, "day": 29}, timedelta(hours=2)),
            ({"year": "2015", "month": 8}, timedelta(days=1)),
            ({"year": "2015", "month": 8, "day": 29, "hour": 23, "minute": 5}, AHEAD),
        ],
        ids=["day-by-hours", "month-by-days", "minute-by-seconds"],
    )
    def test_a_date_less_precise_than_the_duration(self, fields, delta):
        with pytest.raises(DatingError) as caught:
            _shift({"dates": [{"quality": "sure", **fields}]}, delta)
        assert caught.value.code == "dating.shift.too_coarse"

    def test_one_component_that_cannot_refuses_the_whole(self):
        data = {
            "dates": [
                _camera(STAMPED)["dates"][0],
                {"quality": "sure", "year": "2015", "month": 8, "day": 30},
            ],
            "dates_relationship": "either_or",
        }
        with pytest.raises(DatingError) as caught:
            _shift(data, -AHEAD)
        assert caught.value.code == "dating.shift.too_coarse"

    def test_past_the_years_a_date_may_hold(self):
        data = {"dates": [{"quality": "sure", "year": "100000", "month": 12, "day": 31}]}
        with pytest.raises(DatingError) as caught:
            _shift(data, timedelta(days=1))
        assert caught.value.code == "dating.shift.out_of_range"

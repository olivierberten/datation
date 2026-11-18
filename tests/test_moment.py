"""The proleptic Gregorian moment the dating bounds are computed and stored with.

Expectations come from elsewhere: ``datetime`` for the years it holds,
convertdate's Julian-day and month-length tables for every year, and the
ECMAScript rules for the expanded ISO form.
"""

from __future__ import annotations

import random
from datetime import UTC, date, datetime, timedelta

import pytest

from datation.moment import (
    MAX_ABS_YEAR,
    Moment,
    civil_from_days,
    days_from_civil,
    days_in_month,
    format_instant,
    parse_instant_micros,
)

convertdate = pytest.importorskip("convertdate")
gregorian = convertdate.gregorian

EPOCH = date(1970, 1, 1)


class TestCalendarArithmetic:
    def test_day_counts_agree_with_datetime_where_it_reaches(self):
        rng = random.Random(1)
        for _ in range(2000):
            day = date.fromordinal(rng.randint(1, date.max.toordinal()))
            assert days_from_civil(day.year, day.month, day.day) == (day - EPOCH).days
            assert civil_from_days((day - EPOCH).days) == (day.year, day.month, day.day)

    def test_julian_days_agree_with_convertdate_either_side_of_year_zero(self):
        rng = random.Random(2)
        for _ in range(2000):
            year = rng.randint(-MAX_ABS_YEAR, MAX_ABS_YEAR)
            month = rng.randint(1, 12)
            day = rng.randint(1, gregorian.month_length(year, month))
            assert Moment(year, month, day, utc=True).julian_day() == pytest.approx(
                gregorian.to_jd(year, month, day), abs=1e-6
            )

    @pytest.mark.parametrize("year", [0, -1, -4, -100, -400, 1, 4, 100, 400, 1900, 2000])
    def test_february_follows_the_proleptic_leap_rule(self, year):
        assert days_in_month(year, 2) == gregorian.month_length(year, 2)

    def test_the_day_before_year_1_is_31_december_1_bc(self):
        assert Moment(1, 1, 1) - timedelta(days=1) == Moment(0, 12, 31)

    def test_a_span_across_year_zero(self):
        assert Moment(1, 1, 1) - Moment(-1, 1, 1) == timedelta(days=366 + 365)


class TestKinds:
    def test_wall_clock_and_utc_do_not_compare(self):
        with pytest.raises(TypeError):
            _ = Moment(2000, 1, 1) < Moment(2000, 1, 1, utc=True)

    def test_a_wall_clock_value_has_no_stored_form(self):
        with pytest.raises(ValueError):
            Moment(2000, 1, 1).epoch_micros()

    def test_reading_at_an_offset(self):
        assert Moment(1960, 1, 1).as_utc(timedelta(hours=1)) == Moment(1959, 12, 31, 23, utc=True)

    def test_an_aware_datetime_becomes_its_utc_instant(self):
        aware = datetime(2024, 6, 15, 12, tzinfo=UTC)
        assert Moment.from_datetime(aware) == Moment(2024, 6, 15, 12, utc=True)
        assert Moment.from_datetime(datetime(2024, 6, 15, 12)).utc is False

    def test_the_stored_form_is_unix_microseconds(self):
        instant = datetime(2024, 6, 15, 12, 30, 1, 250, tzinfo=UTC)
        stored = Moment.from_datetime(instant).epoch_micros()
        assert stored == round((instant - datetime(1970, 1, 1, tzinfo=UTC)) / timedelta(microseconds=1))
        assert Moment.from_epoch_micros(stored) == Moment.from_datetime(instant)

    def test_years_beyond_the_range_are_refused(self):
        with pytest.raises(ValueError):
            Moment(-MAX_ABS_YEAR - 1, 1, 1)


class TestIsoText:
    @pytest.mark.parametrize(
        ("moment", "text"),
        [
            (Moment(1944, 12, 20, 23, utc=True), "1944-12-20T23:00:00+00:00"),
            (Moment(-43, 3, 15, utc=True), "-000043-03-15T00:00:00+00:00"),
            (Moment(0, 1, 1, utc=True), "0000-01-01T00:00:00+00:00"),
            (Moment(12000, 1, 1, utc=True), "+012000-01-01T00:00:00+00:00"),
            (Moment(2024, 1, 1, 0, 0, 0, 250_000, utc=True), "2024-01-01T00:00:00.250000+00:00"),
        ],
    )
    def test_the_expanded_form_beyond_years_0_to_9999(self, moment, text):
        assert moment.isoformat() == text
        assert Moment.parse_instant(text) == moment

    def test_an_offset_is_applied(self):
        assert Moment.parse_instant("1960-01-01T00:00:00+01:00") == Moment(1959, 12, 31, 23, utc=True)

    def test_a_value_without_offset_is_read_as_utc(self):
        assert Moment.parse_instant("-000043-03-15") == Moment(-43, 3, 15, utc=True)

    @pytest.mark.parametrize("text", ["-000000-01-01T00:00:00Z", "44 BC", "1960-13-01", "-43-03-15", ""])
    def test_what_is_not_an_instant_is_refused(self, text):
        with pytest.raises(ValueError):
            Moment.parse_instant(text)

    def test_the_epoch_itself_is_a_bound(self):
        """Zero is 1970-01-01, not an absent bound."""
        assert format_instant(0) == "1970-01-01T00:00:00+00:00"
        assert format_instant(None) is None
        assert parse_instant_micros("1970-01-01T00:00:00Z") == 0

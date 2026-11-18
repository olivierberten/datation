"""The Japanese era, and year 0 outside the calendars that count both ways.

201: a Japanese year is counted from an era (nengō), which the expression now
names; without it every year was read in the current era. The era starts below
are the historical ones, never read back from ICU's table.

202: a year 0 written in a calendar with an epoch of its own was accepted and
became the year before the epoch.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from datation.errors import DatingError
from datation.japanese_eras import japanese_era, japanese_eras
from datation.model import DateDetails
from datation.moment import Moment
from datation.service import DateService

pytest.importorskip("icu")

def _details(**fields) -> DateDetails:
    return DateDetails.from_dict({"dates": [{"quality": "sure", **fields}]})


def _bounds(**fields) -> tuple[Moment | None, Moment | None, list[str]]:
    begin, end, reasons = DateService.resolve_with_reasons(_details(calendar="japanese", **fields), "UTC")
    return begin, end, [reason.code for reason in reasons]


def _day(year: int, month: int, day: int) -> tuple[Moment, Moment]:
    return Moment(year, month, day, utc=True), Moment(year, month, day, 23, 59, 59, utc=True)


# ── The table of eras ───────────────────────────────────────────────────


class TestEraTable:
    #: First day of the modern eras, from the imperial proclamations.
    MODERN = {
        "meiji_1868": None,  # proclaimed in the lunisolar calendar
        "taisho_1912": (1912, 7, 30),
        "showa_1926": (1926, 12, 25),
        "heisei_1989": (1989, 1, 8),
        "reiwa_2019": (2019, 5, 1),
    }

    def test_the_modern_eras_start_on_their_proclamation(self):
        for code, start in self.MODERN.items():
            era = japanese_era(code)
            assert era is not None, code
            if start is not None:
                assert (era.start.year, era.start.month, era.start.day) == start

    def test_it_runs_from_taika_to_the_current_era(self):
        eras = japanese_eras()
        assert eras[0].code == "taika_645"
        assert eras[-1].code == "reiwa_2019"
        assert eras[-1].end is None

    def test_codes_are_unique_and_eras_follow_each_other(self):
        eras = japanese_eras()
        assert len({era.code for era in eras}) == len(eras)
        for era, following in zip(eras, eras[1:], strict=False):
            assert era.start < following.start
            assert era.end == following.start.replace(hour=0) - timedelta(seconds=1)

    def test_an_unknown_code_names_no_era(self):
        assert japanese_era("showa_1925") is None


# ── Writing the era ─────────────────────────────────────────────────────


class TestEraField:
    def test_a_japanese_year_requires_its_era(self):
        with pytest.raises(DatingError) as caught:
            _details(calendar="japanese", year="20")
        assert caught.value.code == "dating.era.required"

    @pytest.mark.parametrize("era", ["bce", "Showa", "showa"])
    def test_a_japanese_era_is_a_code(self, era):
        with pytest.raises(DatingError) as caught:
            _details(calendar="japanese", year="20", era=era)
        assert caught.value.code == "dating.era.invalid"

    def test_the_common_era_calendars_take_only_bce(self):
        with pytest.raises(DatingError) as caught:
            _details(year="1945", era="showa_1926")
        assert caught.value.code == "dating.era.invalid"

    def test_other_calendars_take_none(self):
        with pytest.raises(DatingError) as caught:
            _details(calendar="hebrew", year="5720", era="showa_1926")
        assert caught.value.code == "dating.era.unsupported"

    def test_the_era_round_trips(self):
        details = _details(calendar="japanese", year="20", era="showa_1926")
        assert details.dates[0].era == "showa_1926"
        assert DateDetails.from_dict(details.to_dict()) == details


# ── Reading a year in its era (201) ─────────────────────────────────────


class TestJapaneseBounds:
    def test_a_day_is_read_in_its_era(self):
        begin, end, reasons = _bounds(era="showa_1926", year="20", month=8, day=15)
        assert reasons == []
        assert (begin, end) == _day(1945, 8, 15)

    def test_the_same_year_in_another_era_is_another_year(self):
        begin, _, _ = _bounds(era="heisei_1989", year="20", month=8, day=15)
        assert begin == _day(2008, 8, 15)[0]

    def test_the_first_year_of_an_era_starts_with_it(self):
        begin, end, reasons = _bounds(era="showa_1926", year="1")
        assert reasons == []
        assert (begin, end) == (_day(1926, 12, 25)[0], _day(1926, 12, 31)[1])

    def test_the_last_year_of_an_era_ends_with_it(self):
        begin, end, _ = _bounds(era="taisho_1912", year="15")
        assert (begin, end) == (_day(1926, 1, 1)[0], _day(1926, 12, 24)[1])

    @pytest.mark.parametrize(
        ("era", "year", "fields"),
        [
            ("showa_1926", "64", {"month": 1, "day": 10}),  # Heisei from 8 January 1989
            ("taisho_1912", "20", {}),  # Taishō ended in its 15th year
        ],
    )
    def test_a_date_outside_its_era_is_refused(self, era, year, fields):
        begin, end, reasons = _bounds(era=era, year=year, **fields)
        assert (begin, end) == (None, None)
        assert "dating.date.outside_era" in reasons

    def test_an_unknown_era_is_refused(self):
        _, _, reasons = _bounds(era="showa_1925", year="20")
        assert "dating.era.invalid" in reasons

    def test_months_before_the_gregorian_adoption_are_refused(self):
        """Before 1873 Japan's months were lunisolar, not ICU's Gregorian ones."""
        begin, _, reasons = _bounds(era="keio_1865", year="2", month=3)
        assert begin is None
        assert "dating.precision.unsupported" in reasons

    def test_a_year_before_it_is_kept(self):
        begin, _, reasons = _bounds(era="keio_1865", year="2")
        assert reasons == []
        assert begin is not None and begin.year == 1866

    def test_days_are_kept_from_the_adoption(self):
        begin, _, reasons = _bounds(era="meiji_1868", year="6", month=1, day=1)
        assert reasons == []
        assert begin == _day(1873, 1, 1)[0]


# ── Year 0 (202) ────────────────────────────────────────────────────────


class TestYearZero:
    @pytest.mark.parametrize(
        "fields",
        [
            {"calendar": "hebrew"},
            {"calendar": "islamic_civil"},
            {"calendar": "persian"},
            {"calendar": "japanese", "era": "showa_1926"},
            {"calendar": "french_republican"},
        ],
    )
    def test_a_calendar_with_its_own_epoch_has_no_year_zero(self, fields):
        with pytest.raises(DatingError) as caught:
            _details(year="0", **fields)
        assert caught.value.code == "dating.year.invalid"

    def test_nor_in_a_dual_year(self):
        with pytest.raises(DatingError) as caught:
            _details(calendar="hebrew", year="0/1")
        assert caught.value.code == "dating.year.invalid"

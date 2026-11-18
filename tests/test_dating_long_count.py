"""The Maya long count: reading, bounds by precision, correlation, the two cycles.

Expected dates are checked against ``convertdate``'s own long count where it is
installed; the anchors (13.0.0.0.0 on 21 December 2012, 4 Ajaw 8 Kumk'u at the
creation date) are the published ones.
"""

from __future__ import annotations

import random

import pytest

from datation.errors import DatingError
from datation.long_count import GMT_CORRELATION, LongCount
from datation.model import CalendarType, DateComponent, DateDetails, DateQuality
from datation.moment import Moment
from datation.service import DateService

# ── Reading ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "places"),
    [("13.0.8.3.2", (13, 0, 8, 3, 2)), ("9.12", (9, 12)), (" 0 ", (0,)), ("19.19.19.17.19", (19, 19, 19, 17, 19))],
)
def test_a_dotted_count_of_one_to_five_places_is_read(text, places):
    assert LongCount.parse(text).places == places


@pytest.mark.parametrize("text", ["", "13.0.0.0.0.0", "20", "0.0.0.18", "1.20", "13/0", "a.b", "-1", "13..0"])
def test_anything_else_is_refused_with_its_value(text):
    with pytest.raises(DatingError) as refused:
        LongCount.parse(text)
    assert (refused.value.code, refused.value.params) == ("dating.long_count.invalid", {"value": text})


def test_the_precision_is_the_last_place_written():
    assert [LongCount.parse(t).precision for t in ("9", "9.12", "9.12.11", "9.12.11.5", "9.12.11.5.18")] == [
        "baktun",
        "katun",
        "tun",
        "uinal",
        "kin",
    ]


# ── Bounds ─────────────────────────────────────────────────────


def test_13_0_0_0_0_is_21_december_2012():
    start, end = LongCount.parse("13.0.0.0.0").bounds()
    assert (start, end) == (Moment(2012, 12, 21), Moment(2012, 12, 21, 23, 59, 59))


def test_the_creation_date_is_11_august_3114_bc():
    assert LongCount.parse("0.0.0.0.0").bounds()[0] == Moment(-3113, 8, 11)


@pytest.mark.parametrize(("text", "days"), [("9", 144_000), ("9.12", 7_200), ("9.12.11", 360), ("9.12.11.5", 20)])
def test_a_partial_count_covers_one_unit_of_its_last_place(text, days):
    start, end = LongCount.parse(text).bounds()
    assert (end - start).days + 1 == days


def test_the_correlation_is_a_parameter():
    gmt = LongCount.parse("13.0.0.0.0").bounds()[0]
    other = LongCount.parse("13.0.0.0.0").bounds(correlation=GMT_CORRELATION + 2)[0]
    assert (other - gmt).days == 2


def test_a_day_is_read_back_as_its_count():
    assert LongCount.from_moment(Moment(2021, 1, 10)).places == (13, 0, 8, 3, 2)


def test_a_day_before_the_creation_date_has_no_count():
    with pytest.raises(DatingError) as refused:
        LongCount.from_moment(Moment(-3113, 8, 10))
    assert (refused.value.code, refused.value.params) == ("dating.long_count.invalid", {"value": "-3113-08-10"})


# ── Tzolk'in and Haab' ─────────────────────────────────────────


def test_the_creation_date_was_4_ajaw_8_kumku():
    count = LongCount.parse("0.0.0.0.0")
    assert (count.tzolkin(), count.haab()) == ((4, "Ajaw"), (8, "Kumk'u"))


def test_13_0_0_0_0_was_4_ajaw_3_kankin():
    count = LongCount.parse("13.0.0.0.0")
    assert (count.tzolkin(), count.haab()) == ((4, "Ajaw"), (3, "K'ank'in"))


def test_the_count_agrees_with_convertdate():
    mayan = pytest.importorskip("convertdate.mayan")
    rng = random.Random(133)
    for _ in range(500):
        places = tuple(rng.randint(0, high) for high in (19, 19, 19, 17, 19))
        count = LongCount(places)
        start = count.bounds()[0]
        assert (start.year, start.month, start.day) == mayan.to_gregorian(*places)
        assert count.tzolkin()[0] == mayan.lc_to_tzolkin(*places)[0]
        assert count.haab()[0] == mayan.lc_to_haab(*places)[0]
        assert LongCount.from_moment(start).places == places


# ── A date expression in the long count ────────────────────────


def _component(**fields) -> DateComponent:
    return DateComponent(quality=DateQuality.SURE, calendar=CalendarType.MAYA_LONG_COUNT, **fields)


@pytest.mark.parametrize("field", ["month", "day"])
def test_a_long_count_takes_no_month_or_day(field):
    with pytest.raises(DatingError) as refused:
        _component(year="13.0.8.3.2", **{field: 1})
    assert (refused.value.code, refused.value.params) == ("dating.long_count.component_unused", {"field": field})


def test_a_time_needs_a_count_naming_a_day():
    with pytest.raises(DatingError) as refused:
        _component(year="13.0.8", hour=10)
    assert refused.value.params == {"field": "hour"}
    assert _component(year="13.0.8.3.2", hour=10).hour == 10


def test_a_long_count_in_year_is_checked():
    with pytest.raises(DatingError) as refused:
        _component(year="13.0.20")
    assert refused.value.code == "dating.long_count.invalid"


def _bounds(**fields):
    details = DateDetails.from_dict({"dates": [{"quality": "sure", "calendar": "maya_long_count", **fields}]})
    begin, end, reasons = DateService.resolve_with_reasons(details, "UTC")
    return begin, end, [reason.code for reason in reasons]


def test_the_example_of_the_specification_resolves_to_its_day():
    begin, end, reasons = _bounds(granularity="date", year="13.0.8.3.2")
    assert (begin, end, reasons) == (Moment(2021, 1, 10, utc=True), Moment(2021, 1, 10, 23, 59, 59, utc=True), [])


def test_a_tun_resolves_to_its_360_days():
    begin, end, _ = _bounds(granularity="date", year="9.12.11")
    assert (end - begin).days == 359


def test_a_time_of_day_narrows_a_full_count():
    begin, end, _ = _bounds(granularity="date", year="13.0.8.3.2", hour=10, minute=30)
    assert (begin, end) == (Moment(2021, 1, 10, 10, 30, utc=True), Moment(2021, 1, 10, 10, 30, 59, utc=True))


@pytest.mark.parametrize(
    "fields",
    [
        {"granularity": "season", "season_system": "temperate_4", "season": "summer", "hemisphere": "north"},
        {"granularity": "decade"},
    ],
)
def test_a_long_count_has_no_season_or_period(fields):
    begin, end, reasons = _bounds(year="13.0.8", **fields)
    assert (begin, end) == (None, None)
    assert "dating.granularity.unsupported" in reasons

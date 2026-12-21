"""
Tests for the Dating module.

Tests value objects, date service, and season calculator according to spec Section 5.1.
"""

from datetime import timedelta

import pytest

from datation.errors import DatingError
from datation.model import (
    CalendarType,
    DateComponent,
    DateDetails,
    DateGranularity,
    DateQualifier,
    DateQuality,
    DateRelation,
    DateRelationship,
    Hemisphere,
    NewYearBegin,
    SeasonSystem,
)
from datation.moment import Moment
from datation.service import DateService, SeasonCalculator

# ─── Optional dependency detection ──────────────────────────────


def _can_import(name: str) -> bool:
    """Check if an optional dependency is available."""
    try:
        __import__(name)
        return True
    except ImportError:
        return False


_HAS_CONVERTDATE = _can_import("convertdate")


def _thirds(start: Moment, end: Moment, index: int) -> tuple[Moment, Moment]:
    """The ``index``-th third of an interval longer than a day (spec #dating-fields).

    Cuts fall at the start of the day holding the exact third; a third ends one
    second before the next begins.
    """
    span = end - start + timedelta(seconds=1)

    def cut(k: int) -> Moment:
        point = start + span * k / 3
        return Moment(point.year, point.month, point.day)

    first = start if index == 0 else cut(index)
    last = end if index == 2 else cut(index + 1) - timedelta(seconds=1)
    return first, last
_HAS_ICU = _can_import("icu")
_HAS_EPHEM = _can_import("ephem")
_HAS_UPOSATHA = _can_import("uposatha")
_HAS_LUNAR_PYTHON = _can_import("lunar_python")

requires_convertdate = pytest.mark.skipif(
    not _HAS_CONVERTDATE,
    reason="convertdate not installed",
)
requires_icu = pytest.mark.skipif(
    not _HAS_ICU,
    reason="PyICU not installed",
)
requires_convertdate_or_icu = pytest.mark.skipif(
    not (_HAS_CONVERTDATE or _HAS_ICU),
    reason="Neither convertdate nor PyICU installed",
)
requires_ephem = pytest.mark.skipif(
    not _HAS_EPHEM,
    reason="ephem not installed",
)
requires_uposatha = pytest.mark.skipif(
    not _HAS_UPOSATHA,
    reason="uposatha not installed",
)
requires_lunar_python = pytest.mark.skipif(
    not _HAS_LUNAR_PYTHON,
    reason="lunar-python not installed",
)

# ─── Tests Value Objects ─────────────────────────────────────────


class TestDateComponent:
    """Test DateComponent value object."""

    def test_create_simple_date_component(self):
        """Test creating a basic date component."""
        component = DateComponent(
            quality=DateQuality.SURE,
            relation=DateRelation.ON,
            calendar=CalendarType.GREGORIAN,
            granularity=DateGranularity.DATE,
            year="2024",
            month=1,
            day=15,
        )

        assert component.quality == DateQuality.SURE
        assert component.year == "2024"
        assert component.month == 1
        assert component.day == 15

    def test_semester_validation(self):
        """Test semester must be 1 or 2."""
        with pytest.raises(ValueError, match="semester must be 1 or 2"):
            DateComponent(
                quality=DateQuality.SURE,
                granularity=DateGranularity.SEMESTER,
                year="2024",
                semester=3,  # Invalid
            )

    def test_trimester_validation(self):
        """Test trimester must be 1-4."""
        with pytest.raises(ValueError, match="trimester must be 1-4"):
            DateComponent(
                quality=DateQuality.SURE,
                granularity=DateGranularity.TRIMESTER,
                year="2024",
                trimester=5,  # Invalid
            )

    def test_month_validation(self):
        """Test month must be 1-13 (13 for Ethiopian calendar)."""
        with pytest.raises(ValueError, match="Invalid month"):
            DateComponent(
                quality=DateQuality.SURE,
                granularity=DateGranularity.DATE,
                year="2024",
                month=14,  # Invalid
            )

    def test_dual_year_detection_seasonal(self):
        """Test detection of seasonal dual dating (winter 1944/1945)."""
        component = DateComponent(
            quality=DateQuality.SURE,
            granularity=DateGranularity.SEASON,
            season_system=SeasonSystem.TEMPERATE_4,
            season="winter",
            hemisphere=Hemisphere.NORTH,
            year="1944/1945",
        )

        assert component.has_dual_year()
        assert component.is_seasonal_dual_dating()
        assert not component.is_calendar_transition_dual_dating()

    def test_dual_year_detection_calendar_transition(self):
        """Test detection of calendar transition dual dating."""
        component = DateComponent(
            quality=DateQuality.SURE,
            calendar=CalendarType.JULIAN,
            granularity=DateGranularity.DATE,
            year="1750/1751",
            month=2,
            day=10,
            new_year_begin=NewYearBegin.MARCH_25,
        )

        assert component.has_dual_year()
        assert not component.is_seasonal_dual_dating()
        assert component.is_calendar_transition_dual_dating()

    def test_to_dict(self):
        """Test serialization to dictionary."""
        component = DateComponent(
            quality=DateQuality.SURE,
            relation=DateRelation.ON,
            calendar=CalendarType.GREGORIAN,
            granularity=DateGranularity.DATE,
            year="2024",
            month=1,
            day=15,
        )

        data = component.to_dict()

        assert data["quality"] == "sure"
        assert data["relation"] == "on"
        assert data["calendar"] == "gregorian"
        assert data["granularity"] == "date"
        assert data["year"] == "2024"
        assert data["month"] == 1
        assert data["day"] == 15


class TestDateDetails:
    """Test DateDetails value object."""

    def test_create_simple_date_details(self):
        """Test creating simple date details."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    granularity=DateGranularity.DATE,
                    year="2024",
                )
            ],
            comment="Test year",
        )

        assert len(details.dates) == 1
        assert details.dates[0].year == "2024"
        assert details.comment == "Test year"

    def test_empty_dates_validation(self):
        """Test that dates array cannot be empty."""
        with pytest.raises(ValueError, match="dates array cannot be empty"):
            DateDetails(dates=[], comment="Invalid")

    def test_either_or_validation(self):
        """Test either_or requires at least 2 dates."""
        with pytest.raises(ValueError, match="either_or requires at least 2 dates"):
            DateDetails(
                dates=[DateComponent(quality=DateQuality.SURE, granularity=DateGranularity.DATE, year="2024")],
                dates_relationship=DateRelationship.EITHER_OR,
            )

    def test_from_to_validation(self):
        """Test from_to requires correct relations."""
        with pytest.raises(ValueError, match="from_to requires first date with relation='from'"):
            DateDetails(
                dates=[
                    DateComponent(
                        quality=DateQuality.SURE,
                        relation=DateRelation.ON,  # Should be FROM
                        granularity=DateGranularity.DATE,
                        year="2024",
                    ),
                    DateComponent(
                        quality=DateQuality.SURE,
                        relation=DateRelation.TO,
                        granularity=DateGranularity.DATE,
                        year="2025",
                    ),
                ],
                dates_relationship=DateRelationship.FROM_TO,
            )

    def test_to_dict_and_from_dict_roundtrip(self):
        """Test serialization and deserialization."""
        original = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.ABOUT,
                    relation=DateRelation.ON,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.DECADE,
                    year="1930",
                )
            ],
            comment="Années 1930",
        )

        # Serialize
        data = original.to_dict()

        # Deserialize
        restored = DateDetails.from_dict(data)

        assert restored.dates[0].quality == original.dates[0].quality
        assert restored.dates[0].year == original.dates[0].year
        assert restored.comment == original.comment

    def test_is_single_date(self):
        """Test single date detection."""
        details = DateDetails(
            dates=[DateComponent(quality=DateQuality.SURE, granularity=DateGranularity.DATE, year="2024")]
        )

        assert details.is_single_date()
        assert not details.is_period()

    def test_is_period(self):
        """Test period detection."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    relation=DateRelation.FROM,
                    granularity=DateGranularity.DATE,
                    year="2024",
                ),
                DateComponent(
                    quality=DateQuality.SURE,
                    relation=DateRelation.TO,
                    granularity=DateGranularity.DATE,
                    year="2025",
                ),
            ],
            dates_relationship=DateRelationship.FROM_TO,
        )

        assert not details.is_single_date()
        assert details.is_period()


# ─── Tests Season Calculator ─────────────────────────────────────


class TestSeasonCalculator:
    """Test SeasonCalculator service."""

    def test_temperate_winter_north_single_year(self):
        """Test northern hemisphere winter within single year."""
        # Note: Winter spans two years, but we test calculation
        start, end = SeasonCalculator.calculate_season_range(
            year="2024/2025",
            season_system=SeasonSystem.TEMPERATE_4,
            season="winter",
            hemisphere=Hemisphere.NORTH,
        )

        assert start.year == 2024
        assert start.month == 12
        assert start.day == 21

        assert end.year == 2025
        assert end.month == 3
        assert 19 <= end.day <= 21  # Vernal equinox varies ±1 day

    def test_temperate_summer_north(self):
        """Test northern hemisphere summer."""
        start, end = SeasonCalculator.calculate_season_range(
            year="2024",
            season_system=SeasonSystem.TEMPERATE_4,
            season="summer",
            hemisphere=Hemisphere.NORTH,
        )

        assert start.month == 6
        assert 20 <= start.day <= 22  # Summer solstice varies ±1 day

        assert end.month == 9
        assert 21 <= end.day <= 23  # Autumnal equinox varies ±1 day

    def test_indian_varsha(self):
        """Test Indian monsoon season (Varsha)."""
        start, end = SeasonCalculator.calculate_season_range(
            year="2024",
            season_system=SeasonSystem.INDIAN_6,
            season="varsha",
            hemisphere=None,
        )

        assert start.month == 7
        assert start.day == 1

        assert end.month == 8
        assert end.day == 31

    def test_kakadu_wurrgeng(self):
        """Test Kakadu cold weather season (Wurrgeng)."""
        start, end = SeasonCalculator.calculate_season_range(
            year="2024",
            season_system=SeasonSystem.KAKADU_6,
            season="wurrgeng",
            hemisphere=None,
        )

        assert start.month == 6
        assert start.day == 1

        assert end.month == 8
        assert end.day == 31

    def test_missing_hemisphere_for_temperate(self):
        """Test error when hemisphere missing for temperate seasons."""
        with pytest.raises(ValueError, match="hemisphere required"):
            SeasonCalculator.calculate_season_range(
                year="2024",
                season_system=SeasonSystem.TEMPERATE_4,
                season="winter",
                hemisphere=None,
            )

    def test_invalid_season_code(self):
        """Test error for invalid season code."""
        with pytest.raises(ValueError, match="Unknown season"):
            SeasonCalculator.calculate_season_range(
                year="2024",
                season_system=SeasonSystem.TEMPERATE_4,
                season="invalid_season",
                hemisphere=Hemisphere.NORTH,
            )


# ─── Tests Date Service ──────────────────────────────────────────


class TestDateService:
    """Test DateService."""

    def test_parse_and_serialize_roundtrip(self):
        """Test parsing from dict and back."""
        json_data = {
            "dates": [
                {
                    "quality": "sure",
                    "relation": "on",
                    "calendar": "gregorian",
                    "granularity": "date",
                    "year": "2024",
                    "month": 1,
                    "day": 15,
                }
            ],
            "dates_relationship": None,
            "comment": "Test date",
        }

        # Parse
        details = DateService.parse_date_details(json_data)
        assert details is not None
        assert details.dates[0].year == "2024"

        # Serialize back
        result = DateService.to_date_details_json(details)
        assert result["dates"][0]["year"] == "2024"
        assert result["comment"] == "Test date"

    def test_parse_invalid_data(self):
        """Test parsing invalid data returns None."""
        invalid_data = {"invalid": "structure"}

        result = DateService.parse_date_details(invalid_data)
        assert result is None

    @pytest.mark.parametrize(
        "malformed",
        [
            {"dates": "1850"},
            {"dates": ["1850"]},
            {"dates": [None]},
            ["not", "an", "object"],
            "1850",
            {"dates": [{"quality": "sure", "year": "1850", "offset": 3}]},
        ],
    )
    def test_parse_malformed_returns_none(self, malformed):
        """A payload of the wrong shape is unreadable, not a crash."""
        assert DateService.parse_date_details(malformed) is None

    def test_malformed_shape_carries_its_code(self):
        with pytest.raises(DatingError) as caught:
            DateDetails.from_dict({"dates": "1850"})
        assert caught.value.code == "dating.date_details.malformed"
        assert caught.value.params == {"field": "dates"}

    def test_parse_none(self):
        """Test parsing None returns None."""
        result = DateService.parse_date_details(None)
        assert result is None


# ─── Tests Date Calculation (Spec 5.1.7) ─────────────────────────


class TestDateCalculation:
    """Test timestamp calculation according to Spec v2.9 Section 5.1.7."""

    def test_annees_1930(self):
        """Test 'Dans les années 1930' → 1930-01-01 to 1939-12-31."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.ABOUT,
                    relation=DateRelation.ON,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.DECADE,
                    year="1930",
                )
            ],
            comment="Années 1930",
        )

        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)

        assert begin == Moment(1930, 1, 1, 0, 0, 0)
        assert end == Moment(1939, 12, 31, 23, 59, 59)

    def test_fin_mai_1940(self):
        """Test 'Fin mai 1940' → 1940-05-21 to 1940-05-31."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    relation=DateRelation.ON,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.DATE,
                    qualifier=DateQualifier.LATE,
                    year="1940",
                    month=5,
                )
            ],
            comment="Fin mai 1940",
        )

        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)

        assert begin == Moment(1940, 5, 21, 0, 0, 0)
        assert end == Moment(1940, 5, 31, 23, 59, 59)

    def test_milieu_19e_siecle(self):
        """Test 'Milieu du 19e siècle' → the middle third of 1801-1900, cut on whole days."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.ABOUT,
                    relation=DateRelation.ON,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.CENTURY,
                    qualifier=DateQualifier.MID,
                    year="1850",  # 19th century: 1801-1900
                )
            ],
            comment="Milieu du 19e siècle",
        )

        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)

        assert (begin, end) == _thirds(Moment(1801, 1, 1), Moment(1900, 12, 31, 23, 59, 59), 1)

    def test_apres_midi_20_juin_1944(self):
        """Test '20 juin 1944 après-midi' → 1944-06-20 12:00 to 18:00."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    relation=DateRelation.ON,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.DATE,
                    qualifier=DateQualifier.AFTERNOON,
                    year="1944",
                    month=6,
                    day=20,
                )
            ],
            comment="20 juin 1944 après-midi",
        )

        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)

        assert begin == Moment(1944, 6, 20, 12, 0, 0)
        assert end == Moment(1944, 6, 20, 18, 0, 0)

    def test_hiver_1944_1945(self):
        """Test 'L'hiver 1944/1945' → 1944-12-21 to ≈1945-03-20 (astronomical)."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    relation=DateRelation.ON,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.SEASON,
                    season_system=SeasonSystem.TEMPERATE_4,
                    season="winter",
                    hemisphere=Hemisphere.NORTH,
                    year="1944/1945",
                )
            ],
            comment="Hiver 1944/1945",
        )

        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)

        assert begin == Moment(1944, 12, 21, 0, 0, 0)
        assert end is not None
        assert end.year == 1945
        assert end.month == 3
        assert 19 <= end.day <= 21  # Vernal equinox ±1 day

    def test_periode_juin_1985_decembre_1990(self):
        """Test period 'De juin 1985 à décembre 1990'."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    relation=DateRelation.FROM,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.DATE,
                    year="1985",
                    month=6,
                ),
                DateComponent(
                    quality=DateQuality.SURE,
                    relation=DateRelation.TO,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.DATE,
                    year="1990",
                    month=12,
                ),
            ],
            dates_relationship=DateRelationship.FROM_TO,
            comment="Période juin 1985 - décembre 1990",
        )

        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)

        assert begin == Moment(1985, 6, 1, 0, 0, 0)
        assert end == Moment(1990, 12, 31, 23, 59, 59)

    def test_as_of_same_point(self):
        """Test relation='as_of' gives same point for begin and end."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    relation=DateRelation.AS_OF,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.DATE,
                    year="1975",
                )
            ],
            comment="État connu en 1975",
        )

        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)

        # For as_of, both should be same point (beginning of period)
        assert begin == Moment(1975, 1, 1, 0, 0, 0)
        assert end == Moment(1975, 1, 1, 0, 0, 0)

    def test_relation_before_null_begin(self):
        """relation='before' leaves date_begin open and ends before the year begins."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    relation=DateRelation.BEFORE,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.DATE,
                    year="2000",
                )
            ],
            comment="Avant 2000",
        )

        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)

        assert begin is None
        assert end == Moment(2000, 1, 1) - timedelta(seconds=1)

    def test_relation_after_null_end(self):
        """relation='after' leaves date_end open and begins once the year is over."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    relation=DateRelation.AFTER,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.DATE,
                    year="2000",
                )
            ],
            comment="Après 2000",
        )

        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)

        assert begin == Moment(2000, 12, 31, 23, 59, 59) + timedelta(seconds=1)
        assert end is None

    def test_early_decade(self):
        """Test 'early' qualifier on decade → the first third of 1930-1939."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.ABOUT,
                    relation=DateRelation.ON,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.DECADE,
                    qualifier=DateQualifier.EARLY,
                    year="1930",
                )
            ],
            comment="Début des années 1930",
        )

        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)

        assert (begin, end) == _thirds(Moment(1930, 1, 1), Moment(1939, 12, 31, 23, 59, 59), 0)

    def test_late_century(self):
        """Test 'late' qualifier on century → the last third of 1801-1900."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.ABOUT,
                    relation=DateRelation.ON,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.CENTURY,
                    qualifier=DateQualifier.LATE,
                    year="1850",
                )
            ],
            comment="Fin du 19e siècle",
        )

        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)

        assert (begin, end) == _thirds(Moment(1801, 1, 1), Moment(1900, 12, 31, 23, 59, 59), 2)

    @requires_convertdate_or_icu
    def test_islamic_calendar_conversion(self):
        """Test Islamic calendar date is correctly converted to Gregorian."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    relation=DateRelation.ON,
                    calendar=CalendarType.ISLAMIC_CIVIL,
                    granularity=DateGranularity.DATE,
                    year="1445",
                    month=9,
                    day=10,
                )
            ],
            comment="10 Ramadan 1445",
        )

        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)

        # 10 Ramadan 1445 ≈ 20 March 2024
        assert begin is not None
        assert begin.year == 2024
        assert begin.month == 3
        assert begin.day == 20
        assert end is not None
        assert end.year == 2024


# ─── Integration Tests ───────────────────────────────────────────


class TestIntegration:
    """Integration tests combining multiple components."""

    def test_complete_workflow_simple_date(self):
        """Test complete workflow: create → serialize → deserialize → calculate."""
        # Create
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    relation=DateRelation.ON,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.DATE,
                    year="2024",
                    month=6,
                    day=15,
                )
            ],
            comment="Test complet",
        )

        # Serialize
        json_data = DateService.to_date_details_json(details)

        # Deserialize
        restored = DateService.parse_date_details(json_data)
        assert restored is not None

        # Calculate
        begin = DateService.calculate_date_begin(restored)
        end = DateService.calculate_date_end(restored)

        assert begin == Moment(2024, 6, 15, 0, 0, 0)
        assert end == Moment(2024, 6, 15, 23, 59, 59)

    def test_complete_workflow_complex_period(self):
        """Test complex period with seasons and qualifiers."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.ABOUT,
                    relation=DateRelation.FROM,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.SEASON,
                    season_system=SeasonSystem.TEMPERATE_4,
                    season="summer",
                    hemisphere=Hemisphere.NORTH,
                    year="1985",
                ),
                DateComponent(
                    quality=DateQuality.ABOUT,
                    relation=DateRelation.TO,
                    calendar=CalendarType.GREGORIAN,
                    granularity=DateGranularity.SEASON,
                    season_system=SeasonSystem.TEMPERATE_4,
                    season="autumn",
                    hemisphere=Hemisphere.NORTH,
                    year="1985",
                ),
            ],
            dates_relationship=DateRelationship.FROM_TO,
            comment="Été à automne 1985",
        )

        json_data = DateService.to_date_details_json(details)
        restored = DateService.parse_date_details(json_data)

        begin = DateService.calculate_date_begin(restored)
        end = DateService.calculate_date_end(restored)

        assert begin.year == 1985
        assert begin.month == 6  # Summer starts June 21
        assert end.year == 1985
        assert end.month == 12  # Autumn ends Dec 20


# ─── Lot 3: Calendar conversion tests ────────────────────────────────


class TestCalendarConversions:
    """Tests for non-Gregorian calendar conversions."""

    @requires_convertdate_or_icu
    def test_hebrew_passover(self):
        """Hebrew 15 Nisan 5784 = 23 April 2024.

        Nisan is month **8** here, not 1. The month a date carries is the one
        the widget wrote, and the widget numbers in ICU's order — from
        Tishrei, with a slot for Adar I, so Nisan falls eighth in a leap year
        such as 5784. This test used to pass month=1 and expect Passover, which
        was `convertdate`'s Nisan-first numbering: it asserted the very
        disagreement between converter and widget that put every Hebrew date
        entered through the interface some six months out.
        """
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    calendar=CalendarType.HEBREW,
                    granularity=DateGranularity.DATE,
                    year="5784",
                    month=8,
                    day=15,
                )
            ],
        )
        begin = DateService.calculate_date_begin(details)
        assert begin is not None
        assert (begin.year, begin.month, begin.day) == (2024, 4, 23)
        assert begin.month == 4

    @requires_convertdate_or_icu
    def test_persian_nowruz(self):
        """Persian 1 Farvardin 1403 ≈ 20 March 2024."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    calendar=CalendarType.PERSIAN,
                    granularity=DateGranularity.DATE,
                    year="1403",
                    month=1,
                    day=1,
                )
            ],
        )
        begin = DateService.calculate_date_begin(details)
        assert begin is not None
        assert begin.year == 2024
        assert begin.month == 3
        assert begin.day == 20

    @requires_convertdate
    def test_french_republican(self):
        """French Republican An II, mois 11, jour 10 ≈ 28 July 1794."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    calendar=CalendarType.FRENCH_REPUBLICAN,
                    granularity=DateGranularity.DATE,
                    year="2",
                    month=11,
                    day=10,
                )
            ],
        )
        begin = DateService.calculate_date_begin(details)
        assert begin is not None
        assert begin.year == 1794
        assert begin.month == 7

    def test_buddhist_year(self):
        """Buddhist 2567 = Gregorian 2024."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    calendar=CalendarType.BUDDHIST,
                    granularity=DateGranularity.DATE,
                    year="2567",
                )
            ],
        )
        begin = DateService.calculate_date_begin(details)
        assert begin is not None
        assert begin.year == 2024
        assert begin.month == 1
        assert begin.day == 1

    @requires_convertdate
    def test_julian_date(self):
        """Julian calendar conversion."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    calendar=CalendarType.JULIAN,
                    granularity=DateGranularity.DATE,
                    year="1700",
                    month=1,
                    day=1,
                )
            ],
        )
        begin = DateService.calculate_date_begin(details)
        assert begin is not None
        # Julian 1 Jan 1700 = Gregorian 11 Jan 1700
        assert begin.year == 1700
        assert begin.month == 1
        assert begin.day == 11

    @requires_icu
    def test_indian_saka_via_icu(self):
        """Indian (Saka) calendar via PyICU: 1946/1/1 ≈ 21 March 2024."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    calendar=CalendarType.INDIAN,
                    granularity=DateGranularity.DATE,
                    year="1946",
                    month=1,
                    day=1,
                )
            ],
        )
        begin = DateService.calculate_date_begin(details)
        assert begin is not None
        assert begin.year == 2024
        assert begin.month == 3
        assert 20 <= begin.day <= 22

    @requires_convertdate_or_icu
    def test_coptic_calendar(self):
        """Coptic 1740/7/11 ≈ 20 March 2024."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    calendar=CalendarType.COPTIC,
                    granularity=DateGranularity.DATE,
                    year="1740",
                    month=7,
                    day=11,
                )
            ],
        )
        begin = DateService.calculate_date_begin(details)
        assert begin is not None
        assert begin.year == 2024
        assert begin.month == 3

    @requires_icu
    def test_icu_fallback_for_persian(self):
        """Persian via ICU produces same result as convertdate."""
        from datation.service import _icu_to_gregorian

        result = _icu_to_gregorian(CalendarType.PERSIAN, 1403, 1, 1)
        assert result is not None
        assert result == (2024, 3, 20)


class TestLocalizedFormatting:
    """Tests for PyICU localized date formatting."""

    @requires_icu
    def test_format_islamic_arabic(self):
        """Islamic date formatted in Arabic script."""
        from datation.service import format_date_localized

        result = format_date_localized(1445, 9, 10, "islamic", "ar")
        assert result is not None
        assert "رمضان" in result  # Ramadan in Arabic

    @requires_icu
    def test_format_buddhist_khmer(self):
        """Buddhist date formatted in Khmer script."""
        from datation.service import format_date_localized

        result = format_date_localized(2567, 3, 20, "buddhist", "km")
        assert result is not None
        assert "2567" in result or "២៥៦៧" in result  # Year in ASCII or Khmer digits

    @requires_icu
    def test_format_persian_farsi(self):
        """Persian date formatted in Farsi script."""
        from datation.service import format_date_localized

        result = format_date_localized(1403, 1, 1, "persian", "fa")
        assert result is not None
        assert "فروردین" in result  # Farvardin in Farsi


# ─── Lot 3: Holiday tests ────────────────────────────────────────────


class TestHolidays:
    """Tests for holiday date calculation."""

    def test_easter_2024(self):
        """Easter 2024 = 31 March 2024."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    granularity=DateGranularity.HOLIDAY,
                    holiday="easter",
                    year="2024",
                )
            ],
        )
        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)
        assert begin is not None
        assert begin == Moment(2024, 3, 31, 0, 0, 0)
        assert end == Moment(2024, 3, 31, 23, 59, 59)

    def test_christmas(self):
        """Christmas is always Dec 25."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    granularity=DateGranularity.HOLIDAY,
                    holiday="christmas",
                    year="2024",
                )
            ],
        )
        begin = DateService.calculate_date_begin(details)
        assert begin == Moment(2024, 12, 25, 0, 0, 0)

    @requires_convertdate
    def test_ramadan_1445(self):
        """Ramadan 1445 spans ~30 days in March-April 2024.

        The component names the Hijri calendar its year is given in. It used to
        leave the calendar at its Gregorian default beside the Hijri year 1445,
        and passed only because the resolver read the year in the holiday's
        calendar whatever the row said — the contradiction defect 132 closed.
        """
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    calendar=CalendarType.ISLAMIC_CIVIL,
                    granularity=DateGranularity.HOLIDAY,
                    holiday="ramadan_begin",
                    year="1445",
                )
            ],
        )
        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)
        assert begin is not None
        assert begin.year == 2024
        assert begin.month == 3
        assert end is not None
        # End is roughly 30 days later
        assert (end - begin).days >= 28

    @requires_uposatha
    def test_vesak_2024_via_uposatha(self):
        """Vesak 2024 ≈ 22 May 2024 (via uposatha library)."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    granularity=DateGranularity.HOLIDAY,
                    holiday="vesak",
                    year="2024",
                )
            ],
        )
        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)
        assert begin is not None
        assert begin.year == 2024
        assert begin.month == 5
        assert end is not None
        assert begin.day == end.day  # Single-day holiday

    @requires_uposatha
    def test_asalha_puja_2024(self):
        """Asalha Puja 2024 via uposatha."""
        from datation.service import _calculate_holiday_range

        result = _calculate_holiday_range("asalha_puja", 2024)
        assert result is not None
        start, end = result
        assert start.year == 2024
        # Asalha Puja is in July
        assert start.month == 7


# ─── Lot 3: New season system tests ──────────────────────────────────


class TestNewSeasonSystems:
    """Tests for season systems added in Lot 3."""

    def test_tropical_2_dry(self):
        """Tropical 2: dry season Nov–Apr."""
        start, end = SeasonCalculator.calculate_season_range("2024", SeasonSystem.TROPICAL_2, "dry")
        assert start.month == 11
        assert start.year == 2024
        assert end.month == 4
        assert end.year == 2025  # Cross-year

    def test_tropical_2_wet(self):
        """Tropical 2: wet season May–Oct."""
        start, end = SeasonCalculator.calculate_season_range("2024", SeasonSystem.TROPICAL_2, "wet")
        assert start.month == 5
        assert end.month == 10
        assert start.year == end.year == 2024

    def test_tropical_3_cool(self):
        """Tropical 3: cool season Nov–Feb (cross-year)."""
        start, end = SeasonCalculator.calculate_season_range("2024", SeasonSystem.TROPICAL_3, "cool")
        assert start.month == 11
        assert start.year == 2024
        assert end.month == 2
        assert end.year == 2025

    def test_sami_8_winter(self):
        """Sámi 8: dálvi (winter) Dec 16–Mar 14, cross-year."""
        start, end = SeasonCalculator.calculate_season_range("2024", SeasonSystem.SAMI_8, "dálvi")
        assert start.month == 12
        assert start.day == 16
        assert end.month == 3
        assert end.day == 14
        assert end.year == 2025

    def test_sami_8_summer(self):
        """Sámi 8: geassi (summer) Jul 1–Aug 15."""
        start, end = SeasonCalculator.calculate_season_range("2024", SeasonSystem.SAMI_8, "geassi")
        assert start == Moment(2024, 7, 1, 0, 0, 0)
        assert end == Moment(2024, 8, 15, 23, 59, 59)

    def test_ojibwe_6_spring(self):
        """Ojibwe 6: ziigwan (spring) Mar–Apr."""
        start, end = SeasonCalculator.calculate_season_range("2024", SeasonSystem.OJIBWE_6, "ziigwan")
        assert start.month == 3
        assert end.month == 4

    def test_ojibwe_6_winter_cross_year(self):
        """Ojibwe 6: biboon (winter) Dec–Jan, cross-year."""
        start, end = SeasonCalculator.calculate_season_range("2024", SeasonSystem.OJIBWE_6, "biboon")
        assert start.month == 12
        assert end.month == 1
        assert end.year == 2025

    @requires_ephem
    def test_chinese_24_lichun(self):
        """Chinese 24: lichun (Beginning of Spring) ≈ Feb 4."""
        start, end = SeasonCalculator.calculate_season_range("2024", SeasonSystem.CHINESE_24, "lichun")
        assert start.month == 2
        assert 3 <= start.day <= 5  # Typically Feb 3-5

    def test_chinese_24_invalid_term(self):
        """Chinese 24: invalid term raises ValueError."""
        with pytest.raises(ValueError, match="Unknown Chinese solar term"):
            SeasonCalculator.calculate_season_range("2024", SeasonSystem.CHINESE_24, "bogus")

    def test_temperate_4_astronomical_winter_cross_year(self):
        """Temperate 4 astronomical: winter 2024/2025 spans Dec–Mar."""
        start, end = SeasonCalculator.calculate_season_range(
            "2024/2025", SeasonSystem.TEMPERATE_4, "winter", Hemisphere.NORTH
        )
        assert start.month == 12
        assert start.year == 2024
        assert end.month == 3
        assert end.year == 2025

    def test_temperate_4_south_winter(self):
        """Southern hemisphere winter is Jun–Sep."""
        start, end = SeasonCalculator.calculate_season_range(
            "2024", SeasonSystem.TEMPERATE_4, "winter", Hemisphere.SOUTH
        )
        assert start.month == 6
        assert end.month == 9


# ─── Lot 3: Day qualifier tests ──────────────────────────────────────


class TestDayQualifiers:
    """Tests for dawn/dusk and other time-of-day qualifiers."""

    def test_dawn(self):
        """Dawn = 05:00–07:00."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    granularity=DateGranularity.DATE,
                    qualifier=DateQualifier.DAWN,
                    year="2024",
                    month=6,
                    day=15,
                )
            ],
        )
        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)
        assert begin == Moment(2024, 6, 15, 5, 0, 0)
        assert end == Moment(2024, 6, 15, 7, 0, 0)

    def test_dusk(self):
        """Dusk = 18:00–20:00."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    granularity=DateGranularity.DATE,
                    qualifier=DateQualifier.DUSK,
                    year="2024",
                    month=6,
                    day=15,
                )
            ],
        )
        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)
        assert begin == Moment(2024, 6, 15, 18, 0, 0)
        assert end == Moment(2024, 6, 15, 20, 0, 0)

    def test_night_cross_midnight(self):
        """Night = 22:00–06:00 (next day)."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    granularity=DateGranularity.DATE,
                    qualifier=DateQualifier.NIGHT,
                    year="2024",
                    month=6,
                    day=15,
                )
            ],
        )
        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)
        assert begin == Moment(2024, 6, 15, 22, 0, 0)
        assert end == Moment(2024, 6, 16, 6, 0, 0)


# ─── Lot 3: Multi-date relationship tests ────────────────────────────


class TestMultiDateRelationships:
    """Tests for either_or, and, range relationships."""

    def test_either_or(self):
        """either_or: date_begin=min, date_end=max."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.MAYBE,
                    granularity=DateGranularity.DATE,
                    year="1920",
                ),
                DateComponent(
                    quality=DateQuality.MAYBE,
                    granularity=DateGranularity.DATE,
                    year="1925",
                ),
            ],
            dates_relationship=DateRelationship.EITHER_OR,
        )
        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)
        assert begin == Moment(1920, 1, 1, 0, 0, 0)
        assert end == Moment(1925, 12, 31, 23, 59, 59)

    def test_either_or_spans_more_than_two_alternatives(self):
        """either_or covers the earliest to the latest of its alternatives."""
        details = DateDetails(
            dates=[
                DateComponent(quality=DateQuality.MAYBE, granularity=DateGranularity.DATE, year="2024", month=3),
                DateComponent(quality=DateQuality.MAYBE, granularity=DateGranularity.DATE, year="2024", month=6),
                DateComponent(quality=DateQuality.MAYBE, granularity=DateGranularity.DATE, year="2024", month=9),
            ],
            dates_relationship=DateRelationship.EITHER_OR,
        )
        begin = DateService.calculate_date_begin(details)
        end = DateService.calculate_date_end(details)
        assert begin == Moment(2024, 3, 1, 0, 0, 0)
        assert end == Moment(2024, 9, 30, 23, 59, 59)

    def test_either_or_rejects_a_single_alternative(self):
        """An alternative needs something to be an alternative to."""
        with pytest.raises(ValueError, match="at least 2"):
            DateDetails(
                dates=[DateComponent(quality=DateQuality.MAYBE, year="2024")],
                dates_relationship=DateRelationship.EITHER_OR,
            )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


# ─── Chinese Lunar Calendar (lunar-python) ──────────────────────


@requires_lunar_python
class TestLunarPythonConversion:
    """Tests for Chinese lunar → Gregorian conversion via lunar-python."""

    def test_chinese_new_year_2024(self):
        """Chinese lunar 2024/1/1 → Gregorian 2024-02-10."""
        from datation.service import _convert_to_gregorian

        result = _convert_to_gregorian(CalendarType.CHINESE, 2024, 1, 1)
        assert result == (2024, 2, 10)

    def test_mid_autumn_2024(self):
        """Chinese lunar 2024/8/15 → Gregorian 2024-09-17."""
        from datation.service import _convert_to_gregorian

        result = _convert_to_gregorian(CalendarType.CHINESE, 2024, 8, 15)
        assert result == (2024, 9, 17)

    def test_dragon_boat_2025(self):
        """Chinese lunar 2025/5/5 → Gregorian 2025-05-31."""
        from datation.service import _convert_to_gregorian

        result = _convert_to_gregorian(CalendarType.CHINESE, 2025, 5, 5)
        assert result == (2025, 5, 31)


@requires_lunar_python
class TestChineseHolidays:
    """Tests for Chinese festival date calculations."""

    def test_chinese_new_year_2024(self):
        from datation.service import _calculate_holiday_range

        result = _calculate_holiday_range("chinese_new_year", 2024)
        assert result is not None
        start, end = result
        assert start.year == 2024
        assert start.month == 2
        assert start.day == 10

    def test_mid_autumn_2024(self):
        from datation.service import _calculate_holiday_range

        result = _calculate_holiday_range("mid_autumn", 2024)
        assert result is not None
        assert result[0].month == 9
        assert result[0].day == 17

    def test_dragon_boat_2024(self):
        from datation.service import _calculate_holiday_range

        result = _calculate_holiday_range("dragon_boat", 2024)
        assert result is not None
        assert result[0].month == 6
        assert result[0].day == 10

    def test_chinese_new_year_eve_2024(self):
        from datation.service import _calculate_holiday_range

        result = _calculate_holiday_range("chinese_new_year_eve", 2024)
        assert result is not None
        # Eve is day before CNY (2024-02-10) → 2024-02-09
        assert result[0].month == 2
        assert result[0].day == 9

    def test_all_chinese_festivals_calculable(self):
        """All 9 Chinese festivals should return results for 2024."""
        from datation.service import _calculate_holiday_range

        codes = [
            "chinese_new_year",
            "chinese_new_year_eve",
            "lantern_festival",
            "dragon_head",
            "dragon_boat",
            "qixi",
            "mid_autumn",
            "chongyang",
            "laba",
        ]
        for code in codes:
            result = _calculate_holiday_range(code, 2024)
            assert result is not None, f"{code} returned None for 2024"


@requires_lunar_python
class TestChineseYearMetadata:
    """Tests for get_chinese_year_metadata."""

    def test_2024_dragon(self):
        from datation.service import get_chinese_year_metadata

        meta = get_chinese_year_metadata(2024)
        assert meta is not None
        assert meta["gan_zhi"] == "甲辰"
        assert meta["zodiac"] == "龙"
        assert meta["zodiac_pinyin"] == "Dragon"
        assert meta["year"] == 2024

    def test_2025_snake(self):
        from datation.service import get_chinese_year_metadata

        meta = get_chinese_year_metadata(2025)
        assert meta is not None
        assert meta["zodiac_pinyin"] == "Snake"

    def test_leap_year_detection(self):
        """2023 has a leap month (leap 2nd month)."""
        from datation.service import get_chinese_year_metadata

        meta = get_chinese_year_metadata(2023)
        assert meta is not None
        assert meta["is_leap_year"] is True

    def test_non_leap_year(self):
        """2024 has no leap month."""
        from datation.service import get_chinese_year_metadata

        meta = get_chinese_year_metadata(2024)
        assert meta is not None
        assert meta["is_leap_year"] is False

    def test_a_library_failure_is_raised_coded_not_flattened_to_none(self, monkeypatch):
        """A present library refusing the year is not the same as an absent one."""
        import lunar_python
        import pytest as _pytest

        from datation.errors import DatingError
        from datation.service import get_chinese_year_metadata

        def _boom(*args, **kwargs):
            raise RuntimeError("refused")

        monkeypatch.setattr(lunar_python.Lunar, "fromYmd", _boom)
        with _pytest.raises(DatingError) as excinfo:
            get_chinese_year_metadata(2024)
        assert excinfo.value.code == "dating.conversion.failed"
        assert excinfo.value.params == {"calendar": "chinese", "date": "2024"}


class TestTimezoneHandling:
    """Wall-clock values are read in a timezone and stored in UTC."""

    def _details(self, **overrides) -> DateDetails:
        fields = {
            "quality": DateQuality.SURE,
            "granularity": DateGranularity.DATE,
            "year": "2024",
            "month": 6,
            "day": 15,
        }
        fields.update(overrides)
        return DateDetails(dates=[DateComponent(**fields)])

    def test_bounds_stay_naive_without_a_default(self):
        """Callers that omit the timezone keep the previous wall-clock behaviour."""
        begin = DateService.calculate_date_begin(self._details())
        assert begin is not None
        assert begin.utc is False
        assert (begin.hour, begin.minute) == (0, 0)

    def test_default_timezone_shifts_the_bound_to_utc(self):
        """Midnight in Brussels is 22:00 UTC the previous day in June."""
        begin = DateService.calculate_date_begin(self._details(), "Europe/Brussels")
        assert begin is not None
        assert begin.utc is True
        assert (begin.year, begin.month, begin.day, begin.hour) == (2024, 6, 14, 22)

    def test_component_timezone_wins_over_the_default(self):
        """An explicit timezone on the component overrides the instance default."""
        begin = DateService.calculate_date_begin(
            self._details(timezone="Asia/Tokyo"),
            "Europe/Brussels",
        )
        assert begin is not None
        assert (begin.year, begin.month, begin.day, begin.hour) == (2024, 6, 14, 15)

    def test_time_precision_is_converted(self):
        """An hour-precision component lands on the matching UTC instant."""
        details = self._details(hour=14, minute=30)
        begin = DateService.calculate_date_begin(details, "Europe/Brussels")
        assert begin is not None
        assert (begin.hour, begin.minute) == (12, 30)

    def test_unknown_timezone_falls_back_to_utc(self):
        """An unusable identifier still yields a UTC, comparable moment."""
        begin = DateService.calculate_date_begin(self._details(), "Mars/Olympus_Mons")
        assert begin is not None
        assert begin.utc is True
        assert (begin.year, begin.month, begin.day, begin.hour) == (2024, 6, 15, 0)

    def test_mixed_timezones_across_alternatives_stay_comparable(self):
        """either_or picks the earliest bound even across different timezones."""
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.MAYBE,
                    granularity=DateGranularity.DATE,
                    year="2024",
                    month=6,
                    day=15,
                    timezone="Asia/Tokyo",
                ),
                DateComponent(
                    quality=DateQuality.MAYBE,
                    granularity=DateGranularity.DATE,
                    year="2024",
                    month=6,
                    day=15,
                ),
            ],
            dates_relationship=DateRelationship.EITHER_OR,
        )
        begin = DateService.calculate_date_begin(details, "Europe/Brussels")
        assert begin is not None
        assert begin.hour == 15  # Tokyo midnight, the earlier of the two


class TestPeriodBoundaries:
    """Centuries and millennia are counted from year 1."""

    def _bounds(self, granularity: DateGranularity, year: str):
        details = DateDetails(
            dates=[DateComponent(quality=DateQuality.ABOUT, granularity=granularity, year=year)]
        )
        return DateService.calculate_date_begin(details), DateService.calculate_date_end(details)

    def test_century_runs_from_01_to_00(self):
        """The 19th century is 1801-1900, not 1800-1899."""
        begin, end = self._bounds(DateGranularity.CENTURY, "1850")
        assert begin == Moment(1801, 1, 1, 0, 0, 0)
        assert end == Moment(1900, 12, 31, 23, 59, 59)

    def test_year_ending_in_00_closes_its_century(self):
        """1900 is the last year of the 19th century."""
        begin, end = self._bounds(DateGranularity.CENTURY, "1900")
        assert begin == Moment(1801, 1, 1, 0, 0, 0)
        assert end == Moment(1900, 12, 31, 23, 59, 59)

    def test_year_ending_in_01_opens_the_next_century(self):
        """1901 opens the 20th century."""
        begin, end = self._bounds(DateGranularity.CENTURY, "1901")
        assert begin == Moment(1901, 1, 1, 0, 0, 0)
        assert end == Moment(2000, 12, 31, 23, 59, 59)

    def test_millennium_runs_from_001_to_000(self):
        """The 2nd millennium is 1001-2000."""
        begin, end = self._bounds(DateGranularity.MILLENNIUM, "1850")
        assert begin == Moment(1001, 1, 1, 0, 0, 0)
        assert end == Moment(2000, 12, 31, 23, 59, 59)

    def test_millennium_boundary_year(self):
        """2000 closes the 2nd millennium; 2001 opens the 3rd."""
        assert self._bounds(DateGranularity.MILLENNIUM, "2000")[1] == Moment(2000, 12, 31, 23, 59, 59)
        assert self._bounds(DateGranularity.MILLENNIUM, "2001")[0] == Moment(2001, 1, 1, 0, 0, 0)

    def test_decade_keeps_the_common_reading(self):
        """The 1930s remain 1930-1939, which is how a decade is named."""
        begin, end = self._bounds(DateGranularity.DECADE, "1937")
        assert begin == Moment(1930, 1, 1, 0, 0, 0)
        assert end == Moment(1939, 12, 31, 23, 59, 59)


@requires_lunar_python
class TestChineseLunarBounds:
    """A lunar month straddles Gregorian months, so its span comes from the
    lunar calendar itself rather than from Gregorian month lengths."""

    def _bounds(self, **fields):
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    calendar=CalendarType.CHINESE,
                    granularity=DateGranularity.DATE,
                    **fields,
                )
            ]
        )
        return DateService.calculate_date_begin(details), DateService.calculate_date_end(details)

    def test_day_precision_matches_the_known_conversion(self):
        """The 15th day of the 8th lunar month of 2024 is 17 September 2024."""
        begin, end = self._bounds(year="2024", month=8, day=15)
        assert begin == Moment(2024, 9, 17, 0, 0, 0)
        assert end == Moment(2024, 9, 17, 23, 59, 59)

    def test_month_precision_spans_two_gregorian_months(self):
        """The 8th lunar month of 2024 runs 3 September to 2 October."""
        begin, end = self._bounds(year="2024", month=8)
        assert begin == Moment(2024, 9, 3, 0, 0, 0)
        assert end == Moment(2024, 10, 2, 23, 59, 59)

    def test_year_precision_ends_on_the_eve_of_the_next_new_year(self):
        """The lunar year 2024 runs from 10 February 2024 to 28 January 2025."""
        begin, end = self._bounds(year="2024")
        assert begin == Moment(2024, 2, 10, 0, 0, 0)
        assert end == Moment(2025, 1, 28, 23, 59, 59)

    def test_embolismic_year_covers_thirteen_months(self):
        """2023 has a leap 2nd month, so its year span reaches into 2024."""
        begin, end = self._bounds(year="2023")
        assert begin == Moment(2023, 1, 22, 0, 0, 0)
        assert end == Moment(2024, 2, 9, 23, 59, 59)

    def test_leap_month_is_distinct_from_the_regular_one(self):
        """The leap 2nd month of 2023 follows the regular 2nd month."""
        regular_begin, regular_end = self._bounds(year="2023", month=2)
        leap_begin, leap_end = self._bounds(year="2023", month=-2)
        assert regular_begin == Moment(2023, 2, 20, 0, 0, 0)
        assert regular_end == Moment(2023, 3, 21, 23, 59, 59)
        assert leap_begin == Moment(2023, 3, 22, 0, 0, 0)
        assert leap_end == Moment(2023, 4, 19, 23, 59, 59)

    def test_leap_month_absent_from_the_year_resolves_to_nothing(self):
        """2024 has no leap 2nd month, so the component cannot be placed."""
        assert self._bounds(year="2024", month=-2) == (None, None)

    def test_day_beyond_the_lunar_month_resolves_to_nothing(self):
        """Lunar months hold 29 or 30 days, never 31."""
        assert self._bounds(year="2024", month=8, day=31) == (None, None)

    def test_time_of_day_is_applied_to_the_resolved_day(self):
        """An hour-precision component keeps the converted Gregorian day."""
        begin, end = self._bounds(year="2024", month=8, day=15, hour=14, minute=30)
        assert begin == Moment(2024, 9, 17, 14, 30, 0)
        assert end == Moment(2024, 9, 17, 14, 30, 59)


@requires_lunar_python
class TestChineseLunarMonths:
    """The month listing reflects the real composition of the lunar year."""

    def test_ordinary_year_has_twelve_months(self):
        from datation.service import chinese_lunar_months

        months = chinese_lunar_months(2024)
        assert months is not None
        assert [number for number, _ in months] == list(range(1, 13))

    def test_embolismic_year_inserts_a_negative_month(self):
        from datation.service import chinese_lunar_months

        months = chinese_lunar_months(2023)
        assert months is not None
        assert [number for number, _ in months] == [1, 2, -2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]

    def test_every_month_holds_twenty_nine_or_thirty_days(self):
        from datation.service import chinese_lunar_months

        for year in (2023, 2024, 2025):
            months = chinese_lunar_months(year)
            assert months is not None
            assert all(count in (29, 30) for _, count in months)

    def test_metadata_names_the_leap_month(self):
        from datation.service import get_chinese_year_metadata

        assert get_chinese_year_metadata(2023)["leap_month"] == -2
        assert get_chinese_year_metadata(2024)["leap_month"] is None
        assert get_chinese_year_metadata(2024)["month_count"] == 12
        assert get_chinese_year_metadata(2023)["month_count"] == 13


class TestLeapMonthValidation:
    """Negative month numbers denote leap months and must survive validation."""

    def test_negative_month_is_accepted(self):
        component = DateComponent(quality=DateQuality.SURE, month=-4)
        assert component.month == -4

    def test_out_of_range_month_is_still_rejected(self):
        with pytest.raises(ValueError):
            DateComponent(quality=DateQuality.SURE, month=14)
        with pytest.raises(ValueError):
            DateComponent(quality=DateQuality.SURE, month=-14)
        with pytest.raises(ValueError):
            DateComponent(quality=DateQuality.SURE, month=0)

    def test_a_leap_month_survives_the_json_round_trip(self):
        original = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    calendar=CalendarType.CHINESE,
                    year="2023",
                    month=-2,
                    day=1,
                )
            ]
        )
        restored = DateDetails.from_dict(original.to_dict())
        assert restored.dates[0].month == -2


class TestFractionalSeconds:
    """Sub-second precision rides on the decimal part of `second`."""

    def _bounds(self, second):
        details = DateDetails(
            dates=[
                DateComponent(
                    quality=DateQuality.SURE,
                    granularity=DateGranularity.DATE,
                    year="2024",
                    month=1,
                    day=15,
                    hour=14,
                    minute=23,
                    second=second,
                )
            ]
        )
        return DateService.calculate_date_begin(details), DateService.calculate_date_end(details)

    def test_a_fraction_reaches_the_computed_bound(self):
        begin, end = self._bounds(45.12)
        assert begin == Moment(2024, 1, 15, 14, 23, 45, 120000)
        assert end == Moment(2024, 1, 15, 14, 23, 45, 120000)

    def test_a_whole_second_carries_no_microseconds(self):
        begin, _ = self._bounds(45)
        assert begin.microsecond == 0

    def test_two_frames_of_one_burst_are_distinguishable(self):
        """Whole seconds would tie them; the fraction is what separates them."""
        first, _ = self._bounds(45.10)
        second, _ = self._bounds(45.35)
        assert first < second

    def test_a_value_just_under_sixty_saturates(self):
        """Rounding must not carry into a sixtieth second, which datetime rejects."""
        begin, _ = self._bounds(59.9999999)
        assert begin == Moment(2024, 1, 15, 14, 23, 59, 999999)

    def test_it_survives_the_json_round_trip(self):
        original = DateDetails(
            dates=[DateComponent(quality=DateQuality.SURE, year="2024", second=45.125)]
        )
        assert DateDetails.from_dict(original.to_dict()).dates[0].second == 45.125


class TestTimeValidation:
    """Time components were previously unchecked."""

    def test_a_fractional_second_is_accepted(self):
        assert DateComponent(quality=DateQuality.SURE, second=45.5).second == 45.5

    def test_sixty_seconds_is_rejected(self):
        with pytest.raises(ValueError):
            DateComponent(quality=DateQuality.SURE, second=60)

    def test_out_of_range_hour_and_minute_are_rejected(self):
        with pytest.raises(ValueError):
            DateComponent(quality=DateQuality.SURE, hour=24)
        with pytest.raises(ValueError):
            DateComponent(quality=DateQuality.SURE, minute=60)
        with pytest.raises(ValueError):
            DateComponent(quality=DateQuality.SURE, second=-1)

    def test_zero_stays_valid(self):
        component = DateComponent(quality=DateQuality.SURE, hour=0, minute=0, second=0)
        assert (component.hour, component.minute, component.second) == (0, 0, 0)


class TestUnresolvableNet:
    """The verdict does not depend on anyone having enumerated the cause.

    Every known silence records a reason, so the net is invisible in normal
    operation; the test therefore silences the recording to reach it.
    """

    def test_null_bounds_are_reported_even_when_nothing_was_recorded(self, monkeypatch):
        from datation.errors import UNRESOLVABLE
        from datation.service import DateService

        monkeypatch.setattr(DateService, "_record", staticmethod(lambda *args, **kwargs: None))
        details = DateDetails.from_dict(
            {"dates": [{"quality": "sure", "granularity": "holiday", "year": "1944", "holiday": "bogus"}]}
        )
        begin, end, reasons = DateService.resolve_with_reasons(details, "UTC")
        assert begin is None and end is None
        assert [r.code for r in reasons] == [UNRESOLVABLE]

    def test_a_missing_year_is_recorded_at_its_site_not_left_to_the_net(self):
        """The net answers the verdict; the site answers the question "why"."""
        from datation.service import DateService

        details = DateDetails.from_dict({"dates": [{"quality": "sure", "granularity": "date"}]})
        _begin, _end, reasons = DateService.resolve_with_reasons(details, "UTC")
        assert [r.code for r in reasons] == ["dating.year.missing"]

    def test_a_raised_failure_keeps_the_code_it_carries(self):
        """A code produced at the raise site is not flattened by the collector."""
        from datation.service import DateService

        details = DateDetails.from_dict(
            {
                "dates": [
                    {
                        "quality": "sure",
                        "granularity": "season",
                        "year": "1944",
                        "season_system": "chinese_24",
                        "season": "not_a_term",
                    }
                ]
            }
        )
        _begin, _end, reasons = DateService.resolve_with_reasons(details, "UTC")
        assert [(r.code, r.params) for r in reasons] == [
            ("dating.season.unknown", {"season": "not_a_term", "system": "chinese_24"})
        ]

    def test_an_open_ended_relation_does_not_trip_the_net(self):
        from datation.service import DateService

        details = DateDetails.from_dict(
            {"dates": [{"quality": "sure", "granularity": "date", "relation": "before", "year": "1900"}]}
        )
        begin, end, reasons = DateService.resolve_with_reasons(details, "UTC")
        assert begin is None
        assert end is not None
        assert reasons == []

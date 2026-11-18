"""What the catalog lists, read directly rather than through an application."""

from __future__ import annotations

import pytest

from datation import catalog
from datation.model import CalendarType, SeasonSystem
from datation.service import HOLIDAY_YEAR_CALENDAR


class TestHolidays:
    def test_a_group_keeps_its_own_holidays_only(self):
        jewish = catalog.holidays("en", "jewish")
        assert jewish and {h.group for h in jewish} == {"jewish"}
        assert len(jewish) == sum(1 for h in catalog.NAMED_HOLIDAYS if h["group"] == "jewish")

    def test_every_holiday_is_listed_without_a_group(self):
        assert {h.code for h in catalog.holidays()} == set(HOLIDAY_YEAR_CALENDAR)

    def test_a_label_falls_back_to_english(self):
        purim = next(h for h in catalog.holidays("nl") if h.code == "purim")
        assert purim.label == "Purim"
        assert next(h for h in catalog.holidays("he") if h.code == "purim").label == "פורים"

    def test_the_groups_are_named_in_the_language_asked(self):
        assert catalog.holiday_groups("fr")["jewish"] == "Juif"


class TestCalendars:
    def test_every_calendar_of_the_model_is_listed(self):
        assert {c.code for c in catalog.calendars()} == {c.value for c in CalendarType}

    def test_a_search_matches_a_label_in_any_language(self):
        assert [c.code for c in catalog.calendars("en", "hébraïque")] == ["hebrew"]


class TestSeasons:
    @pytest.mark.parametrize("system", list(SeasonSystem))
    def test_the_count_a_system_declares_is_the_seasons_it_lists(self, system):
        declared = next(s for s in catalog.season_systems() if s.code == system.value)
        assert declared.season_count == len(catalog.seasons(system))

    def test_only_the_temperate_system_needs_a_hemisphere(self):
        assert [s.code for s in catalog.season_systems() if s.requires_hemisphere] == ["temperate_4"]


class TestMonths:
    def test_the_long_count_has_no_months(self):
        assert catalog.months(CalendarType.MAYA_LONG_COUNT.value) == []

    def test_the_french_republican_calendar_has_its_complementary_days(self):
        months = catalog.months(CalendarType.FRENCH_REPUBLICAN.value)
        assert len(months) == 13 and months[-1].name == "Sansculottides"

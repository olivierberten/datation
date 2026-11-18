"""The month a date carries means the same thing to the catalog and the converter.

Hebrew, Ethiopian and Islamic dates were converted by `convertdate` first, and
on all three it disagreed with the catalog:

- Hebrew: `convertdate` numbers months from Nisan, the catalog (through ICU) from
  Tishrei. Choosing "15 Nisan" in the interface converted as 15 Tishrei, some
  six months out.
- Ethiopian: converted as *Coptic* — the two share a structure but not an era,
  the Era of Martyrs (AD 284) against Amete Mihret (AD 8), so every Ethiopian
  date came out 276 years late.
- Islamic: a single `islamic` code meant the tabular civil reckoning when
  `convertdate` was installed and the astronomical one when it was not.

All three now go through ICU alone, the library that lists their months. The
expected values below are dates one can check against any almanac, and none is
derived from the code under test.
"""

from __future__ import annotations

import pytest

from datation.catalog import months
from datation.model import CalendarType
from datation.service import _convert_to_gregorian

pytest.importorskip("icu")


def _listed_number(year: int, name: str) -> int:
    """The number the catalog attaches to a Hebrew month name in a given year."""
    return next(m.number for m in months("hebrew", "en", year) if m.name == name)


class TestHebrewFollowsTheWidget:
    @pytest.mark.parametrize(
        ("year", "month_name", "day", "expected", "what"),
        [
            (5784, "Nisan", 15, (2024, 4, 23), "Passover, a leap year"),
            (5784, "Tishrei", 15, (2023, 9, 30), "Sukkot"),
            (5784, "Adar II", 14, (2024, 3, 24), "Purim, a leap year"),
            (5785, "Adar", 14, (2025, 3, 14), "Purim, an ordinary year"),
            (5785, "Nisan", 15, (2025, 4, 13), "Passover, an ordinary year"),
        ],
    )
    def test_a_month_chosen_by_name_converts_to_its_date(self, year, month_name, day, expected, what):
        """Pick the month by the name the catalog shows, convert its number."""
        number = _listed_number(year, month_name)
        assert _convert_to_gregorian(CalendarType.HEBREW, year, number, day) == expected, what

    def test_an_ordinary_year_offers_no_adar_one(self):
        """The leap-year handling was unreachable: every year showed thirteen."""
        names = [m.name for m in months("hebrew", "en", 5785)]
        assert len(names) == 12
        assert "Adar I" not in names and "Adar II" not in names
        assert "Adar" in names

    def test_a_leap_year_offers_both_and_marks_the_added_one(self):
        listed = {m.name: m for m in months("hebrew", "en", 5784)}
        assert len(listed) == 13
        assert listed["Adar I"].intercalary is True
        assert listed["Adar II"].intercalary is False


class TestEthiopianIsNotCoptic:
    def test_the_new_year_lands_in_the_right_century(self):
        """Meskerem 1, 2016 = 12 September 2023; as Coptic it came out in 2299."""
        assert _convert_to_gregorian(CalendarType.ETHIOPIAN, 2016, 1, 1) == (2023, 9, 12)

    def test_coptic_itself_is_unchanged(self):
        """Thout 1, 1740 = 12 September 2023 — Coptic keeps its own converter.

        The 12th, not the usual 11th: Coptic 1739 was a leap year (year mod 4
        == 3), which pushes the following Nayrouz back a day.
        """
        assert _convert_to_gregorian(CalendarType.COPTIC, 1740, 1, 1) == (2023, 9, 12)


class TestIslamicVariantsAreNamed:
    def test_there_is_no_unqualified_islamic_code(self):
        assert "islamic" not in {c.value for c in CalendarType}

    @pytest.mark.parametrize(
        "variant",
        ["islamic_civil", "islamic_umalqura", "islamic_astronomical", "islamic_tbla", "islamic_rgsa"],
    )
    def test_every_variant_converts(self, variant):
        assert _convert_to_gregorian(CalendarType(variant), 1445, 9, 1) is not None

    def test_ramadan_1445_begins_on_11_march_2024_in_the_civil_reckoning(self):
        assert _convert_to_gregorian(CalendarType.ISLAMIC_CIVIL, 1445, 9, 1) == (2024, 3, 11)

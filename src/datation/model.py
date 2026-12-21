"""
The ``date_details`` structure: a date expression and its components.

Implements the format of the specification (#dating-system): temporal
expressions across cultures and historical periods, stored as JSON.
"""

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Self

from datation.errors import MALFORMED, DatingError
from datation.long_count import LongCount
from datation.moment import MAX_ABS_YEAR

# ─── Metadata enums ────────────────────────────────────────────────


class DateQuality(StrEnum):
    """
    Certainty level for a date.

    Spec: #dating-fields - quality field
    """

    SURE = "sure"  # Certain
    ABOUT = "about"  # Approximate ("around", "circa")
    MAYBE = "maybe"  # Uncertain, possible
    ESTIMATED = "estimated"  # Estimated by calculation or inference
    CALCULATED = "calculated"  # Computed from other data


class DateRelation(StrEnum):
    """
    Temporal relation of the date.

    Spec: #dating-fields - relation field
    """

    ON = "on"  # On this date (single event, default)
    AS_OF = "as_of"  # State known at this point, no known start/end
    BEFORE = "before"  # Before this date, the date itself excluded
    AFTER = "after"  # After this date, the date itself excluded
    FROM = "from"  # From this date on, the date included; the start of from_to
    TO = "to"  # Up to this date, the date included; the end of from_to


class DateGranularity(StrEnum):
    """
    Temporal precision level.

    Spec: #dating-fields - granularity field

    The ``DATE`` granularity covers all calendar-precision levels (year, month,
    day, hour, minute, second). The actual precision is inferred from which
    fields are populated in the DateComponent: if ``second`` is set, precision
    is second; if only ``year`` is set, precision is year.

    The remaining explicit granularities cover supra-annual periods and special
    cases that cannot be inferred from populated fields alone. ``RELATIVE`` is
    a date counted from another: an ``offset`` before or after a ``reference``.
    """

    MILLENNIUM = "millennium"
    CENTURY = "century"
    DECADE = "decade"
    DATE = "date"  # Precision inferred: year → month → day → hour → minute → second
    SEASON = "season"
    SEMESTER = "semester"
    TRIMESTER = "trimester"
    HOLIDAY = "holiday"
    RELATIVE = "relative"  # An offset from a reference date: "24 years before the wedding"


class DateQualifier(StrEnum):
    """
    Sub-period qualifier.

    Spec: #dating-fields - qualifier field
    """

    # Temporal thirds
    EARLY = "early"  # First third of the period
    MID = "mid"  # Middle third of the period
    LATE = "late"  # Last third of the period
    BEGINNING = "beginning"  # First 15 % of the period
    END = "end"  # Last 15 % of the period

    # Day periods: only for a date known to the day
    MORNING = "morning"  # Morning
    AFTERNOON = "afternoon"  # Afternoon
    EVENING = "evening"  # Evening
    NIGHT = "night"  # Night
    DAWN = "dawn"  # Dawn
    DUSK = "dusk"  # Dusk / twilight


class CalendarType(StrEnum):
    """
    Calendar systems.

    Spec: #dating-fields - calendar field (extensible)

    Julian, Persian, French Republican, Coptic and Maya are converted by
    ``convertdate``; Chinese by ``lunar-python``. Hebrew, Ethiopian and the
    Islamic variants are converted by ``PyICU`` **only**, because the date
    catalog lists their months through ICU and the two must agree on what a
    month number means. Indian, Japanese and Dangi are ICU-only too.
    The stored field is a free string, so new values change nothing stored.
    """

    GREGORIAN = "gregorian"
    JULIAN = "julian"
    FRENCH_REPUBLICAN = "french_republican"
    HEBREW = "hebrew"
    # Hijri calendar, one code per variant. A single "islamic" used to mean the
    # tabular civil reckoning when convertdate was installed and the
    # astronomical one when it was not, so a stored date changed meaning with
    # the deployment. Each variant is now named, and converted by ICU alone.
    ISLAMIC_CIVIL = "islamic_civil"  # tabular, Friday epoch — the common arithmetical reckoning
    ISLAMIC_UMALQURA = "islamic_umalqura"  # Umm al-Qura, the official Saudi calendar
    ISLAMIC_ASTRONOMICAL = "islamic_astronomical"  # astronomical new moon
    ISLAMIC_TBLA = "islamic_tbla"  # tabular, Thursday (astronomical) epoch
    ISLAMIC_RGSA = "islamic_rgsa"  # Saudi sighting-based
    PERSIAN = "persian"  # Jalali / Solar Hijri
    BUDDHIST = "buddhist"
    CHINESE = "chinese"
    ETHIOPIAN = "ethiopian"
    MAYA_LONG_COUNT = "maya_long_count"
    # ICU-only calendars (require PyICU; not available in convertdate)
    INDIAN = "indian"  # Saka / Indian National Calendar
    JAPANESE = "japanese"
    DANGI = "dangi"  # Korean traditional calendar
    COPTIC = "coptic"
    # Extensible: can add regional/historical calendars


class Era(StrEnum):
    """
    The era a year is counted in.

    Spec: #dating-fields - era field

    A year is written as the sources write it, a positive number, and the era
    says from where it is counted. Its values depend on the calendar:

    - Gregorian and Julian: ``bce`` places the year before the common era —
      44 with ``bce`` is 44 BC; absent, the year is of the common era.
      Historical counting has no year 0, so 1 BC is followed by AD 1.
    - Japanese: the era (nengō) the year counts from, required, by its code —
      ``showa_1926`` with year 20 is 1945. The codes are listed by
      ``datation.japanese_eras``; this enumeration holds only the fixed value.
    - Every other calendar counts its years from an epoch of its own and takes
      none.
    """

    BCE = "bce"


#: Calendars whose years may be counted before the common era.
ERA_CALENDARS = frozenset({CalendarType.GREGORIAN, CalendarType.JULIAN})

#: A Japanese era code: romanized name and the Gregorian year it began.
_JAPANESE_ERA_CODE = re.compile(r"^[a-z0-9_]+_\d+$")

#: A year as written: one number, or two for dual dating ("1944/1945"). No sign:
#: a year before the common era is written with its era.
_YEAR_TEXT = re.compile(r"^\d+(/\d+)?$")


class NewYearBegin(StrEnum):
    """
    New year start date for non-standard calendars.

    Spec: #dating-fields - new_year_begin field
    """

    JANUARY_1 = "january_1"  # Default Gregorian
    MARCH_1 = "march_1"  # Ancient Roman
    MARCH_25 = "march_25"  # Old English style (pre-1752)
    SEPTEMBER_1 = "september_1"  # Byzantine


class SeasonSystem(StrEnum):
    """
    Season systems across cultures.

    Spec: #dating-season-systems
    """

    TEMPERATE_4 = "temperate_4"  # Four temperate seasons
    TROPICAL_2 = "tropical_2"  # Two tropical seasons (dry/wet)
    TROPICAL_3 = "tropical_3"  # Three tropical seasons
    INDIAN_6 = "indian_6"  # Six Indian seasons (Ritu)
    CHINESE_24 = "chinese_24"  # 24 Chinese solar terms
    KAKADU_6 = "kakadu_6"  # Six Kakadu seasons (Australian Aboriginal)
    SAMI_8 = "sami_8"  # Eight Sami seasons (Lapland)
    OJIBWE_6 = "ojibwe_6"  # Six Ojibwe seasons (Great Lakes)


class Hemisphere(StrEnum):
    """Hemisphere for season systems."""

    NORTH = "north"
    SOUTH = "south"


class DateRelationship(StrEnum):
    """
    Relationship between multiple dates.

    Spec: #dating-fields - dates_relationship field
    """

    # Note: None (absent) = single date (default)
    EITHER_OR = "either_or"  # Alternatives, one of which is the real date
    FROM_TO = "from_to"  # From date A to date B (period the subject spans)
    BETWEEN = "between"  # Somewhere within two dates (uncertain single date)
    AND = "and"  # Several dates that all apply


class OffsetDirection(StrEnum):
    """Which side of its reference a relative date lies on."""

    BEFORE = "before"
    AFTER = "after"


#: The units of an offset, longest first. The last one written is the offset's
#: precision: "24 years" is known to the year, "68 years 3 months 14 days" to
#: the day.
OFFSET_UNITS = ("years", "months", "weeks", "days", "hours")

#: How deep relative dates may nest, a reference itself counted from another.
MAX_RELATIVE_DEPTH = 8

#: Calendars an offset cannot be counted in. The Maya long count is a count of
#: days with no year or month to add.
OFFSET_UNSUPPORTED_CALENDARS = frozenset({CalendarType.MAYA_LONG_COUNT})


# ─── Value Objects ───────────────────────────────────────────────


@dataclass(frozen=True)
class RelativeOffset:
    """How far a relative date lies from its reference, and on which side.

    Spec: #dating-fields - offset field

    The amounts are whole, non-negative and counted in completed units, as an
    age is: "24 years" is any time from 24 years to just under 25. At least one
    unit is written; the shortest written is the precision (``unit``).
    """

    direction: OffsetDirection
    years: int | None = None
    months: int | None = None
    weeks: int | None = None
    days: int | None = None
    hours: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.direction, OffsetDirection):
            raise DatingError(
                "dating.relative.offset_invalid",
                {"field": "direction"},
                f"an offset lies before or after its reference, not {self.direction!r}",
            )
        written = [name for name in OFFSET_UNITS if getattr(self, name) is not None]
        if not written:
            raise DatingError("dating.relative.offset_missing", {}, "an offset needs at least one amount")
        for name in written:
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise DatingError(
                    "dating.relative.offset_invalid",
                    {"field": name},
                    f"the {name} of an offset are a whole number, zero or more",
                )

    @property
    def unit(self) -> str:
        """The shortest unit written: the precision of the offset."""
        return [name for name in OFFSET_UNITS if getattr(self, name) is not None][-1]

    def amounts(self, extra: int = 0) -> dict[str, int]:
        """The amount of every unit, ``extra`` added to the shortest written."""
        values = {name: getattr(self, name) or 0 for name in OFFSET_UNITS}
        values[self.unit] += extra
        return values

    def to_dict(self) -> dict[str, Any]:
        """Convert to the stored JSON form."""
        result: dict[str, Any] = {"direction": self.direction.value}
        for name in OFFSET_UNITS:
            value = getattr(self, name)
            if value is not None:
                result[name] = value
        return result

    @classmethod
    def from_dict(cls, data: Any) -> Self:
        """Parse the stored JSON form."""
        if not isinstance(data, dict):
            raise DatingError("dating.relative.offset_missing", {}, "an offset is an object")
        try:
            direction = OffsetDirection(data.get("direction"))
        except ValueError as exc:
            raise DatingError(
                "dating.relative.offset_invalid",
                {"field": "direction"},
                f"an offset lies before or after its reference, not {data.get('direction')!r}",
            ) from exc
        return cls(direction=direction, **{name: data.get(name) for name in OFFSET_UNITS})


@dataclass(frozen=True)
class DateComponent:
    """
    Single date component within the dates array.

    Spec: #dating-fields - dates[] array element

    Important:
    - null = undefined
    - 0 = zero (for hour/minute/second only)
    - year can be a string for dual dating (e.g., "1944/1945", "1750/1751")
    """

    # Metadata
    quality: DateQuality
    relation: DateRelation = DateRelation.ON
    calendar: CalendarType = CalendarType.GREGORIAN
    new_year_begin: NewYearBegin | None = None
    era: str | None = None

    # Precision
    granularity: DateGranularity = DateGranularity.DATE
    qualifier: DateQualifier | None = None

    # Date components
    year: str | None = None  # String to support dual dating "1944/1945"
    month: int | None = None
    day: int | None = None

    # Time components (null = undefined, 0 = zero)
    hour: int | None = None
    minute: int | None = None
    #: Seconds, fractional when sub-second precision is known. A digital camera
    #: records it in a separate EXIF tag, and a burst shares one whole second,
    #: so the fraction is what tells its frames apart.
    second: int | float | None = None

    # Timezone (IANA format)
    timezone: str | None = None

    # Season system
    season_system: SeasonSystem | None = None
    season: str | None = None  # Season code specific to system
    hemisphere: Hemisphere | None = None

    # Alternative periods
    semester: int | None = None  # 1 or 2
    trimester: int | None = None  # 1, 2, 3, or 4
    holiday: str | None = None  # e.g., "easter", "christmas"

    # A date counted from another (granularity ``relative``)
    offset: RelativeOffset | None = None
    reference: "DateDetails | None" = None

    def __post_init__(self) -> None:
        """Validate constraints."""
        self._validate_era()
        self._validate_year()
        self._validate_relative()

        # Semester validation
        if self.semester is not None and self.semester not in (1, 2):
            raise DatingError(
                "dating.semester.invalid",
                {"value": self.semester},
                f"semester must be 1 or 2, got {self.semester}",
            )

        # Trimester validation
        if self.trimester is not None and self.trimester not in (1, 2, 3, 4):
            raise DatingError(
                "dating.trimester.invalid",
                {"value": self.trimester},
                f"trimester must be 1-4, got {self.trimester}",
            )

        # Month validation. A negative number denotes a leap month in calendars
        # that have one (spec #dating-fields): -4 is the leap 4th month. The
        # upper bound is 13 for calendars with a thirteenth month, e.g. Ethiopian.
        if self.month is not None and not (1 <= abs(self.month) <= 13):
            raise DatingError("dating.month.invalid", {"value": self.month}, f"Invalid month: {self.month}")

        # Day validation (basic)
        if self.day is not None and not 1 <= self.day <= 31:
            raise DatingError("dating.day.invalid", {"value": self.day}, f"Invalid day: {self.day}")

        # Time validation. Seconds are compared with a strict upper bound so a
        # fractional value such as 59.9 stays valid.
        if self.hour is not None and not 0 <= self.hour <= 23:
            raise DatingError("dating.hour.invalid", {"value": self.hour}, f"Invalid hour: {self.hour}")
        if self.minute is not None and not 0 <= self.minute <= 59:
            raise DatingError("dating.minute.invalid", {"value": self.minute}, f"Invalid minute: {self.minute}")
        if self.second is not None and not 0 <= self.second < 60:
            raise DatingError("dating.second.invalid", {"value": self.second}, f"Invalid second: {self.second}")

    def _validate_era(self) -> None:
        """The era a calendar takes, in the form it takes it (see ``Era``).

        Whether a Japanese code names an era ICU knows is the service's to
        check: the table is not the model's.
        """
        if self.granularity == DateGranularity.RELATIVE:
            return  # placed by its reference; an era is refused with the other placing fields
        calendar = self.calendar.value
        if self.calendar == CalendarType.JAPANESE:
            if self.era is None:
                raise DatingError(
                    "dating.era.required",
                    {"calendar": calendar},
                    "a Japanese year is counted from an era, which the date does not name",
                )
            if not isinstance(self.era, str) or not _JAPANESE_ERA_CODE.match(self.era):
                raise DatingError(
                    "dating.era.invalid",
                    {"era": str(self.era), "calendar": calendar},
                    f"{self.era!r} is not an era of the {calendar} calendar",
                )
            return
        if self.era is None:
            return
        if self.calendar not in ERA_CALENDARS:
            raise DatingError(
                "dating.era.unsupported",
                {"calendar": calendar},
                f"the {calendar} calendar counts its own years and takes no era",
            )
        if self.era != Era.BCE:
            raise DatingError(
                "dating.era.invalid",
                {"era": str(self.era), "calendar": calendar},
                f"{self.era!r} is not an era of the {calendar} calendar",
            )

    def _validate_relative(self) -> None:
        """A relative date is an offset and a reference, and nothing else.

        Its calendar is the one the offset is counted in — 60 Hijri years are
        some 58 solar ones —, its relation and certainty apply as anywhere.
        Every field that places a date by itself stays empty.
        """
        if self.granularity != DateGranularity.RELATIVE:
            for name in ("offset", "reference"):
                if getattr(self, name) is not None:
                    raise DatingError(
                        "dating.relative.field_unused",
                        {"field": name},
                        f"only a relative date carries an {name}",
                    )
            return
        if self.offset is None:
            raise DatingError("dating.relative.offset_missing", {}, "a relative date needs an offset")
        if self.reference is None:
            raise DatingError("dating.relative.reference_missing", {}, "a relative date needs a reference")
        for name in _PLACING_FIELDS:
            if getattr(self, name) is not None:
                raise DatingError(
                    "dating.relative.field_unused",
                    {"field": name},
                    f"a relative date is placed by its reference and carries no {name}",
                )
        if self.calendar in OFFSET_UNSUPPORTED_CALENDARS:
            raise DatingError(
                "dating.relative.calendar_unsupported",
                {"calendar": self.calendar.value},
                f"an offset cannot be counted in the {self.calendar.value} calendar",
            )
        if self.relative_depth() > MAX_RELATIVE_DEPTH:
            raise DatingError(
                "dating.relative.too_deep",
                {"limit": MAX_RELATIVE_DEPTH},
                f"relative dates nest at most {MAX_RELATIVE_DEPTH} deep",
            )

    def relative_depth(self) -> int:
        """How many relative dates lead down to a date placed by itself: 0 for one."""
        if self.reference is None:
            return 0
        return 1 + max((date.relative_depth() for date in self.reference.dates), default=0)

    def _validate_year(self) -> None:
        """A year is unsigned and starts at 1; a Maya long count is its own form.

        A sign used to slip through to the converters, which read "-44" as an
        astronomical year no one meant and ``datetime`` then refused. Historical
        counting has no year 0, and no calendar offered here counts one: a year
        0 used to be read silently as the year before the epoch — Hebrew 0 as
        3762 BC, Hijri 0 as AD 621. The bounds are stored in a range the year must
        fit.
        """
        if self.year is None:
            return
        if self.calendar == CalendarType.MAYA_LONG_COUNT:
            self._validate_long_count()
            return
        invalid = DatingError(
            "dating.year.invalid",
            {"year": self.year, "calendar": self.calendar.value},
            f"{self.year!r} is not a year the {self.calendar.value} calendar can read",
        )
        if not isinstance(self.year, str) or not _YEAR_TEXT.match(self.year):
            raise invalid
        values = [int(part) for part in self.year.split("/")]
        if any(value > MAX_ABS_YEAR for value in values):
            raise invalid
        if any(value < 1 for value in values):
            raise invalid

    def _validate_long_count(self) -> None:
        """A Maya date is a dotted long count in ``year``, alone.

        The count's places are its own fields: there is no month or day beside
        it, and a time of day needs the count to name a single day.
        """
        count = self.long_count()
        unused = [name for name in ("month", "day") if getattr(self, name) is not None]
        if not count.is_complete:
            unused += [name for name in ("hour", "minute", "second") if getattr(self, name) is not None]
        if unused:
            raise DatingError(
                "dating.long_count.component_unused",
                {"field": unused[0]},
                f"a Maya long count carries no {unused[0]}"
                + ("" if unused[0] in ("month", "day") else " unless it names a single day"),
            )

    def long_count(self) -> LongCount:
        """The ``year`` of a ``maya_long_count`` component, read as a long count.

        Raises:
            DatingError: ``dating.year.missing`` without a year;
                ``dating.long_count.invalid`` when it is not a long count.
        """
        if self.year is None:
            raise DatingError("dating.year.missing", {}, "the component carries no year")
        return LongCount.parse(str(self.year))

    def astronomical_years(self) -> tuple[int, int]:
        """First and second year, astronomically numbered (0 is 1 BC, -43 is 44 BC).

        A single year is its own second. Only the calendars of
        ``ERA_CALENDARS`` can carry an era; for every other the numbers are
        returned as written.
        """
        if self.year is None:
            raise DatingError("dating.year.missing", {}, "the component carries no year")
        values = [int(part) for part in self.year.split("/")]
        first, second = values[0], values[-1]
        if self.era == Era.BCE:
            return 1 - first, 1 - second
        return first, second

    def has_dual_year(self) -> bool:
        """Check if year contains dual dating (slash)."""
        return self.year is not None and "/" in self.year

    def is_seasonal_dual_dating(self) -> bool:
        """
        Check if dual dating represents a season across years.

        Example: winter 1944/1945
        """
        return self.has_dual_year() and self.season is not None

    def is_calendar_transition_dual_dating(self) -> bool:
        """
        Check if dual dating represents calendar transition.

        Example: February 10, 1750/1751 (old style, March 25 new year)
        """
        return self.has_dual_year() and self.new_year_begin is not None

    def to_dict(self) -> dict[str, Any]:
        """Convert to the stored JSON form."""
        result: dict[str, Any] = {
            "quality": self.quality.value,
            "relation": self.relation.value,
            "calendar": self.calendar.value,
            "granularity": self.granularity.value,
        }

        # Add optional fields only if present
        if self.new_year_begin:
            result["new_year_begin"] = self.new_year_begin.value
        if self.era:
            result["era"] = str(self.era)
        if self.qualifier:
            result["qualifier"] = self.qualifier.value
        if self.year is not None:
            result["year"] = self.year
        if self.month is not None:
            result["month"] = self.month
        if self.day is not None:
            result["day"] = self.day
        if self.hour is not None:
            result["hour"] = self.hour
        if self.minute is not None:
            result["minute"] = self.minute
        if self.second is not None:
            result["second"] = self.second
        if self.timezone:
            result["timezone"] = self.timezone
        if self.season_system:
            result["season_system"] = self.season_system.value
        if self.season:
            result["season"] = self.season
        if self.hemisphere:
            result["hemisphere"] = self.hemisphere.value
        if self.semester is not None:
            result["semester"] = self.semester
        if self.trimester is not None:
            result["trimester"] = self.trimester
        if self.holiday:
            result["holiday"] = self.holiday
        if self.offset is not None:
            result["offset"] = self.offset.to_dict()
        if self.reference is not None:
            result["reference"] = self.reference.to_dict()

        return result


@dataclass(frozen=True)
class DateDetails:
    """
    Complete date_details structure.

    Spec: #dating-json-structure

    Structure:
    {
        "dates": [...],
        "dates_relationship": "...",
        "comment": "..."
    }
    """

    dates: list[DateComponent] = field(default_factory=list)
    dates_relationship: DateRelationship | None = None
    comment: str | None = None

    def __post_init__(self) -> None:
        """Validate constraints."""
        if not self.dates:
            raise DatingError("dating.dates.empty", {}, "dates array cannot be empty")

        # Validate dates_relationship constraints
        if self.dates_relationship == DateRelationship.EITHER_OR:
            if len(self.dates) < 2:
                raise DatingError(
                    "dating.relationship.needs_two",
                    {"relationship": DateRelationship.EITHER_OR.value},
                    "either_or requires at least 2 dates",
                )
        elif self.dates_relationship == DateRelationship.FROM_TO:
            if len(self.dates) != 2:
                raise DatingError(
                    "dating.relationship.needs_two",
                    {"relationship": DateRelationship.FROM_TO.value},
                    "from_to requires exactly 2 dates",
                )
            if self.dates[0].relation != DateRelation.FROM or self.dates[1].relation != DateRelation.TO:
                raise DatingError(
                    "dating.relationship.from_to_relations",
                    {},
                    "from_to requires first date with relation='from', second with 'to'",
                )
        elif self.dates_relationship == DateRelationship.BETWEEN:
            if len(self.dates) != 2:
                raise DatingError(
                    "dating.relationship.needs_two",
                    {"relationship": DateRelationship.BETWEEN.value},
                    "between requires exactly 2 dates",
                )

    def to_dict(self) -> dict[str, Any]:
        """Convert to the stored JSON form."""
        return {
            "dates": [date.to_dict() for date in self.dates],
            "dates_relationship": self.dates_relationship.value if self.dates_relationship else None,
            "comment": self.comment,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], _depth: int = 0) -> Self:
        """Parse the stored JSON form.

        A reference is parsed as an expression of its own, at most
        ``MAX_RELATIVE_DEPTH`` deep, so a nesting past the limit is refused
        before it is read rather than by the interpreter's recursion limit.
        """
        if _depth > MAX_RELATIVE_DEPTH:
            raise DatingError(
                "dating.relative.too_deep",
                {"limit": MAX_RELATIVE_DEPTH},
                f"relative dates nest at most {MAX_RELATIVE_DEPTH} deep",
            )
        if not isinstance(data, dict):
            raise DatingError(MALFORMED, {"field": "date_details"}, "an expression is an object")
        listed = data.get("dates", [])
        if not isinstance(listed, list) or not all(isinstance(item, dict) for item in listed):
            raise DatingError(MALFORMED, {"field": "dates"}, "dates is a list of objects")
        dates = []
        for date_data in listed:
            offset = date_data.get("offset")
            reference = date_data.get("reference")
            if reference is not None and not isinstance(reference, dict):
                raise DatingError("dating.relative.reference_missing", {}, "a reference is a date expression")
            dates.append(
                DateComponent(
                    quality=DateQuality(date_data["quality"]),
                    relation=DateRelation(date_data.get("relation", "on")),
                    calendar=CalendarType(date_data.get("calendar", "gregorian")),
                    new_year_begin=(
                        NewYearBegin(date_data["new_year_begin"]) if date_data.get("new_year_begin") else None
                    ),
                    era=date_data.get("era") or None,
                    granularity=DateGranularity(date_data.get("granularity", "date")),
                    qualifier=DateQualifier(date_data["qualifier"]) if date_data.get("qualifier") else None,
                    year=date_data.get("year"),
                    month=date_data.get("month"),
                    day=date_data.get("day"),
                    hour=date_data.get("hour"),
                    minute=date_data.get("minute"),
                    second=date_data.get("second"),
                    timezone=date_data.get("timezone"),
                    season_system=SeasonSystem(date_data["season_system"]) if date_data.get("season_system") else None,
                    season=date_data.get("season"),
                    hemisphere=Hemisphere(date_data["hemisphere"]) if date_data.get("hemisphere") else None,
                    semester=date_data.get("semester"),
                    trimester=date_data.get("trimester"),
                    holiday=date_data.get("holiday"),
                    offset=RelativeOffset.from_dict(offset) if offset is not None else None,
                    reference=cls.from_dict(reference, _depth + 1) if reference is not None else None,
                )
            )

        relationship = data.get("dates_relationship")
        return cls(
            dates=dates,
            dates_relationship=DateRelationship(relationship) if relationship else None,
            comment=data.get("comment"),
        )

    def is_single_date(self) -> bool:
        """Check if this represents a single date."""
        return self.dates_relationship is None and len(self.dates) == 1

    def is_period(self) -> bool:
        """Check if this represents a period (from_to)."""
        return self.dates_relationship == DateRelationship.FROM_TO


#: The fields that place a date by themselves, which a relative date leaves empty.
_PLACING_FIELDS = (
    "era",
    "new_year_begin",
    "qualifier",
    "year",
    "month",
    "day",
    "hour",
    "minute",
    "second",
    "season_system",
    "season",
    "hemisphere",
    "semester",
    "trimester",
    "holiday",
)


__all__ = [
    "DateQuality",
    "DateRelation",
    "DateGranularity",
    "DateQualifier",
    "CalendarType",
    "Era",
    "ERA_CALENDARS",
    "NewYearBegin",
    "SeasonSystem",
    "Hemisphere",
    "DateRelationship",
    "MAX_RELATIVE_DEPTH",
    "OFFSET_UNITS",
    "OFFSET_UNSUPPORTED_CALENDARS",
    "OffsetDirection",
    "RelativeOffset",
    "DateComponent",
    "DateDetails",
]

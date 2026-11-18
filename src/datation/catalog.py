"""
What a date entry offers: calendars, months, eras, season systems, seasons and holidays.

A date entry form lists these to its user; the codes are the ones a
``date_details`` expression stores (#dating-fields), the labels are given in
English and French, and in the script of their culture where one is usual.
Month names come from ICU in any locale it knows, with English names in its
absence.

Spec reference: #dating-fields, #dating-season-systems
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from datation.japanese_eras import japanese_era_label, japanese_eras
from datation.model import CalendarType, SeasonSystem
from datation.seasons import CHINESE_24_ORDER, SEASON_LABELS
from datation.service import HOLIDAY_YEAR_CALENDAR, chinese_lunar_months, dangi_lunar_months

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CalendarEntry:
    """A calendar system: its code, its label, and whether ICU converts and names it."""

    code: str
    label: str
    has_icu_support: bool


@dataclass
class MonthEntry:
    """A month of a calendar year, by the number a ``date_details`` month stores."""

    number: int
    name: str
    intercalary: bool


@dataclass(frozen=True)
class EraEntry:
    """An era a year is counted from, with the Gregorian years it spans."""

    code: str
    label: str
    start_year: int
    end_year: int | None


@dataclass(frozen=True)
class SeasonSystemEntry:
    """A season system, its number of seasons and whether it needs a hemisphere."""

    code: str
    label: str
    season_count: int
    requires_hemisphere: bool


@dataclass(frozen=True)
class SeasonEntry:
    """A season of a season system."""

    code: str
    label: str


@dataclass(frozen=True)
class HolidayEntry:
    """A named holiday, its group, and the calendar its year is written in."""

    code: str
    label: str
    group: str
    year_calendar: str


def label_in(labels: dict[str, str], lang: str, fallback: str) -> str:
    """The label in ``lang``, else the English one, else ``fallback``."""
    return labels.get(lang, labels.get("en", fallback))


# ── Calendars ─────────────────────────────────────────────────────────

# Each calendar has a code, its labels, and the ICU keyword it is formatted with.
# ``icu_name`` is None for a calendar ICU does not support (Maya, French Republican).
CALENDARS: list[dict] = [
    {"code": "gregorian", "icu_name": "gregorian", "labels": {"en": "Gregorian", "fr": "Grégorien"}},
    {"code": "julian", "icu_name": None, "labels": {"en": "Julian", "fr": "Julien"}},
    # One row per Hijri variant. The label names the variant, because two
    # of them can differ by a day on the same written date and a reader must
    # know which reckoning a date was entered in.
    {
        "code": "islamic_civil",
        "icu_name": "islamic-civil",
        "labels": {"en": "Islamic — civil (tabular)", "fr": "Islamique — civil (tabulaire)"},
    },
    {
        "code": "islamic_umalqura",
        "icu_name": "islamic-umalqura",
        "labels": {"en": "Islamic — Umm al-Qura (Saudi)", "fr": "Islamique — Umm al-Qura (saoudien)"},
    },
    {
        "code": "islamic_astronomical",
        "icu_name": "islamic",
        "labels": {"en": "Islamic — astronomical", "fr": "Islamique — astronomique"},
    },
    {
        "code": "islamic_tbla",
        "icu_name": "islamic-tbla",
        "labels": {"en": "Islamic — tabular, astronomical epoch", "fr": "Islamique — tabulaire, époque astronomique"},
    },
    {
        "code": "islamic_rgsa",
        "icu_name": "islamic-rgsa",
        "labels": {"en": "Islamic — Saudi sighting", "fr": "Islamique — observation saoudienne"},
    },
    {"code": "hebrew", "icu_name": "hebrew", "labels": {"en": "Hebrew", "fr": "Hébraïque"}},
    {"code": "persian", "icu_name": "persian", "labels": {"en": "Persian (Jalali)", "fr": "Persan (Jalali)"}},
    {"code": "buddhist", "icu_name": "buddhist", "labels": {"en": "Buddhist", "fr": "Bouddhiste"}},
    {"code": "chinese", "icu_name": "chinese", "labels": {"en": "Chinese", "fr": "Chinois"}},
    {"code": "ethiopian", "icu_name": "ethiopic", "labels": {"en": "Ethiopian", "fr": "Éthiopien"}},
    {"code": "coptic", "icu_name": "coptic", "labels": {"en": "Coptic", "fr": "Copte"}},
    {"code": "indian", "icu_name": "indian", "labels": {"en": "Indian (Saka)", "fr": "Indien (Saka)"}},
    {"code": "japanese", "icu_name": "japanese", "labels": {"en": "Japanese", "fr": "Japonais"}},
    {"code": "dangi", "icu_name": "dangi", "labels": {"en": "Korean (Dangi)", "fr": "Coréen (Dangi)"}},
    {
        "code": "french_republican",
        "icu_name": None,
        "labels": {"en": "French Republican", "fr": "Républicain français"},
    },
    {"code": "maya_long_count", "icu_name": None, "labels": {"en": "Maya Long Count", "fr": "Compte long maya"}},
]


# ── Named holidays ────────────────────────────────────────────────────

NAMED_HOLIDAYS: list[dict] = [
    # ── Christian (Western — Catholic / Protestant) ──
    {
        "code": "epiphany",
        "group": "christian_western",
        "labels": {"en": "Epiphany", "fr": "Épiphanie"},
    },
    {
        "code": "candlemas",
        "group": "christian_western",
        "labels": {"en": "Candlemas", "fr": "Chandeleur"},
    },
    {
        "code": "shrove_tuesday",
        "group": "christian_western",
        "labels": {"en": "Shrove Tuesday (Mardi Gras)", "fr": "Mardi Gras"},
    },
    {
        "code": "ash_wednesday",
        "group": "christian_western",
        "labels": {"en": "Ash Wednesday", "fr": "Mercredi des Cendres"},
    },
    {
        "code": "laetare_sunday",
        "group": "christian_western",
        "labels": {"en": "Laetare Sunday", "fr": "Dimanche de Laetare"},
    },
    {
        "code": "palm_sunday",
        "group": "christian_western",
        "labels": {"en": "Palm Sunday", "fr": "Dimanche des Rameaux"},
    },
    {
        "code": "holy_thursday",
        "group": "christian_western",
        "labels": {"en": "Holy Thursday", "fr": "Jeudi Saint"},
    },
    {
        "code": "good_friday",
        "group": "christian_western",
        "labels": {"en": "Good Friday", "fr": "Vendredi Saint"},
    },
    {
        "code": "holy_saturday",
        "group": "christian_western",
        "labels": {"en": "Holy Saturday", "fr": "Samedi Saint"},
    },
    {
        "code": "easter",
        "group": "christian_western",
        "labels": {"en": "Easter", "fr": "Pâques"},
    },
    {
        "code": "easter_monday",
        "group": "christian_western",
        "labels": {"en": "Easter Monday", "fr": "Lundi de Pâques"},
    },
    {
        "code": "ascension",
        "group": "christian_western",
        "labels": {"en": "Ascension", "fr": "Ascension"},
    },
    {
        "code": "pentecost",
        "group": "christian_western",
        "labels": {"en": "Pentecost", "fr": "Pentecôte"},
    },
    {
        "code": "whit_monday",
        "group": "christian_western",
        "labels": {"en": "Whit Monday", "fr": "Lundi de Pentecôte"},
    },
    {
        "code": "assumption",
        "group": "christian_western",
        "labels": {"en": "Assumption of Mary", "fr": "Assomption"},
    },
    {
        "code": "all_saints",
        "group": "christian_western",
        "labels": {"en": "All Saints' Day", "fr": "Toussaint"},
    },
    {
        "code": "all_souls",
        "group": "christian_western",
        "labels": {"en": "All Souls' Day", "fr": "Jour des Défunts"},
    },
    {
        "code": "christmas",
        "group": "christian_western",
        "labels": {"en": "Christmas", "fr": "Noël"},
    },
    # ── Christian (Orthodox) ──
    {
        "code": "christmas_orthodox",
        "group": "christian_orthodox",
        "labels": {"en": "Christmas (Orthodox)", "fr": "Noël (orthodoxe)"},
    },
    {
        "code": "theophany",
        "group": "christian_orthodox",
        "labels": {"en": "Theophany (Orthodox Epiphany)", "fr": "Théophanie (Épiphanie orthodoxe)"},
    },
    {
        "code": "clean_monday",
        "group": "christian_orthodox",
        "labels": {"en": "Clean Monday", "fr": "Lundi Pur"},
    },
    {
        "code": "palm_sunday_orthodox",
        "group": "christian_orthodox",
        "labels": {"en": "Palm Sunday (Orthodox)", "fr": "Dimanche des Rameaux (orthodoxe)"},
    },
    {
        "code": "good_friday_orthodox",
        "group": "christian_orthodox",
        "labels": {"en": "Good Friday (Orthodox)", "fr": "Vendredi Saint (orthodoxe)"},
    },
    {
        "code": "easter_orthodox",
        "group": "christian_orthodox",
        "labels": {"en": "Easter (Orthodox)", "fr": "Pâques (orthodoxe)"},
    },
    {
        "code": "easter_monday_orthodox",
        "group": "christian_orthodox",
        "labels": {"en": "Easter Monday (Orthodox)", "fr": "Lundi de Pâques (orthodoxe)"},
    },
    {
        "code": "ascension_orthodox",
        "group": "christian_orthodox",
        "labels": {"en": "Ascension (Orthodox)", "fr": "Ascension (orthodoxe)"},
    },
    {
        "code": "pentecost_orthodox",
        "group": "christian_orthodox",
        "labels": {"en": "Pentecost (Orthodox)", "fr": "Pentecôte (orthodoxe)"},
    },
    # ── Jewish ──
    {
        "code": "rosh_hashanah",
        "group": "jewish",
        "labels": {"en": "Rosh Hashanah", "fr": "Roch Hachana", "he": "ראש השנה"},
    },
    {
        "code": "yom_kippur",
        "group": "jewish",
        "labels": {"en": "Yom Kippur", "fr": "Yom Kippour", "he": "יום כיפור"},
    },
    {
        "code": "sukkot",
        "group": "jewish",
        "labels": {"en": "Sukkot", "fr": "Souccot", "he": "סוכות"},
    },
    {
        "code": "hanukkah",
        "group": "jewish",
        "labels": {"en": "Hanukkah", "fr": "Hanoukka", "he": "חנוכה"},
    },
    {
        "code": "purim",
        "group": "jewish",
        "labels": {"en": "Purim", "fr": "Pourim", "he": "פורים"},
    },
    {
        "code": "passover",
        "group": "jewish",
        "labels": {"en": "Passover (Pesach)", "fr": "Pessah", "he": "פסח"},
    },
    {
        "code": "shavuot",
        "group": "jewish",
        "labels": {"en": "Shavuot", "fr": "Chavouot", "he": "שבועות"},
    },
    # ── Islamic ──
    {
        "code": "ramadan_begin",
        "group": "islamic",
        "labels": {"en": "Beginning of Ramadan", "fr": "Début du Ramadan", "ar": "رمضان"},
    },
    {
        "code": "eid_al_fitr",
        "group": "islamic",
        "labels": {"en": "Eid al-Fitr", "fr": "Aïd el-Fitr", "ar": "عيد الفطر"},
    },
    {
        "code": "eid_al_adha",
        "group": "islamic",
        "labels": {"en": "Eid al-Adha", "fr": "Aïd el-Adha", "ar": "عيد الأضحى"},
    },
    {
        "code": "mawlid",
        "group": "islamic",
        "labels": {"en": "Mawlid (Prophet's Birthday)", "fr": "Mawlid (Naissance du Prophète)", "ar": "المولد النبوي"},
    },
    {
        "code": "isra_miraj",
        "group": "islamic",
        "labels": {"en": "Isra and Mi'raj (Night Journey)", "fr": "Isra et Miraj", "ar": "الإسراء والمعراج"},
    },
    # ── Persian ──
    {
        "code": "nowruz",
        "group": "persian",
        "labels": {"en": "Nowruz (Persian New Year)", "fr": "Norouz (Nouvel An persan)", "fa": "نوروز"},
    },
    # ── Buddhist (Theravada) ──
    {
        "code": "vesak",
        "group": "buddhist_theravada",
        "labels": {"en": "Vesak (Buddha Day)", "fr": "Vesak (Jour de Bouddha)"},
    },
    {
        "code": "asalha_puja",
        "group": "buddhist_theravada",
        "labels": {"en": "Asalha Puja (Dhamma Day)", "fr": "Asalha Puja (Jour du Dhamma)"},
    },
    # ── Chinese traditional ──
    {
        "code": "chinese_new_year",
        "group": "chinese",
        "labels": {
            "en": "Chinese New Year (Spring Festival)",
            "fr": "Nouvel An chinois (Fête du printemps)",
            "zh": "春节",
        },
    },
    {
        "code": "chinese_new_year_eve",
        "group": "chinese",
        "labels": {"en": "Chinese New Year's Eve", "fr": "Réveillon du Nouvel An chinois", "zh": "除夕"},
    },
    {
        "code": "lantern_festival",
        "group": "chinese",
        "labels": {"en": "Lantern Festival", "fr": "Fête des lanternes", "zh": "元宵节"},
    },
    {
        "code": "dragon_boat",
        "group": "chinese",
        "labels": {"en": "Dragon Boat Festival", "fr": "Fête des bateaux-dragons", "zh": "端午节"},
    },
    {
        "code": "mid_autumn",
        "group": "chinese",
        "labels": {"en": "Mid-Autumn Festival", "fr": "Fête de la mi-automne", "zh": "中秋节"},
    },
    {
        "code": "qixi",
        "group": "chinese",
        "labels": {"en": "Qixi Festival (Chinese Valentine's Day)", "fr": "Fête de Qixi", "zh": "七夕节"},
    },
    {
        "code": "chongyang",
        "group": "chinese",
        "labels": {"en": "Double Ninth Festival", "fr": "Fête du Double Neuf", "zh": "重阳节"},
    },
    {
        "code": "dragon_head",
        "group": "chinese",
        "labels": {"en": "Dragon Head Raising Day", "fr": "Jour du Dragon", "zh": "龙头节"},
    },
    {
        "code": "laba",
        "group": "chinese",
        "labels": {"en": "Laba Festival", "fr": "Fête de Laba", "zh": "腊八节"},
    },
]

# Group labels for frontend display

# Group labels, in display order
HOLIDAY_GROUPS: dict[str, dict[str, str]] = {
    "christian_western": {"en": "Christian (Catholic / Protestant)", "fr": "Chrétien (catholique / protestant)"},
    "christian_orthodox": {"en": "Christian (Orthodox)", "fr": "Chrétien (orthodoxe)"},
    "jewish": {"en": "Jewish", "fr": "Juif"},
    "islamic": {"en": "Islamic", "fr": "Islamique"},
    "persian": {"en": "Persian", "fr": "Persan"},
    "buddhist_theravada": {"en": "Buddhist (Theravada)", "fr": "Bouddhiste (Theravada)"},
    "chinese": {"en": "Chinese traditional", "fr": "Chinois traditionnel"},
}


# ── Season systems ────────────────────────────────────────────────────

SEASON_SYSTEM_LABELS: dict[str, dict[str, str]] = {
    "temperate_4": {"en": "Temperate (4 seasons)", "fr": "Tempéré (4 saisons)"},
    "tropical_2": {"en": "Tropical (dry/wet)", "fr": "Tropical (sèche/humide)"},
    "tropical_3": {"en": "Tropical (3 seasons)", "fr": "Tropical (3 saisons)"},
    "indian_6": {"en": "Indian (6 Ritu)", "fr": "Indien (6 Ritu)"},
    "chinese_24": {"en": "Chinese (24 solar terms)", "fr": "Chinois (24 termes solaires)"},
    "kakadu_6": {"en": "Kakadu (6 seasons)", "fr": "Kakadu (6 saisons)"},
    "sami_8": {"en": "Sámi (8 seasons)", "fr": "Sámi (8 saisons)"},
    "ojibwe_6": {"en": "Ojibwe (6 seasons)", "fr": "Ojibwe (6 saisons)"},
}

# The 24 solar terms have labels of their own.
CHINESE_24_LABELS: dict[str, dict[str, str]] = {
    "lichun": {"en": "Beginning of Spring", "fr": "Début du printemps"},
    "yushui": {"en": "Rain Water", "fr": "Eau de pluie"},
    "jingzhe": {"en": "Awakening of Insects", "fr": "Réveil des insectes"},
    "chunfen": {"en": "Spring Equinox", "fr": "Équinoxe de printemps"},
    "qingming": {"en": "Clear and Bright", "fr": "Clair et lumineux"},
    "guyu": {"en": "Grain Rain", "fr": "Pluie de céréales"},
    "lixia": {"en": "Beginning of Summer", "fr": "Début de l'été"},
    "xiaoman": {"en": "Grain Buds", "fr": "Bourgeons de grain"},
    "mangzhong": {"en": "Grain in Ear", "fr": "Grain en épi"},
    "xiazhi": {"en": "Summer Solstice", "fr": "Solstice d'été"},
    "xiaoshu": {"en": "Minor Heat", "fr": "Petite chaleur"},
    "dashu": {"en": "Major Heat", "fr": "Grande chaleur"},
    "liqiu": {"en": "Beginning of Autumn", "fr": "Début de l'automne"},
    "chushu": {"en": "End of Heat", "fr": "Fin de la chaleur"},
    "bailu": {"en": "White Dew", "fr": "Rosée blanche"},
    "qiufen": {"en": "Autumnal Equinox", "fr": "Équinoxe d'automne"},
    "hanlu": {"en": "Cold Dew", "fr": "Rosée froide"},
    "shuangjiang": {"en": "Frost's Descent", "fr": "Descente du givre"},
    "lidong": {"en": "Beginning of Winter", "fr": "Début de l'hiver"},
    "xiaoxue": {"en": "Minor Snow", "fr": "Petite neige"},
    "daxue": {"en": "Major Snow", "fr": "Grande neige"},
    "dongzhi": {"en": "Winter Solstice", "fr": "Solstice d'hiver"},
    "xiaohan": {"en": "Minor Cold", "fr": "Petit froid"},
    "dahan": {"en": "Major Cold", "fr": "Grand froid"},
}

# ── Public listings ───────────────────────────────────────────────────


def calendars(lang: str = "en", q: str | None = None) -> list[CalendarEntry]:
    """Every calendar, labelled in ``lang``; ``q`` keeps those whose code or a label contains it."""
    needle = q.lower() if q else None
    result = []
    for cal in CALENDARS:
        code = cal["code"]
        if needle and needle not in code.lower() and not any(needle in v.lower() for v in cal["labels"].values()):
            continue
        result.append(
            CalendarEntry(
                code=code,
                label=label_in(cal["labels"], lang, code),
                has_icu_support=cal["icu_name"] is not None,
            )
        )
    return result


def months(calendar: str = "gregorian", lang: str = "en", year: int | None = None) -> list[MonthEntry]:
    """The months of a calendar, named in ``lang``.

    With a ``year``, a calendar whose number of months varies (Hebrew, Chinese,
    Korean) lists the months of that year, an intercalary month marked as such.
    The Maya long count has no months: its places are written in ``year``
    (#dating-fields), and the list is empty.
    """
    if calendar == CalendarType.MAYA_LONG_COUNT.value:
        return []
    cal_def = next((c for c in CALENDARS if c["code"] == calendar), None)
    icu_name = cal_def["icu_name"] if cal_def else None
    # The lunisolar calendars have a variable number of months and need their
    # own listing; ICU only ever reports twelve generic ones.
    if calendar == CalendarType.CHINESE.value:
        chinese = _months_chinese(year)
        if chinese is not None:
            return chinese
    if calendar == CalendarType.DANGI.value:
        dangi = _months_dangi(year)
        if dangi is not None:
            return dangi
    return _months_icu(icu_name, lang, year) if icu_name else _months_fallback(calendar)


def eras(calendar: str = "japanese", lang: str = "en") -> list[EraEntry]:
    """The eras a year of the calendar is counted from, oldest first.

    Only the Japanese calendar has a list: its year counts from an era (nengō),
    which ``date_details`` names by the code returned here. The Gregorian and
    Julian calendars take a single fixed era, ``bce``; every other calendar
    takes none, and the list is empty.
    """
    if calendar != CalendarType.JAPANESE.value:
        return []
    return [
        EraEntry(
            code=era.code,
            label=japanese_era_label(era, lang.split("-")[0]),
            start_year=era.start.year,
            end_year=era.end.year if era.end is not None else None,
        )
        for era in japanese_eras()
    ]


def season_systems(lang: str = "en") -> list[SeasonSystemEntry]:
    """Every season system, labelled in ``lang``."""
    result = []
    for ss in SeasonSystem:
        labels = SEASON_LABELS.get(ss.value, {})
        season_count = len(labels) if labels else (24 if ss == SeasonSystem.CHINESE_24 else 0)
        result.append(
            SeasonSystemEntry(
                code=ss.value,
                label=SEASON_SYSTEM_LABELS.get(ss.value, {}).get(lang, ss.value),
                season_count=season_count,
                requires_hemisphere=ss == SeasonSystem.TEMPERATE_4,
            )
        )
    return result


def seasons(system: SeasonSystem, lang: str = "en") -> list[SeasonEntry]:
    """The seasons of a season system, in order, labelled in ``lang``."""
    if system == SeasonSystem.CHINESE_24:
        return [
            SeasonEntry(code=code, label=label_in(CHINESE_24_LABELS.get(code, {}), lang, code))
            for code in CHINESE_24_ORDER
        ]
    labels = SEASON_LABELS.get(system.value, {})
    return [SeasonEntry(code=code, label=label_in(lang_labels, lang, code)) for code, lang_labels in labels.items()]


def holidays(lang: str = "en", group: str | None = None) -> list[HolidayEntry]:
    """The named holidays, labelled in ``lang``; ``group`` keeps one group (e.g. ``jewish``)."""
    return [
        HolidayEntry(
            code=h["code"],
            label=label_in(h["labels"], lang, h["code"]),
            group=h.get("group", ""),
            year_calendar=HOLIDAY_YEAR_CALENDAR[h["code"]].value,
        )
        for h in NAMED_HOLIDAYS
        if not group or h.get("group") == group
    ]


def holiday_groups(lang: str = "en") -> dict[str, str]:
    """The holiday groups, code to label in ``lang``, in display order."""
    return {code: label_in(labels, lang, code) for code, labels in HOLIDAY_GROUPS.items()}


# ── Month listings ────────────────────────────────────────────────────


def _months_chinese(year: int | None) -> list[MonthEntry] | None:
    """Lunar months of a Chinese year, in traditional hanzi.

    A year holds twelve or thirteen months depending on whether it is
    embolismic. The leap month carries a negative number, matching the
    convention the bounds computation uses, and is named with the 闰 prefix.

    Returns None when the year is unknown or lunar-python is unavailable, so
    the caller falls back to the generic listing.
    """
    if year is None:
        return None

    months = chinese_lunar_months(year)
    if not months:
        return None

    try:
        from lunar_python.util import LunarUtil
    except ImportError:
        return None

    result = []
    for number, _day_count in months:
        stem = LunarUtil.MONTH[abs(number)]
        intercalary = number < 0
        result.append(
            MonthEntry(
                number=number,
                name=f"闰{stem}月" if intercalary else f"{stem}月",
                intercalary=intercalary,
            )
        )
    return result


def _months_dangi(year: int | None) -> list[MonthEntry] | None:
    """Lunar months of a Korean year, named as Korean writes them.

    A leap month carries a negative number, matching the convention the bounds
    computation uses, and the 윤 prefix. Returns None when the year is unknown
    or PyICU is unavailable, so the caller falls back to the generic listing.
    """
    if year is None:
        return None

    months = dangi_lunar_months(year)
    if not months:
        return None

    return [
        MonthEntry(
            number=number,
            name=f"윤{abs(number)}월" if number < 0 else f"{number}월",
            intercalary=number < 0,
        )
        for number, _day_count in months
    ]


def _months_icu(icu_name: str, lang: str, year: int | None) -> list[MonthEntry]:
    """Get month names via PyICU for a specific calendar and locale.

    Note: ICU's getMonths() returns locale-default month names, which for many
    non-Gregorian calendars are just Gregorian month names. In those cases we
    fall back to the hardcoded calendar-specific names.
    """
    try:
        import icu
    except ImportError:
        logger.info("PyICU not available for localized month names")
        return _months_fallback_for_icu(icu_name)

    try:
        loc = icu.Locale(f"{lang}@calendar={icu_name}")
        syms = icu.DateFormatSymbols(loc)
        raw_months = list(syms.getMonths())

        # Detect if ICU gave us generic Gregorian names instead of calendar-specific ones.
        # This happens for most non-Gregorian calendars (islamic, hebrew, persian, etc.)
        # when the locale doesn't have dedicated month name data for that calendar.
        en_greg = icu.DateFormatSymbols(icu.Locale("en@calendar=gregorian"))
        generic_first = list(en_greg.getMonths())[0] if list(en_greg.getMonths()) else ""
        if icu_name != "gregorian" and raw_months and raw_months[0] == generic_first:
            # ICU returned Gregorian months — fall back to calendar-specific
            # names. The Hebrew adjustment below must apply on this path too:
            # it is the one Hebrew always takes, and returning early here is
            # what left the leap-year handling unreached.
            return _adjust_hebrew_months(_months_fallback_for_icu(icu_name), icu_name, year)

        months = []
        for i, name in enumerate(raw_months):
            if not name:
                continue
            months.append(
                MonthEntry(
                    number=i + 1,
                    name=name,
                    intercalary=False,
                )
            )

        return _adjust_hebrew_months(months, icu_name, year)
    except Exception as exc:
        logger.warning("ICU month names failed: %s", exc)
        return _months_fallback_for_icu(icu_name)


def _months_fallback(calendar_code: str) -> list[MonthEntry]:
    """Fallback month names for calendars without ICU support."""
    fallbacks = {
        "french_republican": [
            "Vendémiaire",
            "Brumaire",
            "Frimaire",
            "Nivôse",
            "Pluviôse",
            "Ventôse",
            "Germinal",
            "Floréal",
            "Prairial",
            "Messidor",
            "Thermidor",
            "Fructidor",
            "Sansculottides",
        ],
    }
    names = fallbacks.get(calendar_code, [f"Month {i}" for i in range(1, 13)])
    return [MonthEntry(number=i + 1, name=n, intercalary=False) for i, n in enumerate(names)]


def _is_hebrew_leap_year(year: int) -> bool:
    """Whether a Hebrew year has thirteen months (the 19-year Metonic cycle)."""
    return (7 * year + 1) % 19 < 7


def _adjust_hebrew_months(entries: list[MonthEntry], icu_name: str, year: int | None) -> list[MonthEntry]:
    """Shape the Hebrew month list for one year, in ICU's numbering.

    ICU numbers from Tishrei and keeps a slot for Adar I in every year: slot 6
    is Adar I, which exists only in a leap year, and slot 7 is the Adar that
    carries Purim — "Adar II" in a leap year, plain "Adar" otherwise. So an
    ordinary year drops 6 and names 7 "Adar"; a leap year keeps both and marks
    6, the added month, as intercalary. Without a year there is nothing to
    decide, and all thirteen are offered.
    """
    if icu_name != "hebrew" or year is None:
        return entries
    if _is_hebrew_leap_year(year):
        for month in entries:
            if month.number == 6:
                month.intercalary = True
        return entries
    adjusted = []
    for month in entries:
        if month.number == 6:
            continue
        if month.number == 7:
            month.name = "Adar"
        adjusted.append(month)
    return adjusted


def _months_fallback_for_icu(icu_name: str) -> list[MonthEntry]:
    """English fallback month names for ICU-supported calendars."""
    english_months = {
        "gregorian": [
            "January",
            "February",
            "March",
            "April",
            "May",
            "June",
            "July",
            "August",
            "September",
            "October",
            "November",
            "December",
        ],
        "islamic": [
            "Muharram",
            "Safar",
            "Rabi' al-Awwal",
            "Rabi' ath-Thani",
            "Jumada al-Ula",
            "Jumada ath-Thaniyah",
            "Rajab",
            "Sha'ban",
            "Ramadan",
            "Shawwal",
            "Dhu al-Qi'dah",
            "Dhu al-Hijjah",
        ],
        "hebrew": [
            "Tishrei",
            "Cheshvan",
            "Kislev",
            "Tevet",
            "Shevat",
            "Adar I",
            "Adar II",
            "Nisan",
            "Iyar",
            "Sivan",
            "Tammuz",
            "Av",
            "Elul",
        ],
        "persian": [
            "Farvardin",
            "Ordibehesht",
            "Khordad",
            "Tir",
            "Mordad",
            "Shahrivar",
            "Mehr",
            "Aban",
            "Azar",
            "Dey",
            "Bahman",
            "Esfand",
        ],
    }
    # The Hijri variants differ in where a month begins, not in what it is
    # called: all five read the same twelve names.
    key = "islamic" if icu_name.startswith("islamic") else icu_name
    names = english_months.get(key, [f"Month {i}" for i in range(1, 13)])
    return [MonthEntry(number=i + 1, name=n, intercalary=False) for i, n in enumerate(names)]


__all__ = [
    "CALENDARS",
    "CHINESE_24_LABELS",
    "HOLIDAY_GROUPS",
    "NAMED_HOLIDAYS",
    "SEASON_SYSTEM_LABELS",
    "CalendarEntry",
    "EraEntry",
    "HolidayEntry",
    "MonthEntry",
    "SeasonEntry",
    "SeasonSystemEntry",
    "calendars",
    "eras",
    "holiday_groups",
    "holidays",
    "label_in",
    "months",
    "season_systems",
    "seasons",
]

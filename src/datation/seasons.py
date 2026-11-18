"""
Season system definitions for regional and cultural seasons.

Each system maps season codes to (start_month, start_day, end_month, end_day).
An end day past the length of its month means the month's last day: February
is written 29 and ends on the 28th in a common year.
These are approximate fixed ranges used for the ``regional`` calculation method.
Astronomical systems (temperate_4 with ephem, chinese_24 with solar longitude)
have their own computation logic in SeasonCalculator.

Spec reference: #dating-season-systems
"""

from __future__ import annotations

# ── Tropical 2 seasons (dry/wet) ──────────────────────────────────────

TROPICAL_2: dict[str, tuple[int, int, int, int]] = {
    "dry": (11, 1, 4, 30),  # November – April
    "wet": (5, 1, 10, 31),  # May – October
}

# ── Tropical 3 seasons (hot/rainy/cool) ──────────────────────────────

TROPICAL_3: dict[str, tuple[int, int, int, int]] = {
    "hot": (3, 1, 5, 31),  # March – May
    "rainy": (6, 1, 10, 31),  # June – October
    "cool": (11, 1, 2, 29),  # November – February (spans year)
}

# ── Indian 6 seasons (Ritu) ──────────────────────────────────────────

INDIAN_6: dict[str, tuple[int, int, int, int]] = {
    "vasanta": (3, 1, 4, 30),  # Spring (Vasanta)
    "grishma": (5, 1, 6, 30),  # Summer (Grishma)
    "varsha": (7, 1, 8, 31),  # Monsoon (Varsha)
    "sharad": (9, 1, 10, 31),  # Autumn (Sharad)
    "hemanta": (11, 1, 12, 31),  # Pre-winter (Hemanta)
    "shishira": (1, 1, 2, 29),  # Winter (Shishira)
}

# ── Kakadu 6 seasons (Australian Aboriginal) ─────────────────────────

KAKADU_6: dict[str, tuple[int, int, int, int]] = {
    "gudjewg": (12, 1, 3, 31),  # Monsoon season — spans year
    "banggerreng": (4, 1, 4, 30),  # Knock 'em down storm
    "yegge": (5, 1, 6, 30),  # Cooler but humid
    "wurrgeng": (6, 1, 8, 31),  # Cold weather
    "gurrung": (8, 1, 10, 31),  # Hot dry weather
    "gunumeleng": (10, 1, 11, 30),  # Pre-monsoon storm
}

# ── Sámi 8 seasons (Lapland) ─────────────────────────────────────────

SAMI_8: dict[str, tuple[int, int, int, int]] = {
    "giđđadálvi": (3, 15, 4, 30),  # Spring-winter
    "giđđa": (5, 1, 5, 31),  # Spring
    "giđđageassi": (6, 1, 6, 30),  # Spring-summer
    "geassi": (7, 1, 8, 15),  # Summer
    "čakčageassi": (8, 16, 9, 30),  # Autumn-summer
    "čakča": (10, 1, 10, 31),  # Autumn
    "čakčadálvi": (11, 1, 12, 15),  # Autumn-winter
    "dálvi": (12, 16, 3, 14),  # Winter — spans year
}

# ── Ojibwe 6 seasons (Great Lakes) ───────────────────────────────────

OJIBWE_6: dict[str, tuple[int, int, int, int]] = {
    "ziigwan": (3, 1, 4, 30),  # Spring
    "niibin": (5, 1, 7, 31),  # Summer
    "dagwaagin": (8, 1, 10, 31),  # Autumn
    "bibooni_giizis": (11, 1, 11, 30),  # Freezing moon
    "biboon": (12, 1, 1, 31),  # Winter — spans year
    "onaabani_giizis": (2, 1, 2, 29),  # Crust on the snow moon
}

# ── Seasons that span year boundaries ─────────────────────────────────

CROSS_YEAR_SEASONS: dict[str, set[str]] = {
    "tropical_2": {"dry"},
    "tropical_3": {"cool"},
    "kakadu_6": {"gudjewg"},
    "sami_8": {"dálvi"},
    "ojibwe_6": {"biboon"},
}

# ── Chinese 24 solar terms ────────────────────────────────────────────
# Each term starts when the sun reaches a specific ecliptic longitude.
# Listed in chronological order starting from Lichun (≈ Feb 4).

CHINESE_24_TERMS: dict[str, float] = {
    "lichun": 315,  # 立春 Beginning of Spring
    "yushui": 330,  # 雨水 Rain Water
    "jingzhe": 345,  # 惊蛰 Awakening of Insects
    "chunfen": 0,  # 春分 Spring Equinox
    "qingming": 15,  # 清明 Clear and Bright
    "guyu": 30,  # 谷雨 Grain Rain
    "lixia": 45,  # 立夏 Beginning of Summer
    "xiaoman": 60,  # 小满 Grain Buds
    "mangzhong": 75,  # 芒种 Grain in Ear
    "xiazhi": 90,  # 夏至 Summer Solstice
    "xiaoshu": 105,  # 小暑 Minor Heat
    "dashu": 120,  # 大暑 Major Heat
    "liqiu": 135,  # 立秋 Beginning of Autumn
    "chushu": 150,  # 处暑 End of Heat
    "bailu": 165,  # 白露 White Dew
    "qiufen": 180,  # 秋分 Autumnal Equinox
    "hanlu": 195,  # 寒露 Cold Dew
    "shuangjiang": 210,  # 霜降 Frost's Descent
    "lidong": 225,  # 立冬 Beginning of Winter
    "xiaoxue": 240,  # 小雪 Minor Snow
    "daxue": 255,  # 大雪 Major Snow
    "dongzhi": 270,  # 冬至 Winter Solstice
    "xiaohan": 285,  # 小寒 Minor Cold
    "dahan": 300,  # 大寒 Major Cold
}

# Ordered list of term codes for finding "next" term
CHINESE_24_ORDER: list[str] = list(CHINESE_24_TERMS.keys())

# ── Multilingual labels (fr, en) ─────────────────────────────────────

SEASON_LABELS: dict[str, dict[str, dict[str, str]]] = {
    "temperate_4": {
        "spring": {"fr": "Printemps", "en": "Spring"},
        "summer": {"fr": "Été", "en": "Summer"},
        "autumn": {"fr": "Automne", "en": "Autumn"},
        "winter": {"fr": "Hiver", "en": "Winter"},
    },
    "tropical_2": {
        "dry": {"fr": "Saison sèche", "en": "Dry season"},
        "wet": {"fr": "Saison des pluies", "en": "Wet season"},
    },
    "tropical_3": {
        "hot": {"fr": "Saison chaude", "en": "Hot season"},
        "rainy": {"fr": "Saison des pluies", "en": "Rainy season"},
        "cool": {"fr": "Saison fraîche", "en": "Cool season"},
    },
    "indian_6": {
        "vasanta": {"fr": "Vasanta (Printemps)", "en": "Vasanta (Spring)"},
        "grishma": {"fr": "Grishma (Été)", "en": "Grishma (Summer)"},
        "varsha": {"fr": "Varsha (Mousson)", "en": "Varsha (Monsoon)"},
        "sharad": {"fr": "Sharad (Automne)", "en": "Sharad (Autumn)"},
        "hemanta": {"fr": "Hemanta (Pré-hiver)", "en": "Hemanta (Pre-winter)"},
        "shishira": {"fr": "Shishira (Hiver)", "en": "Shishira (Winter)"},
    },
    "kakadu_6": {
        "gudjewg": {"fr": "Gudjewg (Mousson)", "en": "Gudjewg (Monsoon)"},
        "banggerreng": {"fr": "Banggerreng (Tempête)", "en": "Banggerreng (Storm)"},
        "yegge": {"fr": "Yegge (Frais humide)", "en": "Yegge (Cool humid)"},
        "wurrgeng": {"fr": "Wurrgeng (Froid)", "en": "Wurrgeng (Cold)"},
        "gurrung": {"fr": "Gurrung (Chaud sec)", "en": "Gurrung (Hot dry)"},
        "gunumeleng": {"fr": "Gunumeleng (Pré-mousson)", "en": "Gunumeleng (Pre-monsoon)"},
    },
    "sami_8": {
        "giđđadálvi": {"fr": "Printemps-hiver", "en": "Spring-winter"},
        "giđđa": {"fr": "Printemps", "en": "Spring"},
        "giđđageassi": {"fr": "Printemps-été", "en": "Spring-summer"},
        "geassi": {"fr": "Été", "en": "Summer"},
        "čakčageassi": {"fr": "Automne-été", "en": "Autumn-summer"},
        "čakča": {"fr": "Automne", "en": "Autumn"},
        "čakčadálvi": {"fr": "Automne-hiver", "en": "Autumn-winter"},
        "dálvi": {"fr": "Hiver", "en": "Winter"},
    },
    "ojibwe_6": {
        "ziigwan": {"fr": "Ziigwan (Printemps)", "en": "Ziigwan (Spring)"},
        "niibin": {"fr": "Niibin (Été)", "en": "Niibin (Summer)"},
        "dagwaagin": {"fr": "Dagwaagin (Automne)", "en": "Dagwaagin (Autumn)"},
        "bibooni_giizis": {"fr": "Bibooni-giizis (Lune glaciale)", "en": "Bibooni-giizis (Freezing moon)"},
        "biboon": {"fr": "Biboon (Hiver)", "en": "Biboon (Winter)"},
        "onaabani_giizis": {"fr": "Onaabani-giizis (Lune de croûte)", "en": "Onaabani-giizis (Crust moon)"},
    },
}

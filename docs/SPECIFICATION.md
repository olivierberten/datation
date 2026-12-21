# datation — Specification <a name="dating-system"></a>

datation expresses moments in time as archives and family histories write them,
across cultures and historical periods: a `date_details` expression, stored as
JSON, of one or more dates, each with its certainty, calendar and granularity.
It resolves an expression to the two instants that bound it, for sorting and
searching.

Sections are referred to as §1 to §8.

## 1. JSON Structure `date_details` <a name="dating-json-structure"></a>

**Base schema:**

```json
{
  "dates": [
    {
      "quality": "sure",
      "relation": "on",
      "calendar": "gregorian",
      "new_year_begin": null,
      "era": null,
      
      "granularity": "date",
      "qualifier": null,
      
      "year": "2024",
      "month": 1,
      "day": 15,
      "hour": 14,
      "minute": 30,
      "second": 0,
      "timezone": "Europe/London",
      
      "season_system": null,
      "season": null,
      "hemisphere": null,
      "semester": null,
      "trimester": null,
      "holiday": null
    }
  ],
  "dates_relationship": null,
  "comment": "Exact date of the event"
}
```

## 2. Main Fields <a name="dating-fields"></a>

**Certainty and relation metadata:**

- `quality`: Date certainty level
  - `sure` = Certain
  - `about` = Approximate ("around", "circa")
  - `maybe` = Perhaps, uncertain
  - `estimated` = Estimated by calculation or deduction
  - `calculated` = Calculated from other data

- `relation`: Temporal relation of the date
  - `on` = On this date (one-time event, default)
  - `as_of` = As of (state known at this point, without known start/end)
  - `before` = Before this date, the date excluded
  - `after` = After this date, the date excluded
  - `from` = From this date on, the date included; also the first date of a
    `from_to` relationship
  - `to` = Up to this date, the date included; also the second date of a
    `from_to` relationship

**Granularity and precision:**

- `granularity`: Level of temporal precision expressed
  - `millennium` = Millennium (e.g. "2nd millennium")
  - `century` = Century (e.g. "19th century")
  - `decade` = Decade (e.g. "1930s")
  - `date` = Calendar date — precision is **inferred** from filled fields:
    - Only `year` → year precision
    - `year` + `month` → month precision
    - `year` + `month` + `day` → day precision
    - With `hour` → hour precision
    - With `hour` + `minute` → minute precision
    - With `hour` + `minute` + `second` → second precision
  - `season` = Season (uses `season_system`)
  - `semester` = Half-year
  - `trimester` = Quarter
  - `holiday` = Holiday or calendar event
  - `relative` = A date counted from another — "the groom is 24", "died aged
    68 years 3 months 14 days": an `offset` before or after a `reference`
    (below)

- `qualifier`: Sub-period qualifier (optional)
  - `early` = Beginning (first third)
  - `mid` = Middle (central third)
  - `late` = End (last third)
  - `beginning` = Very beginning (first 15 %)
  - `end` = Very end (last 15 %)
  - `morning` = Morning (for granularity=date, a date known to the day)
  - `afternoon` = Afternoon
  - `evening` = Evening
  - `night` = Night
  - `dawn` = Dawn
  - `dusk` = Dusk

**Calendars and time systems:**

- `calendar`: Calendar type (free VARCHAR, extensible)
  - `gregorian` (default)
  - `julian`
  - `french_republican`
  - `hebrew` — months numbered from Tishrei, as ICU and the catalog number
    them: Nisan is 7th in an ordinary year, 8th in a leap year
  - Hijri, **one code per variant** — the variants differ by up to a day on the
    same written date, so a stored date must say which reckoning it was entered
    in:
    - `islamic_civil` — tabular, Friday epoch; the common arithmetical reckoning
    - `islamic_umalqura` — Umm al-Qura, the official Saudi calendar
    - `islamic_astronomical` — astronomical new moon
    - `islamic_tbla` — tabular, Thursday (astronomical) epoch
    - `islamic_rgsa` — Saudi sighting-based
  - `persian` (Jalali)
  - `buddhist`
  - `chinese`
  - `ethiopian` — Amete Mihret era; distinct from Coptic despite the shared
    month structure (the eras differ by 276 years)
  - `maya_long_count`
  - `indian` (Saka / Indian national calendar — via PyICU)
  - `japanese` (via PyICU) — its `year` counts from an era (nengō), which
    `era` names: Shōwa 20 is `{"year": "20", "era": "showa_1926"}`, 1945.
    Months and days are Gregorian, which Japan adopted on 1 January 1873
    (Meiji 6); before it the months were lunisolar, and a date there is known
    to the year at most (`dating.precision.unsupported`)
  - `dangi` (traditional Korean lunisolar calendar — via PyICU). Its `year` is
    the Gregorian year the lunar year begins in, as Korean usage writes it
    (음력 1985년), not the Dangun era count; a leap month carries a negative
    number, as for `chinese`. It is not the Chinese calendar: the two part
    ways when a new moon falls either side of midnight between the Seoul and
    Beijing meridians — Seollal 1997 fell a day after the Chinese new year
  - `coptic` (via convertdate or PyICU)

  No Hindu lunisolar calendar is offered. "Hindu" names a family rather than a
  calendar — months ending at the new moon (*amanta*) or the full moon
  (*purnimanta*), the Vikram or Shaka era, observational or traditional
  reckoning — and its day is a *tithi*, which can be skipped or repeated, so
  one date may fall on zero or two civil days. None of the libraries above
  implements it. Offering it would begin by choosing named variants, as for the
  Islamic calendar. `indian` above is the Indian *national* calendar, which is
  solar and unambiguous.
  - etc. (new calendars can be added without schema migration)
  
  **Extensibility:** The `calendar` field is a free VARCHAR allowing regional or historical calendars to be added (e.g. `swedish_1700` for the Swedish calendar 1700–1753). Validation is delegated to conversion libraries. Each date stores its original calendar; conversion to Julian Day Numbers enables comparisons.

- `era`: where the year is counted from; what it takes depends on the
  calendar:
  - `gregorian`, `julian`: `"bce"` for a year before the common era; absent
    (or `null`) for a year of it. The year stays written as the sources write
    it: 44 BC is `{"year": "44", "era": "bce"}`
  - `japanese`: required (`dating.era.required`) — the code of the era the year
    counts from, as `catalog.eras()` lists them (§8): the era's
    romanized name and the Gregorian year it began, `showa_1926`. The name
    alone is not unique across thirteen centuries of eras. A year read outside
    its era — Shōwa 64 after 7 January 1989 — is `dating.date.outside_era`
  - every other calendar counts its years from an epoch of its own, and an era
    there is refused (`dating.era.unsupported`)

  A value the calendar does not take is `dating.era.invalid`

- `new_year_begin`: For calendars with non-standard new year
  - `january_1` (Gregorian default)
  - `march_1` (old Roman calendar)
  - `march_25` (old English style before 1752)
  - `september_1` (Byzantine calendar)
  - Or JSON structure: `{"month": 3, "day": 25}`

**Basic temporal components:**

- `year`: Year (may contain "/" for dual dating or seasons)
  - Examples: `"2024"`, `"1944/1945"`, `"1750/1751"`; `"45/44"` with
    `era: "bce"` is a season of 45/44 BC
  - String format to support double years
  - **Unsigned**: one or two non-negative integers. A year before the common
    era is written with `era`, never with a sign. A year starts at 1 — in
    `gregorian` and `julian` either side of the era boundary, since historical
    counting has no year 0, and in every other calendar at its epoch or its
    era's start. A year is at most 100,000. A year outside these rules is
    `dating.year.invalid`
  - **`maya_long_count`**: `year` holds the long count itself, one to five
    dotted places — baktun.katun.tun.uinal.kin, a uinal 0-17 and the others
    0-19, counted from 0.0.0.0.0 (`"13.0.8.3.2"`, `"9.12"`). The count covers
    one unit of its last place: `9.12.11` is a tun, the 360 days from
    9.12.11.0.0 to 9.12.11.17.19. It stands alone — no `month`, `day` or `era`,
    and a time of day only with all five places
    (`dating.long_count.component_unused`); anything else in `year` is
    `dating.long_count.invalid`. Day 0.0.0.0.0 is Julian Day Number 584283
    (Goodman-Martinez-Thompson correlation): 13.0.0.0.0 is 21 December 2012.
    The module `datation.long_count` takes the
    correlation as a parameter and also gives a day's Tzolk'in and Haab'

- `month`, `day`, `hour`, `minute`, `second`: Numeric components
  - `null` = not defined
  - `0` = zero (for hour/minute/second only)
  - Important distinction: `null` ≠ `0`
  - A **negative month** denotes an intercalary month in calendars that have
    one (`chinese`, `dangi`): `-4` is the leap 4th month. Validation therefore accepts `1 ≤ |month| ≤ 13`,
    the upper bound covering calendars with a thirteenth month
  - `second` may carry a **decimal part** for sub-second precision: `45.12` is
    45.12 s. This needs no precision level of its own, a granularity of `second`
    already meaning "this instant". It is what tells apart the frames of a burst,
    which all share one whole second
  - Ranges are `0 ≤ hour ≤ 23`, `0 ≤ minute ≤ 59` and `0 ≤ second < 60`, the
    strict upper bound on seconds keeping a value such as `59.9` valid

- `timezone`: IANA timezone
  - e.g. `Europe/London`, `America/New_York`, `Asia/Tokyo`
  - `null` = the default timezone the caller gives the resolver (§6)

**Season system:**

- `season_system`: Identifier of the season system used
  - `temperate_4` = Four temperate seasons (spring/summer/autumn/winter)
  - `tropical_2` = Two tropical seasons (dry/wet)
  - `tropical_3` = Three tropical seasons (hot/rainy/cool)
  - `indian_6` = Six Indian seasons (Ritu)
  - `chinese_24` = 24 Chinese solar terms
  - `kakadu_6` = Six Kakadu seasons (Australian Aboriginal)
  - `sami_8` = Eight Sami seasons (Lapland)
  - `ojibwe_6` = Six Ojibwe seasons (Great Lakes)
  - etc. (see section 5.1.6 for complete list)

- `season`: Season code within the chosen system
  - For `temperate_4`: `spring`, `summer`, `autumn`, `winter`
  - For `indian_6`: `vasanta`, `grishma`, `varsha`, `sharad`, `hemanta`, `shishira`
  - For `chinese_24`: `lichun`, `yushui`, `jingzhe`, etc.
  - See section 5.1.6 for codes per system

- `hemisphere`: Hemisphere (for dependent systems)
  - `north` = Northern hemisphere
  - `south` = Southern hemisphere
  - Required for `temperate_4`, optional or ignored for other systems

**Alternative periods:**

- `semester`: Half-year
  - `1` = First half (January-June)
  - `2` = Second half (July-December)

- `trimester`: Quarter of the year
  - `1` = First quarter (January-March)
  - `2` = Second quarter (April-June)
  - `3` = Third quarter (July-September)
  - `4` = Fourth quarter (October-December)

- `holiday`: Holiday or calendar event
  - **Western Christian** (18): `epiphany`, `candlemas`, `shrove_tuesday`, `ash_wednesday`, `laetare_sunday`, `palm_sunday`, `holy_thursday`, `good_friday`, `holy_saturday`, `easter`, `easter_monday`, `ascension`, `pentecost`, `whit_monday`, `assumption`, `all_saints`, `all_souls`, `christmas`
  - **Orthodox Christian** (9): `christmas_orthodox`, `theophany`, `clean_monday`, `palm_sunday_orthodox`, `good_friday_orthodox`, `easter_orthodox`, `easter_monday_orthodox`, `ascension_orthodox`, `pentecost_orthodox`
  - **Jewish** (7): `rosh_hashanah`, `yom_kippur`, `sukkot`, `hanukkah`, `purim`, `passover`, `shavuot`
  - **Islamic** (5): `ramadan_begin`, `eid_al_fitr`, `eid_al_adha`, `mawlid`, `isra_miraj`
  - **Persian** (1): `nowruz`
  - **Theravada Buddhist** (2): `vesak`, `asalha_puja`
  - **Chinese** (9): `chinese_new_year`, `chinese_new_year_eve`, `lantern_festival`, `dragon_boat`, `mid_autumn`, `qixi`, `chongyang`, `dragon_head`, `laba`
  - Computed via fixed dates (Christmas, Epiphany, All Saints, etc.), `dateutil` (Catholic and Orthodox Easter + offsets), `convertdate` (Jewish and Islamic holidays, Nowruz), `uposatha` (Vesak, Asalha Puja) and `lunar-python` (Chinese holidays)
  - Easter-based holidays use an offset table from Easter Sunday (e.g. Shrove Tuesday = -47 days, Ascension = +39 days)
  - `dateutil.easter` distinguishes `EASTER_WESTERN` (Catholic/Protestant) and `EASTER_ORTHODOX` — dates differ in most years
  - Orthodox Christmas (Jan 7) and Theophany (Jan 19): Gregorian dates corresponding to Dec 25 and Jan 6 of the Julian calendar
  - Complete grouped list: `catalog.holidays()` (§8)
  - **The year of a holiday is given in the holiday's own calendar, and the
    component's `calendar` must name it.** Each holiday has one — `hebrew` for
    the Jewish holidays, `islamic_civil` for the Islamic ones, `persian` for
    Nowruz, `chinese` for the Chinese ones, `gregorian` for the rest, Vesak
    included — published as `year_calendar` by the catalog. A Gregorian
    year cannot stand in for it: the Hijri year is eleven days shorter, so a
    Gregorian year sometimes holds two Eid al-Fitr and the next holds none, and
    does not identify an occurrence. The
    resolver refuses a component whose `calendar` differs, with
    `dating.holiday.calendar_mismatch` (params `holiday`, `expected`, `given`),
    rather than read its year in a calendar the expression does not name. A
    holiday component carries no `month` or `day`: the holiday fixes them.

**Relative dates:**

A component of granularity `relative` is placed by another date:

- `offset`: how far from it, and on which side
  - `direction`: `before` or `after`
  - `years`, `months`, `weeks`, `days`, `hours`: whole numbers, zero or more,
    at least one written. They are **completed units**, as an age is: "24
    years" is any time from 24 years to just under 25. The shortest unit
    written is the offset's precision — "68 years 3 months 14 days" is known to
    the day, "24 years 0 months" to the month
- `reference`: the date it is counted from, a whole `date_details` expression,
  which may itself be relative (at most eight deep, `dating.relative.too_deep`)
- `calendar`: the calendar the years and months are counted in — 60 Hijri
  years are some 58 solar ones. An entry form sets it to the reference's. The
  Gregorian, Buddhist, Japanese and French Republican calendars count Gregorian
  years and months, the Julian its own, the others ICU's; the Maya long count
  has none to count (`dating.relative.calendar_unsupported`)
- `quality`, `relation` and `timezone` apply as anywhere; every field that
  places a date by itself — `year` to `second`, `era`, `qualifier`, the season,
  semester, trimester and holiday fields — stays empty
  (`dating.relative.field_unused`), and only a relative component carries an
  `offset` or a `reference`

An application that keeps the reference elsewhere (a person's birth, an
event) writes the component when it resolves the date, the reference copied
in: the expression stands on its own.

Refusals: `dating.relative.offset_missing`, `dating.relative.offset_invalid`
(param `field`), `dating.relative.reference_missing`,
`dating.relative.field_unused` (param `field`),
`dating.relative.calendar_unsupported` (param `calendar`),
`dating.relative.too_deep` (param `limit`). A reference that does not resolve
reports its own reasons.

**Double years (slash in year):**

The "/" character in the `year` field has two meanings depending on context:

1. **Season spanning two years** (presence of `season`):
   - Example: `"year": "1944/1945", "season": "winter"`
   - Winter begins in 1944 and ends in 1945
   - Detection: `season` is defined

2. **Dual dating - Calendar transition** (presence of `new_year_begin`):
   - Example: `"year": "1750/1751", "new_year_begin": "march_25"`
   - Ambiguous date before calendar reform (year began on March 25)
   - Detection: `new_year_begin` is defined
   - Historical context: England before 1752, France before 1564, etc.

**Automatic detection logic:**

```python
def detect_dual_dating_type(date_obj):
    """Determines the type of double year."""
    year = str(date_obj.get("year", ""))
    if "/" not in year:
        return None
    
    if date_obj.get("season"):
        return "seasonal"  # Season spanning two years
    
    if date_obj.get("new_year_begin"):
        return "calendar_transition"  # Historical dual dating
    
    # Default: infer from calendar
    if date_obj.get("calendar") in ["julian", "french_republican"]:
        return "calendar_transition"
    
    return "seasonal"  # Default for ambiguous cases
```

**`dates_relationship` field:**

For multiple dates:
- `null` = Single date (default)
- `either_or` = Alternatives, one of which is the real date (2 or more)
- `from_to` = From...to, the period the subject spans (exactly 2, carrying the
  `from` and `to` relations)
- `between` = Somewhere within two dates, an uncertain single date (exactly 2)
- `and` = Several dates that all apply (2 or more)

`from_to` and `between` yield the same `date_begin`/`date_end`; they differ in
meaning and in how the expression reads, not in the computed bounds.

## 3. Common Date Examples

The `date_begin` / `date_end` shown under an example are **wall-clock values in
the component's own zone**, as a reader would say them. The resolver returns
their UTC equivalent (§6), which can fall on another day: the "Winter 1944/1945"
example below begins on 21 December at midnight in London, returned as 20 December
23:00 UTC, Britain having kept GMT+1 through that winter.

**Expression "In the 1930s":**

```json
{
  "dates": [{
    "quality": "about",
    "relation": "on",
    "calendar": "gregorian",
    "granularity": "decade",
    "year": "1930"
  }],
  "dates_relationship": null,
  "comment": "1930s"
}
```
→ `date_begin` = 1930-01-01 00:00:00  
→ `date_end` = 1939-12-31 23:59:59

**Expression "Late May 1940":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "gregorian",
    "granularity": "date",
    "qualifier": "late",
    "year": "1940",
    "month": 5
  }],
  "dates_relationship": null,
  "comment": "Late May 1940"
}
```
→ `date_begin` = 1940-05-21 00:00:00  
→ `date_end` = 1940-05-31 23:59:59

**Expression "Mid-19th century":**

```json
{
  "dates": [{
    "quality": "about",
    "relation": "on",
    "calendar": "gregorian",
    "granularity": "century",
    "qualifier": "mid",
    "year": "1850"
  }],
  "dates_relationship": null,
  "comment": "Mid-19th century"
}
```
→ `date_begin` = 1834-05-02 00:00:00  
→ `date_end` = 1867-08-31 23:59:59

The year may be any year of the century — here 1850. Centuries are counted from
year 1, so the 19th runs 1801-1900 and **1800 belongs to the 18th**, which is
also how a century should be named when the expression is displayed.

**Expression "June 20, 1944 in the afternoon":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "gregorian",
    "granularity": "date",
    "qualifier": "afternoon",
    "year": "1944",
    "month": 6,
    "day": 20,
    "timezone": "Europe/London"
  }],
  "dates_relationship": null,
  "comment": "June 20, 1944 afternoon"
}
```
→ `date_begin` = 1944-06-20 12:00:00  
→ `date_end` = 1944-06-20 18:00:00

**Expression "Winter 1944/1945":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "gregorian",
    "granularity": "season",
    "season_system": "temperate_4",
    "season": "winter",
    "hemisphere": "north",
    "year": "1944/1945",
    "timezone": "Europe/London"
  }],
  "dates_relationship": null,
  "comment": "Winter 1944/1945"
}
```
→ `date_begin` = 1944-12-21 00:00:00  
→ `date_end` = 1945-03-19 23:59:59  
→ Detection: `season` defined → season spanning two years

**Dual dating - Calendar transition "10 February 1750/1751":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "julian",
    "granularity": "date",
    "year": "1750/1751",
    "month": 2,
    "day": 10,
    "new_year_begin": "march_25"
  }],
  "dates_relationship": null,
  "comment": "10 February 1750/1751 (old style, before reform)"
}
```
→ Detection: `new_year_begin` defined → dual dating (calendar transition)  
→ Context: pre-1752 England, the civil year began on March 25  
→ February was in the old year 1750 but in the new year 1751

**Period "From June 1985 to December 1990":**

```json
{
  "dates": [
    {
      "quality": "sure",
      "relation": "from",
      "calendar": "gregorian",
      "granularity": "date",
      "year": "1985",
      "month": 6
    },
    {
      "quality": "sure",
      "relation": "to",
      "calendar": "gregorian",
      "granularity": "date",
      "year": "1990",
      "month": 12
    }
  ],
  "dates_relationship": "from_to",
  "comment": "Period June 1985 - December 1990"
}
```

**Exact date with maximum precision:**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "gregorian",
    "granularity": "date",
    "year": "2024",
    "month": 1,
    "day": 15,
    "hour": 14,
    "minute": 30,
    "second": 45,
    "timezone": "Europe/London"
  }],
  "dates_relationship": null,
  "comment": "January 15, 2024 at 14:30:45"
}
```

**State known at a date (as_of):**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "as_of",
    "calendar": "gregorian",
    "granularity": "date",
    "year": "1975"
  }],
  "dates_relationship": null,
  "comment": "State known in 1975, start and end unknown"
}
```

Use cases for `as_of`:
- Relations between people: "John is classmates with Mary in 1975"
- Occupations: "Worked at Airbus in 2010" (exact dates unknown)
- Residences: "Lived in Coventry in 1985"
- Civil status: "Was married in 1990" (without knowing the wedding or divorce date)

For a document or an event, `on` is generally more appropriate, since it is bounded in time.

**Relative date - "aged 24 at his wedding on 12 May 1890":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "gregorian",
    "granularity": "relative",
    "offset": {"direction": "before", "years": 24},
    "reference": {
      "dates": [{"quality": "sure", "granularity": "date", "year": "1890", "month": 5, "day": 12}]
    }
  }],
  "dates_relationship": null,
  "comment": "Birth of the groom, from his age in the marriage record"
}
```
→ `date_begin` = 1865-05-13 00:00:00  
→ `date_end` = 1866-05-12 23:59:59

**Relative date - "died on 3 March 1890 aged 68 years 3 months 14 days":**

```json
{
  "dates": [{
    "quality": "sure",
    "granularity": "relative",
    "offset": {"direction": "before", "years": 68, "months": 3, "days": 14},
    "reference": {
      "dates": [{"quality": "sure", "granularity": "date", "year": "1890", "month": 3, "day": 3}]
    }
  }],
  "dates_relationship": null,
  "comment": "Birth, from the age in the death record"
}
```
→ `date_begin` = 1821-11-19 00:00:00  
→ `date_end` = 1821-11-19 23:59:59

## 4. Non-Western Cultural Examples

**Islamic Calendar - "10 Ramadan 1445":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "islamic_civil",
    "granularity": "date",
    "year": "1445",
    "month": 9,
    "day": 10
  }],
  "dates_relationship": null,
  "comment": "10 Ramadan 1445 (Hijri calendar)"
}
```

**Hebrew Calendar - "15 Nisan 5784 (Passover)":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "hebrew",
    "granularity": "holiday",
    "holiday": "passover",
    "year": "5784"
  }],
  "dates_relationship": null,
  "comment": "15 Nisan 5784 - Passover"
}
```

**Chinese Calendar - "3rd month of the Year of the Dragon":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "chinese",
    "granularity": "date",
    "year": "2024",
    "month": 3
  }],
  "dates_relationship": null,
  "comment": "3rd lunar month of the Year of the Dragon (2024)"
}
```

**24 Chinese Solar Terms - "Xiaoman (小满) 2023":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "gregorian",
    "granularity": "season",
    "season_system": "chinese_24",
    "season": "xiaoman",
    "year": "2023"
  }],
  "dates_relationship": null,
  "comment": "Xiaoman 小满 (minor fullness) 2023"
}
```

**Buddhist holiday - "Vesak 2024" (2567 BE):**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "gregorian",
    "granularity": "holiday",
    "holiday": "vesak",
    "year": "2024"
  }],
  "dates_relationship": null,
  "comment": "Vesak 2024 (2567 BE) — Buddha's birthday"
}
```

**Ethiopian Calendar - "5 Pagume 2016":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "ethiopian",
    "granularity": "date",
    "year": "2016",
    "month": 13,
    "day": 5
  }],
  "dates_relationship": null,
  "comment": "5 Pagume 2016 — Pagume is the 13th month, of 5 or 6 days"
}
```

**Persian Calendar (Jalali) - "1 Farvardin 1403 (Nowruz)":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "persian",
    "granularity": "holiday",
    "holiday": "nowruz",
    "year": "1403",
    "month": 1,
    "day": 1
  }],
  "dates_relationship": null,
  "comment": "1 Farvardin 1403 SH - Nowruz (Persian New Year)"
}
```

**Maya Calendar - Long Count "13.0.8.3.2":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "maya_long_count",
    "granularity": "date",
    "year": "13.0.8.3.2"
  }],
  "dates_relationship": null,
  "comment": "13.0.8.3.2 (Maya long count)"
}
```

The five places are written in `year`; the date resolves to 10 January 2021.
`"13.0.8"` would be the tun from 9 November 2020 to 3 November 2021.

**French Republican Calendar - "10 Thermidor Year II":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "french_republican",
    "granularity": "date",
    "year": "2",
    "month": 11,
    "day": 10
  }],
  "dates_relationship": null,
  "comment": "10 Thermidor Year II (fall of Robespierre)"
}
```

**Indian Seasons - "Varsha (monsoon) 1965":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "gregorian",
    "granularity": "season",
    "season_system": "indian_6",
    "season": "varsha",
    "year": "1965"
  }],
  "dates_relationship": null,
  "comment": "Varsha वर्षा (monsoon season) 1965"
}
```

**Kakadu Seasons (Aboriginal) - "Wurrgeng 2019":**

```json
{
  "dates": [{
    "quality": "sure",
    "relation": "on",
    "calendar": "gregorian",
    "granularity": "season",
    "season_system": "kakadu_6",
    "season": "wurrgeng",
    "year": "2019"
  }],
  "dates_relationship": null,
  "comment": "Wurrgeng (cold season) 2019 - Kakadu"
}
```

## 5. Season Systems <a name="dating-season-systems"></a>

The eight systems are the members of `SeasonSystem`. Their seasons and ranges
live in `datation.seasons`, and their computation in `SeasonCalculator` (§7):
adding a system means adding
an enumeration member, its ranges and its labels.

**Available systems:**

1. **temperate_4** - Four temperate seasons
   - Seasons: spring, summer, autumn, winter
   - The only hemisphere-dependent system: `hemisphere` is required
   - Astronomical: bounded by the equinoxes and solstices computed with
     `ephem`; a season ends the day before the next one begins. Fixed dates
     (20 March, 21 June, 23 September, 21 December in the north) are used only when the
     astronomical computation is unavailable

2. **chinese_24** - 24 Chinese solar terms (二十四节气)
   - Astronomical: a term begins on the day the sun reaches its ecliptic
     longitude and ends the day before the next term
   - Codes: lichun, yushui, jingzhe, chunfen, qingming, guyu, lixia, xiaoman,
     mangzhong, xiazhi, xiaoshu, dashu, liqiu, chushu, bailu, qiufen, hanlu,
     shuangjiang, lidong, xiaoxue, daxue, dongzhi, xiaohan, dahan

The six others are **regional**: each season is a fixed range of Gregorian
months and days, the same every year and in either hemisphere.

3. **tropical_2** - Two tropical seasons: dry, wet
4. **tropical_3** - Three tropical seasons (Southeast Asia): hot, rainy, cool
5. **indian_6** - Six Indian seasons (Ritu): vasanta, grishma, varsha, sharad,
   hemanta, shishira
6. **kakadu_6** - Six Kakadu seasons (Bininj/Mungguy, Australia): gudjewg,
   banggerreng, yegge, wurrgeng, gurrung, gunumeleng
7. **sami_8** - Eight Sámi seasons (Lapland), transitions included:
   giđđadálvi, giđđa, giđđageassi, geassi, čakčageassi, čakča, čakčadálvi,
   dálvi
8. **ojibwe_6** - Six Ojibwe seasons (Great Lakes, North America): ziigwan,
   niibin, dagwaagin, bibooni_giizis, biboon, onaabani_giizis

**A season that spans the new year** (northern winter, southern summer,
dongzhi, and the regional seasons listed in `CROSS_YEAR_SEASONS`) accepts a
dual year, `1944/1945`, or the single year it **begins** in: winter `1944` runs
from December 1944 into 1945. The labels of systems and seasons are listed by
`catalog.season_systems()` and `catalog.seasons()` (§8).

**Note on edge cases:**

Information such as "day of their birthday but year unknown" or "the church bells ring 10am on the video" is better handled via the `comment` field rather than the formal date structure, as it represents context rather than dating.

## 6. Computation of `date_begin` and `date_end` <a name="dating-bounds"></a>

The two bounds of an expression, `date_begin` and `date_end`, are the earliest
and the latest instant it can denote: what an application sorts and searches by.

**Form.** A bound is a `Moment` in UTC (`datation.moment`), and every computation
is done in the **proleptic Gregorian calendar with astronomical years**: year 0
is 1 BC, year −43 is 44 BC. Python's `datetime` stops at year 1, and the history
of a place or an object reaches before the common era. `Moment.epoch_micros()`
gives a bound as a count of microseconds since 1970-01-01T00:00 UTC: a 64-bit
integer holds any year a date may name (±100,000), and sorts and compares like
the instant it stands for.

**Timezone resolution.** The rules below yield wall-clock values. Each component is then read in its own `timezone`, or in the default timezone the caller gives the resolver when that field is null, and converted to UTC. An identifier the runtime cannot resolve falls back to UTC, which keeps every component of one expression comparable.

The time-zone database starts every zone on its local mean time, the offset of
its meridian, and reaches no further back than year 1. Before it, that same
local mean time applies: a date of 44 BC read in `Europe/Brussels` is read at
+00:17:30, as every year was until Belgium first adopted a standard time.

Shown as days, the bounds are read back in the zone they were computed in, since in any other they can fall on the neighbouring day: "1960" read in `Europe/Brussels` begins at `1959-12-31T23:00Z`.

**Computation rules by granularity:**

- **millennium**:
  - e.g. 2nd millennium → 1001-01-01 00:00:00 to 2000-12-31 23:59:59

- **century**:
  - e.g. 19th century → 1801-01-01 00:00:00 to 1900-12-31 23:59:59

- **decade**:
  - e.g. 1930s → 1930-01-01 00:00:00 to 1939-12-31 23:59:59

Centuries and millennia are counted from year 1, so a year ending in 00 closes
its period rather than opening the next: 1900 belongs to the 19th century and
2000 to the 2nd millennium. The `year` field holds any year of the period. Decades
keep the common reading instead, the 1930s being 1930 through 1939. There is no
year 0, so the first decade of an era holds nine years: years 1 to 9.

Before the common era the periods count backward from 1 BC with the same
numbers: the 1st century BC runs from 100 BC to 1 BC, the 40s BC from 49 BC to
40 BC, the 3rd millennium BC from 3000 BC to 2001 BC.

In another calendar the period is counted in that calendar's own years: the
Julian 18th century runs from Julian 1 January 1601 to Julian 31 December 1700
(1601-01-11 to 1701-01-11). `japanese`, whose year counts from the start of an
era, has no decade, century or millennium, and `maya_long_count` takes the
`date` granularity alone — no season, half, quarter, holiday or period:
`dating.granularity.unsupported`.

- **Chinese calendar**:
  - Bounds are read from the lunar calendar itself, never approximated with
    Gregorian month lengths: a lunar month straddles two Gregorian months, and
    an embolismic year holds thirteen of them
  - Year → first day of the first month to the last day of the last month,
    e.g. the lunar year 2024 → 2024-02-10 to 2025-01-28
  - Month → e.g. the 8th month of 2024 → 2024-09-03 to 2024-10-02
  - Day → e.g. 2024/8/15 → 2024-09-17
  - A leap month absent from the year, or a day past the length of its month
    (lunar months hold 29 or 30 days), resolves to no bound

- **date** (precision inferred from filled fields):
  - Only `year` → e.g. 1985 → 1985-01-01 00:00:00 to 1985-12-31 23:59:59
  - `year` + `month` → e.g. May 1940 → 1940-05-01 00:00:00 to 1940-05-31 23:59:59
  - `year` + `month` + `day` → e.g. 15/01/2024 → 2024-01-15 00:00:00 to 2024-01-15 23:59:59
  - With `hour`/`minute`/`second` → maximum precision per defined level

- **season**:
  - Computed according to the season system and hemisphere (§5)
  - e.g. northern winter 2024 → 2024-12-21 to 2025-03-19 (astronomical via
    ephem: from the solstice to the day before the equinox)

- **relative**:
  - Counted between calendar days of the component's zone (clock hours for
    an offset in hours), years and months in the component's calendar: years
    first, then months, a day past the end of the month reached falling back
    to its last day, then weeks, days and hours
  - Before its reference, the date runs from one unit more than the offset
    before the reference's earliest bound, that day (or hour) excluded, to the
    offset before its latest: "24 years before 12 May 1890" → 1865-05-13 to
    1866-05-12
  - After its reference, it runs from the offset after the reference's
    earliest bound to one unit more after its latest, that day (or hour)
    excluded: "3 days after 12 May 1890" → 1890-05-15
  - An uncertain reference widens the date ("24 years before 1890" →
    1865-01-02 to 1866-12-31); a reference open on one side leaves the date
    open there

**Qualifier application:**

A period qualifier keeps a share of the interval the component yields without
it, whatever its granularity or calendar — a year, a season, a semester, a
holiday, a Hebrew month or a Julian century alike: the first, middle or last
third for `early`, `mid` and `late`, the first or last 15 % for `beginning` and
`end`. When that interval spans more than a day, a cut falls at the start of the
day it lands in, so shares are whole days; within a day, it falls on the second.
A share ends one second before the next begins.

- **Month with qualifier "late"**: May 1940 → 1940-05-21 to 1940-05-31
- **Month with qualifier "beginning"**: March 1985 → 1985-03-01 to 1985-03-04
- **Year with qualifier "early"**: 1985 → 1985-01-01 to 1985-05-01
- **Century with qualifier "mid"**: 19th century → 1834-05-02 to 1867-08-31
- **Day with qualifier "mid"**: 8:00:00 to 15:59:59

A part-of-day qualifier (`morning` to `dusk`) needs a date known to the day, in
any calendar; given a coarser date it is refused
(`dating.component.incomplete`), and a stated hour prevails over it.

- **Day with qualifier "afternoon"** (granularity=date, day precision):
  - 12:00:00 to 18:00:00

**Relation application:**

- **relation = "on"**:
  - Full range of inferred precision
  - e.g. day precision → 00:00:00 to 23:59:59

- **relation = "as_of"**:
  - Single temporal point (same timestamp for begin and end)
  - Indicates a state known at this point without a defined duration
  - e.g. year 1975 → 1975-01-01 00:00:00 (same value for begin and end)
  - Useful for relations between people, occupations, residences

- **relation = "before"**:
  - `date_begin` = NULL
  - `date_end` = one second before the start of the specified period: the
    period itself is excluded
  - e.g. before 1970 → `date_end` 1969-12-31 23:59:59

- **relation = "after"**:
  - `date_begin` = one second after the end of the specified period: the
    period itself is excluded
  - `date_end` = NULL
  - e.g. after 1970 → `date_begin` 1971-01-01 00:00:00; after May 1970 →
    1970-06-01 00:00:00

- **relation = "from"** (alone):
  - `date_begin` = start of the specified period
  - `date_end` = NULL
  - e.g. from 1970 → `date_begin` 1970-01-01 00:00:00

- **relation = "to"** (alone):
  - `date_begin` = NULL
  - `date_end` = end of the specified period
  - e.g. to 1970 → `date_end` 1970-12-31 23:59:59

The specified period is the one the component names with its qualifier
applied, in its zone: "after early 1970" begins once the first third of 1970
is over. Under `from_to`, `from` and `to` bound the period both dates span
(above).

**Calendar conversion:**

All dates are converted to the proleptic Gregorian calendar for `date_begin`/`date_end`. The original calendar is preserved in `date_details` for display and documentation.

Two of the libraries below switch to the Julian calendar before 15 October 1582
and are kept from doing so. ICU's Gregorian calendar — and the Buddhist and
Japanese calendars built on it — is made proleptic, and its year read as the
extended (astronomical) year; ephem's dates go in and out as Julian days, since
it names a date before the reform in the Julian calendar. A Julian date is
entered as `julian`, which is how a historian of antiquity writes the Ides of
March; the same day entered as `gregorian` is the proleptic Gregorian one, two
days later in 44 BC.

A holiday has no occurrence before the common era: a `holiday` component in a
year before 1 resolves to `dating.holiday.unknown`.

A `japanese` date is the Gregorian date of the same fields, its year counted
from the first year of its era, the Gregorian year the era began in: Shōwa 20
is 1945. The eras are ICU's table, from Taika (645) to the current era. A year
is bounded by its era as well: Shōwa 1 runs from 25 December 1926, the day
the era began, and Taishō 15 ends on 24 December 1926. Before 1 January 1873
only a year is accepted (§2).

A month or a year is bounded in its own calendar, never by Gregorian month
lengths: it ends the day before the next one begins, and the month after the
last of a year is the first of the next year. The number of months in a year is
the calendar's — ICU's for the calendars it converts, twelve or thirteen for the
others — because the converters accept a month past the last and wrap it
silently, sometimes to the wrong day; a month the year does not hold is refused
(`dating.month.invalid`). So Ramadan 1445 in `islamic_civil` → 2024-03-11 to
2024-04-09, and the Hebrew year 5784, a leap year, → 2023-09-16 to 2024-10-02.

**Resolution order:**
1. `convertdate` (julian, persian, french_republican, coptic); `maya_long_count`
   is computed by `datation.long_count` (§2)
2. `lunar-python` (Chinese calendar — takes priority over PyICU for Chinese)
3. `PyICU` — the **only** converter for hebrew, ethiopian and the five Islamic
   variants, because it is the library the catalog lists their months with;
   also buddhist, indian, dangi, the table of `japanese` eras, and chinese as
   a fallback. ICU's
   lunisolar calendars (`dangi`, and `chinese` as a fallback) count their years
   from an epoch of their own and expose the count as the extended year, their
   `YEAR` field holding only a place in the current sixty-year cycle: a date is
   addressed by the extended year (the stated year plus 2333 for `dangi`, 2637
   for `chinese`) and, for an intercalary month, the leap-month flag
4. Buddhist offset (year − 543) as last resort if PyICU absent — assumes Thai solar calendar (new year on January 1, Thai convention since 1941). Does not handle traditional Buddhist lunar months or April new year.

**Libraries used:**
- `convertdate` ≥ 2.3: Conversion between calendars
- `lunar-python` ≥ 1.2: Chinese lunar calendar (conversion + Gan-Zhi + zodiac + holidays)
- `pyicu` ≥ 2.8: Unicode support, internationalization, Buddhist calendar (Thai Solar Calendar), Chinese fallback if lunar-python absent
- `ephem` ≥ 4.1.4: Astronomical event computation (equinoxes, solstices)
- `uposatha` ≥ 0.1: Theravada observance days (the Buddhist holidays of §2)

## 7. Computation Service <a name="dating-service"></a>

`DateService`, in `datation.service`, resolves an expression:

```python
DateService.resolve_with_reasons(
    details: DateDetails,
    default_timezone: str | None = None,   # IANA zone of components with a null `timezone`
) -> tuple[Moment | None, Moment | None, list[DatingError]]

DateService.calculate_date_begin(details, default_timezone) -> Moment | None
DateService.calculate_date_end(details, default_timezone) -> Moment | None
```

`resolve_with_reasons` returns both bounds and every reason one could not be
computed, each a `DatingError` with its code and parameters, reported once. A
pair of null bounds no reason explains is reported as `dating.unresolvable`:
the open-ended relations (`before`, `after`, and `from` or `to` alone)
legitimately leave one end open, and none leaves both. `calculate_date_begin` and `calculate_date_end` answer `None` for what
they cannot resolve, for a caller that must not be stopped by a bad date. A
structure that cannot be read at all raises a `DatingError` from
`DateDetails.from_dict`: with the code `dating.date_details.malformed` (param
`field`) when the payload is not an object or `dates` is not a list of objects,
or a `KeyError` or `TypeError` for a member that is missing or of the wrong
type; `dating.date_details.malformed` is the code an application reports for
all of these. `DateService.parse_date_details` answers `None` for any of them.

`SeasonCalculator`, in `datation.service`, computes season ranges; `DateService` calls it for every `season` component.

```python
class SeasonCalculator:
    @staticmethod
    def calculate_season_range(
        year: str,                       # "1944" or "1944/1945"
        season_system: SeasonSystem,
        season: str,
        hemisphere: Hemisphere | None = None,  # required for temperate_4
    ) -> tuple[Moment, Moment]: ...  # proleptic Gregorian wall-clock values
```

It has three methods, chosen by the system, never by the caller:

- **astronomical** (`temperate_4`) — equinoxes and solstices with `ephem`,
  falling back to fixed dates when that computation fails
- **solar longitude** (`chinese_24`) — the day the sun reaches each term's
  longitude on the ecliptic **of the date**, which is what defines a solar term;
  the J2000 ecliptic would move the terms a day every seventy years or so from
  2000
- **regional** (the six others) — the fixed ranges of `datation.seasons`

An unknown season, or `temperate_4` without a hemisphere, raises a `DatingError`
(`dating.season.unknown`, `dating.hemisphere.required`), reported by
`DateService.resolve_with_reasons` like any other reason (§6).

### Shift <a name="dating-shift"></a>

`shift_date_details`, in `datation.shift`, moves an expression by a fixed
duration, as a wrong clock is corrected — a camera two hours ahead stamped
every photo two hours late:

```python
shift_date_details(details: DateDetails, seconds: int) -> DateDetails
```

Every component moves by `seconds` (later when positive) on the wall clock: the
fields as written move, `timezone` stays, and so do the relation, quality and
the fraction of a second a component carries. The duration's precision is the
longest unit it is a whole number of — a day, an hour, a minute or a second.

Every component moves, or none. A component refuses the expression when it is
not a Gregorian date of granularity `date`, written from the year down without
a gap, without qualifier, `new_year_begin` or double year
(`dating.shift.unsupported`); when it is written less precisely than the
duration — a date known to the day moved by hours (`dating.shift.too_coarse`);
or when the result leaves the years a date may hold
(`dating.shift.out_of_range`). A year moved before the common era is written
with `era: "bce"`. A duration of zero changes nothing.

## 8. Catalog <a name="dating-catalog"></a>

`datation.catalog` lists what a date entry form offers. Each listing takes a
language code; labels exist in English and French, and in the script of their
culture where one is usual (Hebrew, Arabic, Persian, Chinese holidays), with
English as the fallback. Month names come from ICU in any locale it knows.

| Function | Returns |
|---|---|
| `calendars(lang, q)` | every calendar of `CalendarType`: code, label, whether ICU supports it; `q` keeps those whose code or a label contains it |
| `months(calendar, lang, year)` | the months of a calendar, each with the number a `month` stores and whether it is intercalary; with a `year`, the months of that year (Hebrew Adar I in a leap year, the leap month of a Chinese or Korean year, numbered negatively); empty for `maya_long_count` |
| `eras(calendar, lang)` | the Japanese eras, oldest first, with the Gregorian years they span; empty for every other calendar |
| `season_systems(lang)` | every season system, its number of seasons, whether it needs a hemisphere |
| `seasons(system, lang)` | the seasons of a system, in order |
| `holidays(lang, group)` | the named holidays of §2, each with its group and the calendar its year is written in (`year_calendar`) |
| `holiday_groups(lang)` | the holiday groups, in display order |

The tables behind them (`CALENDARS`, `NAMED_HOLIDAYS`, `HOLIDAY_GROUPS`,
`SEASON_SYSTEM_LABELS`, `CHINESE_24_LABELS`) carry every label, for an
application that keeps its own translations.

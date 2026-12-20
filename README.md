# datation

Date expressions as archives and family histories write them — uncertain,
partial, in any of eighteen calendars, before the common era — and the sortable
bounds they resolve to.

```python
from datation.model import DateDetails
from datation.service import DateService

details = DateDetails.from_dict({
    "dates": [{"quality": "about", "granularity": "season", "season_system": "temperate_4",
               "season": "winter", "hemisphere": "north", "year": "1944/1945"}],
})
begin, end, reasons = DateService.resolve_with_reasons(details, "Europe/Brussels")
# begin, end: datation.moment.Moment, in UTC; reasons: why an expression did not resolve

groom = DateDetails.from_dict({
    "dates": [{"quality": "sure", "granularity": "relative",
               "offset": {"direction": "before", "years": 24},
               "reference": {"dates": [{"quality": "sure", "year": "1890", "month": 5, "day": 12}]}}],
})
DateService.resolve_with_reasons(groom, "UTC")  # born 13 May 1865 to 12 May 1866
```

An expression is a JSON object, `date_details`, of one or more dates bound by a
relationship (`from_to`, `between`, `either_or`, `and`). Each date carries its
certainty, its calendar, its granularity — a day, a decade, a season, a holiday,
a quarter… — and the fields that granularity reads. A date may also be counted
from another, as genealogy records give them: "aged 24 at his wedding",
"died aged 68 years 3 months 14 days". `DateService` resolves it to
the earliest and the latest instant it can denote; `datation.catalog` lists what
an entry form offers (calendars, months by year, eras, seasons, holidays).

The format and the computation of the bounds are specified in
[docs/SPECIFICATION.md](docs/SPECIFICATION.md).

## Installation

```
pip install "datation[calendars] @ git+https://github.com/olivierberten/datation@v0.1.0"
```

Without the `calendars` extra only the Gregorian calendar resolves. The extra
brings convertdate, ephem, lunar-python, uposatha and PyICU; PyICU builds
against the ICU development files (`libicu-dev` and `pkg-config` on Debian and
Ubuntu).

## Errors

A failure is a `datation.errors.DatingError` carrying a stable `code`
(`dating.season.unknown`, `dating.year.invalid`…) and its parameters, for an
application to translate; its English message is a developer hint.

## Licence

MIT.

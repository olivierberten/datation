"""Every `date_details` example in the specification means what it says.

The examples of the specification were checked by running them through the resolver. All of
them *resolved*; reading the resulting dates showed several were wrong — a
"mid-19th century" landing in the 18th, a Chinese year given in an era the code
does not use, a holiday dated in a calendar other than its own. An example that
resolves is not thereby correct, so two things are checked here: that each
example resolves, and that where the specification states the bounds an example
produces, the resolver produces those bounds.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from datation.model import DateDetails
from datation.service import DateService

SPEC = Path(__file__).resolve().parents[1] / "docs" / "SPECIFICATION.md"

#: Examples the specification itself marks as not yet representable.
_NOT_REPRESENTABLE = "*not representable today*"


def _examples() -> list[tuple[int, dict, str | None]]:
    """(line, date_details, stated begin) for every example in the document."""
    text = SPEC.read_text(encoding="utf-8")
    found = []
    for match in re.finditer(r"```json\n(.*?)\n```", text, re.S):
        try:
            data = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if not (isinstance(data, dict) and isinstance(data.get("dates"), list)):
            continue
        heading = text[text.rfind("\n**", 0, match.start()) : match.start()]
        if _NOT_REPRESENTABLE in heading:
            continue
        after = text[match.end() : match.end() + 120]
        stated = re.search(r"→ `date_begin` = (\d{4}-\d{2}-\d{2})", after)
        line = text[: match.start()].count("\n") + 1
        found.append((line, data, stated.group(1) if stated else None))
    return found


_EXAMPLES = _examples()


def test_the_document_carries_examples():
    assert len(_EXAMPLES) >= 20


@pytest.mark.parametrize(("line", "data", "stated"), _EXAMPLES, ids=[f"l{e[0]}" for e in _EXAMPLES])
def test_the_example_resolves(line, data, stated):
    errors: list = []
    begin = DateService.calculate_date_begin(DateDetails.from_dict(data), errors=errors)
    assert errors == [], f"l.{line}: {[e.code for e in errors]}"
    assert begin is not None, f"l.{line}"
    if stated:
        # The specification states bounds as wall-clock values in the
        # component's own zone; they are returned in UTC (§6). Compare in the
        # zone the example names — Europe/London kept GMT+1 through the winter
        # of 1944-45, so "21 December 00:00" there is 20 December 23:00 UTC.
        zone = data["dates"][0].get("timezone")
        local = begin.to_datetime().astimezone(ZoneInfo(zone)) if zone and begin.utc else begin
        day = f"{local.year:04d}-{local.month:02d}-{local.day:02d}"
        assert day == stated, f"l.{line}: the specification states {stated}"

"""§5 to §7 of the specification against the code they describe.

These sections had once drifted into describing a design that was never built —
a JSON configuration file, a `SeasonCalculator` stub at a path that does not
exist. Nothing fails on prose, so each claim a reader would act on is held here:
the modules named exist, the season codes are the enumeration's, the libraries
are the `calendars` extra.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from datation import seasons as season_definitions
from datation.model import SeasonSystem

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "docs" / "SPECIFICATION.md"
PYPROJECT = ROOT / "pyproject.toml"

_REGIONAL = {
    SeasonSystem.TROPICAL_2: season_definitions.TROPICAL_2,
    SeasonSystem.TROPICAL_3: season_definitions.TROPICAL_3,
    SeasonSystem.INDIAN_6: season_definitions.INDIAN_6,
    SeasonSystem.KAKADU_6: season_definitions.KAKADU_6,
    SeasonSystem.SAMI_8: season_definitions.SAMI_8,
    SeasonSystem.OJIBWE_6: season_definitions.OJIBWE_6,
}


def _section(start: str, end: str) -> str:
    text = SPEC.read_text(encoding="utf-8")
    begin = text.index(start)
    return text[begin : text.index(end, begin)]


def test_every_module_named_exists():
    modules = set(re.findall(r"`datation\.(\w+)`", SPEC.read_text(encoding="utf-8")))
    assert modules, "the document names no module — the pattern no longer matches"
    source = ROOT / "src" / "datation"
    assert sorted(m for m in modules if not (source / f"{m}.py").is_file()) == []


def test_every_season_system_and_code_is_listed():
    """Both directions for the codes: a stored season code the section omits is
    as misleading as one it invents."""
    section = _section("## 5. ", "## 6. ")
    assert [s.value for s in SeasonSystem if f"**{s.value}**" not in section] == []
    listed = set(re.findall(r"[\w\u0100-\u017f]+", section))
    expected = {code for ranges in _REGIONAL.values() for code in ranges}
    expected |= set(season_definitions.CHINESE_24_ORDER)
    assert sorted(expected - listed) == []


def test_libraries_are_the_calendars_extra():
    extra = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["optional-dependencies"]["calendars"]
    packages = {re.split(r"[<>=\[ ]", dep, maxsplit=1)[0].lower() for dep in extra}
    section = _section("**Libraries used:**", "## 7. ")
    named = {m.lower() for m in re.findall(r"^- `([\w-]+)`", section, flags=re.MULTILINE)}
    assert named == packages

"""Lightweight OpenStreetMap ``opening_hours`` syntax check (plan 7.1).

Full OSM opening_hours is a large grammar
(https://wiki.openstreetmap.org/wiki/Key:opening_hours). We accept the
subset labs actually use and reject anything else, so an unparseable
string is flagged rather than silently accepted:

    rule (; rule)*
    rule  := selector? times
    selector := day_selector (',' day_selector)*   e.g. Mo-Fr, Sa, PH
    times := 'off' | 'closed' | timeslot (',' timeslot)*
    timeslot := HH:MM-HH:MM (may cross midnight, e.g. 22:00-02:00)
"""

from __future__ import annotations

import re

_DAYS = {"mo", "tu", "we", "th", "fr", "sa", "su"}
_MONTHLY_CONSTANTS = {"ph", "sh", "easter"}
_SLOT = re.compile(r"^(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})$")


def _valid_time(hour: int, minute: int) -> bool:
    # OSM allows times past midnight, e.g. 22:00-02:00.
    return 0 <= hour <= 47 and 0 <= minute <= 59


def _parse_day_selector(token: str) -> bool:
    for part in token.split(","):
        part = part.strip().lower()
        if not part:
            return False
        if part in _MONTHLY_CONSTANTS or part == "week":
            continue
        if "-" in part:
            start, _, end = part.partition("-")
            if start.lower() not in _DAYS or end.lower() not in _DAYS:
                return False
        elif part not in _DAYS:
            return False
    return True


def _parse_times(token: str) -> bool:
    if token in {"off", "closed"}:
        return True
    for slot in token.split(","):
        slot = slot.strip()
        if not slot:
            return False
        match = _SLOT.match(slot)
        if not match:
            return False
        h1, m1, h2, m2 = (int(g) for g in match.groups())
        if not (_valid_time(h1, m1) and _valid_time(h2, m2)):
            return False
    return True


def _looks_like_day_selector(token: str) -> bool:
    first = token.split(",")[0].partition("-")[0].strip().lower()
    return first in _DAYS


def is_valid_opening_hours(value: str) -> bool:
    """True when ``value`` parses under the supported subset."""
    value = value.strip()
    if not value:
        return False
    if value == "24/7":
        return True
    for rule in value.split(";"):
        tokens = rule.split()
        if not tokens:
            return False
        if _looks_like_day_selector(tokens[0]) or tokens[0].lower() in _MONTHLY_CONSTANTS:
            selector, times = tokens[0], " ".join(tokens[1:])
        else:
            selector, times = "Mo-Su", " ".join(tokens)
        if not _parse_day_selector(selector):
            return False
        if not times or not _parse_times(times):
            return False
    return True

"""Strict course/fee associations for dated selectable-day and overnight schedules."""
from datetime import date
import re

from . import guides, identity

_TABLE = re.compile(r"대회\s*종목\s*(?:&|및)\s*참가비\s+(.{3,240}?)\s+출발\s*시간\s+(.{4,220}?)(?=\s*[*※]|\s+시상|$)", re.I)
_PRICE = re.compile(r"(\d+(?:\.\d+)?\s*km?)\s*[-:]?\s*(\d{1,3}(?:,\d{3})+)\s*원?", re.I)
_TIME = r"(?:[01]\d|2[0-3]):[0-5]\d"
_CHOICE = re.compile(
    rf"대회\s*일정\s*{identity.DATE.pattern}일?\s*(?:\([^)]+\))?\s*{identity.DATE.pattern}일?\s*(?:\([^)]+\))?"
    r"\s*동일\s*종목.{0,60}?날짜를\s*선택"
)
_WAVE = re.compile(rf"({_TIME})\s*([A-Za-z0-9]+그룹)")
_START = re.compile(r"(\d+(?:\.\d+)?\s*km?)\s*[-:]\s*([01]?\d|2[0-3])시(?:\s*([0-5]?\d)분)?\s*출발", re.I)


def _read_all(pattern, text):
    matches = []
    rest = text.strip()
    while rest:
        found = pattern.match(rest)
        if not found:
            return []
        matches.append(found.groups())
        rest = rest[found.end():].strip()
    return matches


def observe(text, race):
    table = _TABLE.search(text)
    if not table or not identity.title_matches(text, race):
        return {}
    values = _read_all(_PRICE, table[1])
    rates = {guides.distance(k): int(v.replace(",", "")) for k, v in values}
    if not rates or len(rates) != len(values) or not all(1000 <= v <= 2_000_000 for v in rates.values()):
        return {}
    day = date.fromisoformat(race["raceDate"])
    choice = _CHOICE.search(text)
    if choice:
        try:
            first, second = [date(*map(int, group)) for group in (choice.groups()[:3], choice.groups()[3:])]
        except ValueError:
            return {}
        if day != first or second <= first or second.year != first.year:
            return {}
        waves = _read_all(_WAVE, table[2])
        repeat = re.search(r"중복\s*출전도?\s*가능", text[choice.end():choice.end()+60])
        return {"distances": [
            {"name": name, "fee": price, "selectableDays": [str(first), str(second)],
             **({"repeatEntryAllowed": True} if repeat else {}),
             **({"waves": [{"name": label, "time": time} for time, label in waves]} if waves else {})}
            for name, price in rates.items()
        ]}
    period = identity.PERIOD.search(text)
    if not period or not identity.start_in_period(text, race):
        return {}
    y, m, d, last_y, last_m, last_d = period.groups()
    try:
        start = date(int(y), int(m), int(d))
        end = date(int(last_y or y), int(last_m or m), int(last_d))
    except ValueError:
        return {}
    if day != start or (end - start).days != 1:
        return {}
    listed = _read_all(_START, table[2])
    starts = {guides.distance(key): f"{int(h):02}:{int(minute or 0):02}" for key, h, minute in listed}
    if len(listed) != len(starts) or starts.keys() != rates.keys():
        return {}
    # A shuttle line or the next day's awards must not count as a race start.
    section = text[table.end():]
    timeline = re.search(rf"{day.month}월\s*{day.day}일(.{{1,1200}}?){end.month}월\s*{end.day}일", section)
    if not timeline:
        return {}
    actual = re.findall(rf"({_TIME})\s*(\d+(?:\.\d+)?\s*km?)\s*레이스\s*출발(?!지)", timeline[1], re.I)
    if len(actual) != len(starts) or {guides.distance(k): v for v, k in actual} != starts:
        return {}
    return {"raceEndDate": str(end), "distances": [
        {"name": key, "fee": price, "startTime": starts[key]} for key, price in rates.items()
    ]}

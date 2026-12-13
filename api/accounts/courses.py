"""Curated course identity and finish metrics shared across API responses."""

import math
import re
from collections import Counter
from typing import TYPE_CHECKING, NamedTuple

from races.constants import SPORT_CODES
from races.edition_guides import public_distances

if TYPE_CHECKING:
    from accounts.models import RaceRecord
    from races.models import Race


class Course(NamedTuple):
    code: str
    label: str
    meters: float | None
    original_label: str


def _meters(distance: dict) -> float | None:
    value = distance.get('distance_meter')
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0:
        return value
    return None


def course_code_for(distance: dict) -> str:
    """Exact meter codes where tenths of a kilometer would lose information."""
    meters = _meters(distance)
    if meters:
        if meters < 1000 or meters % 100:
            return f'{meters if meters % 1 else int(meters)}M'
        km = meters / 1000
        return f'{int(km) if km.is_integer() else km}K'
    return str(distance.get('name') or '').strip()[:4].upper()


def _division_id(name: str, start: str, occurrence: int) -> str:
    # Non-cryptographic FNV-1a over UTF-8. Same course independent of display
    # order or price. Occurrence only distinguishes otherwise identical rows.
    value = 2166136261
    for byte in f'{name}\n{start}\n{occurrence}'.encode():
        value = ((value ^ byte) * 16777619) & 0xFFFFFFFF
    return f'{value:08x}'


def course_rows(distances: object) -> list[dict]:
    """Read old string lists and mixed imports without changing the stored race."""
    if not isinstance(distances, list):
        return []
    rows: list[dict] = []
    for item in distances:
        if isinstance(item, dict):
            rows.append(item)
        elif isinstance(item, str) and (name := item.strip()):
            row: dict = {'name': name}
            # Only infer an unambiguous measurement, never a wave number or time.
            match = re.fullmatch(r'([0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?)\s*(km|k|m)', name, re.I)
            if match:
                value = float(match[1].replace(',', ''))
                meters = value if match[2].lower() == 'm' else value * 1000
                if math.isfinite(meters) and 0 < meters <= 1_000_000_000:
                    row['distance_meter'] = round(meters, 6)
            rows.append(row)
    return rows


def courses(race: Race) -> list[Course]:
    rows = [(course_code_for(d), d) for d in course_rows(public_distances(race))]
    counts = Counter(code for code, _ in rows)
    occurrences: Counter[tuple[str, str, str]] = Counter()
    options = []
    for code, distance in rows:
        if not code:
            continue
        name = str(distance.get('name') or code).strip() or code
        label = name
        if counts[code] > 1 or len(code) > 20:
            start = str(distance.get('start_time') or '').strip()
            key = (code, name, start)
            occurrences[key] += 1
            code = f'{code[:11]}@{_division_id(name, start, occurrences[key])}'
            if start:
                label += f' ({start} 출발)'
            if occurrences[key] > 1:
                label += f' ({occurrences[key]})'
        options.append(Course(code, label, _meters(distance), name))
    if not options and race.sport in SPORT_CODES:
        options.append(Course(SPORT_CODES[race.sport], race.sport_label, None, race.sport_label))
    return options


def race_course_options(race: Race) -> list[tuple[str, str]]:
    return [(option.code, option.label) for option in courses(race)]


def normalize_course_code(race: Race, code: str) -> str:
    """Only translate an older tenths-of-a-km code when its meaning is unique."""
    options = courses(race)
    if any(course.code == code for course in options):
        return code
    matches = [course.code for course in options
               if course.meters and f'{course.meters / 1000:.1f}K' == code]
    return matches[0] if len(matches) == 1 else code


def recorded_course(race: Race, record: RaceRecord) -> Course | None:
    """A rounded legacy code may refer to several divisions. Never guess one."""
    options = courses(race)
    exact = [c for c in options if c.code == record.course_code]
    if len(exact) == 1:
        return exact[0]
    matching = [c for c in options if record.distance in (c.label, c.original_label)]
    if len(matching) == 1:
        return matching[0]
    if not record.distance:
        legacy = normalize_course_code(race, record.course_code)
        return next((c for c in options if c.code == legacy), None)
    return None


def needs_course_confirmation(race: Race, record: RaceRecord) -> bool:
    """Old JS and Python clients disagreed at 50 m ties. Only the owner knows
    which course was intended, even if the database has the wrong course label.
    """
    code = record.course_code
    if not code:
        return False
    options = courses(race)
    if len(options) < 2 or any(c.code == code for c in options):
        return False
    if code == SPORT_CODES.get(race.sport):
        return True
    if not re.fullmatch(r'[0-9]+\.[0-9]K', code):
        return False
    rounded = round(float(code[:-1]) * 1000)
    return sum(1 for c in options if c.meters and abs(c.meters - rounded) <= 50) > 1


def finish_metric(race: Race, record: RaceRecord) -> str:
    course = recorded_course(race, record)
    if not course or not course.meters or not record.duration_seconds:
        return ''
    meters = course.meters
    if race.sport == 'cycling':
        return f'{meters * 3.6 / record.duration_seconds:.1f} km/h'
    if race.sport not in ('running', 'trail_running', 'swimming'):
        return ''
    unit, label = (100, '100m') if race.sport == 'swimming' else (1000, 'km')
    minutes, seconds = divmod(round(record.duration_seconds * unit / meters), 60)
    return f'{minutes}′{seconds:02d}″/{label}'

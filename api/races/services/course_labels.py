"""Compare a bare listing distance with a more descriptive organizer label."""
import re
from typing import Any

from .enrichment import course_key


DISTANCE = re.compile(r'(?<![\d.])(\d+(?:\.\d+)?)\s*(km?|m)\b', re.I)
START = re.compile(r'(오전|오후)?\s*(\d{1,2})(?:시(?:\s*(\d{1,2})분)?|:([0-5]\d))\s*출발')


def matches_label(stored: str, observed: str) -> bool:
    key = course_key(observed)
    if course_key(stored) == key:
        return True
    if not DISTANCE.fullmatch(key):
        return False
    lengths = DISTANCE.findall(stored)
    return len(lengths) == 1 and course_key(''.join(lengths[0])) == key


def departure(row: dict[str, Any]) -> str | None:
    if row.get('start_time'):
        return str(row['start_time'])
    match = START.search(row['name'])
    if not match:
        return None
    hour = int(match[2])
    if match[1]:
        hour = hour % 12 + (12 if match[1] == '오후' else 0)
    return f'{hour:02d}:{int(match[3] or match[4] or 0):02d}'

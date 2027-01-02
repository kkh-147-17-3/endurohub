"""Introductions written from organizers' own pages, each for one reviewed edition."""

import json
from pathlib import Path
from typing import TypedDict

from .models import Race
from .publication import has_public_schedule


class Introduction(TypedDict):
    text: str
    sources: list[str]


_REVIEWED = {row['id']: row for row in json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))}


def introduction(race: Race) -> Introduction | None:
    # A schedule correction or a repurposed listing needs another editorial check.
    row = _REVIEWED.get(race.pk)
    if (not row or (row['title'], row['raceDate'], row['sport']) != (race.title, race.race_date.isoformat(), race.sport)
            or race.is_cancelled or not has_public_schedule(race)):
        return None
    return {'text': row['text'], 'sources': row['sources']}

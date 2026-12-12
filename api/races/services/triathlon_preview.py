"""Compare association results with races and retained source aliases using reads only."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from difflib import SequenceMatcher
import re
from unicodedata import normalize
from urllib.parse import parse_qs, urlsplit

from django.db.models import Q

from races.models import Race, RaceAlias
from races.services.triathlon_source import TriathlonEvent


_TITLE_STATUS = re.compile(r'\s*\(\s*(?:접수\s*)?마감\s*\)$')
_EDITION_AND_DIVISION = re.compile(
    r'\d+(?:[.,]\d+)?|(?<![a-z])[ivx]+(?![a-z])|[월화수목금토일]요일|'
    r'듀애슬론|아쿠아슬론|스프린트|스탠다드|표준거리|동호인부|엘리트'
)


@dataclass(frozen=True)
class RaceMatch:
    id: int
    slug: str
    title: str
    race_date: date
    sport: str


@dataclass(frozen=True)
class FieldChange:
    old: str | date | None
    new: str | date | None


@dataclass(frozen=True)
class PreviewEntry:
    event: TriathlonEvent
    matches: list[RaceMatch]
    changes: dict[str, FieldChange]


def _identity_from_url(url: str | None) -> str | None:
    if not url:
        return None
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme not in ('http', 'https')
            or parsed.hostname not in {'triathlon.or.kr', 'www.triathlon.or.kr', 'forms.triathlon.or.kr'}
            or not parsed.path.startswith('/events/tour/')
        ):
            return None
    except ValueError:
        return None
    identifiers = parse_qs(parsed.query).get('tourcd', [])
    if len(identifiers) == 1 and identifiers[0].isascii() and identifiers[0].isdigit():
        return identifiers[0]
    return None


def _match_title(title: str) -> tuple[str, list[str]]:
    folded = normalize('NFKC', title).casefold().strip()
    cleaned = _TITLE_STATUS.sub('', folded).rstrip().removesuffix('대회').rstrip()
    return ''.join(char for char in cleaned if char.isalnum()), _EDITION_AND_DIVISION.findall(cleaned)


def _similar_titles(first: str, second: str) -> bool:
    first_key, first_identifiers = _match_title(first)
    second_key, second_identifiers = _match_title(second)
    if not first_key or not second_key or first_identifiers != second_identifiers:
        return False
    if first_key == second_key:
        return True
    # Require more evidence for a typo match than an exact match after cleaning.
    return (
        min(len(first_key), len(second_key)) >= 12
        and SequenceMatcher(None, first_key, second_key, autojunk=False).ratio() >= 0.93
    )


def _changes(race: Race, event: TriathlonEvent) -> dict[str, FieldChange]:
    fields = ('title', 'race_date', 'race_end_date', 'location', 'registration_start', 'registration_end')
    changes: dict[str, FieldChange] = {}
    for field in fields:
        old, new = getattr(race, field), getattr(event, field)
        if new is None and field in ('registration_start', 'registration_end'):
            continue  # A missing public registration date is not a proposed deletion.
        if field == 'race_end_date' and old == race.race_date:
            old = None  # The DB can also represent a single-day event with equal dates.
        if isinstance(old, str) and isinstance(new, str) and old.split() == new.split():
            continue
        if old != new:
            changes[field] = FieldChange(old=old, new=new)
    return changes


def compare_events(events: list[TriathlonEvent]) -> dict[str, list[PreviewEntry]]:
    buckets: dict[str, list[PreviewEntry]] = {'new': [], 'changes': [], 'duplicates': [], 'unchanged': []}
    if not events:
        return buckets

    identifiers = {event.external_id for event in events}
    earliest_day = min(event.race_date for event in events)
    latest_day = max(event.race_end_date or event.race_date for event in events)
    linked_races: dict[str, set[int]] = defaultdict(set)
    alias_ids: set[int] = set()
    aliases = RaceAlias.objects.filter(source_url__icontains='triathlon.or.kr')
    for race_id, source_url in aliases.values_list('race_id', 'source_url').iterator():
        identifier = _identity_from_url(source_url)
        if identifier is not None and identifier in identifiers:
            linked_races[identifier].add(race_id)
            alias_ids.add(race_id)

    races_for_title_match: list[Race] = []
    races_by_id: dict[int, Race] = {}
    conflicting_race_ids: set[int] = set()
    races = Race.objects.filter(
        Q(pk__in=alias_ids)
        | Q(source_url__icontains='triathlon.or.kr')
        | Q(official_url__icontains='triathlon.or.kr')
        | Q(sport='triathlon', race_date__range=(earliest_day, latest_day))
    ).only(
        'slug', 'sport', 'title', 'race_date', 'race_end_date', 'location', 'source_url',
        'official_url', 'registration_start', 'registration_end',
    )
    for race in races.iterator():
        source_id = _identity_from_url(race.source_url)
        official_id = _identity_from_url(race.official_url)
        if source_id and official_id and source_id != official_id:
            conflicting_race_ids.add(race.pk)
        for identifier in (source_id, official_id):
            if identifier is not None and identifier in identifiers:
                linked_races[identifier].add(race.pk)
        if race.sport == 'triathlon':
            races_for_title_match.append(race)
        races_by_id[race.pk] = race

    identity_counts = Counter(race_id for ids in linked_races.values() for race_id in ids)
    conflicting_race_ids.update(race_id for race_id, count in identity_counts.items() if count > 1)

    for event in sorted(events, key=lambda item: (item.race_date, item.title, item.external_id)):
        exact_ids = linked_races[event.external_id]
        end_day = event.race_end_date or event.race_date
        title_ids = {
            race.pk for race in races_for_title_match
            if event.race_date <= race.race_date <= end_day and _similar_titles(event.title, race.title)
        }
        candidate_ids = exact_ids | title_ids
        found = [races_by_id[race_id] for race_id in sorted(candidate_ids)]
        matches = [RaceMatch(race.pk, race.slug, race.title, race.race_date, race.sport) for race in found]
        changes: dict[str, FieldChange] = {}
        if not found:
            bucket = 'new'
        elif (len(found) == 1 and exact_ids and found[0].sport == 'triathlon'
              and found[0].pk not in conflicting_race_ids):
            changes = _changes(found[0], event)
            bucket = 'changes' if changes else 'unchanged'
        else:
            bucket = 'duplicates'
        buckets[bucket].append(PreviewEntry(event, matches, changes))
    return buckets

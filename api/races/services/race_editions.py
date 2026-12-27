"""The next edition, bookable alternatives and past races for race detail pages."""

import math
import re
import unicodedata
from datetime import date, timedelta
from heapq import nsmallest
from urllib.parse import urlsplit

from django.db.models import Q
from django.utils import timezone

from ..constants import REGIONS, SCHEDULE_FIELDS, SCHEDULE_REVIEW_FIELDS, SPORT_LABELS
from ..models import Race, RacePendingChange
from ..publication import has_public_schedule, preferred_slug, public_races
from .recommendations import eligible_races, public_link

_EDITION = re.compile(r'(?:제\s*)?(?<!\d)(\d{1,3})\s*(회|차)|(?<!\d)(\d{1,3})(?:st|nd|rd|th)\b')
# Only use a wider administrative area for cities and their surrounding provinces.
_AREAS = (
    ('서울', '경기', '인천'), ('대전', '세종', '충남'), ('대구', '경북'),
    ('부산', '울산', '경남'), ('광주', '전남'),
)
_RADIUS_KM = 80
_PAST_WINDOW = timedelta(days=45)


def _series(race: Race) -> tuple[str, int | None]:
    text = unicodedata.normalize('NFKC', race.title).casefold()
    # Strip the edition year only. Keep course lengths, seasons and town names.
    text = re.sub(rf'(?<!\d){race.race_date.year}(?!\d|\s*k?m\b)년?', '', text)
    number = _EDITION.search(text) or _EDITION.search((race.edition or '').casefold())
    ordinal = int(number[1] or number[3]) if number else None
    return re.sub(r'[\W_]', '', _EDITION.sub('', text)).removesuffix('대회'), ordinal


def _official_host(race: Race) -> str:
    try:
        link = urlsplit(race.official_url or '')
        if link.scheme in ('http', 'https') and link.hostname:
            return link.hostname.removeprefix('www.')
    except ValueError:
        pass
    return ''


def edition_alert_eligible(race: Race) -> bool:
    return (
        race.computed_status == 'finished' and not race.schedule_under_review
        and not preferred_slug(race)
        and not race.pending_changes.filter(status='pending', field_name__in=SCHEDULE_FIELDS).exists()
    )


def next_edition(race: Race) -> Race | None:
    name, number = _series(race)
    if race.region not in REGIONS or len(name) < 3 or name in ('마라톤', '전국마라톤', '하프마라톤', '트레일러닝', '철인3종'):
        return None
    host = _official_host(race)
    if len(name) == 3 and not host:
        return None
    # Short names need both a matching region and an official host. A long,
    # distinctive name may lack a region on the new edition, never contradict it.
    regions = [race.region]
    if host and len(name) >= 7:
        regions.append('기타')
    # Match before any popularity cutoff. Defer heavy fields for non-matches.
    rows = eligible_races(include_closed=True).filter(
        sport=race.sport, region__in=regions, race_date__gt=race.race_end_date or race.race_date,
        race_date__gte=timezone.localdate(),
    ).only('title', 'slug', 'race_date', 'edition', 'region', 'official_url').order_by('race_date', 'pk')
    matches: list[Race] = []
    for other in rows:
        if matches and other.race_date.year > matches[0].race_date.year:
            break
        stem, ordinal = _series(other)
        if stem != name or not public_link(other.title, other.slug):
            continue
        if (len(name) == 3 or race.region != other.region) and _official_host(other) != host:
            continue
        if number is not None and ordinal is not None:
            if ordinal <= number:
                continue
        elif other.race_date.year == race.race_date.year:
            continue
        matches.append(other)
    # Two events with the same normalized title in one year may be separate legs.
    if len(matches) > 1 and number is not None:
        matches = [r for r in matches if _series(r)[1] == number + 1]
    if len(matches) != 1:
        return None
    return Race.objects.filter(pk=matches[0].pk).first()


def _coordinates(race: Race) -> tuple[float, float] | None:
    if race.latitude is None or race.longitude is None:
        return None
    lat, lon = float(race.latitude), float(race.longitude)
    if not (32 <= lat <= 39 and 124 <= lon <= 132):
        return None
    return math.radians(lat), math.radians(lon)


def _proximity(source: Race, other: Race) -> float | None:
    a, b = _coordinates(source), _coordinates(other)
    if a and b:
        h = math.sin((a[0] - b[0]) / 2)**2 + math.cos(a[0]) * math.cos(b[0]) * math.sin((a[1] - b[1]) / 2)**2
        km = 12742 * math.asin(math.sqrt(h))
        return km if km <= _RADIUS_KM else None
    if source.region not in REGIONS:
        return None
    # Known distances rank ahead of coarser region-only matches.
    if source.region == other.region:
        return _RADIUS_KM + 1
    if any(source.region in group and other.region in group for group in _AREAS):
        return _RADIUS_KM + 2
    return None


def _courses(race: Race) -> set[float]:
    courses: set[float] = set()
    for course in race.distances if isinstance(race.distances, list) else []:
        km = Race.course_km(course)
        if km and 0 < km < math.inf:
            courses.add(km)
        elif race.sport == 'running':
            name = str(course.get('name') if isinstance(course, dict) else course).casefold()
            if '하프' in name or 'half' in name:
                courses.add(21.0975)
            elif '풀' in name or 'full' in name:
                courses.add(42.195)
    if not courses and race.sport == 'running' and '하프' in race.title:
        courses.add(21.0975)
    return courses


def _formats(race: Race) -> set[str]:
    if race.sport not in ('cycling', 'triathlon'):
        return set()
    names = [race.title, *Race.distance_names(race.distances or [])]
    return {kind for name in names if (kind := Race.detect_distance_category([name], race.sport))}


def _nearby(source: Race, original: Race) -> list[Race]:
    today = timezone.localdate()
    rows = eligible_races().filter(
        Q(status='registration_open') |
        Q(registration_start__lte=today, registration_end__gte=today),
        sport=source.sport, race_date__gte=today,
    ).exclude(pk__in=[source.pk, original.pk]).only(
        'title', 'slug', 'race_date', 'distances', 'sport', 'region', 'latitude', 'longitude', 'registration_end',
    )
    # A new edition can be announced before its course list or map is published.
    courses = _courses(source) or _courses(original)
    formats = _formats(source) or _formats(original)
    venue = source
    if not _coordinates(source) and (not source.location.strip() or source.location == original.location):
        venue = original
    scored = []
    for other in rows:
        proximity = _proximity(venue, other)
        if proximity is None or not public_link(other.title, other.slug):
            continue
        if formats and not formats.intersection(_formats(other)):
            continue
        options = _courses(other)
        common = {km for km in courses if any(math.isclose(km, value, rel_tol=0.1) for value in options)}
        if courses and not common:
            continue
        # A half marathon with a 5K side event should favor another half over a 5K.
        key = (
            -max(common, default=0), proximity, -len(common),
            abs((other.race_date - source.race_date).days), other.registration_end or date.max, other.pk,
        )
        scored.append((key, other.pk))
    ids = [pk for _, pk in nsmallest(3, scored)]
    winners = Race.objects.in_bulk(ids)
    return [winners[pk] for pk in ids if pk in winners]


def race_options(race: Race) -> tuple[Race | None, list[Race]]:
    if race.schedule_under_review:
        return None, []
    edition = next_edition(race)
    target = edition or race
    if target.computed_status in ('registration_closed', 'finished', 'cancelled'):
        return edition, _nearby(target, race)
    return edition, []


def past_races(race: Race) -> list[Race]:
    """Closest start dates in the same province and sport, independent of entry recommendations."""
    if race.region not in REGIONS or race.sport not in SPORT_LABELS:
        return []
    if race.event_review or race.registration_review or race.computed_status != 'finished':
        return []
    rows = public_races().by_status('finished').filter(
        sport=race.sport, region=race.region,
        race_date__range=(race.race_date - _PAST_WINDOW, race.race_date + _PAST_WINDOW),
    ).exclude(organizer_review__has_any_keys=SCHEDULE_REVIEW_FIELDS).exclude(
        pk__in=RacePendingChange.objects.filter(status='pending', field_name__in=SCHEDULE_FIELDS).values('race_id'),
    ).only(
        'slug', 'title', 'race_date', 'race_end_date', 'registration_start', 'registration_end',
        'schedule_under_review', 'organizer_review',
    ).order_by()
    # Include the source in the same query so both ends must pass the same publication checks.
    eligible = {other.pk: other for other in rows if has_public_schedule(other)}
    if eligible.pop(race.pk, None) is None:
        return []
    return nsmallest(4, eligible.values(), key=lambda other: (
        abs(other.race_date - race.race_date), other.race_date, other.pk,
    ))

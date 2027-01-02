"""The next edition, bookable alternatives and past races for race detail pages."""

import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, timedelta
from heapq import nsmallest
from typing import NamedTuple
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
# Later editions under a different title, by race ID. Organizer, venue and official
# site were compared on 2027-01-02. next_edition() does not read this list, because
# it would also send next-edition alerts to members.
_RENAMED = {
    4: 714,    # 전마협 새해 맞이 마라톤
    8: 713,    # 제천 의림지 삼한초록길 알몸마라톤
    9: 717,    # 스노우 트레일 (태백)
    16: 712,   # 네버스탑 팀 마라톤
    22: 725,   # 전마협 청주 무심천 투데이 마라톤 (토)
    28: 728,   # 전마협 청주 무심천 투데이 마라톤 (일)
    36: 809,   # 3·1절 기념 마라톤
    53: 750,   # 서울마라톤
    65: 774,   # 금강울트라마라톤
    67: 752,   # 태화강 마라톤
    76: 757,   # 장수트레일레이스 Spring
    109: 770,  # 통일기원 포항 마라톤
    141: 783,  # 이순신 트레일런
    149: 818,  # 공룡나라 그란폰도
    170: 782,  # 장수트레일레이스 Fall
    172: 832,  # 홍성마라톤
    203: 813,  # 국립창원대 MBC경남 벚꽃마라톤
    208: 743,  # 산불조심 남산 우정마라톤
    391: 833,  # 한강 브릿지런 (2026년 6월)
    621: 833,  # 한강 브릿지런 (2026년 11월)
    792: 719,  # 동계 훈련 마라톤
}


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


def last_day(race: Race) -> date:
    return race.race_end_date or race.race_date


class _Series(NamedTuple):
    name: str
    number: int | None
    host: str
    regions: tuple[str, ...]


def _identify(race: Race) -> _Series | None:
    """Return nothing when the title is too generic to recognize another edition."""
    name, number = _series(race)
    if race.region not in REGIONS or len(name) < 3 or name in ('마라톤', '전국마라톤', '하프마라톤', '트레일러닝', '철인3종'):
        return None
    host = _official_host(race)
    if len(name) == 3 and not host:
        return None
    # Short names need both a matching region and an official host. A long,
    # distinctive name may lack a region on the new edition, never contradict it.
    regions = (race.region, '기타') if host and len(name) >= 7 else (race.region,)
    return _Series(name, number, host, regions)


def _later_edition(race: Race, series: _Series, other: Race) -> bool:
    name, number = _series(other)
    if (name != series.name or other.sport != race.sport or other.region not in series.regions
            or other.race_date <= last_day(race)):
        return False
    if (len(name) == 3 or race.region != other.region) and _official_host(other) != series.host:
        return False
    if series.number is not None and number is not None:
        return number > series.number
    return other.race_date.year != race.race_date.year


def edition_alert_eligible(race: Race) -> bool:
    return (
        race.computed_status == 'finished' and not race.schedule_under_review
        and not preferred_slug(race)
        and not race.pending_changes.filter(status='pending', field_name__in=SCHEDULE_FIELDS).exists()
    )


def next_edition(race: Race) -> Race | None:
    series = _identify(race)
    if not series:
        return None
    # Match before any popularity cutoff. Defer heavy fields for non-matches.
    rows = eligible_races(include_closed=True).filter(
        sport=race.sport, region__in=series.regions, race_date__gt=last_day(race),
        race_date__gte=timezone.localdate(),
    ).only('title', 'slug', 'sport', 'race_date', 'edition', 'region', 'official_url').order_by('race_date', 'pk')
    matches: list[Race] = []
    for other in rows:
        if matches and other.race_date.year > matches[0].race_date.year:
            break
        if public_link(other.title, other.slug) and _later_edition(race, series, other):
            matches.append(other)
    # Two events with the same normalized title in one year may be separate legs.
    if len(matches) > 1 and series.number is not None:
        matches = [r for r in matches if _series(r)[1] == series.number + 1]
    if len(matches) != 1:
        return None
    return Race.objects.filter(pk=matches[0].pk).first()


def superseded(races: Sequence[Race]) -> set[int]:
    """IDs of races with a newer public edition, including editions that have finished since."""
    if not races:
        return set()
    known = {race.pk: series for race in races if (series := _identify(race))}
    rows = Race.objects.filter(
        Q(sport__in={race.sport for race in races}, region__in={r for series in known.values() for r in series.regions})
        | Q(pk__in=[_RENAMED[race.pk] for race in races if race.pk in _RENAMED]),
        race_date__gt=min(map(last_day, races)),
    ).only(
        'title', 'slug', 'description', 'status', 'sport', 'region', 'edition', 'official_url',
        'race_date', 'race_end_date', 'registration_start', 'registration_end',
        'schedule_under_review', 'organizer_review',
    )
    by_id = {other.pk: other for other in rows}
    by_name: dict[str, list[Race]] = defaultdict(list)
    for other in by_id.values():
        by_name[_series(other)[0]].append(other)

    found = set()
    for race in races:
        later = [by_id[pk] for pk in (_RENAMED.get(race.pk),) if pk in by_id and by_id[pk].race_date > last_day(race)]
        if series := known.get(race.pk):
            later += [other for other in by_name[series.name] if _later_edition(race, series, other)]
        if any(has_public_schedule(other) and not other.is_cancelled and not preferred_slug(other) for other in later):
            found.add(race.pk)
    return found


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

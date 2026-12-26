"""Reviewed public listings. Personal records and write actions keep their own race IDs."""

import re
from dataclasses import dataclass
from datetime import date
from html import unescape
from typing import Any

from bs4 import BeautifulSoup
from django.core.exceptions import ValidationError
from django.db.models import Exists, F, Q
from django.db.models.functions import Coalesce

from .models import Race, RaceQuerySet, missing_race_text, schedule_errors
from .status import cancellation_query


@dataclass(frozen=True)
class EditionPair:
    day: date
    sport: str
    region: str
    secondary: str
    preferred: str
    official: str

    def target(self) -> RaceQuerySet:
        # If a source changes, a race disappears, or its dates become suspect,
        # fall back to independent pages instead of publishing a dead canonical.
        return Race.objects.filter(
            slug=self.preferred, race_date=self.day, sport=self.sport, region=self.region,
            official_url=self.official, schedule_under_review=False,
        ).alias(last_day=Coalesce('race_end_date', 'race_date')).exclude(
            Q(title__in=['', '0', '.', '...', '…']) | Q(race_end_date__lt=self.day)
            | Q(registration_start__gt=F('registration_end'))
            | Q(registration_start__gt=F('last_day')) | Q(registration_end__gt=F('last_day'))
            | cancellation_query()
        )


# Same edition, organizer, venue and registration dates checked 2026-12-13.
# Do not infer duplicates from a shared event calendar or normalized name alone.
WINTER = EditionPair(
    date(2027, 1, 30), 'trail_running', '강원', '대관령시리즈-겨울편-트레일런트레킹',
    '2027-대관령-시리즈-겨울편-in-하늘목장-트레일런트레킹', 'https://daegwallyeongrun.com/ko/races/go-winter',
)
PAIRS = (
    WINTER,
    EditionPair(date(2026, 10, 3), 'trail_running', '충남', '제-2회-아산이순신-트레일',
                '제2회-아산이순신-트레일', 'http://isunshintrail.com'),
    EditionPair(date(2026, 4, 11), 'running', '서울', '제15회-행복한가게마라톤',
                '소외계층돕기-제15회-행복한가게-마라톤', 'http://www.kksports.kr/'),
)


def public_races() -> RaceQuerySet:
    rows = Race.objects.all()
    for pair in PAIRS:
        rows = rows.exclude(
            Exists(pair.target()), slug=pair.secondary, race_date=pair.day,
            sport=pair.sport, region=pair.region,
        )
    return rows


def has_public_schedule(race: Race) -> bool:
    # A disputed schedule is still visible to members and remains editable.
    # Do not advertise that event or create an archive from it until reviewed.
    if race.schedule_under_review or missing_race_text(race.title) or not race.slug.strip():
        return False
    # Legacy imports may predate validation in Race.save().
    try:
        Race.validate_public_slug(race.slug)
    except ValidationError:
        return False

    # On-site registration and signups during multi-day events are valid.
    return not schedule_errors(race.race_date, race.race_end_date, race.registration_start, race.registration_end)


def preferred_slug(race: Race) -> str | None:
    for pair in PAIRS:
        if (race.slug == pair.secondary and race.race_date == pair.day
                and race.sport == pair.sport and race.region == pair.region and pair.target().exists()):
            return pair.preferred
    return None


# Some legacy feeds stripped <style> tags but retained a whole, flattened stylesheet.
_STYLE = re.compile(
    r"""(?:@import\s+url\([^)]*\)\s*;\s*)?(?:/\*[^*]*\*/\s*)?\bbody\s*\{\s*font-family\s*:""",
    re.I,
)
_TAG = re.compile(r'<(?:/?[a-z][^>]*|!--.*?--)>', re.I | re.S)


def public_description(raw: str) -> str:
    if _TAG.search(raw):
        soup = BeautifulSoup(raw, 'html.parser')
        for element in soup.select('script, style, template, noscript, head'):
            element.decompose()
        for element in soup.select('br, p, li, div'):
            element.insert_after('\n')
        text = soup.get_text()
    else:
        text = unescape(raw)
    start = _STYLE.search(text)
    if start:
        end = text.rfind('}')
        text = text[:start.start()].rstrip() + ('\n' + text[end + 1:].lstrip() if end > start.end() else '')
    return text.strip()


# Published start waves and fees from WINTER.official, checked 2026-12-13.
# These labels describe the organizer's advertised courses, not new record IDs.
_WINTER_WAVES = (
    ('스노우트레일런 11K', '11:00', 80000),
    ('스노우트레일런 5K', '11:00', 50000),
    ('트레킹 10.7km', '11:15', 30000),
    ('키즈런 600m', '09:30', 30000),
    ('키즈런 1.2km', '09:30', 30000),
)


def public_course_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ignore empty imported labels without changing record codes or distinct divisions."""
    def label(row: dict[str, Any]) -> str:
        return ''.join(str(row.get('name') or '').lower().split())

    plain: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if re.fullmatch(r'\d+(?:\.\d+)?km?', name := label(row)):
            plain.setdefault(name, []).append(row)
    priced = any(row.get('fee') for group in plain.values() for row in group)

    visible = []
    for row in rows:
        fields = {k for k, value in row.items() if value is not None}
        name = label(row)
        if name == '추후안내' and fields == {'name'} and priced:
            continue
        if name.endswith('코스') and fields <= {'name', 'distance_meter'}:
            key = name.removesuffix('코스')
            originals = plain.get(key, [])
            if len(originals) == 1:
                meters = float(key.rstrip('km')) * 1000
                if all(item.get('distance_meter') in (None, meters) for item in (row, originals[0])):
                    continue
        visible.append(dict(row))
    return visible


def review_public_copy(data: dict[str, Any]) -> None:
    if data.get('description'):
        data['description'] = public_description(data['description']) or None
    # Only suppress the copied Seoul campaign text. Retain any corrected summary.
    if (data.get('slug') == '2026-평창-대관령-알몸-마라톤'
            and (data.get('ai_summary') or '').startswith('봄철 산불 예방 캠페인을 겸해 서울 도심')):
        data['ai_summary'] = None

    # Official schedule at WINTER.official. The importer repeated the 11K price
    # for 5K. Keep the course identifiers used by the participant record forms.
    if (data.get('slug') not in (WINTER.secondary, WINTER.preferred)
            or data.get('race_date') != WINTER.day.isoformat() or data.get('sport') != WINTER.sport):
        return
    courses = data.get('distances') or []
    # Stop substituting once either imported course list has been revised.
    original = (
        [('스노우트레일런 11K', 80000), ('스노우트레일런 5K', 80000)] if data['slug'] == WINTER.preferred
        else [('10km', None), ('5km', 80000), ('600m', None), ('1.2km', None)]
    )
    if [(d.get('name'), d.get('fee')) for d in courses] != original:
        return
    if 'address' in data and not data['address']:
        data['address'] = '강원특별자치도 평창군 대관령면 꽃밭양지길 458-23'
    if data.get('official_url') == 'http://daegwallyeongrun.com/ko':
        data['official_url'] = WINTER.official
    if data.get('start_time') == '09:30:00':
        data['start_time'] = None  # Only the kids run starts at 09:30.
    data['published_courses'] = [
        {'name': name, 'start_time': start, 'fee': fee} for name, start, fee in _WINTER_WAVES
    ]
    data['distances'] = [
        {**row, 'fee': 50000} if row.get('name') in ('스노우트레일런 5K', '5km') else row
        for row in courses
    ]
    if 'entry_fee' in data:
        data['entry_fee'] = [{'distance': name, 'fee': str(fee)} for name, _, fee in _WINTER_WAVES]
    if 'description' in data and not data['description']:
        data['description'] = (
            '대관령 하늘목장에서 스노우트레일런 11K와 5K, 선자령 트레킹, 키즈런 600m와 1.2km가 열립니다. '
            '참가비는 11K 8만 원, 5K 5만 원, 트레킹과 키즈런 각각 3만 원입니다.'
        )

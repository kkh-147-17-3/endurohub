"""Apply only confirmed federation events and missing registration dates from a fresh collection."""

from collections import Counter
from datetime import date
import logging
import re

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from races.constants import REGIONS
from races.models import Race, RaceAlias
from races.services.crawl_policy import can_fill_registration, lock_official_imports
from races.services.triathlon_preview import PreviewEntry, _similar_titles, compare_events
from races.services.triathlon_source import (
    BASE_URL, LIST_PATH, PUBLIC_FIELDS, CollectionResult, TriathlonEvent,
    _AGE_BAND, _AMATEUR, _SPECTATOR_OR_EXCLUSION, _UNCONFIRMED_LOCATION, _overview_url,
)

logger = logging.getLogger(__name__)

_PROVINCES = {
    '서울특별시': '서울', '세종특별자치시': '세종', '경기도': '경기',
    '강원도': '강원', '강원특별자치도': '강원', '충청북도': '충북', '충청남도': '충남',
    '전라북도': '전북', '전북특별자치도': '전북', '전라남도': '전남',
    '경상북도': '경북', '경상남도': '경남', '제주도': '제주', '제주특별자치도': '제주',
    **{city + '광역시': city for city in ('부산', '인천', '대구', '광주', '대전', '울산')},
}


def _region(location: str) -> str:
    first = location.split()[0]
    return first if first in REGIONS else _PROVINCES.get(first, '기타')


def _confirmed(event: TriathlonEvent, today: date) -> bool:
    last = event.race_end_date or event.race_date
    start, end = event.registration_start, event.registration_end
    if (last < max(today, event.race_date) or (end and end > last) or (start and start > (end or last))
            or not event.title.strip() or not event.location.strip()
            or _UNCONFIRMED_LOCATION.search(event.location) or re.search(r'취소|연기|미정|미확정', event.title)
            or not re.fullmatch(r'[0-9]{1,20}', event.external_id)
            or event.source_url != _overview_url(event.external_id)):
        return False
    # _inspect checks the complete competition sections. Evidence may also be a course on a calendar tab.
    evidence_urls = {event.source_url, *(
        _overview_url(event.external_id, submode='contents', field=name) for name in PUBLIC_FIELDS
    )}
    calendar = re.fullmatch(re.escape(BASE_URL + LIST_PATH) + r'\?sYear=[0-9]{4}&vType=list&page=[0-9]+',
                            event.evidence_url)
    if event.evidence_url not in evidence_urls and not calendar:
        return False
    return not _SPECTATOR_OR_EXCLUSION.search(event.evidence) and (
        bool(_AMATEUR.search(event.evidence)) or
        ('일반' in event.evidence and len(set(_AGE_BAND.findall(event.evidence))) >= 2)
    )


def _create(event: TriathlonEvent) -> Race | None:
    key = f'triathlon:{event.external_id}'
    if Race.objects.filter(external_id=key).exists() or RaceAlias.objects.filter(external_id=key).exists():
        return None
    # The preview looks for race days within the federation period. Also guard the reverse overlap.
    earlier = Race.objects.filter(
        sport='triathlon', race_date__lt=event.race_date, race_end_date__gte=event.race_date,
    )
    if any(_similar_titles(event.title, title) for title in earlier.values_list('title', flat=True)):
        return None
    race = Race(
        title=event.title, sport='triathlon', slug=Race.generate_unique_slug(event.title),
        region=_region(event.location), location=event.location, race_date=event.race_date,
        race_end_date=event.race_end_date, registration_start=event.registration_start,
        registration_end=event.registration_end, source='triathlon', external_id=key,
        source_url=event.source_url, official_url=event.source_url,
    )
    race.full_clean()
    race.save()
    return race


def _fill(entry: PreviewEntry, locked: dict[int, Race]) -> Race | None:
    event = entry.event
    race = locked.get(entry.matches[0].id)
    if (not race or race.source != 'triathlon' or race.source_url != event.source_url
            or (race.external_id and race.external_id != f'triathlon:{event.external_id}')
            or set(entry.changes) - {'registration_start', 'registration_end'}):
        return None
    dates = {}
    for field, change in entry.changes.items():
        if change.old is not None or not isinstance(change.new, date):
            return None
        dates[field] = change.new
    if not dates or not can_fill_registration(race, dates):
        return None
    for field, value in dates.items():
        setattr(race, field, value)
    race.save(update_fields=[*dates, 'updated_at'])
    return race


@transaction.atomic
def import_confirmed(
    collection: CollectionResult, preview: dict[str, list[PreviewEntry]],
) -> dict[str, list[PreviewEntry]]:
    """Recompare under the shared import lock. Only persisted rows leave the review list."""
    lock_official_imports()
    targets = [entry.matches[0].id for entry in preview['changes']]
    locked = {row.pk: row for row in Race.objects.select_for_update().filter(pk__in=targets).order_by('pk')}
    buckets = compare_events(collection.events)
    imported = buckets['imported'] = []
    today = timezone.localdate()
    occurrences = Counter(event.external_id for event in collection.events)
    disputed = {issue.external_id for issue in collection.issues}
    for bucket in ('new', 'changes'):
        for entry in buckets[bucket].copy():
            event = entry.event
            if (entry not in preview[bucket] or occurrences[event.external_id] > 1 or event.external_id in disputed
                    or not _confirmed(event, today)):
                continue
            if any(other != event and other.race_date <= (event.race_end_date or event.race_date)
                   and event.race_date <= (other.race_end_date or other.race_date)
                   and _similar_titles(event.title, other.title) for other in collection.events):
                continue
            try:
                with transaction.atomic():
                    race = _create(event) if bucket == 'new' else _fill(entry, locked)
            except (DatabaseError, ValidationError):
                logger.exception('Federation auto-import failed for tourcd=%s', event.external_id)
                continue
            if race:
                logger.info('Federation auto-import %s tourcd=%s race=%s', bucket, event.external_id, race.pk)
                buckets[bucket].remove(entry)
                imported.append(entry)
    return buckets

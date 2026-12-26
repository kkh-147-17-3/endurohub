"""Field-level evidence. Writers hold the race row lock or have just inserted it."""
import hashlib
import json
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit

from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import F
from django.utils import timezone

from races.models import Race, RaceSourceConflict

TRACKED = set(Race.CRAWLER_TRACKED_FIELDS) | {
    'giveaways', 'course_images', 'course_image_uploads', 'giveaway_images', 'giveaway_image_uploads',
    'status', 'registration_phases', 'organizer_notices', 'period_race',
}

PRIORITY = {'roadrun': 1, 'official': 2, 'official_notice': 3, 'admin': 4}


def is_roadrun(url: str | None) -> bool:
    try:
        host = (urlsplit(url or '').hostname or '').rstrip('.')
    except ValueError:
        return False
    return host == 'roadrun.co.kr' or host.endswith('.roadrun.co.kr')


def owner(race: Race, field: str) -> str:
    if race.is_field_locked(field):
        return 'admin'
    record = (race.field_sources or {}).get(field)
    if record:
        return str(record['source'])
    if race.source == 'official_organizer' and getattr(race, field) not in (None, '', []):
        return 'official'
    return ''


def remember(race: Race, fields: Iterable[str], source: str, url: str | None = None, *,
             replaced_venue: bool = False) -> None:
    """A confirmation refreshes evidence without changing the public update timestamp."""
    fields = set(fields) & TRACKED
    if not fields:
        return
    sources = dict(race.field_sources or {})
    now = timezone.now()
    checked = now.isoformat()
    if source in {'official', 'official_notice'}:
        race.pending_changes.filter(field_name__in=fields, source='roadrun', status='pending').update(
            status='superseded', reviewed_by='system', reviewed_at=now, updated_at=now,
        )
    for field in fields:
        current = owner(race, field)
        # A newer guide changed the meeting point and archived its previous source.
        updated = replaced_venue and field == 'location' and source == 'official' and current == 'official_notice'
        if not updated and PRIORITY.get(current, 0) > PRIORITY[source]:
            if field in sources:
                sources[field] = {**sources[field], 'last_matched_at': checked, 'matched_by': source}
            continue
        sources[field] = {'source': source, 'url': url, 'verified_at': checked}
    if sources != (race.field_sources or {}):
        Race.objects.filter(pk=race.pk).update(field_sources=sources)
        race.field_sources = sources


def supersede_roadrun(race: Race, field: str) -> None:
    """Only call under the race lock after validating the higher-priority observation."""
    now = timezone.now()
    race.pending_changes.filter(field_name=field, source='roadrun', status='pending').update(
        status='superseded', reviewed_by='system', reviewed_at=now, updated_at=now,
    )


def conflict(race: Race, field: str, incoming: Any, source: str, url: str | None,
             review_id: int | None = None) -> None:
    values = dict(field_name=field, source=source, source_url=url or '', kept_source=owner(race, field),
                  kept_value=getattr(race, field), incoming_value=incoming, review_id=review_id)
    signature = hashlib.sha256(json.dumps(values, cls=DjangoJSONEncoder, sort_keys=True).encode()).hexdigest()
    record, created = RaceSourceConflict.objects.get_or_create(race=race, signature=signature, defaults=values)
    if not created:
        RaceSourceConflict.objects.filter(pk=record.pk).update(count=F('count') + 1, last_seen=timezone.now())


"""Preview and apply the fixed corrections from the 29-race editorial review."""
import hashlib
import json
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone

from races.models import Race, RacePendingChange
from races.services.crawl_policy import lock_official_imports
from races.services.field_sources import remember

from ._reviewed_details import REVIEW


def encode(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, cls=DjangoJSONEncoder)


def matches(race: Race, expected: dict[str, Any]) -> bool:
    return all(getattr(race, field) == old for field, old in expected.items())


def history_value(value: Any) -> str | None:
    if value is None:
        return None
    return encode(value) if isinstance(value, (dict, list)) else str(value)


class Command(BaseCommand):
    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--expected-preview')

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> str:
        lock_official_imports()
        updates: dict[int, Any] = {}
        held: dict[int, str] = {}
        races = Race.objects.select_for_update().filter(pk__in=REVIEW).in_bulk()
        for pk, race in sorted(races.items()):
            identity, before, after, url = REVIEW[pk]
            if not matches(race, identity) or not matches(race, before):
                held[pk] = 'changed'
                continue
            if race.schedule_under_review or race.computed_status == 'cancelled' or race.period_race:
                held[pk] = 'schedule'
                continue
            if 'sport' in after and race.records.exists():
                held[pk] = 'linked result'
                continue
            if ('distances' in after
                    and set(Race.distance_names(before['distances'])) - set(Race.distance_names(after['distances']))
                    and race.records.exclude(course_code='').exists()):
                held[pk] = 'linked course'
                continue
            if set(after).intersection(race.organizer_review or {}) or race.organizer_event_review:
                held[pk] = 'organizer review'
                continue
            if race.pending_changes.filter(field_name__in=after, status='pending').exclude(source='roadrun').exists():
                held[pk] = 'pending'
                continue
            updates[pk] = {
                'before': {f: getattr(race, f) for f in after}, 'after': after, 'url': url,
                'locked': sorted(set(after).intersection(race.locked_fields or [])),
                'verified_at': race.verified_at, 'auto': race.auto_update_enabled,
                'clear_forecast': 'latitude' in after and race.weather_forecast is not None,
            }
        plan = {'updates': updates, 'held': held}
        fingerprint = hashlib.sha256(encode(plan).encode()).hexdigest()
        if options['apply']:
            if options['expected_preview'] != fingerprint:
                raise CommandError('미리보기가 없거나 검토한 값이 바뀌었습니다.')
            for pk, change in updates.items():
                race = races[pk]
                fields = change['after']
                for field, value in fields.items():
                    old = getattr(race, field)
                    RacePendingChange.objects.create(
                        race=race, field_name=field, source='detail_audit_20261227',
                        old_value=history_value(old), new_value=history_value(value), status='approved',
                        reviewed_at=timezone.now(), reviewed_by='repair_reviewed_details',
                    )
                    setattr(race, field, value)
                written = [*fields, 'updated_at']
                if 'latitude' in fields:
                    race.weather_forecast = None
                    written.append('weather_forecast')
                race.save(update_fields=written)
                remember(race, fields, 'official', change['url'])
        return 'REVIEW_PLAN ' + encode({**plan, 'fingerprint': fingerprint, 'applied': options['apply']})

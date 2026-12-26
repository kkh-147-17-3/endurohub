"""Review only the fields named by organizer discrepancies. The caller holds the race row lock."""
import json
from typing import Any

from django.core.serializers.json import DjangoJSONEncoder

from races.models import Race, RacePendingChange
from .enrichment import cancellation_pending, identity
from .field_sources import owner, supersede_roadrun

CHECK_FIELDS = {
    'STALE_REGISTRATION': 'registration_end', 'REFUND_DEADLINE': 'registration_end',
    'DATE_CONFLICT': 'race_date', 'START_CONFLICT': 'start_time', 'KIT_SCOPE': 'giveaways',
    'VENUE_CONFLICT': 'location', 'OPTION_CONFLICT': 'distances',
}
REGISTRATION = ('registration_start', 'registration_end', 'registration_end_time', 'status')


def reviewable(race: Race, field: str, check: dict[str, Any]) -> bool:
    if race.verified_at or race.source == 'manual' or owner(race, field) == 'admin':
        return False
    if field == 'registration_end':
        return bool(race.registration_end and check.get('end') == str(race.registration_end)
                    and check.get('start') == (str(race.registration_start) if race.registration_start else None)
                    and not any(owner(race, name) == 'admin' for name in REGISTRATION))
    return True


def original(race: Race, field: str) -> str | None:
    value = getattr(race, field)
    if field in RacePendingChange.JSON_FIELDS:
        return json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False)
    return None if value is None else str(value)


def queue_checks(race: Race, checks: list[dict[str, Any]]) -> None:
    if not checks or race.verified_at or race.source == 'manual' or cancellation_pending(race):
        return
    token = identity(race)
    reviews = dict(race.organizer_review or {})
    for check in checks:
        field = CHECK_FIELDS[check['code']]
        if not reviewable(race, field, check):
            continue
        changes = race.pending_changes.filter(field_name=field)
        if changes.filter(status='pending').exclude(source='roadrun').exists():
            continue
        before = original(race, field)
        if changes.filter(source='organizer', old_value=before, status__in=['approved', 'rejected'],
                          organizer_data__identity=token, organizer_data__check=check).exists():
            continue
        data = {'identity': token, 'url': check['sources'][0], 'check': check,
                'previous_time': str(race.registration_end_time)}
        supersede_roadrun(race, field)
        proposal = RacePendingChange.objects.create(
            race=race, field_name=field, old_value=before, new_value=before, source='organizer',
            organizer_data=data,
        )
        reviews[field] = proposal.pk
    if reviews != (race.organizer_review or {}):
        race.organizer_review = reviews
        race.save(update_fields=['organizer_review', 'updated_at'])

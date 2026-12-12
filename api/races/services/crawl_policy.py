"""Shared constraints for unattended race imports."""
from datetime import date

from django.db import connection
from django.utils import timezone

from races.models import Race, RacePendingChange


REGISTRATION_FIELDS = frozenset({'registration_start', 'registration_end'})
SCHEDULE_FIELDS = REGISTRATION_FIELDS | {'race_date', 'race_end_date', 'registration_phases', 'status'}


def lock_official_imports() -> None:
    """Serialize scheduled and manual imports, including races with no row to lock yet."""
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtext('official_organizers'))")


def can_fill_registration(race: Race, dates: dict[str, date]) -> bool:
    """Only fill gaps, never mix new dates with a disputed or manually managed schedule."""
    if (not dates or not dates.keys() <= REGISTRATION_FIELDS
            or not race.auto_update_enabled or race.schedule_under_review or race.verified_at or race.source == 'manual'
            or race.status or race.registration_phases or race.computed_status == 'cancelled'
            or (race.race_end_date or race.race_date) < timezone.localdate()
            or SCHEDULE_FIELDS.intersection(race.locked_fields or [])):
        return False
    if any(getattr(race, field) is not None for field in dates):
        return False
    start = dates.get('registration_start', race.registration_start)
    end = dates.get('registration_end', race.registration_end)
    if ((start and end and start > end) or (end or start or race.race_date) > race.race_date):
        return False
    history = RacePendingChange.objects.filter(race=race)
    if history.filter(status='pending', field_name__in=SCHEDULE_FIELDS).exists():
        return False
    return not any(history.filter(
        field_name=field, status='rejected', old_value__isnull=True, new_value=value.isoformat(),
    ).exists() for field, value in dates.items())

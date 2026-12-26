"""Atomic review of a team race spanning several days, including per-person entry windows."""
from datetime import date
import json
import re
from typing import Any

from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone
from rest_framework import serializers

from races.models import Race, RacePendingChange
from .enrichment import cancellation_pending, identity, matches_target, same_registration
from .field_sources import owner, supersede_roadrun


class Recruitment(serializers.Serializer):
    name = serializers.CharField(max_length=40)
    start = serializers.DateField()
    end = serializers.DateField()
    per_person = serializers.IntegerField(min_value=1000, max_value=2_000_000)


class Finale(serializers.Serializer):
    day = serializers.DateField()
    time = serializers.RegexField(r'^(?:[01]\d|2[0-3]):[0-5]\d$')


class PeriodRace(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    team_size = serializers.IntegerField(min_value=2, max_value=1000)
    verification = serializers.CharField(max_length=400)
    roster_deadline = serializers.DateField()
    finale = Finale()
    phases = serializers.ListField(child=Recruitment(), allow_empty=False, max_length=12)
    sources = serializers.ListField(child=serializers.URLField(max_length=500), min_length=2, max_length=4)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        start, end = attrs['start_date'], attrs['end_date']
        if (end <= start or attrs['finale']['day'] != end or attrs['roster_deadline'] > start
                or attrs['roster_deadline'] < attrs['phases'][0]['start']):
            raise serializers.ValidationError('기간과 피날레, 명단 마감일을 확인해 주세요.')
        previous = None
        for row in attrs['phases']:
            if not row['start'] <= row['end'] <= start or previous and row['start'] <= previous:
                raise serializers.ValidationError('모집 단계가 기간을 벗어나거나 중복됩니다.')
            previous = row['end']
        return attrs


AFFECTED = ('start_time', 'distances', 'race_end_date', 'registration_start', 'registration_end',
            'registration_end_time', 'registration_phases', 'period_race')


def snapshot(race: Race) -> dict[str, Any]:
    fields = {name: getattr(race, name) for name in (*AFFECTED, 'status', 'race_date')}
    result: dict[str, Any] = json.loads(json.dumps(fields, cls=DjangoJSONEncoder))
    return result


def allowed(race: Race) -> bool:
    # This conversion only retires a category copied from the team event's name.
    # Independently published fees, distances and start waves require a manual edit.
    title = re.search(r'(\d+)\s*k(?:m)?\s*돌파\s*팀', race.title, re.I)
    if race.distances:
        if not title or len(race.distances) != 1:
            return False
        course = race.distances[0]
        if (not isinstance(course, dict) or set(course) - {'name', 'distance_meter'}
                or course.get('name', '').lower() != title[1] + 'km'
                or course.get('distance_meter') not in (None, int(title[1]) * 1000)):
            return False
    return bool(race.auto_update_enabled and not race.verified_at and race.source != 'manual'
                and not race.registration_phases and not race.registration_end_time
                and race.computed_status not in ('finished', 'cancelled') and not cancellation_pending(race)
                and (not race.start_time or race.start_time.isoformat() == '00:00:00')
                and not any(owner(race, field) == 'admin' for field in (*AFFECTED, 'status')))


def queue_period(race: Race, entry: dict[str, Any]) -> bool:
    """Return False for mismatched evidence. A protected or reviewed event is a no-op."""
    urls = entry['sources']
    token = identity(race)
    if (entry['start_date'] != race.race_date or len({u.split('#')[0] for u in urls}) < 2
            or any(not matches_target(race, token, u) for u in urls) or not same_registration(*urls)):
        return False
    changes = race.pending_changes.filter(field_name__in=AFFECTED)
    if (not allowed(race) or race.period_race or race.organizer_review
            or changes.filter(status='pending').exclude(source='roadrun').exists()):
        return True
    proposed = json.dumps(entry, cls=DjangoJSONEncoder, ensure_ascii=False)
    if changes.filter(field_name='period_race', status='rejected', new_value=proposed,
                      organizer_data__identity=token).exists():
        return True
    for name in AFFECTED:
        supersede_roadrun(race, name)
    change = RacePendingChange.objects.create(
        race=race, source='organizer', field_name='period_race', old_value=None, new_value=proposed,
        organizer_data={'identity': token, 'url': urls[0], 'sources': urls, 'snapshot': snapshot(race)},
    )
    race.organizer_review = {'period_race': change.pk}
    race.save(update_fields=['organizer_review', 'updated_at'])
    return True


def current(race: Race, change: RacePendingChange, value: Any) -> bool:
    if (not allowed(race) or (race.organizer_review or {}).get('period_race') != change.pk
            or snapshot(race) != (change.organizer_data or {}).get('snapshot')
            or race.pending_changes.filter(status='pending', field_name__in=AFFECTED).exclude(pk=change.pk).exists()):
        return False
    checked = PeriodRace(data=value)
    return checked.is_valid() and checked.validated_data['start_date'] == race.race_date


def apply_period(race: Race, value: dict[str, Any]) -> list[str]:
    """Apply the group the administrator reviewed. An existing closed status is never cleared."""
    race.race_end_date = date.fromisoformat(value['end_date'])
    race.distances = []
    race.start_time = None
    race.registration_start = date.fromisoformat(value['phases'][0]['start'])
    fields = ['race_end_date', 'distances', 'start_time', 'registration_start', 'registration_end']
    deadline = date.fromisoformat(value['phases'][-1]['end'])
    if not race.status and race.registration_end and race.registration_end < timezone.localdate() <= deadline:
        # A past deadline may be the only record of closure. Reopening needs its own decision.
        race.status = 'registration_closed'
        fields.append('status')
    race.registration_end = deadline
    return fields

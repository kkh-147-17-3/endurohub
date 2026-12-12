"""Record only reviewed edits, in the same transaction as the race itself."""

from collections.abc import Collection, Iterator
from contextlib import contextmanager
from datetime import date, time

from django.db import transaction
from django.db.models import QuerySet
from django.utils import timezone

from races.models import Race

from .models import RaceEmailChange


_FIELDS = {
    'race_date': '대회일',
    'race_end_date': '대회 종료일',
    'start_time': '출발 시간',
    'location': '대회 장소',
    'address': '주소',
    'registration_start': '접수 시작일',
    'registration_end': '접수 마감일',
}
_CANCELLATION_FIELDS = frozenset({'status', 'title', 'description'})


def _display(value: object) -> str:
    if isinstance(value, date):
        return value.strftime('%Y.%m.%d')
    if isinstance(value, time):
        return value.isoformat(timespec='seconds' if value.second else 'minutes')
    return str(value or '').strip() or '미정'


def current_changes(race: Race, changes: list[dict[str, str]]) -> list[dict[str, str]]:
    """Drop superseded changes, including stale details from a merged race."""
    values = {_FIELDS[name]: _display(getattr(race, name)) for name in _FIELDS}
    values['대회 상태'] = race.status_label
    return [change for change in changes if values.get(change['field_label']) == change['new_value']]


def _changes(before: Race, after: Race, edited: list[str], check_cancellation: bool) -> list[dict[str, str]]:
    changes = []
    if check_cancellation and (before.computed_status == 'cancelled') != (after.computed_status == 'cancelled'):
        changes.append({
            'field_label': '대회 상태',
            'old_value': before.status_label,
            'new_value': after.status_label,
        })
    for field in edited:
        old = _display(getattr(before, field))
        new = _display(getattr(after, field))
        if old != new:
            changes.append({
                'field_label': _FIELDS[field],
                'old_value': old,
                'new_value': new,
            })
    return changes


@contextmanager
def reviewed_race_edit(race: Race, fields: Collection[str]) -> Iterator[None]:
    """Compare persisted values, not a cached instance or a crawler's proposal."""
    edited = [name for name in _FIELDS if name in fields]
    check_cancellation = not _CANCELLATION_FIELDS.isdisjoint(fields)
    if race._state.adding or not (edited or check_cancellation):
        yield
        return

    # Read back normalized dates and times. An approved proposal arrives as text,
    # and its old_value may already be stale by the time someone reviews it.
    rows = Race.objects.only(*_FIELDS, *_CANCELLATION_FIELDS)
    with transaction.atomic():
        before = rows.select_for_update().get(pk=race.pk)
        yield
        after = rows.get(pk=race.pk)
        changes = _changes(before, after, edited, check_cancellation)
        if changes:
            RaceEmailChange.objects.create(race=race, changes=changes)


@transaction.atomic
def set_reviewed_status(selection: QuerySet[Race], status: str) -> None:
    """The two admin bulk actions bypass ModelAdmin.save_model."""
    rows = Race.objects.only(*_FIELDS, *_CANCELLATION_FIELDS)
    selected = rows.filter(pk__in=selection.values('pk')).order_by('pk').select_for_update()
    before = {race.pk: race for race in selected}
    targets = rows.filter(pk__in=list(before))
    targets.update(status=status, updated_at=timezone.now())
    entries = []
    for race in targets:
        changes = _changes(before[race.pk], race, [], True)
        if changes:
            entries.append(RaceEmailChange(race=race, changes=changes))
    RaceEmailChange.objects.bulk_create(entries)

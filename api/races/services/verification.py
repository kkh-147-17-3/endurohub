import json
from datetime import date, time
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from races.listing_cache import invalidate_listings
from races.models import Race, RaceObservation, RacePendingChange, RaceVerification, missing_race_text
from races.services.course_labels import matches_label
from races.services.crawl_policy import REGISTRATION_FIELDS, can_fill_registration
from races.services.enrichment import course_key
from races.services.field_sources import is_roadrun, remember, supersede_roadrun
from races.services.timeline import GENERAL, propose, validate_source


def propose_event(race: Race, event: dict[str, Any], run: RaceVerification) -> None:
    try:
        propose(dict(event, race_id=race.pk, race_date=race.race_date.isoformat(), title=race.title),
                allow_registered_http=True)
    except (ValidationError, KeyError, ValueError, TypeError) as exc:
        run.issues.append({'message': str(exc)[:200], 'source_url': event.get('source')})
        run.save(update_fields=['issues'])


def confirm(race: Race, change: RacePendingChange) -> None:
    observation = change.observations.select_related('run').order_by('-run__checked_at').first()
    if not observation:
        return
    observation.verified_at = change.reviewed_at
    observation.save(update_fields=['verified_at'])
    for event in observation.run.deferred_events:
        if GENERAL.get(event['kind']) == change.field_name and event['day'] == change.new_value:
            propose_event(race, event, observation.run)
    transaction.on_commit(invalidate_listings, robust=True)


def validate_row(race: Race, row: dict[str, Any]) -> None:
    field, value = row['field'], row['value']
    if is_roadrun(row['source']):
        raise ValueError
    validate_source(race, row['source'], allow_registered_http=True)
    if len(row['source']) > 1000 or not 3 <= len(row['evidence'].strip()) <= 800:
        raise ValueError
    if field == 'distances':
        if not isinstance(value, list) or not value:
            raise ValueError
        for course in value:
            if (not isinstance(course, dict) or set(course) != {'name', 'fee'}
                    or not isinstance(course['name'], str) or not course['name'].strip()
                    or (course['fee'] is not None and (type(course['fee']) is not int
                                                       or not 0 <= course['fee'] <= 10_000_000))):
                raise ValueError
        return
    if (field not in {'title', 'location', 'address', 'organizer', 'description', *RacePendingChange.CRAWLER_SCHEDULE_FIELDS}
            or not isinstance(value, str) or missing_race_text(value) or value.strip() in {'미정', '추후 공지', 'TBD'}):
        raise ValueError
    if field == 'start_time':
        if time.fromisoformat(value).strftime('%H:%M') != value:
            raise ValueError
    elif field in RacePendingChange.CRAWLER_SCHEDULE_FIELDS:
        day = date.fromisoformat(value)
        if day.isoformat() != value or (field in REGISTRATION_FIELDS and not 0 <= (race.race_date - day).days <= 366):
            raise ValueError
    elif len(value) > (getattr(Race._meta.get_field(field), 'max_length', None) or 800) or value not in row['evidence']:
        raise ValueError


def course_proposal(current: list[Any] | None, observed: list[dict[str, Any]]) -> list[Any]:
    courses = list(current or [])
    seen: set[str] = set()
    for item in observed:
        name = item['name']
        key = course_key(name)
        matches = [i for i, old in enumerate(courses)
                   if matches_label((old.get('name') if isinstance(old, dict) else old) or '', name)]
        if len(matches) > 1 or key in seen:
            raise ValueError('동일 이름 출발 그룹 확인 필요')
        seen.add(key)
        if not matches:
            courses.append(item)
        elif item['fee'] is not None:
            index = matches[0]
            old = courses[index]
            courses[index] = {**(old if isinstance(old, dict) else {'name': old}), 'fee': item['fee']}
    return courses


def fill(race: Race, rows: list[dict[str, Any]]) -> set[str]:
    if (not settings.RACE_AUTO_IMPORT_ENABLED or not race.auto_update_enabled or race.verified_at
            or race.source == 'manual' or race.schedule_under_review or race.race_date < timezone.localdate()):
        return set()
    changes: dict[str, Any] = {}
    dates: dict[str, date] = {}
    for row in rows:
        field, value = row['field'], row['value']
        if (race.is_field_locked(field) or getattr(race, field) not in (None, '')
                or any(other['field'] == field and other['value'] != value for other in rows)
                or row.get('review_only')
                or race.pending_changes.filter(field_name=field, status__in=['pending', 'rejected'],
                                               new_value=as_text(value)).exists()):
            continue
        if field in REGISTRATION_FIELDS:
            dates[field] = date.fromisoformat(value)
        elif field in {'address', 'organizer', 'start_time'}:
            changes[field] = time.fromisoformat(value) if field == 'start_time' else value
    # Consider the entire announcement before saving either end of a period.
    consistent = all(
        row['value'] == str(dates.get(row['field']) or getattr(race, row['field']))
        for row in rows if row['field'] in REGISTRATION_FIELDS
    )
    if consistent and can_fill_registration(race, dates):
        changes.update(dates)
    if changes:
        for field, value in changes.items():
            setattr(race, field, value)
        race.save(update_fields=[*changes, 'updated_at'])
        transaction.on_commit(invalidate_listings, robust=True)
    return set(changes)


def as_text(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False) if isinstance(value, list) else str(value)


def review(race: Race, field: str, previous: Any, value: Any) -> RacePendingChange:
    history = RacePendingChange.objects.filter(
        race=race, field_name=field, old_value=as_text(previous), new_value=as_text(value),
    )
    if existing := history.filter(status__in=['pending', 'rejected']).exclude(source='roadrun').first():
        return existing
    supersede_roadrun(race, field)
    return history.create(
        race=race, field_name=field, old_value=as_text(previous), new_value=as_text(value),
        source='official_verification',
    )


@transaction.atomic
def record(snapshot: dict[str, Any], report: dict[str, Any]) -> None:
    race = Race.objects.select_for_update().filter(pk=snapshot['id']).first()
    if not race:
        return
    run = RaceVerification(race=race)
    if 'run' in snapshot:
        pending = race.verifications.select_for_update().filter(pk=snapshot['run'], completed=False).first()
        if pending is None:
            return
        run = pending
    issues = list(report['issues'])
    if (race.computed_status == 'cancelled' or race.title != snapshot['title']
            or race.race_date.isoformat() != snapshot['raceDate'] or race.official_url != snapshot['officialUrl']
            or race.schedule_under_review != snapshot.get('scheduleUnderReview', race.schedule_under_review)):
        issues.append({'message': '수집 후 대회 변경 또는 취소'})
        report = dict(report, fields=[], events=[])
    rows = []
    for row in report['fields']:
        if race.schedule_under_review and row.get('field') != 'race_date':
            continue
        try:
            validate_row(race, row)
            if row['field'] == 'distances':
                observed = row['value']
                proposed = course_proposal(race.distances, observed)
                # Preserving missing values is not evidence they were verified.
                if race.distances and (len(observed) < len(proposed) or any(
                        item['fee'] is None for item in observed)):
                    issues.append(dict(field='distances', source_url=row['source'],
                                       message='종목 또는 참가비 누락 — 기존 정보 유지'))
                    if proposed == race.distances:
                        continue
                row = dict(row, value=proposed)
            rows.append(row)
        except (ValueError, TypeError, AttributeError, KeyError, ValidationError):
            issues.append({'field': row.get('field'), 'message': '출처, 근거 또는 값 오류'})
    run.pages, run.issues, run.completed = report['pages'], issues, True
    run.checked_at = timezone.now()
    run.save()
    before = {row['field']: getattr(race, row['field']) for row in rows}
    filled = fill(race, rows)
    for row in rows:
        current = before[row['field']]
        previous = current if isinstance(current, list) else as_text(current)
        if isinstance(current, time) and not current.second and not current.microsecond:
            previous = current.strftime('%H:%M')
        matched = previous == row['value'] or row['field'] in filled
        if matched:
            remember(race, [row['field']], 'official', row['source'])
        RaceObservation.objects.create(
            change=None if matched else review(race, row['field'], previous, row['value']),
            run=run, field=row['field'], previous=previous, value=row['value'],
            source=row['source'], evidence=row['evidence'],
            verified_at=run.checked_at if matched else None,
        )
    for event in ([] if race.schedule_under_review else report['events']):
        field = GENERAL.get(event['kind'])
        if (field and not event.get('course') and not event.get('phase')
                and str(getattr(race, field)) != event['day']):
            run.deferred_events.append(event)
        else:
            propose_event(race, event, run)
    if run.deferred_events:
        run.save(update_fields=['deferred_events'])

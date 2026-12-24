"""Keep general dates authoritative, with separately reviewed revisions for every milestone."""
from datetime import date, time
from typing import Any
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.race_changes import reviewed_race_edit
from races.listing_cache import invalidate_listings
from races.models import Race, RaceTimelineEvent as Event, schedule_errors

LABELS = {
    'open': '접수 오픈', 'close': '접수 마감', 'refund': '환불 마감',
    'change': '정보 변경 마감', 'draw': '당첨자 발표', 'payment': '결제 마감',
    'shipping': '배번호 배송', 'pickup': '물품 수령', 'gather': '집결',
    'start': '출발', 'results': '기록 발표', 'appeal': '이의신청 마감',
}
GENERAL = {'open': 'registration_start', 'close': 'registration_end'}


def general_field(event: Event) -> str | None:
    return GENERAL.get(event.kind) if not event.course and not event.phase else None


def current(race: Race, event: Event) -> dict[str, Any]:
    old = Event.objects.filter(race=race, kind=event.kind, course=event.course,
                               phase=event.phase, state='approved').first()
    field = general_field(event)
    day = getattr(race, field) if field else old.day if old else None
    match = old if old and old.day == day else None
    return dict(race_id=race.pk, title=race.title, id=old.pk if old else None, race_date=race.race_date.isoformat(),
                day=day.isoformat() if day else None, at=match.at.strftime('%H:%M') if match and match.at else '',
                detail=match.detail if match else '')


def validate_source(race: Race, url: str, *, allow_registered_http: bool = False) -> None:
    source = urlsplit(url)
    official = urlsplit(race.official_url or '')
    # Compare with the same ASCII host representation used by the crawler.
    official_host = (official.hostname or '').encode('idna').decode()
    source_host = (source.hostname or '').encode('idna').decode()
    if (allow_registered_http and source.scheme == official.scheme == 'http' and source.hostname
            and source_host == official_host and source.port in (None, 80)
            and official.port in (None, 80) and source.username is None and official.username is None
            and '\\' not in url and not any(c.isspace() for c in url)):
        return
    if (not source.hostname or source.scheme != 'https' or source.username is not None
            or source.port not in (None, 443) or '\\' in url
            or source_host.removeprefix('www.') != official_host.removeprefix('www.')):
        raise ValidationError('등록된 공식 홈페이지와 출처가 일치하지 않습니다.')


def validate(race: Race, e: Event, *, allow_registered_http: bool = False) -> None:
    if race.schedule_under_review or race.status == 'cancelled':
        raise ValidationError('대회 일정 또는 취소 여부를 확인하세요.')
    if e.kind not in LABELS or not e.evidence.strip() or len(e.evidence) > 800:
        raise ValidationError('일정 유형 또는 근거 오류')
    validate_source(race, e.source, allow_registered_http=allow_registered_http)
    end = race.race_end_date or race.race_date
    if (e.day - race.race_date).days < -366 or (e.day - end).days > 90:
        raise ValidationError('대회 연도 확인 필요')
    if e.kind in ('refund', 'change', 'payment', 'draw', 'gather', 'pickup', 'shipping') and e.day > end:
        raise ValidationError('대회 종료 후의 참가 일정입니다.')
    if e.kind in ('results', 'appeal') and e.day < race.race_date:
        raise ValidationError('대회 전의 결과 일정입니다.')
    if e.kind == 'start' and not race.race_date <= e.day <= end:
        raise ValidationError('출발일 확인 필요')
    if e.kind in GENERAL:
        if e.day > end:
            raise ValidationError('접수 기간 확인 필요')
        other = Event(kind='close' if e.kind == 'open' else 'open', course=e.course, phase=e.phase)
        peer = current(race, other)
        if peer['day']:
            left = (e.day.isoformat(), e.at.strftime('%H:%M') if e.at else '')
            right = (peer['day'], peer['at'])
            start, finish = (left, right) if e.kind == 'open' else (right, left)
            if start > (finish[0], finish[1] or '23:59'):
                raise ValidationError('접수 시작과 마감 순서를 확인하세요.')


@transaction.atomic
def propose(row: dict[str, Any], *, allow_registered_http: bool = False) -> str:
    race = Race.objects.select_for_update().get(pk=row['race_id'])
    if race.race_date.isoformat() != row['race_date'] or race.title != row['title']:
        raise ValidationError('수집 후 대회 정보가 변경됐습니다.')
    at = time.fromisoformat(row['at']) if row.get('at') else None
    if at and at.strftime('%H:%M') != row['at']:
        raise ValidationError('한국 시간 HH:MM 형식이 필요합니다.')
    event = Event(race=race, kind=row['kind'], day=date.fromisoformat(row['day']), at=at,
                  source=row['source'], evidence=row['evidence'], course=row.get('course', '').strip(),
                  phase=row.get('phase', '').strip(), detail=row.get('detail', '').strip())
    event.full_clean(exclude=['baseline', 'reviewed_at'])
    validate(race, event, allow_registered_http=allow_registered_http)
    event.baseline = current(race, event)
    # A partial announcement must not erase a previously verified time or condition.
    if event.baseline['day'] == event.day.isoformat():
        if not event.at and event.baseline['at']:
            event.at = time.fromisoformat(event.baseline['at'])
        event.detail = event.detail or event.baseline['detail']
    slot = Event.objects.filter(race=race, kind=event.kind, course=event.course, phase=event.phase)
    if (event.baseline['day'] == row['day'] and (not at or event.baseline['at'] == row['at'])
            and (not event.detail or event.detail == event.baseline['detail'])):
        slot.filter(state='approved', day=event.day).update(checked_at=timezone.now())
        return 'unchanged'
    seen = slot.filter(day=event.day, at=event.at, detail=event.detail, baseline=event.baseline,
                       state__in=['pending', 'rejected'])
    if seen.update(checked_at=timezone.now()):
        return 'duplicate'
    conflict = slot.filter(state='pending').exists() or bool(
        event.baseline['day'] and (event.baseline['day'] != row['day']
                                   or at and event.baseline['at'] and event.baseline['at'] != row['at']
                                   or event.detail and event.baseline['detail']
                                   and event.detail != event.baseline['detail']))
    enrichment = bool(event.baseline['day'])
    event.save()
    return 'conflict' if conflict else 'enrichment' if enrichment else 'new'


@transaction.atomic
def decide(pk: int, reviewer: str, approve: bool) -> None:
    race = Race.objects.select_for_update().get(pk=Event.objects.values_list('race_id', flat=True).get(pk=pk))
    event = Event.objects.select_for_update().get(pk=pk, race=race, state='pending')
    if approve:
        validate(race, event, allow_registered_http=True)
        if current(race, event) != event.baseline:
            raise ValidationError('기존 일정이 변경됐습니다. 다시 수집해 주세요.')
        field = general_field(event)
        if field and getattr(race, field) != event.day:
            if race.is_field_locked(field):
                raise ValidationError('잠긴 일반 접수일은 대회 관리에서 수정하세요.')
            setattr(race, field, event.day)
            errors = schedule_errors(race.race_date, race.race_end_date, race.registration_start, race.registration_end)
            if errors:
                raise ValidationError(errors)
            changed = [field]
            if race.lock_fields_for_edit(changed):
                changed.append('locked_fields')
            with reviewed_race_edit(race, changed):
                race.save(update_fields=[*changed, 'updated_at'])
            transaction.on_commit(invalidate_listings, robust=True)
        else:
            Race.objects.filter(pk=race.pk).update(updated_at=timezone.now())
        Event.objects.filter(pk=event.baseline['id'], race=race).update(state='superseded')
    event.state = 'approved' if approve else 'rejected'
    event.reviewer = reviewer
    event.reviewed_at = timezone.now()
    event.save(update_fields=['state', 'reviewer', 'reviewed_at'])


def published(race: Race) -> list[dict[str, Any]]:
    if race.schedule_under_review or schedule_errors(race.race_date, race.race_end_date,
                                                    race.registration_start, race.registration_end):
        return []
    result = []
    for e in Event.objects.filter(race=race, state='approved').order_by('day', 'at', 'pk'):
        field = general_field(e)
        if field and getattr(race, field) != e.day:
            continue
        result.append(dict(kind=e.kind, label=' '.join(filter(None, [e.course, e.phase, LABELS[e.kind]])),
                           general=bool(field), day=e.day.isoformat(), at=e.at.strftime('%H:%M') if e.at else None,
                           detail=e.detail, source=e.source))
    return result

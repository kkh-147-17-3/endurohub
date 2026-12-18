"""Apply a staff decision and its race edit as a single transaction."""

from copy import deepcopy
from datetime import date
import re
from typing import Any
from urllib.parse import unquote, urlsplit

from django.contrib.auth.models import AnonymousUser, User
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.db.models import DateField, Q
from django.utils import timezone

from accounts.courses import courses, recorded_course
from accounts.race_changes import reviewed_race_edit
from races.constants import REGIONS, SPORT_LABELS
from races.listing_cache import invalidate_listings
from races.models import InstagramRaceReview, Race, RaceAlias
from races.services.crawl_policy import lock_official_imports
from races.services.official_import import same_title, url_key


_REQUIRED = {'title', 'sport', 'region', 'location', 'organizer', 'official_url', 'race_date'}
_DATES = {'race_date', 'race_end_date', 'registration_start', 'registration_end'}
_HTTPS = URLValidator(schemes=['https'])
MAX_COURSE_FEE = 10_000_000


def _staff(actor: User | AnonymousUser, permission: str | None = None) -> User:
    if (isinstance(actor, AnonymousUser) or not actor.is_active or not actor.is_staff
            or not actor.has_perm('races.change_instagramracereview')
            or (permission and not actor.has_perm(permission))):
        raise PermissionDenied
    return actor


def _pending(review_id: int) -> InstagramRaceReview:
    review = InstagramRaceReview.objects.select_for_update().filter(pk=review_id).first()
    if not review or review.status != InstagramRaceReview.STATUS_PENDING:
        raise ValidationError('이미 처리했거나 존재하지 않는 검토 건입니다.')
    return review


def _decide(review: InstagramRaceReview, status: str, actor: User, note: str, race: Race | None) -> None:
    review.race = race
    review.status = status
    review.decided_by = actor
    review.decided_at = timezone.now()
    review.decision_note = note.strip()
    review.save(update_fields=['status', 'race', 'decided_by', 'decided_at', 'decision_note'])


def _check_official_url(url: str) -> None:
    try:
        _HTTPS(url)
        parts = urlsplit(url)
        host = (parts.hostname or '').rstrip('.')
        if (parts.username is not None or parts.port not in (None, 443)
                or not re.fullmatch(r'[\w.-]+\.[a-z]{2,63}', host)
                or host.endswith(('.localhost', '.internal', '.local', '.lan', '.home', '.invalid'))
                or any(host == domain or host.endswith('.' + domain) for domain in (
                    'instagram.com', 'cdninstagram.com', 'fbcdn.net', 'facebook.com', 'linktr.ee',
                ))
                or re.search(r'[\s\\\x00-\x1f]', url)
                or re.search(r'[?&](?:access_token|token|secret|api[_-]?key|password|signature)=', unquote(url), re.I)):
            raise ValueError
    except (ValueError, ValidationError):
        raise ValidationError('누구나 확인할 수 있는 공식 대회 HTTPS 주소를 입력해 주세요.') from None


def course_key(name: str) -> str:
    key = ''.join(name.casefold().split())
    return re.sub(r'(?<=\d)km$', 'k', key)


def _merge_courses(current: Any, edits: Any) -> list[Any] | None:
    """Indexes refer to the version-checked race, including separate starts with the same name."""
    if not isinstance(edits, list) or (current is not None and not isinstance(current, list)):
        raise ValidationError('코스 목록을 확인해 주세요.')
    if not edits:
        return current
    courses = list(current or [])
    removed: set[int] = set()
    additions: list[dict[str, Any]] = []
    updated: set[int] = set()
    for edit in edits:
        if not isinstance(edit, dict) or set(edit) not in ({'index', 'fee'}, {'name', 'fee'}, {'index', 'remove'}):
            raise ValidationError('코스 이름과 참가비를 확인해 주세요.')
        fee = edit.get('fee')
        if fee is not None and (type(fee) is not int or not 0 <= fee <= MAX_COURSE_FEE):
            raise ValidationError('참가비는 0원부터 10,000,000원까지 정수로 입력해 주세요.')
        if 'index' in edit:
            index = edit['index']
            if type(index) is not int or not 0 <= index < len(current or []) or index in updated:
                raise ValidationError('수정할 기존 코스를 확인해 주세요.')
            updated.add(index)
            if 'remove' in edit:
                if edit['remove'] is not True:
                    raise ValidationError('삭제할 코스를 확인해 주세요.')
                removed.add(index)
                continue
            row = courses[index]
            if isinstance(row, str) and row.strip():
                row = {'name': row}
            if not isinstance(row, dict) or fee is None:
                raise ValidationError('기존 코스의 참가비를 확인해 주세요.')
            courses[index] = {**row, 'fee': fee}
        else:
            name = edit['name']
            if (not isinstance(name, str) or not name.strip() or len(name.strip()) > 100
                    or re.fullmatch(r'[\d\s]*:[\d:\s]*|km?|m', name.strip(), re.I)):
                raise ValidationError('추가할 코스 이름을 확인해 주세요.')
            additions.append({'name': name.strip(), 'fee': fee})

    # Apply deletions together so that a preceding deletion never shifts another row's index.
    kept = [row for i, row in enumerate(courses) if i not in removed]
    names = {course_key(name) for name in Race.distance_names(kept) if isinstance(name, str)}
    for addition in additions:
        key = course_key(addition['name'])
        if key in names:
            raise ValidationError(f"중복된 코스입니다. {addition['name']} 코스의 참가비를 확인해 주세요.")
        names.add(key)
    return kept + additions


def _check_course_removal(race: Race, proposed: list[Any] | None) -> None:
    """A change to one start can also change the codes of the remaining starts."""
    after = deepcopy(race)
    after.distances = deepcopy(proposed)
    after._fill_distance_meters()
    lost = {c.code for c in courses(race)} - {c.code for c in courses(after)}
    plans = race.participations.select_for_update().values_list('planned_codes', flat=True)
    if lost and any(isinstance(plan, list) and lost.intersection(plan) for plan in plans):
        raise ValidationError('참가 예정 코스가 연결되어 있어 삭제할 수 없습니다. 대회 관리 화면에서 확인해 주세요.')
    for record in race.records.select_for_update().only('course_code', 'distance'):
        before = recorded_course(race, record)
        if before and before != recorded_course(after, record):
            raise ValidationError('완주 기록이 연결된 코스는 대회 관리 화면에서 확인해 주세요.')


def _apply_details(race: Race, details: dict[str, Any]) -> list[str]:
    if not isinstance(details, dict) or details.keys() - (_REQUIRED | _DATES | {'status', 'distances'}):
        raise ValidationError('수정할 수 없는 대회 항목입니다.')
    changed = []
    for field, value in details.items():
        if isinstance(value, str):
            value = value.strip()
        if value is None or value == '':
            continue
        if field == 'distances':
            merged = _merge_courses(race.distances, value)
            if race.pk and any('remove' in edit for edit in value):
                _check_course_removal(race, merged)
            value = merged
        elif field in _DATES:
            if isinstance(value, str) and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
                value = DateField().to_python(value)
            if type(value) is not date:
                raise ValidationError('날짜는 연-월-일 형식으로 입력해 주세요.')
        elif not isinstance(value, str):
            raise ValidationError('대회 정보의 입력 형식을 확인해 주세요.')
        if field == 'status' and value not in ('registration_open', 'registration_closed'):
            raise ValidationError('접수 중 또는 접수 마감만 선택할 수 있습니다.')
        if value != getattr(race, field):
            if field == 'status' and race.computed_status == 'cancelled':
                raise ValidationError('취소된 대회의 상태는 대회 관리 화면에서 확인해 주세요.')
            if race.is_field_locked(field):
                raise ValidationError('잠긴 항목은 대회 관리 화면에서 확인해 주세요.')
            setattr(race, field, value)
            changed.append(field)

    if not all(getattr(race, key) for key in _REQUIRED):
        raise ValidationError('대회명, 종목, 개최일, 지역, 장소, 주최사, 공식 주소가 필요합니다.')
    if race.sport not in SPORT_LABELS or race.region not in (*REGIONS, '기타'):
        raise ValidationError('종목과 지역을 확인해 주세요.')
    _check_official_url(race.official_url or '')
    end = race.race_end_date or race.race_date
    start, close = race.registration_start, race.registration_end
    if end < race.race_date or (start and start > (close or end)) or (close and close > end):
        raise ValidationError('대회 기간과 접수 기간의 순서를 확인해 주세요.')
    return changed


def _check_duplicates(race: Race) -> None:
    # Annual editions can reuse a website. Also cover multi-day races straddling New Year.
    key = url_key(race.official_url)
    aliases = RaceAlias.objects.exclude(race_id=race.pk).exclude(source_url='')
    if any(url_key(url) == key for url in aliases.values_list('source_url', flat=True)):
        raise ValidationError('이미 다른 대회에 병합된 주소입니다.')
    start, end = race.race_date, race.race_end_date or race.race_date
    window = (Q(race_date__year=start.year) | Q(race_date__range=(start, end))
              | Q(race_date__lte=start, race_end_date__gte=start))
    others = Race.objects.exclude(pk=race.pk).filter(window).only(
        'title', 'race_date', 'race_end_date', 'source_url', 'official_url',
    )
    for other in others.iterator():
        overlap = other.race_date <= end and start <= (other.race_end_date or other.race_date)
        if (key in (url_key(other.source_url), url_key(other.official_url))
                or (overlap and same_title(race, other))):
            raise ValidationError(f'기존 대회 #{other.pk}와 중복될 수 있어 저장하지 않았습니다.')


@transaction.atomic
def approve_review(review_id: int, *, actor: User | AnonymousUser, details: dict[str, Any], target_id: int | None,
                   target_version: str | None, note: str = '') -> Race:
    actor = _staff(actor, 'races.add_race' if target_id is None else 'races.change_race')
    review = _pending(review_id)
    matches = review.payload.get('matches', []) if isinstance(review.payload, dict) else None
    if not isinstance(matches, list):
        raise ValidationError('기존 대회 대조 결과를 확인해 주세요.')
    lock_official_imports()
    if target_id is None:
        if matches:
            raise ValidationError('기존 대회 후보 중 한 건을 선택해 주세요.')
        race = Race(source='manual')
    else:
        if type(target_id) is not int or not any(
            isinstance(match, dict) and type(match.get('id')) is int and match['id'] == target_id
            for match in matches
        ):
            raise ValidationError('이 검토 건에 연결된 기존 대회만 선택할 수 있습니다.')
        try:
            race = Race.objects.select_for_update().get(pk=target_id)
        except Race.DoesNotExist:
            raise ValidationError('선택한 대회가 존재하지 않습니다.') from None
        if target_version != race.updated_at.isoformat():
            raise ValidationError('검토 도중 기존 대회가 변경됐습니다. 새로고침 후 다시 확인해 주세요.')

    changed = _apply_details(race, details)
    if target_id is None:
        race.slug = Race.generate_unique_slug(race.title)
        race.source_url = race.official_url
    _check_duplicates(race)
    # Follow the admin's verification action, without replacing prior verification on a routine edit.
    if not race.verified_at or race.schedule_under_review:
        if race.schedule_under_review and race.is_field_locked('schedule_under_review'):
            raise ValidationError('일정 확인 상태가 잠겨 있습니다.')
        race.verified_at = timezone.now()
        race.verified_by = actor.get_username() or 'admin'
        race.schedule_under_review = False
        changed.extend(['verified_at', 'verified_by', 'schedule_under_review'])
    race.full_clean()
    if target_id is None:
        race.save()
    elif changed:
        if race.lock_fields_for_edit(changed):
            changed.append('locked_fields')
        with reviewed_race_edit(race, changed):
            race.save(update_fields=[*changed, 'updated_at'])
    _decide(review, InstagramRaceReview.STATUS_APPROVED, actor, note, race)
    if changed:
        transaction.on_commit(invalidate_listings, robust=True)
    return race


@transaction.atomic
def exclude_review(review_id: int, *, actor: User | AnonymousUser, note: str = '') -> InstagramRaceReview:
    actor = _staff(actor)
    review = _pending(review_id)
    _decide(review, InstagramRaceReview.STATUS_EXCLUDED, actor, note, None)
    return review

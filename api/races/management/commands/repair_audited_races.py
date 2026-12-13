"""Preview the December 2026 audit corrections. See docs/race-data-repairs.md."""

import hashlib
import json
from datetime import date, time
from typing import Any
from urllib.parse import urlsplit

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone

from accounts.models import RaceRecord
from posts.models import PostRace
from races.models import Race, RaceAlias, RacePendingChange
from races.listing_cache import invalidate_listings
from races.services.merge_races import MergeConflict, merge_races

DAEGU = '2026-여수낭도트레일'
GYEONGJU = '2026-문경새재-트레일런'
POHANG = '2026-포항-이차전지-마라톤'
DUPLICATE = '포항이차전지전국마라톤대회'
SEOUL = '제3회서울트레일런-대회'
GOLD = '2026-gold-rush-race-2'
ROMANTIC = '2027-낭만러너마라톤'
SIGNATURES = {
    DAEGU: ('2027 대구 붕어빵트레일', date(2026, 12, 6), '오월드 주차장'),
    GYEONGJU: ('경주 통포트레일', date(2026, 12, 27), '경주남산 통일전주차장'),
    POHANG: ('2026포항이차전지전국마라톤', date(2026, 9, 13), '포항운하관주차장'),
    DUPLICATE: ('2026포항이차전지전국마라톤', date(2026, 9, 13), '포항운하관주차장'),
    SEOUL: ('제3회서울트레일런 대회', date(2026, 10, 10), '시청 덕수궁돌담길'),
    GOLD: ('2026 GOLD RUSH RACE', date(2026, 5, 23), '미사경정공원'),
    ROMANTIC: ('2027 낭만러너마라톤', date(2027, 2, 20), '신정교 하부 영롱이 억새구장'),
}


def _matches(race: Race) -> bool:
    title, day, venue = SIGNATURES[race.slug]
    # A later fetch corrected the date and venue but kept the prior
    # edition's explicit 'finished' status and marathon classification.
    if race.slug == DAEGU and race.race_date == date(2027, 2, 14):
        day, venue = race.race_date, '앞산 강당골입구'
    return (race.title.strip() == title and race.race_date == day
            and ''.join(race.location.split()) == ''.join(venue.split())
            and race.auto_update_enabled and race.source != 'manual'
            and not race.verified_at and race.computed_status != 'cancelled')


def _courses(*km: int) -> list[dict[str, Any]]:
    return [{'name': f'{length}km', 'distance_meter': length * 1000} for length in km]


def _plain_fragments(rows: list[Any]) -> bool:
    # Never discard newly entered fees, cutoffs or start groups.
    return all(isinstance(d, str) or (
        isinstance(d, dict) and all(k in {'name', 'distance_meter'} or v is None for k, v in d.items())
    ) for d in rows)


def _unit_fragment(rows: list[Any]) -> bool:
    # The same fee may have been copied onto both halves of "32 km".
    suffix = rows[-1]
    if isinstance(suffix, str):
        return True
    if not isinstance(suffix, dict) or suffix.get('distance_meter') is not None:
        return False
    if any(k not in {'name', 'fee'} and v is not None for k, v in suffix.items()):
        return False
    amount = suffix.get('fee')
    return amount is None or (isinstance(rows[-2], dict) and rows[-2].get('fee') == amount)


def _changes(race: Race) -> dict[str, Any]:
    distances = race.distances or []
    names = Race.distance_names(distances)
    if not isinstance(distances, list) or len(names) != len(distances):
        return {}
    if race.slug == GYEONGJU and race.region == '경기':
        return {'region': '경북', 'schedule_under_review': True}
    if race.slug == DAEGU and race.region == '대구':
        # The old venue and date describe a different race. Never transfer a
        # participant, bookmark or post to a different edition automatically.
        linked = (race.reviews.exists() or race.participations.exists() or race.favorites.exists()
                  or RaceRecord.objects.filter(race=race).exists() or PostRace.objects.filter(race=race).exists())
        day = date(2027, 2, 14)
        if race.race_date == day:
            if (race.source != 'crawl' or race.external_id != '41744' or race.sport != 'running'
                    or race.status != 'finished' or race.start_time != time(9)
                    or race.registration_start != date(2026, 12, 1) or race.registration_end != date(2027, 2, 13)
                    or race.race_end_date or race.registration_phases or race.address
                    or race.latitude is not None or race.longitude is not None
                    or distances != _courses(22)):
                return {}
            # Never reassign linked member history to another event. A date
            # already corrected by the feed stays untouched.
            changes: dict[str, Any] = {'status': None, 'schedule_under_review': True}
            if not linked and not race.legacy_aliases.exists():
                changes.update(sport='trail_running', start_time=time(8), weather_forecast=None,
                               distances=[{**d, 'fee': 28000} for d in _courses(22, 10)])
            return changes
        if (linked or race.locked_fields or race.race_end_date or race.registration_phases or race.status
                or race.legacy_aliases.exists() or race.source != 'crawl'
                or names != ['22km'] or race.start_time != time(9) or race.registration_end != date(2026, 12, 5)
                or not _plain_fragments(distances) or race.sport != 'running'
                or race.address or race.latitude is not None or race.longitude is not None
                or race.pending_changes.filter(status='pending').exclude(
                    field_name__in=['image_path', 'course_image_uploads', 'giveaway_image_uploads'], source='crawler',
                ).exists()
                or Race.objects.filter(race_date=day, title__contains='붕어빵').exists()):
            return {'schedule_under_review': True}
        return {
            'race_date': day, 'sport': 'trail_running', 'location': '대구 남구 구민체육공원 강당골 입구',
            'start_time': time(8), 'registration_start': None, 'registration_end': date(2027, 2, 13),
            'weather_forecast': None,
            'distances': [{**d, 'fee': 28000} for d in _courses(22, 10)], 'schedule_under_review': True,
        }
    if race.slug == SEOUL and names == ['37:', '20:11'] and _plain_fragments(distances):
        return {'distances': _courses(37, 20, 11, 5, 3)}
    if race.slug == GOLD and names == ['10km', '08:00', '11:00'] and _plain_fragments(distances[1:]):
        course = distances[0] if isinstance(distances[0], dict) else _courses(10)[0]
        if course.get('start_time') or course.get('distance_meter') not in (None, 10000):
            return {}
        return {'distances': [{**course, 'distance_meter': 10000, 'start_time': start} for start in names[1:]]}
    # The feed recombined the unit while dropping only the 32km entry fee.
    # The organizer confirms 50,000 KRW for every course (hope-young.kr/join/).
    if (race.slug == ROMANTIC and race.source == 'crawl' and race.external_id == '41960'
            and names == ['21.0975km', '10km', '5km', '32km']
            and all(isinstance(d, dict) and d.get('fee') == 50000 for d in distances[:-1])
            and distances[-1] == _courses(32)[0]):
        return {'distances': [*distances[:-1], {**distances[-1], 'fee': 50000}]}
    if (race.slug == ROMANTIC and names == ['21.0975km', '10km', '5km', '32', 'km']
            and _unit_fragment(distances)):
        kept = [dict(d) if isinstance(d, dict) else {'name': d} for d in distances[:-1]]
        if kept[-1].get('distance_meter') not in (None, 32000):
            return {}
        kept[-1].update(_courses(32)[0])
        return {'distances': kept}
    return {}


def _same_event(source: Race, target: Race) -> bool:
    if source.organizer != '매일신사' or target.organizer != '매일신문사':
        return False
    # The duplicate has a half-course fee that was missing in the canonical
    # row. No other metadata or price discrepancy was in the reviewed list.
    left, right = source.distances or [], target.distances or []
    if len(left) != 3 or len(right) != 3:
        return False
    for i, (duplicate, canonical) in enumerate(zip(left, right)):
        if not isinstance(duplicate, dict) or not isinstance(canonical, dict):
            return False
        if duplicate.get('fee') not in (None, 35000) or (i == 2 and duplicate.get('fee') != 35000):
            return False
        if duplicate != canonical and not (
            i == 0 and canonical.get('fee') is None and duplicate == {**canonical, 'fee': 35000}
        ):
            return False
    return (source.source == target.source == 'crawl'
            and source.registration_end == date(2026, 8, 31) and target.registration_end == date(2026, 7, 20)
            and all(race.start_time == time(8) and race.region == '경북' and race.sport == 'running'
                    and urlsplit(race.official_url or '').hostname in ('energyrun.co.kr', 'www.energyrun.co.kr')
                    and Race.distance_names(race.distances) == ['21.0975km', '10km', '5km']
                    and not race.registration_phases and not race.locked_fields and not race.schedule_under_review
                    and not race.pending_changes.filter(status='pending').exclude(
                        source='crawler', field_name__in=['image_path', 'course_image_uploads', 'giveaway_image_uploads'],
                    ).exists()
                    for race in (source, target)))


def _value(item: Any) -> str | None:
    if item is None:
        return None
    if isinstance(item, (dict, list, bool)):
        return json.dumps(item, cls=DjangoJSONEncoder, ensure_ascii=False)
    return str(item)


def _apply(race: Race, changes: dict[str, Any]) -> None:
    now = timezone.now()
    for field, value in changes.items():
        RacePendingChange.objects.create(
            race=race, field_name=field, old_value=_value(getattr(race, field)), new_value=_value(value),
            source='audit_20261212', status='approved', reviewed_by='repair_audited_races', reviewed_at=now,
        )
        setattr(race, field, value)
    race.lock_fields_for_edit(list(changes))
    race.save(update_fields=[*changes, 'locked_fields', 'updated_at'])


class Command(BaseCommand):
    help = '12월 점검 대회 정정안을 미리 봅니다. --apply로만 저장하고 포항 병합은 --merge-pohang으로 선택합니다.'
    requires_migrations_checks = True

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--merge-pohang', action='store_true')
        parser.add_argument('--expected-preview', help='검토한 미리보기 SHA-256과 일치할 때만 저장합니다.')

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        apply = options['apply']
        candidates = {race.slug: race for race in Race.objects.select_for_update()
                      .filter(slug__in=SIGNATURES).order_by('pk')}
        races = {slug: race for slug, race in candidates.items() if _matches(race)}
        planned: dict[str, dict[str, Any]] = {}
        result: dict[str, Any] = {}
        pending = list(RacePendingChange.objects.select_for_update().filter(
            race_id__in=[r.pk for r in candidates.values()], status='pending',
        ).order_by('pk').values('id', 'race_id', 'field_name', 'source', 'old_value', 'new_value'))
        for slug, race in races.items():
            changes = {key: val for key, val in _changes(race).items() if getattr(race, key) != val}
            if not changes:
                continue
            if (any(p['race_id'] == race.pk and p['field_name'] in changes for p in pending)
                    or set(changes).intersection(race.locked_fields or [])):
                result[slug] = '검토 대기 또는 잠금으로 건너뜀'
                continue
            planned[slug] = changes
            result[slug] = {k: {'before': getattr(race, k), 'after': v} for k, v in changes.items()}

        pair: tuple[Race, Race] | None = None
        if options['merge_pohang'] and (POHANG not in races or DUPLICATE not in races):
            if DUPLICATE in candidates or not RaceAlias.objects.filter(alias=DUPLICATE, race__slug=POHANG).exists():
                raise CommandError('두 대회의 현재 정보가 점검 자료와 일치하지 않아 병합하지 않았습니다.')
        if options['merge_pohang'] and DUPLICATE in races and POHANG in races:
            source, target = races[DUPLICATE], races[POHANG]
            if not _same_event(source, target):
                raise CommandError('포항 대회 정보가 점검 당시와 달라 병합하지 않았습니다.')
            pair = source, target
            try:
                merge = merge_races(source.pk, target.pk)
            except MergeConflict as exc:
                raise CommandError(str(exc)) from exc
            # Retain both deadlines in the merge snapshot. Neither one is verified.
            planned[POHANG] = {'registration_end': None}
            if source.distances != target.distances:
                planned[POHANG]['distances'] = source.distances
            result[POHANG] = {'merged': DUPLICATE, **planned[POHANG], 'relations': merge['relations'],
                              'overlap': merge['overlapping_users_or_posts']}

        # Hash locked inputs and the actual plan. Never include member data in
        # console output. Page views do not affect the result of the repair.
        state = [{field.name: getattr(row, field.attname) for field in Race._meta.concrete_fields
                  if field.name != 'view_count'} for row in candidates.values()]
        payload = json.dumps([state, pending, result], cls=DjangoJSONEncoder, sort_keys=True)
        fingerprint = hashlib.sha256(payload.encode()).hexdigest()
        expected = options['expected_preview']
        if expected is not None and (not apply or expected != fingerprint):
            raise CommandError('미리보기 이후 정보가 바뀌었거나 승인값이 잘못되었습니다. 변경하지 않았습니다.')
        if apply and planned:
            if pair:
                source, target = pair
                try:
                    applied = merge_races(source.pk, target.pk, apply=True)
                except MergeConflict as exc:
                    raise CommandError(str(exc)) from exc
                if RaceAlias.objects.filter(
                    alias__in=[str(source.pk), DUPLICATE], race=target,
                ).count() != 2:
                    raise CommandError('포항 원본 링크 보존 실패')
                result[POHANG]['merge_log_id'] = applied['merge_log_id']
                # A proposal for the duplicate's gallery must never overwrite
                # the surviving race. Retain it as review history.
                retired = [p['id'] for p in pending if p['race_id'] == source.pk]
                now = timezone.now()
                RacePendingChange.objects.filter(pk__in=retired, status='pending').update(
                    status='superseded', reviewed_by='repair_audited_races', reviewed_at=now, updated_at=now,
                )
            for slug, changes in planned.items():
                _apply(races[slug], changes)
                stored = Race.objects.filter(pk=races[slug].pk).values(*changes).get()
                if stored != changes:
                    raise CommandError(f'{slug} 저장 검증 실패')
            if not pair:
                transaction.on_commit(invalidate_listings, robust=True)
        self.stdout.write(json.dumps({
            'apply': apply, 'fingerprint': fingerprint, 'changes': result,
            'pending_fields': {r.slug: sorted(p['field_name'] for p in pending if p['race_id'] == r.pk)
                               for r in candidates.values()},
            'not_eligible': [r.slug for r in candidates.values() if r.slug not in races],
            'locked_fields': {r.slug: r.locked_fields for r in candidates.values() if r.locked_fields},
        }, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2))

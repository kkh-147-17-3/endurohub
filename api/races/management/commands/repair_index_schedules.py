"""Reviewed schedule corrections from the December 13 annual schedule comparison."""

from datetime import date, datetime
import hashlib
import json
import re
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone

from races.listing_cache import invalidate_listings
from races.models import Race, RacePendingChange


# Never use these as a general-purpose edit interface. Each tuple contains
# the exact state we inspected and the changes supported by the organizer.
MUJU = '무주-베리-로드-트레일-덕유산'
BATCH: dict[int, tuple[dict[str, Any], dict[str, Any]]] = {
    422: (
        dict(slug=MUJU, sport='trail_running', title='0', race_date=date(2026, 2, 27),
             race_end_date=date(2026, 6, 28), registration_start=date(2026, 6, 1),
             registration_end=date(2026, 6, 19), description='.', official_url='http://rocknrun.kr',
             source='crawl', location='덕유산국립공원다목적광장'),
        dict(title='2026 무주 베리 로드 트레일 (덕유산)', race_date=date(2026, 6, 27),
             official_url='https://rocknrun.kr/program/?idx=248',
             description='덕유산국립공원 다목적광장에서 출발하는 19km 비경쟁 트레일 행사입니다. '
                         '당일 참가와 1박 2일 프로그램으로 운영됐습니다.'),
    ),
    429: (
        dict(slug='2026-어라운드-태백-그란폰도', sport='cycling', title='2026 어라운드 태백 그란폰도',
             source='manual', race_date=date(2026, 9, 1), race_end_date=None,
             registration_start=date(2026, 8, 12), registration_end=date(2026, 9, 9), description=None),
        # Keep the original record and its references. No verified 2026 date.
        dict(schedule_under_review=True, registration_start=None, registration_end=None,
             description='2026년 개최일과 접수 일정은 주최 측 확인이 필요합니다.'),
    ),
}
# The organizer's eventInfo.registDeadline agrees with paymentDeadline.
# Both editions can close early. Preserve the existing start, not inferred from the deadline.
for pk, title, event_id, venue, day, old_close, opened, deadline, capacity in (
    (721, '2027 전마협 고흥 누리호 마라톤대회', 'c0c0a4a4-eb54-4f93-a0b8-f21d9b2bd168',
     '고흥만 수변노을공원', date(2027, 2, 13), date(2027, 12, 1), date(2026, 10, 16), date(2027, 1, 1), '1,500'),
    (742, '2027 금산 인삼 웰빙 마라톤대회', '6397382b-be8d-4aee-b724-68f9fad03f29',
     '금산인삼엑스포주차장', date(2027, 3, 13), date(2027, 12, 31), date(2026, 10, 29), date(2027, 1, 31), '3,000'),
):
    page = f'mara1080.com/event/{event_id}'
    BATCH[pk] = (
        dict(slug=title.replace(' ', '-'), title=title, source='crawl', sport='running',
             location=venue, race_date=day, race_end_date=None, description=title,
             registration_start=opened, registration_end=old_close, official_url='http://' + page),
        dict(registration_end=deadline, official_url='https://' + page,
             description=f'전국마라톤협회 접수 시스템상 신청과 입금 기한은 2027년 1월 {deadline.day}일 오전 6시입니다. '
                         f'선착순 {capacity}명이 입금을 완료하면 그 전에 마감됩니다.'),
    )

# Five reversed registration periods from the full annual comparison.
# Correct only the dates. Never infer an opening from an early close or
# treat a file update, refund date or sold-out notice as a deadline.
BATCH.update({
    21: (
        dict(slug='제7회-휴먼레이스취소', title='제7회 휴먼레이스(취소)', sport='running',
             race_date=date(2026, 2, 21), registration_start=date(2025, 11, 21), registration_end=date(2005, 1, 1)),
        dict(registration_end=None),  # Cancelled. The reported 2005 deadline predates this edition.
    ),
    91: (
        # Preserve the existing review and opening date. Only the impossible
        # deadline in this particular verified version was rechecked.
        dict(verified_at=datetime.fromisoformat('2026-02-03T15:26:18+09:00'),
             slug='제15회-양천마라톤', title='제15회 양천마라톤', sport='running',
             race_date=date(2026, 4, 11), registration_start=date(2026, 1, 8), registration_end=date(2026, 1, 7)),
        dict(registration_end=None),  # https://yangcheon.newstool.co.kr/view.php?aid=17087&eid=8993
    ),
    435: (
        # https://triathlon.or.kr/events/tour/overview/?field=tour_participation_fee&mode=overview&submode=contents&tourcd=2043
        dict(slug='2026-lotte-aquathlon-롯데-아쿠아슬론-대회', title='2026 LOTTE AQUATHLON 롯데 아쿠아슬론 대회',
             sport='triathlon', race_date=date(2026, 7, 11), race_end_date=date(2026, 7, 12),
             registration_start=date(2026, 7, 6), registration_end=date(2026, 6, 30)),
        dict(registration_start=date(2026, 5, 28), registration_end=date(2026, 6, 11)),
    ),
    465: (
        dict(slug='2026-평택항마라톤', title='2026 평택항마라톤[마감]', sport='running',
             race_date=date(2026, 10, 11), registration_start=date(2026, 6, 15), registration_end=date(2026, 6, 13)),
        dict(registration_end=None),  # https://www.ptportmarathon.com/
    ),
    588: (
        dict(slug='제5회-밤섬-마라톤', title='제5회 밤섬 마라톤', sport='running',
             race_date=date(2026, 12, 13), registration_start=date(2026, 12, 6), registration_end=date(2024, 11, 10)),
        dict(registration_start=None, registration_end=date(2026, 12, 6)),  # https://bamseom.com/info/
    ),
})

BAD_DATES = {'registration_start': ('2026-06-01', '2026-11-01'),
             'registration_end': ('2026-06-19', '2026-11-10')}


def matches(race: Race, name: str, expected: Any) -> bool:
    actual = getattr(race, name)
    if name == 'verified_at' and actual is not None and timezone.is_naive(actual):
        # Match the public DRF DateTimeField representation of a legacy
        # timestamp without time zone. Never change the stored review time.
        actual = timezone.make_aware(actual, timezone.get_default_timezone())
    return bool(actual == expected)


def value(item: Any) -> str | None:
    if item is None:
        return None
    return str(item)


class Command(BaseCommand):
    help = '12월 13일 색인 점검에서 확인한 대회 일정의 정정 사항을 검토합니다.'

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--expected-preview')

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        rows = {r.pk: r for r in Race.objects.select_for_update().filter(pk__in=BATCH).order_by('pk')}
        pending = list(RacePendingChange.objects.select_for_update().filter(
            race_id__in=BATCH, status='pending').order_by('pk'))
        changes: dict[int, dict[str, Any]] = {}
        rejected = []
        preserved = []
        for key, (original, patch) in BATCH.items():
            race = rows.get(key)
            if race is None:
                raise CommandError(f'{key} missing')
            if all(matches(race, k, v) for k, v in {**original, **patch}.items()):
                continue
            mismatches = [k for k, v in original.items() if not matches(race, k, v)]
            reviewed_deadline = (key == 91 and matches(race, 'verified_at', original['verified_at'])
                                 and patch == {'registration_end': None})
            if (mismatches or race.registration_phases or race.schedule_under_review
                    or (race.verified_at and not reviewed_deadline)
                    or (key != 422 and not reviewed_deadline and set(patch).intersection(race.locked_fields or []))):
                raise CommandError(f'{key} was edited or protected. Recheck before applying. {mismatches} '
                                   f'verified_at={race.verified_at!s} locked={sorted(set(patch).intersection(race.locked_fields or []))}')
            changes[key] = patch
        for proposal in pending:
            name = proposal.field_name
            if (proposal.race_id == 422 and proposal.source == 'crawler'
                    and (proposal.old_value, proposal.new_value) == BAD_DATES.get(name)):
                rejected.append(proposal.pk)
            elif (proposal.race_id in (21, 91, 435, 465, 588)
                  and name in RacePendingChange.CRAWLER_SCHEDULE_FIELDS):
                # Report competing dates for manual comparison in the preview.
                # Approval is a separate action. Leave these proposals untouched.
                # The fingerprint below covers even hidden/non-date text.
                proposed = proposal.new_value or ''
                preserved.append({
                    'id': proposal.pk, 'race': proposal.race_id, 'field': name, 'source': proposal.source,
                    'date': proposed if re.fullmatch(r'\d{4}-\d{2}-\d{2}', proposed) else None,
                })
            elif name in BATCH[proposal.race_id][1] or name in RacePendingChange.CRAWLER_SCHEDULE_FIELDS:
                raise CommandError(f'Unexpected pending change {proposal.pk}. Review it first.')

        # Include the data behind the preview, not just the public output.
        # Viewing a race while this is being reviewed must not affect the plan.
        state = [{f.name: getattr(r, f.attname) for f in Race._meta.concrete_fields
                  if f.name != 'view_count'} for r in rows.values()]
        proposals = [(p.pk, p.race_id, p.field_name, p.source, p.old_value, p.new_value) for p in pending]
        digest = hashlib.sha256(json.dumps([state, proposals, changes, rejected], sort_keys=True,
                                           cls=DjangoJSONEncoder).encode()).hexdigest()
        apply = options['apply']
        if (apply and options['expected_preview'] != digest) or (not apply and options['expected_preview']):
            raise CommandError('The locked records differ from the approved preview. Nothing was applied.')
        if apply:
            now = timezone.now()
            for key, fields in changes.items():
                race = rows[key]
                for field, update in fields.items():
                    RacePendingChange.objects.create(
                        race=race, field_name=field, old_value=value(getattr(race, field)), new_value=value(update),
                        source='index_20261213', status='approved', reviewed_by='repair_index_schedules',
                        reviewed_at=now)
                    setattr(race, field, update)
                race.lock_fields_for_edit(list(fields))
                race.save(update_fields=[*fields, 'locked_fields', 'updated_at'])
                if Race.objects.filter(pk=key).values(*fields).get() != fields:
                    raise CommandError(f'{key}: verification failed')
            if rejected:
                RacePendingChange.objects.filter(pk__in=rejected, status='pending').update(
                    status='rejected', reviewed_by='repair_index_schedules', reviewed_at=now, updated_at=now)
            if changes or rejected:
                transaction.on_commit(invalidate_listings, robust=True)
        self.stdout.write('INDEX_RESULT ' + json.dumps(
            {'fingerprint': digest, 'applied': apply, 'changes': changes, 'reject_ids': rejected,
             'preserved': preserved},
            cls=DjangoJSONEncoder, ensure_ascii=False, sort_keys=True))

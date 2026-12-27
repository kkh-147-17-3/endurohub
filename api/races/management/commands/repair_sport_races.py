"""Fixed, operator-reviewed corrections for the 2026-12-27 source audit."""
from datetime import date, time
import hashlib
import json
from typing import Any

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone

from races.models import Race, RacePendingChange
from races.services.crawl_policy import lock_official_imports
from races.services.field_sources import TRACKED, remember
from races.services.instagram_review_decision import _check_course_removal
from races.services.official_import import matching

TRAILS = {
    779: ('2027 쿨밸리트레일레이스', '2027-07-18', '42000'),
    780: ('2027 장수 나이트 트레일', '2027-08-14', '42001'),
    782: ('장수트레일레이스 Fall with 노스페이스', '2027-09-25', '41998'),
}


SPEED = 'https://www.speedagency.kr/more.html?game_code='


def yeosu_courses(race: Race) -> dict[str, Any]:
    course = {'name': '메디오폰도 (84.9km)', 'fee': 60000, 'distance_meter': 84900}
    if (race.pk == 788 and race.title == '제13회 여수시장배 여자만 메디오폰도'
            and race.source == 'official_organizer' and race.sport == 'cycling'
            and race.source_url == race.official_url == SPEED + '120'
            and race.race_date == date(2027, 3, 27) and race.registration_end == date(2026, 12, 29)
            and race.distances == [course, *[{'name': f'{n}K', 'distance_meter': n * 1000} for n in (16, 27, 40)]]):
        return {'distances': [course]}
    return {}


def changes(race: Race) -> dict[str, Any]:
    if (race.pk == 788 and race.title == '제13회 여수시장배 여자만 메디오폰도'
            and race.source == 'official_organizer' and race.sport == 'cycling'
            and race.source_url == race.official_url == SPEED + '120'
            and race.race_date == date(2027, 3, 27) and race.registration_start == date(2026, 12, 10)
            and race.registration_end == date(2026, 12, 15) and not race.registration_phases
            and not race.registration_end_time and not race.registration_review and not race.event_review
            and race.status in (None, '', 'registration_closed') and timezone.localdate() <= date(2026, 12, 29)):
        return {'registration_end': date(2026, 12, 29), **({'status': None} if race.status else {})}
    if race.pk in TRAILS:
        title, day, number = TRAILS[race.pk]
        if (race.sport == 'running' and race.source == 'crawl' and race.title == title
                and race.race_date.isoformat() == day
                and race.source_url == f'http://www.roadrun.co.kr/schedule/view.php?no={number}'):
            return {'sport': 'trail_running'}
    return {}


def goseong() -> Race | None:
    # The organizer's poster and list disagree on registration. Keep both fields
    # empty and locked even if a later automated pass sees only one of them.
    title = '2027 WINSPACE 공룡나라 그란폰도'
    url = SPEED + '119'
    race = Race(
        title=title, slug=Race.generate_unique_slug(title), sport='cycling',
        race_date=date(2027, 4, 3), start_time=time(7, 30), location='경상남도 고성군 종합운동장',
        region='경남', source='official_organizer', source_url=url, official_url=url,
        organizer='고성군사이클연맹', status='registration_closed',
        distances=[{'name': '그란폰도 A 120km', 'fee': 70000}, {'name': '그란폰도 B 119km', 'fee': 70000}],
        locked_fields=['registration_start', 'registration_end'],
    )
    if (timezone.localdate() > race.race_date
            or Race.objects.filter(race_date__year=2027, title__contains='공룡나라').exists()
            or Race.objects.filter(race_date=race.race_date, sport='cycling', region='경남').exists()
            or matching(race, automatic=True)):
        return None
    race.full_clean()
    return race


def serialize(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, cls=DjangoJSONEncoder)


def audit_value(value: Any) -> str | None:
    if value is None:
        return None
    return serialize(value) if isinstance(value, list) else str(value)


class Command(BaseCommand):
    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--expected-preview')
        parser.add_argument('--yeosu-courses-only', action='store_true')

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> str:
        lock_official_imports()
        updates: dict[int, dict[str, Any]] = {}
        courses_only = options['yeosu_courses_only']
        races = Race.objects.select_for_update().filter(pk__in=[788] if courses_only else [*TRAILS, 788]).in_bulk()
        held = {}
        for pk, race in sorted(races.items()):
            fields = yeosu_courses(race) if courses_only else changes(race)
            if not fields:
                continue
            protected = set(fields) | {'title', 'race_date', 'race_end_date'}
            if pk == 788:
                protected.update({'status', 'registration_start', 'registration_end_time', 'registration_phases'})
            if (not race.auto_update_enabled or race.verified_at or race.computed_status in ('cancelled', 'finished')
                    or protected.intersection(race.locked_fields or [])
                    or race.pending_changes.filter(status='pending', field_name__in=protected).exists()):
                held[pk] = 'protected'
                continue
            if 'distances' in fields:
                try:
                    _check_course_removal(race, fields['distances'])
                except ValidationError:
                    held[pk] = 'linked_course'
                    continue
            updates[pk] = fields
        new = None if courses_only else goseong()
        plan = {'updates': updates, 'held': held,
                'create': {k: getattr(new, k) for k in ('title', 'race_date', 'start_time', 'location', 'status',
                                                       'distances', 'source_url', 'locked_fields')} if new else None,
                'before': {pk: {key: getattr(races[pk], key) for key in fields} for pk, fields in updates.items()}}
        fingerprint = hashlib.sha256(serialize(plan).encode()).hexdigest()
        if options['apply']:
            if options['expected_preview'] != fingerprint:
                raise CommandError('변경 대상이 달라졌거나 미리보기 확인값이 없습니다.')
            if new:
                new.save(force_insert=True)
                remember(new, [k for k in TRACKED if getattr(new, k, None)], 'official', new.source_url)
            for pk, fields in updates.items():
                race = races[pk]
                for key, value in fields.items():
                    old = getattr(race, key)
                    RacePendingChange.objects.create(
                        race=race, field_name=key, old_value=audit_value(old),
                        new_value=audit_value(value), source='audit_20261227',
                        status='approved', reviewed_by='repair_sport_races', reviewed_at=timezone.now(),
                    )
                    setattr(race, key, value)
                if 'distances' in fields:
                    race.lock_fields_for_edit(['distances'])
                    race.save(update_fields=['distances', 'locked_fields', 'updated_at'])
                    remember(race, fields, 'admin', race.source_url)
                else:
                    race.save(update_fields=[*fields, 'updated_at'])
                    remember(race, fields, 'official' if race.source == 'official_organizer' else 'roadrun', race.source_url)
        return serialize({**plan, 'fingerprint': fingerprint, 'apply': options['apply']})

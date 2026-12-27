"""Reviewed 2026-12-27 organizer guides. Never update an existing race."""
from datetime import date, time
from hashlib import sha256
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction
from django.utils import timezone

from races.management.commands.repair_sport_races import serialize
from races.models import Race
from races.services.crawl_policy import lock_official_imports
from races.services.field_sources import TRACKED, remember
from races.services.official_import import matching


def reviewed() -> dict[str, Race]:
    return {
        '백두대간': Race(
            title='2027 스캇 백두대간챌린지', sport='cycling', organizer='예천군체육회',
            race_date=date(2027, 4, 10), start_time=time(8), region='경북', location='예천군 한천체육공원',
            registration_start=date(2026, 11, 9), status='registration_closed',
            source_url='https://www.xcworks.com/sub/race.html?type=view&wrNo=20',
            distances=[{'name': 'CHALLENGE A 99.9km', 'fee': 70000}, {'name': 'CHALLENGE B 89.8km', 'fee': 70000}],
        ),
        '제주국제트레일': Race(
            title='2027 파타고니아 제주국제트레일러닝', sport='trail_running', organizer='트레일월드',
            race_date=date(2027, 4, 8), race_end_date=date(2027, 4, 11), region='제주',
            location='제주 성읍민속마을·하도해수욕장·조랑말체험공원', status='registration_closed',
            source_url='https://www.jejutrail.com/',
            distances=[{'name': '100K 스테이지'}, {'name': '36K'}, {'name': '10K'}],
        ),
        '울릉도': Race(
            title='2027 울릉도 국제 트레일러닝 대회', sport='trail_running', organizer='OSK아웃도어스포츠코리아',
            race_date=date(2027, 7, 18), start_time=time(7), region='경북', location='울릉군공설운동장',
            source_url='https://www.osk.run/46',
            distances=[{'name': '16km', 'fee': 549000}, {'name': '40km', 'fee': 599000}],
        ),
    }


class Command(BaseCommand):
    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--expected-preview')

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> str:
        lock_official_imports()
        create: dict[str, Race] = {}
        held = []
        for key, race in reviewed().items():
            race.source = 'official_organizer'
            race.official_url = race.source_url
            race.slug = Race.generate_unique_slug(race.title)
            possible = Race.objects.filter(race_date__year=2027, sport__in=[race.sport, 'running'])
            if (timezone.localdate() > race.race_date
                    or any(key in ''.join(t.split()) for t in possible.values_list('title', flat=True))
                    or possible.filter(region=race.region, race_date__range=(
                        race.race_date, race.race_end_date or race.race_date)).exists()
                    or matching(race, automatic=True)):
                held.append(key)
                continue
            race.full_clean()
            create[key] = race
        fields = ('title', 'slug', 'sport', 'race_date', 'race_end_date', 'start_time', 'location', 'region',
                  'registration_start', 'registration_end', 'status', 'distances', 'organizer', 'source_url')
        plan = {'held': held, 'create': [{k: getattr(r, k) for k in fields} for r in create.values()]}
        fingerprint = sha256(serialize(plan).encode()).hexdigest()
        if options['apply']:
            if options['expected_preview'] != fingerprint:
                raise CommandError('미리보기와 현재 등록 대상이 다릅니다.')
            for race in create.values():
                race.save(force_insert=True)
                remember(race, [k for k in TRACKED if getattr(race, k, None)], 'official', race.source_url)
        return serialize({**plan, 'fingerprint': fingerprint, 'apply': options['apply']})

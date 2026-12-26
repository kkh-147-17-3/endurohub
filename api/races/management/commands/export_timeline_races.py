import json
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from races.publication import public_races


class Command(BaseCommand):
    help = '대회 일정 수집용 공개 대회 목록 내보내기'

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument('year', type=int)
        parser.add_argument('filename', type=Path)

    def handle(self, *args: Any, **options: Any) -> None:
        races = public_races().filter(race_date__year=options['year']).order_by('pk')
        items = [
            dict(id=r.pk, title=r.title, officialUrl=r.official_url, raceDate=r.race_date,
                 raceEndDate=r.race_end_date, registrationStart=r.registration_start,
                 scheduleUnderReview=r.schedule_under_review, status=r.status)
            for r in races
        ]
        with options['filename'].open('x', encoding='utf8') as out:
            json.dump(items, out, default=str, ensure_ascii=False)
        self.stdout.write(f'{len(items)}건 추출')

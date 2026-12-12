"""Apply one operator-reviewed proposal from a trusted official-organizer preview."""
import json
from pathlib import Path
from typing import Any

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import IntegrityError

from races.models import Race
from races.services.official_import import process_entry


class Command(BaseCommand):
    help = '공식 주최사 보고서 한 건을 재검증합니다. --apply를 지정해야 저장합니다.'

    def add_arguments(self, parser: CommandParser) -> None:
        parser.allow_abbrev = False
        parser.add_argument('report', type=Path)
        parser.add_argument('--approve', required=True)
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args: Any, **options: Any) -> None:
        apply = options['apply']
        try:
            report = json.loads(Path(options['report']).read_text(encoding='utf-8'))
            bucket, race, fields = process_entry(report, options['approve'], apply=apply)
        except (OSError, AttributeError, ValueError, KeyError, TypeError, ValidationError,
                Race.DoesNotExist, IntegrityError) as exc:
            raise CommandError('보고서 형식 또는 최신 대회 정보를 확인하세요.') from exc
        result = 'already applied' if fields == [] else ('applied' if apply else 'dry-run')
        self.stdout.write(f'{result} {bucket} {options["approve"]} {race.title} ({race.race_date})')

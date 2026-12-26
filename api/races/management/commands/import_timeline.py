import json
from collections import Counter
from typing import Any

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from races.models import Race
from races.services.timeline import propose


class Command(BaseCommand):
    help = '수집된 일정 JSONL 검증. --apply 지정 시에만 검토 대기 항목 생성'

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument('filename')
        parser.add_argument('--apply', action='store_true')

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        counts: Counter[str] = Counter()
        with open(options['filename'], encoding='utf8') as stream:
            for i, line in enumerate(stream, 1):
                try:
                    counts[propose(json.loads(line))] += 1
                except (ValidationError, KeyError, ValueError, TypeError, AttributeError, Race.DoesNotExist) as exc:
                    counts['invalid'] += 1
                    self.stderr.write(f'{i}행 오류 {exc}')
        self.stdout.write(str(dict(counts)))
        if counts['invalid']:
            raise CommandError('오류가 있어 전체 반영을 취소했습니다.')
        if not options['apply']:
            transaction.set_rollback(True)
            self.stdout.write('미리보기 완료. 저장하지 않았습니다.')

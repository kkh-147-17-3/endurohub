from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from races.services.verification_schedule import dispatch


class Command(BaseCommand):
    help = '공식 홈페이지 재검증 대상 확인. --apply로 수집 큐에 등록합니다.'

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument('year', type=int)
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--llm', action='store_true', help='유료 모델로 이미지와 PDF까지 검토')

    def handle(self, *args: Any, **options: Any) -> None:
        preview = not options['apply']
        count = dispatch(options['year'], preview=preview, llm=options['llm'])
        label = '수집 대상' if preview else '수집 요청'
        self.stdout.write(f'{label} {count}건')

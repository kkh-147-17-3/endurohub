from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from races.services.reg_status import update_registration_status


class Command(BaseCommand):
    help = '마감 전 대회의 공식 페이지를 확인해 접수마감 상태를 갱신'

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            '--dry-run', action='store_true',
            help='판정만 하고 DB에는 반영하지 않음',
        )
        parser.add_argument(
            '--limit', type=int, default=None,
            help='확인할 대회 수 상한 (테스트용)',
        )

    def handle(self, *args: Any, **options: Any) -> str | None:
        summary = update_registration_status(dry_run=options['dry_run'], limit=options['limit'])
        mode = '모의 실행' if options['dry_run'] else '완료'
        self.stdout.write(self.style.SUCCESS(
            f"{mode} — 대상 {summary['total']}건 / 판정 {summary['checked']}건 / "
            f"마감 처리 {summary['closed']}건 / 변경 검토 {summary['pending']}건 / 잘못된 기간 {summary['invalid']}건 / "
            f"근거 기각 {summary['rejected_evidence']}건 / 변경 보류 {summary['skipped_locked']}건 / 오류 {summary['errors']}건"
        ))
        return None

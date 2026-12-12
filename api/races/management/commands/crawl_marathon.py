from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from races.services import MarathonCrawlerService


class Command(BaseCommand):
    help = 'Roadrun 마라톤 대회 정보를 크롤링합니다'

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            '--year', type=int, default=None,
            help='지정한 연도만 수집합니다. 생략하면 한국 시간 기준 1~8월은 올해, 9~12월은 올해와 내년을 수집합니다.',
        )
        parser.add_argument(
            '--month', type=int, default=None,
            help='크롤링할 월 (선택)',
        )
        parser.add_argument(
            '--with-details', action='store_true',
            help='각 대회의 상세 정보도 크롤링',
        )
        parser.add_argument(
            '--dry-run', action='store_true',
            help='데이터베이스에 저장하지 않고 결과만 출력',
        )

    def handle(self, *args: Any, **options: Any) -> str | None:
        service = MarathonCrawlerService()
        years = service.target_years(options['year'])
        month = options['month']
        with_details = options['with_details']
        dry_run = options['dry_run']

        self.stdout.write('마라톤 대회 정보 크롤링을 시작합니다...')
        month_str = f'{month}월' if month else '전체'

        if with_details:
            self.stdout.write('상세 정보 크롤링 모드 (시간이 더 소요됩니다)')

        if dry_run:
            self.stdout.write(self.style.WARNING(
                '--dry-run 모드: 데이터베이스에 저장하지 않습니다.'
            ))

        crawl_func = service.crawl_with_details if with_details else service.crawl
        for year in years:
            self.stdout.write(f'대상: {year}년 {month_str}')
            result = crawl_func(year=year, month=month, dry_run=dry_run)
            self._write_result(result, dry_run)
        return None

    def _write_result(self, result: dict[str, Any], dry_run: bool) -> None:
        self.stdout.write('')
        self.stdout.write(self.style.SUCCESS('크롤링이 완료되었습니다.'))
        self.stdout.write(f"전체: {result.get('total', 0)}")
        self.stdout.write(f"신규: {result.get('created', 0)}")
        self.stdout.write(f"업데이트: {result.get('updated', 0)}")
        self.stdout.write(f"스킵: {result.get('skipped', 0)}")

        if dry_run:
            races = result.get('races', [])
            preview_count = min(len(races), 10)
            if preview_count:
                self.stdout.write('')
                self.stdout.write(f'미리보기 ({preview_count}건):')
                for race in races[:preview_count]:
                    self.stdout.write(
                        f"- {race.get('race_date')} | {race.get('region')} | {race.get('title')}"
                    )

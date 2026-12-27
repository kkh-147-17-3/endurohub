from collections import Counter
from dataclasses import asdict
import json
import logging
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone

from races.services.triathlon_import import import_confirmed
from races.services.triathlon_preview import compare_events
from races.services.triathlon_source import CollectionIssue, collect_events


DISCIPLINE_LABELS = {'triathlon': '철인3종', 'duathlon': '듀애슬론', 'aquathlon': '아쿠아슬론'}


class Command(BaseCommand):
    help = '철인3종·듀애슬론·아쿠아슬론 아마추어 대회의 신규·변경·중복 후보를 읽기 전용으로 미리 봅니다.'
    # Reserved for the scheduled task. The CLI remains read-only, including --notify-admin.
    stealth_options = ('auto_import',)

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            '--year', type=int, action='append',
            help='실제 개최 연도. 반복 지정할 수 있습니다. 기본은 올해와 내년입니다.',
        )
        parser.add_argument('--format', choices=('text', 'json'), default='text', help='미리보기 출력 형식')
        parser.add_argument('--notify-admin', action='store_true', help='검토 후보와 오류를 관리자 메일로 알립니다.')
        parser.add_argument('--max-pages', type=int, help='협회 연도별로 조회할 목록 페이지 상한')

    def handle(self, *args: Any, **options: Any) -> None:
        current_year = timezone.localdate().year
        years = set(options['year'] or (current_year, current_year + 1))
        max_pages = options['max_pages']
        try:
            if max_pages is None:
                collection = collect_events(years)
            else:
                collection = collect_events(years, max_pages=max_pages)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        buckets = compare_events(collection.events)
        auto_import = options.get('auto_import') is True
        if auto_import:
            buckets = import_confirmed(collection, buckets)
        counts = {key: len(entries) for key, entries in buckets.items()}
        counts.update({kind: sum(issue.kind == kind for issue in collection.issues)
                       for kind in ('filtered', 'uncertain', 'error')})
        collected_disciplines: Counter[str] = Counter(event.discipline for event in collection.events)
        discipline_counts = {key: collected_disciplines.get(key, 0) for key in DISCIPLINE_LABELS}
        if options['format'] == 'json' or options['notify_admin']:
            if options['notify_admin']:
                imports = buckets.get('imported', [])
                updated = sum(bool(item.matches) for item in imports)
                logging.getLogger(__name__).info(
                    'race_crawl source=federation sport=triathlon found=%d created=%d updated=%d review=%d errors=%d',
                    len(collection.events), len(imports) - updated, updated,
                    counts['new'] + counts['changes'] + counts['duplicates'] + counts['uncertain'], counts['error'],
                )
            report = {
                'years': sorted(years),
                'counts': counts,
                'discipline_counts': discipline_counts,
                **{key: [asdict(entry) for entry in entries] for key, entries in buckets.items()},
                'issues': [asdict(issue) for issue in collection.issues],
            }
            serialized = json.dumps(report, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2)
            if options['notify_admin']:
                from races.tasks import notify_race_review

                notify_race_review.delay({
                    'source': 'triathlon_federation', 'checked_at': timezone.now().isoformat(),
                    **json.loads(serialized),
                })
            if options['format'] == 'json':
                self.stdout.write(serialized)
                return

        labels = {'new': '신규', 'changes': '변경', 'duplicates': '중복 후보', 'unchanged': '변경 없음', 'imported': '자동 반영',
                  'filtered': '제외', 'uncertain': '참가 자격·부문 확인 필요', 'error': '수집 오류'}
        year_text = ', '.join(str(year) for year in sorted(years))
        mode = '자동 반영' if auto_import else '읽기 전용'
        self.stdout.write(f'대한철인3종협회 아마추어 대회 미리보기 ({year_text}) · {mode}')
        self.stdout.write(' / '.join(f'{DISCIPLINE_LABELS[key]} {count}건' for key, count in discipline_counts.items()))
        self.stdout.write(' / '.join(f'{labels[key]} {count}건' for key, count in counts.items()))
        for key, entries in buckets.items():
            if not entries or key in ('unchanged', 'imported'):
                continue
            self.stdout.write(f'\n[{labels[key]}]')
            for entry in entries:
                event = entry.event
                race_period = str(event.race_date)
                if event.race_end_date:
                    race_period += f' ~ {event.race_end_date}'
                discipline = DISCIPLINE_LABELS[event.discipline]
                self.stdout.write(f'- [{discipline}] {race_period} | {event.title} | {event.location}')
                self.stdout.write(f'  출처 {event.source_url}')
                self.stdout.write(f'  근거 {event.evidence} ({event.evidence_url})')
                for match in entry.matches:
                    self.stdout.write(f'  기존 #{match.id} {match.title} ({match.race_date}, {match.slug})')
                for field, change in entry.changes.items():
                    self.stdout.write(f'  {field}  {change.old} → {change.new}')
        self._write_issues(collection.issues, labels)

    def _write_issues(self, issues: list[CollectionIssue], labels: dict[str, str]) -> None:
        for issue in issues:
            self.stdout.write(f'[{labels[issue.kind]}] {issue.message} ({issue.source_url})')

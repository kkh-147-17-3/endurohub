from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from itertools import groupby
from operator import itemgetter
from typing import Any
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from core.models import AnalyticsEvent

KST = ZoneInfo('Asia/Seoul')
SURFACES = ('home', 'detail')
SMOKE_SESSION_PREFIX = 'qa-first-card-'


@dataclass
class Browsers:
    exposed: int = 0
    clicked: int = 0
    eligible: int = 0
    returned: int = 0


def rate(count: int, total: int) -> str:
    return f'{count / total:.1%}' if total else '—'


class Command(BaseCommand):
    help = '추천을 본 브라우저의 24시간 내 클릭률과 1~7일 내 대회 상세 재방문율을 집계합니다.'

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument('--days', type=int, default=28, help='오늘을 포함한 집계 일수 (KST, 기본 28일)')

    def handle(self, *args: Any, **options: Any) -> None:
        days = options['days']
        if days < 1:
            raise CommandError('--days는 1 이상이어야 합니다.')
        now = timezone.now().astimezone(KST)
        start = datetime.combine(now.date() - timedelta(days=days - 1), time.min, KST)
        events = (
            AnalyticsEvent.objects.filter(
                event_type__in=('recommendation_impression', 'recommendation_click', 'race_view'),
                item_type='race', created_at__range=(start, now),
            )
            .exclude(session_id='').exclude(item_id='')
            .exclude(session_id__startswith=SMOKE_SESSION_PREFIX)
            .order_by('session_id', 'created_at', 'pk')
            .values_list('session_id', 'event_type', 'item_id', 'properties__surface', 'created_at')
            .iterator()
        )
        totals = {surface: Browsers() for surface in ('전체', *SURFACES)}
        # 시간순으로 한 브라우저씩 처리해 상세 조회 이력을 메모리에 쌓지 않는다.
        for session, rows in groupby(events, key=itemgetter(0)):
            if not session.strip():
                continue
            first: dict[str, date] = {}
            last_seen: dict[tuple[str, str], datetime] = {}
            clicked: set[str] = set()
            views: set[date] = set()
            for _, kind, item, surface, at in rows:
                day = at.astimezone(KST).date()
                if kind == 'race_view':
                    views.add(day)
                elif surface in SURFACES:
                    key = surface, item
                    if kind == 'recommendation_impression':
                        first.setdefault(surface, day)
                        first.setdefault('전체', day)
                        last_seen[key] = at
                    elif key in last_seen and at - last_seen[key] <= timedelta(hours=24):
                        clicked.update((surface, '전체'))

            for surface, day in first.items():
                counts = totals[surface]
                counts.exposed += 1
                counts.clicked += int(surface in clicked)
                if (now.date() - day).days > 7:
                    counts.eligible += 1
                    counts.returned += int(any(1 <= (view - day).days <= 7 for view in views))

        self.stdout.write(f'{start:%Y-%m-%d} ~ {now:%Y-%m-%d %H:%M} KST')
        self.stdout.write('화면\t노출 브라우저\t클릭 브라우저\t24시간 내 클릭률\t1~7일 재방문/관찰 완료\t재방문율')
        for surface, counts in totals.items():
            self.stdout.write(
                f'{surface}\t{counts.exposed}\t{counts.clicked}\t{rate(counts.clicked, counts.exposed)}\t'
                f'{counts.returned}/{counts.eligible}\t{rate(counts.returned, counts.eligible)}'
            )

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from itertools import groupby
from operator import itemgetter
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from core.models import AnalyticsEvent

from .recommendation_report import KST, SMOKE_SESSION_PREFIX, rate

IMPRESSION = 'recommendation_impression'
CLICK = 'recommendation_click'
ARRIVAL = 'recommendation_arrival'
WINDOW = timedelta(hours=24)


@dataclass
class Browsers:
    exposed: int = 0
    eligible: int = 0
    clicked: int = 0
    arrived: int = 0
    first_seen: int = 0
    first_clicked: int = 0
    all_arrived: int = 0

    def add_browser(self, rows: Iterable[tuple]) -> None:
        """한 그룹의 한 브라우저를 시간순으로 읽어 각 지표에 한 번씩 반영한다."""
        eligible_seen = clicked = arrived = all_arrived = False
        first_seen = first_clicked = False
        seen: dict[tuple, datetime] = {}
        clicks: dict[tuple, datetime] = {}
        for _, _, kind, item, props, at in rows:
            eligible = props.get('eligible')
            if type(eligible) is not bool or (eligible and props['strategy'] != 'related'):
                continue
            position = props['position']
            key = (props['list_id'], props['source_id'], item, props['strategy'], position, eligible)
            if kind == IMPRESSION:
                seen[key] = at
                eligible_seen |= eligible
                first_seen |= eligible and position == 1
                continue

            click_id = props.get('click_id')
            if not click_id:
                continue
            action = (key, click_id)
            if kind == CLICK and key in seen and at - seen[key] <= WINDOW:
                # 이후 같은 카드가 재노출되어도 도착 인정 기한은 클릭 당시 노출 기준이다.
                clicks.setdefault(action, seen[key])
                clicked |= eligible
                first_clicked |= eligible and position == 1
            elif kind == ARRIVAL and action in clicks and at - clicks[action] <= WINDOW:
                all_arrived = True
                arrived |= eligible

        self.exposed += bool(seen)
        self.eligible += eligible_seen
        self.clicked += clicked
        self.arrived += arrived
        self.first_seen += first_seen
        self.first_clicked += first_clicked
        self.all_arrived += all_arrived


class Command(BaseCommand):
    help = '대회 상세 첫 추천 카드 실험의 브라우저별 참여율, 클릭률과 상세 도착률을 집계합니다.'

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument('--days', type=int, default=28, help='오늘을 포함한 집계 일수 (KST, 기본 28일)')

    def handle(self, *args: Any, **options: Any) -> None:
        if options['days'] < 1:
            raise CommandError('--days는 1 이상이어야 합니다.')
        now = timezone.now().astimezone(KST)
        start = datetime.combine(now.date() - timedelta(days=options['days'] - 1), time.min, KST)
        totals = {'A': Browsers(), 'B': Browsers()}
        events = (
            AnalyticsEvent.objects.filter(
                event_type__in=(IMPRESSION, CLICK, ARRIVAL), item_type='race', created_at__range=(start, now),
                properties__experiment='detail_first_v1', properties__surface='detail',
                properties__strategy__in=('nearby', 'related'), properties__variant__in=tuple(totals),
                properties__scope='all', properties__sort='recommended',
            )
            .exclude(session_id='').exclude(item_id='')
            .exclude(session_id__startswith=SMOKE_SESSION_PREFIX)
            .order_by('session_id', 'properties__variant', 'created_at', 'pk')
            .values_list('session_id', 'properties__variant', 'event_type', 'item_id', 'properties', 'created_at')
            .iterator()
        )
        for (browser, arm), rows in groupby(events, key=itemgetter(0, 1)):
            if not browser.strip():
                continue
            totals[arm].add_browser(rows)

        self.stdout.write(f'{start:%Y-%m-%d} ~ {now:%Y-%m-%d %H:%M} KST · detail_first_v1 · 전국 추천순')
        self.stdout.write(
            '그룹\t노출 브라우저\t실험 대상\t대상 비율\t클릭\t클릭률\t상세 도착\t도착률\t첫 카드 노출\t첫 카드 클릭\t첫 카드 클릭률'
            '\t전체 상세 도착\t전체 도착률'
        )
        for arm, c in totals.items():
            self.stdout.write(
                f'{arm}\t{c.exposed}\t{c.eligible}\t{rate(c.eligible, c.exposed)}\t'
                f'{c.clicked}\t{rate(c.clicked, c.eligible)}\t{c.arrived}\t{rate(c.arrived, c.eligible)}\t'
                f'{c.first_seen}\t{c.first_clicked}\t{rate(c.first_clicked, c.first_seen)}\t'
                f'{c.all_arrived}\t{rate(c.all_arrived, c.exposed)}'
            )

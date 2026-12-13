"""Admin dashboard template tags.

Renders aggregate browser activity and a registered user × day matrix
on the Unfold admin home (`/dj-admin/`). Kept as an inclusion tag so it works with the
default admin site without swapping in UnfoldAdminSite.
"""
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django import template
from django.contrib.auth import get_user_model
from django.db.models import Count, Q, QuerySet
from django.db.models.functions import TruncDate
from django.urls import reverse
from django.utils import timezone

from core.analytics import BROWSER_ACTIONS, BROWSER_EVENTS, RACE_ACTIONS
from core.models import AnalyticsEvent

register = template.Library()

KST = ZoneInfo('Asia/Seoul')
DAILY_GOAL = 100
TREND_DAYS = 7
BROWSER_WINDOW_DAYS = 30
WINDOW_DAYS = 14
ACCENT = (67, 165, 100)  # #43a564


def _daily_activity(events: QuerySet[AnalyticsEvent], today: date) -> dict[str, Any]:
    views = events.filter(event_type='page_view')
    # An indexed first row distinguishes unmeasured dates from days with no traffic,
    # even when the last page view falls outside both reporting windows.
    first = views.order_by('created_at').values_list('created_at', flat=True).first()
    started = timezone.localdate(first, KST) if first else None
    start = today - timedelta(days=TREND_DAYS)
    rows = (
        views.filter(created_at__gte=datetime.combine(start, time.min, KST))
        .annotate(day=TruncDate('created_at', tzinfo=KST))
        .values('day')
        .annotate(total=Count('session_id', distinct=True))
    )
    counts = {row['day']: row['total'] for row in rows} if started else {}

    def count(day: date) -> int | None:
        return counts.get(day, 0) if started and day >= started else None

    days = [start + timedelta(days=i) for i in range(TREND_DAYS)]
    trend = [(day, count(day)) for day in days]
    measured = [total for _, total in trend if total is not None]
    current = count(today)
    yesterday = trend[-1][1]
    previous = trend[-2][1]
    change = yesterday - previous if yesterday is not None and previous is not None else None
    return {
        'started': started,
        'goal': DAILY_GOAL,
        'today': current,
        'today_gap': max(DAILY_GOAL - current, 0) if current is not None else None,
        'yesterday': yesterday,
        'yesterday_gap': max(DAILY_GOAL - yesterday, 0) if yesterday is not None else None,
        'change': change,
        'trend': trend,
        'goal_days': sum(value >= DAILY_GOAL for value in measured),
        'measured_days': len(measured),
    }


@register.inclusion_tag('admin/analytics_browsers.html')
def analytics_browsers() -> dict[str, Any]:
    now = timezone.now()
    today = timezone.localdate(now, KST)
    start = today - timedelta(days=BROWSER_WINDOW_DAYS - 1)
    events = AnalyticsEvent.objects.filter(created_at__lte=now).exclude(session_id='')
    page_view = Q(event_type='page_view')
    # 한 브라우저의 여러 페이지 조회나 반복 클릭은 지표별로 한 번만 센다.
    browsers = (
        events.filter(
            created_at__gte=datetime.combine(start, time.min, KST),
            event_type__in=BROWSER_EVENTS,
        )
        .values('session_id')
        .annotate(
            visit_days=Count(TruncDate('created_at', tzinfo=KST), filter=page_view, distinct=True),
            detail_hits=Count('pk', filter=page_view & Q(properties__section='race_detail')),
            **{f'{action}_hits': Count('pk', filter=Q(event_type=action)) for action in BROWSER_ACTIONS},
        )
        .filter(visit_days__gt=0)
    )
    counts = browsers.aggregate(
        active=Count('session_id'),
        returning=Count('session_id', filter=Q(visit_days__gte=2)),
        **{key: Count('session_id', filter=Q(**{f'{key}_hits__gt': 0})) for key in ('detail', *BROWSER_ACTIONS)},
    )
    return {
        'daily': _daily_activity(events, today),
        'start_date': start,
        'end_date': today,
        'window_days': BROWSER_WINDOW_DAYS,
        'active': counts['active'],
        'race_metrics': [(label, counts[key]) for key, label in RACE_ACTIONS.items()],
        'metrics': [
            ('이틀 이상 방문', counts['returning']),
            ('대회 상세 조회', counts['detail']),
            ('기기에 관심 대회 저장', counts['guest_favorite_add']),
            ('계정으로 가져오기', counts['guest_favorite_import']),
            ('다른 달 찾기', counts['calendar_expand_search']),
            ('홈 접수 일정 선택', counts['registration_schedule_click']),
            ('접수 링크 클릭', counts['register_click']),
        ],
    }


def _cell(count: int, max_count: int) -> dict[str, Any]:
    """Build a heatmap cell (count + background color)."""
    if not count:
        return {'count': 0, 'bg': 'transparent', 'fg': '#9ca3af'}
    ratio = count / max_count if max_count else 0
    alpha = round(0.12 + 0.78 * ratio, 3)
    r, g, b = ACCENT
    return {
        'count': count,
        'bg': f'rgba({r},{g},{b},{alpha})',
        'fg': '#ffffff' if ratio > 0.55 else '#14532d',
    }


@register.inclusion_tag('admin/analytics_user_matrix.html')
def analytics_user_matrix() -> dict[str, Any]:
    tz = timezone.get_current_timezone()
    today = timezone.localdate()
    start_date = today - timedelta(days=WINDOW_DAYS - 1)
    days = [start_date + timedelta(days=i) for i in range(WINDOW_DAYS)]

    # Events per (registered user, local day) within the window.
    agg = (
        AnalyticsEvent.objects
        .filter(user__isnull=False, created_at__date__gte=start_date)
        .annotate(day=TruncDate('created_at', tzinfo=tz))
        .values('user_id', 'day')
        .annotate(c=Count('id'))
    )

    counts: dict[int, dict[date, int]] = {}   # user_id -> {day: count}
    totals: dict[int, int] = {}   # user_id -> total
    max_count = 0
    for r in agg:
        counts.setdefault(r['user_id'], {})[r['day']] = r['c']
        totals[r['user_id']] = totals.get(r['user_id'], 0) + r['c']
        if r['c'] > max_count:
            max_count = r['c']

    User = get_user_model()
    user_labels = {}
    for u in User.objects.filter(pk__in=counts.keys()):
        user_labels[u.pk] = u.email or u.get_username() or f'user#{u.pk}'

    rows = []
    for uid in sorted(counts, key=lambda k: totals.get(k, 0), reverse=True):
        try:
            change_url = reverse('admin:auth_user_change', args=[uid])
        except Exception:
            change_url = ''
        rows.append({
            'label': user_labels.get(uid, f'user#{uid}'),
            'url': change_url,
            'cells': [_cell(counts[uid].get(d, 0), max_count) for d in days],
            'total': totals[uid],
        })

    col_totals = [sum(counts.get(uid, {}).get(d, 0) for uid in counts) for d in days]

    return {
        'days': days,
        'rows': rows,
        'col_totals': col_totals,
        'grand_total': sum(totals.values()),
        'user_count': len(rows),
        'window_days': WINDOW_DAYS,
        'start_date': start_date,
        'end_date': today,
    }

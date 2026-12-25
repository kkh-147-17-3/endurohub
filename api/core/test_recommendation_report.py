from datetime import datetime, timedelta
from io import StringIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test.utils import CaptureQueriesContext

from core.models import AnalyticsEvent

pytestmark = pytest.mark.django_db
NOW = datetime(2026, 12, 12, 11, tzinfo=ZoneInfo('Asia/Seoul'))
IMPRESSION = 'recommendation_impression'
CLICK = 'recommendation_click'


def event(session: str, kind: str, at: datetime, surface: str = 'home', item: str = '12345') -> None:
    row = AnalyticsEvent.objects.create(
        session_id=session, event_type=kind, item_type='race', item_id=item,
        properties={} if kind == 'race_view' else {'surface': surface},
    )
    AnalyticsEvent.objects.filter(pk=row.pk).update(created_at=at)


def report(*args: str) -> str:
    output = StringIO()
    with patch('django.utils.timezone.now', return_value=NOW):
        call_command('recommendation_report', *args, stdout=output)
    return output.getvalue()


def test_clicks_require_a_matching_prior_impression_and_count_each_browser_once() -> None:
    start = NOW - timedelta(days=2)
    later = start + timedelta(hours=24)
    event('browser-1', IMPRESSION, start)
    event('browser-1', CLICK, later)
    event('browser-1', CLICK, later)
    event('browser-1', IMPRESSION, start, 'detail')
    event('browser-1', CLICK, later, 'detail')
    event('browser-2', CLICK, start - timedelta(seconds=1))
    event('browser-2', IMPRESSION, start)
    event('browser-2', CLICK, later, 'detail')
    event('browser-2', CLICK, later, item='54321')
    event('browser-2', CLICK, later + timedelta(seconds=1))
    event('browser-3', CLICK, later)
    event('browser-4', IMPRESSION, start, 'unknown')
    event('', IMPRESSION, start)

    with CaptureQueriesContext(connection) as queries:
        result = report()
    assert len(queries) == 1
    assert result.startswith('2026-11-15 ~ 2026-12-12 11:00 KST')
    assert '전체\t2\t1\t50.0%\t0/0\t—' in result
    assert 'home\t2\t1\t50.0%\t0/0\t—' in result
    assert 'detail\t1\t1\t100.0%\t0/0\t—' in result
    assert 'browser-' not in result and '12345' not in result


def test_return_uses_first_exposure_and_seven_complete_kst_calendar_days() -> None:
    first = NOW.replace(day=1, hour=0)
    event('outside', IMPRESSION, first - timedelta(seconds=1))
    event('day1', IMPRESSION, first.replace(hour=23, minute=59))
    event('day1', 'race_view', first + timedelta(days=1), item='456')
    event('day7', IMPRESSION, first)
    event('day7', 'race_view', first + timedelta(days=7, hours=23))
    event('late', IMPRESSION, first)
    event('late', IMPRESSION, first + timedelta(days=4))
    event('late', 'race_view', first + timedelta(days=8))
    event('same', IMPRESSION, first)
    event('same', 'race_view', first + timedelta(hours=20))
    event('partial', IMPRESSION, NOW - timedelta(days=7))
    event('partial', 'race_view', NOW)
    event('future', IMPRESSION, NOW + timedelta(minutes=1))

    assert '전체\t5\t0\t0.0%\t2/4\t50.0%' in report('--days', '12')


def test_empty_period_and_invalid_days() -> None:
    assert '전체\t0\t0\t—\t0/0\t—' in report()
    with pytest.raises(CommandError, match='--days'):
        report('--days', '0')


def test_browser_beacon_preserves_order_and_only_keeps_placement_data() -> None:
    from rest_framework.test import APIClient

    client = APIClient()
    client.cookies['ehub_sid'] = 'browser'
    props = {'surface': 'home', 'strategy': 'popular', 'position': 2, 'item_id': '4', 'item_type': 'race'}
    batch = [
        {'event_type': IMPRESSION, 'properties': {**props, 'page_path': '/private', 'query': 'private'}},
        {'event_type': CLICK, 'properties': props},
        {'event_type': CLICK, 'properties': {**props, 'position': 0}},
        {'event_type': CLICK, 'properties': {**props, 'surface': 'other'}},
    ]
    response = client.post('/api/v1/events/', batch, format='json')
    assert response.json()['saved'] == 2
    rows = list(AnalyticsEvent.objects.order_by('created_at', 'pk'))
    assert [r.event_type for r in rows] == [IMPRESSION, CLICK]
    for row in rows:
        assert row.properties == {'surface': 'home', 'strategy': 'popular', 'position': 2}
        assert row.item_id == '4' and row.item_type == 'race' and row.session_id == 'browser'
        assert not row.ip_hash and row.user_id is None
    assert client.post('/api/v1/events/', batch, format='json', HTTP_USER_AGENT='Googlebot').json()['saved'] == 0


@pytest.mark.parametrize('strategy', ['next_edition', 'nearby'])
def test_top_recommendations_are_attributed_only_to_detail(strategy: str) -> None:
    from rest_framework.test import APIClient

    client = APIClient()
    client.cookies['ehub_sid'] = 'browser'
    props = {'strategy': strategy, 'position': 1, 'item_id': '23', 'item_type': 'race'}
    batch = [
        {'event_type': IMPRESSION, 'properties': {**props, 'surface': 'detail'}},
        {'event_type': CLICK, 'properties': {**props, 'surface': 'detail'}},
        {'event_type': CLICK, 'properties': {**props, 'surface': 'home'}},
    ]
    assert client.post('/api/v1/events/', batch, format='json').json()['saved'] == 2
    assert AnalyticsEvent.objects.filter(properties__surface='detail', properties__strategy=strategy).count() == 2


@pytest.mark.parametrize(('surface', 'strategy', 'limit'), [
    ('detail', 'related', 9),
    ('detail', 'nearby', 9),
    ('detail', 'next_edition', 6),
    ('home', 'popular', 6),
    ('home', 'personalized', 6),
])
def test_only_combined_detail_list_accepts_positions_seven_to_nine(
    surface: str, strategy: str, limit: int,
) -> None:
    from rest_framework.test import APIClient

    client = APIClient()
    client.cookies['ehub_sid'] = 'browser'
    props = {'surface': surface, 'strategy': strategy, 'item_id': '23', 'item_type': 'race'}
    batch = [
        {'event_type': kind, 'properties': {**props, 'position': position}}
        for position in range(6, 11)
        for kind in (IMPRESSION, CLICK)
    ]
    response = client.post('/api/v1/events/', batch, format='json')
    expected = [(kind, position) for position in range(6, limit + 1) for kind in (IMPRESSION, CLICK)]
    assert response.json()['saved'] == len(expected)
    rows = AnalyticsEvent.objects.order_by('pk')
    assert [(row.event_type, row.properties['position']) for row in rows] == expected

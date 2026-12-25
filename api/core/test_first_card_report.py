from datetime import datetime, timedelta
from io import StringIO
from typing import Any
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test.utils import CaptureQueriesContext

from core.models import AnalyticsEvent

pytestmark = pytest.mark.django_db
NOW = datetime(2026, 12, 24, 11, tzinfo=ZoneInfo('Asia/Seoul'))
LIST = str(uuid4())
CLICK = str(uuid4())


def event(browser: str, kind: str = 'impression', *, item: str = '4782', at: datetime = NOW, **fields: Any) -> None:
    props = {
        'experiment': 'detail_first_v1', 'variant': 'A', 'eligible': True,
        'surface': 'detail', 'strategy': 'related', 'scope': 'all', 'sort': 'recommended',
        'list_id': LIST, 'source_id': '11', 'position': 1, 'original_position': 1,
    }
    if kind != 'impression':
        props['click_id'] = CLICK
    row = AnalyticsEvent.objects.create(
        session_id=browser, event_type=f'recommendation_{kind}', item_type='race',
        item_id=item, properties={**props, **fields},
    )
    AnalyticsEvent.objects.filter(pk=row.pk).update(created_at=at)


def report(*args: str) -> str:
    output = StringIO()
    with patch('django.utils.timezone.now', return_value=NOW):
        call_command('first_card_report', *args, stdout=output)
    return output.getvalue()


@pytest.mark.parametrize('name', ['first_card_report', 'recommendation_report'])
def test_production_smoke_sessions_do_not_change_recommendation_metrics(name: str) -> None:
    event('ordinary-browser')
    with patch('django.utils.timezone.now', return_value=NOW):
        before, after = StringIO(), StringIO()
        call_command(name, stdout=before)
        for kind in ('impression', 'click', 'arrival'):
            event('qa-first-card-' + LIST, kind)
        call_command(name, stdout=after)
    assert after.getvalue() == before.getvalue()


def test_counts_unique_exposed_and_eligible_browsers_in_each_arm() -> None:
    start = NOW.replace(day=1, hour=0) - timedelta(days=4)
    event('before', at=start - timedelta(seconds=1))
    event('after', at=NOW + timedelta(seconds=1))
    event('browser-1', eligible=False, at=start)
    event('browser-2')
    event('browser-2', list_id=str(uuid4()), eligible=False)
    event('browser-2', position=2, original_position=2)
    event('browser-3', position=2, variant='B')
    for fields in ({'experiment': None}, {'scope': 'nearby'}, {'sort': 'deadline'},
                   {'sort': 'date'}, {'surface': 'home'}, {'strategy': 'next_edition'}):
        event('irrelevant', **fields)

    with CaptureQueriesContext(connection) as queries:
        text = report()
    assert len(queries) == 1
    assert text.startswith('2026-11-27 ~ 2026-12-24 11:00 KST')
    assert 'A\t2\t1\t50.0%\t0\t0.0%\t0\t0.0%\t1\t0\t0.0%' in text
    assert 'B\t1\t1\t100.0%\t0\t0.0%\t0\t0.0%\t0\t0\t—' in text
    assert 'browser-' not in text and '4782' not in text and LIST not in text
    assert 'A\t1\t1\t100.0%' in report('--days', '1')
    with pytest.raises(CommandError, match='--days'):
        report('--days', '0')


def test_clicks_require_a_matching_eligible_exposure_within_24_hours() -> None:
    start = NOW - timedelta(days=1)
    event('first', at=start)
    event('first', 'click')
    event('first', 'click', click_id=str(uuid4()))
    for kind in ('impression', 'click'):
        event('sixth', kind, variant='B', position=6, original_position=5)
        event('ninth', kind, variant='B', position=9, original_position=9, strategy='nearby', eligible=False)
        event('invalid-nearby', kind, variant='B', strategy='nearby', eligible=True)
    event('unmatched', 'click')
    event('unmatched')
    for mismatch in ({'item': '32'}, {'source_id': '23'}, {'position': 2}, {'variant': 'B'},
                     {'list_id': str(uuid4())}, {'strategy': 'nearby'}, {'eligible': False}):
        event('unmatched', 'click', **mismatch)
    event('new-browser', 'click')
    event('late', at=start - timedelta(seconds=1))
    event('late', 'click')
    event('unchanged', eligible=False)
    event('unchanged', 'click', eligible=False)

    text = report()
    assert 'A\t4\t3\t75.0%\t1\t33.3%\t0\t0.0%\t3\t1\t33.3%' in text
    assert 'B\t2\t1\t50.0%\t1\t100.0%\t0\t0.0%\t0\t0\t—' in text


def test_arrivals_match_the_exact_click_and_use_its_original_exposure_deadline() -> None:
    start = NOW - timedelta(days=1)
    event('arrived', at=start, position=3)
    event('arrived', 'click', at=start, position=3)
    event('arrived', 'arrival', position=3)
    event('arrived', 'arrival', position=3)
    event('before-click')
    event('before-click', 'arrival')
    event('before-click', 'click')
    event('wrong-click')
    event('wrong-click', 'click')
    event('wrong-click', 'arrival', click_id=str(uuid4()))
    event('wrong-click', 'arrival', list_id=str(uuid4()))
    event('wrong-click', 'arrival', item='999')
    event('wrong-click', 'arrival', variant='B')
    event('without-click')
    event('without-click', 'arrival')
    event('late', at=start - timedelta(seconds=1))
    event('late', 'click', at=start)
    event('late', at=NOW)
    event('late', 'arrival')
    event('no-id')
    event('no-id', 'click', click_id='')
    event('no-id', 'arrival', click_id='')

    text = report()
    assert 'A\t6\t6\t100.0%\t4\t66.7%\t1\t16.7%\t5\t3\t60.0%' in text
    assert 'B\t0\t0\t—\t0\t—\t0\t—\t0\t0\t—' in text


def test_overall_arrival_includes_unchanged_lists_without_crossing_eligibility() -> None:
    for kind in ('impression', 'click', 'arrival', 'arrival'):
        event('both', kind)
        event('both', kind, eligible=False, item='42', position=2, original_position=2)
        event('ninth', kind, variant='B', position=9, original_position=9, strategy='nearby', eligible=False)
    event('changed-on-click')
    event('changed-on-click', 'click', eligible=False)
    event('changed-on-click', 'arrival', eligible=False)
    event('changed-on-arrival', eligible=False)
    event('changed-on-arrival', 'click', eligible=False)
    event('changed-on-arrival', 'arrival')
    event('changed-on-arrival', 'arrival', eligible=False, click_id=str(uuid4()))

    _, header, a, b = report().splitlines()
    assert header.endswith('\t전체 상세 도착\t전체 도착률')
    assert a == 'A\t3\t2\t66.7%\t1\t50.0%\t1\t50.0%\t2\t1\t50.0%\t1\t33.3%'
    assert b == 'B\t1\t0\t0.0%\t0\t—\t0\t—\t0\t0\t—\t1\t100.0%'

from uuid import uuid4

import pytest
from rest_framework.test import APIClient

from core.models import AnalyticsEvent

pytestmark = pytest.mark.django_db
CLICK_ID = str(uuid4())
PLACEMENT = {'surface': 'detail', 'strategy': 'related', 'position': 1}
EXPERIMENT = {
    'experiment': 'detail_first_v1', 'variant': 'B', 'eligible': True,
    'scope': 'all', 'sort': 'recommended', 'list_id': str(uuid4()),
    'source_id': '123', 'original_position': 9,
}


@pytest.fixture
def browser() -> APIClient:
    client = APIClient()
    client.cookies['ehub_sid'] = 'browser'
    return client


def event(kind: str, **fields: object) -> dict:
    return {
        'event_type': f'recommendation_{kind}',
        'properties': {'item_type': 'race', 'item_id': '456', **PLACEMENT, **fields},
    }


@pytest.mark.parametrize('optional', [{}, {'days_left': 0}, {'days_left': 365}])
def test_experiment_preserves_only_placement_and_attribution_fields(browser: APIClient, optional: dict) -> None:
    context = {**EXPERIMENT, **optional}
    clicked = {**context, 'click_id': CLICK_ID}
    batch = [event(kind, **clicked, query='private', page_path='/private')
             for kind in ('impression', 'click', 'arrival')]
    assert browser.post('/api/v1/events/', batch, format='json').json()['saved'] == 3
    rows = list(AnalyticsEvent.objects.order_by('pk'))
    assert [row.event_type for row in rows] == [entry['event_type'] for entry in batch]
    assert [row.properties for row in rows] == [
        {**PLACEMENT, **context}, {**PLACEMENT, **clicked}, {**PLACEMENT, **clicked},
    ]
    for row in rows:
        assert row.session_id == 'browser' and row.item_id == '456' and row.item_type == 'race'
        assert not row.ip_hash and row.user_id is None


def test_legacy_events_drop_experiment_fields_and_cannot_record_arrivals(browser: APIClient) -> None:
    batch = [event(kind, variant='A', list_id=EXPERIMENT['list_id'], click_id=CLICK_ID, days_left=2)
             for kind in ('impression', 'click', 'arrival')]
    assert browser.post('/api/v1/events/', batch, format='json').json()['saved'] == 2
    assert list(AnalyticsEvent.objects.order_by('pk').values_list('event_type', 'properties')) == [
        ('recommendation_impression', PLACEMENT), ('recommendation_click', PLACEMENT),
    ]


@pytest.mark.parametrize('scope, order', [
    ('all', 'recommended'), ('all', 'deadline'), ('all', 'date'), ('nearby', 'recommended'),
])
def test_ineligible_context_is_preserved(browser: APIClient, scope: str, order: str) -> None:
    props = {
        **EXPERIMENT, 'eligible': False, 'variant': 'A', 'scope': scope, 'sort': order,
        'strategy': 'nearby', 'position': 9, 'original_position': 1, 'click_id': CLICK_ID,
    }
    assert browser.post('/api/v1/events/', event('arrival', **props), format='json').json()['saved'] == 1
    assert AnalyticsEvent.objects.get().properties == {**PLACEMENT, **props}


@pytest.mark.parametrize('invalid', [
    {'experiment': None}, {'experiment': 'unknown'}, {'strategy': 'next_edition'},
    {'surface': 'home', 'strategy': 'popular'}, {'variant': 'C'}, {'eligible': 1},
    {'scope': 'nearby'}, {'strategy': 'nearby'}, {'sort': 'deadline'}, {'sort': 'date'},
    {'scope': 'invalid', 'eligible': False}, {'sort': [], 'eligible': False},
    {'list_id': 1}, {'list_id': uuid4().hex}, {'list_id': 'x' * 36},
    {'item_id': 456}, {'source_id': 123}, {'source_id': '0'}, {'source_id': '-1'},
    {'source_id': '１'}, {'source_id': '1' * 20}, {'original_position': 0},
    {'original_position': 10}, {'original_position': True}, {'original_position': '1'},
    {'days_left': -1}, {'days_left': True}, {'days_left': 1.5}, {'days_left': '7'}, {'days_left': None},
])
def test_invalid_experiment_is_rejected_instead_of_saved_as_legacy(browser: APIClient, invalid: dict) -> None:
    props = {**EXPERIMENT, **invalid}
    batch = [event('impression', **props), event('click', **props, click_id=CLICK_ID),
             event('arrival', **props, click_id=CLICK_ID)]
    assert browser.post('/api/v1/events/', batch, format='json').json()['saved'] == 0
    assert not AnalyticsEvent.objects.exists()


def test_missing_experiment_context_is_rejected(browser: APIClient) -> None:
    batch = [event('impression', **{k: v for k, v in EXPERIMENT.items() if k != missing})
             for missing in EXPERIMENT if missing != 'experiment']
    assert browser.post('/api/v1/events/', batch, format='json').json()['saved'] == 0
    assert not AnalyticsEvent.objects.exists()


@pytest.mark.parametrize('kind', ['click', 'arrival'])
def test_click_and_arrival_need_a_canonical_click_id(browser: APIClient, kind: str) -> None:
    batch = [
        event(kind, **EXPERIMENT), event(kind, **EXPERIMENT, click_id=''),
        event(kind, **EXPERIMENT, click_id=uuid4().hex), event(kind, **EXPERIMENT, click_id=42),
    ]
    assert browser.post('/api/v1/events/', batch, format='json').json()['saved'] == 0
    assert not AnalyticsEvent.objects.exists()


@pytest.mark.parametrize('cookie, agent', [('', 'Mozilla'), ('x' * 65, 'Mozilla'), ('browser', 'Googlebot')])
def test_arrivals_keep_browser_checks(browser: APIClient, cookie: str, agent: str) -> None:
    browser.cookies['ehub_sid'] = cookie
    arrival = event('arrival', **EXPERIMENT, click_id=CLICK_ID)
    response = browser.post('/api/v1/events/', arrival, format='json', HTTP_USER_AGENT=agent)
    assert response.json()['saved'] == 0
    assert not AnalyticsEvent.objects.exists()

from datetime import datetime, time, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.template import Context, Template
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import AnalyticsEvent
from core.templatetags.dashboard_tags import KST, analytics_browsers


class BrowserActivityTests(TestCase):
    def event(self, sid: str, when: datetime, kind: str = 'page_view', section: str = '') -> None:
        event = AnalyticsEvent.objects.create(
            session_id=sid, event_type=kind, properties={'section': section},
        )
        AnalyticsEvent.objects.filter(pk=event.pk).update(created_at=when)

    @timezone.override('UTC')
    def test_korean_calendar_days_and_distinct_active_browsers(self) -> None:
        today = datetime.combine(timezone.localdate(timezone=KST), time.min, KST)
        start = today - timedelta(days=29)
        self.event('outside-window', start - timedelta(seconds=1))
        self.event('tomorrow', today + timedelta(days=1))
        self.event('', today)
        self.event('outside-window', today, 'register_click')
        self.event('first-day', start)
        self.event('first-day', start + timedelta(hours=23))
        self.event('returning', today - timedelta(seconds=1))
        self.event('returning', today, section='race_detail')
        self.event('returning', today, section='race_detail')
        self.event('click-only', today, 'register_click', section='race_detail')
        for _ in range(2):
            self.event('first-day', today, 'guest_favorite_add')
            self.event('returning', today, 'guest_favorite_add')
            self.event('returning', today, 'guest_favorite_import')
            self.event('returning', today, 'calendar_expand_search')
            self.event('first-day', today, 'register_click')
            self.event('returning', today, 'registration_schedule_click')

        with self.assertNumQueries(3):
            summary = analytics_browsers()
        self.assertEqual(summary['start_date'], start.date())
        self.assertEqual(summary['end_date'], today.date())
        self.assertEqual(summary['active'], 2)
        daily = summary['daily']
        self.assertEqual(daily['today'], 1)
        self.assertEqual(daily['today_gap'], 99)
        self.assertEqual(daily['yesterday'], 1)
        self.assertEqual(daily['change'], 1)
        self.assertEqual([count for _, count in daily['trend']], [0, 0, 0, 0, 0, 0, 1])
        self.assertEqual(dict(summary['metrics']), {
            '이틀 이상 방문': 1, '대회 상세 조회': 1, '기기에 관심 대회 저장': 2,
            '계정으로 가져오기': 1, '다른 달 찾기': 1, '홈 접수 일정 선택': 1, '접수 링크 클릭': 1,
        })
        rendered = Template('{% load dashboard_tags %}{% analytics_browsers %}').render(Context())
        self.assertIn('최근 30일 활성 브라우저', rendered)
        self.assertNotIn('returning', rendered)
        self.assertNotIn('first-day', rendered)

    def test_empty_dashboard(self) -> None:
        summary = analytics_browsers()
        self.assertEqual(summary['active'], 0)
        self.assertTrue(all(count == 0 for _, count in summary['metrics']))
        self.assertIsNone(summary['daily']['today'])
        self.assertIsNone(summary['daily']['today_gap'])
        self.assertIsNone(summary['daily']['change'])
        self.assertEqual(summary['daily']['measured_days'], 0)
        rendered = Template('{% load dashboard_tags %}{% analytics_browsers %}').render(Context())
        self.assertIn('아직 조회 기록이 없습니다.', rendered)
        self.assertNotIn('100개 남음', rendered)

    def test_target_days_exclude_today_and_unmeasured_days_but_include_zero_days(self) -> None:
        today = datetime.combine(timezone.localdate(timezone=KST), time.min, KST)
        self.event('action-only', today - timedelta(days=8), 'guest_favorite_add')
        self.event('', today - timedelta(days=7))
        for days_ago, size in ((4, 101), (2, 100), (1, 98), (0, 102)):
            when = today - timedelta(days=days_ago)
            AnalyticsEvent.objects.bulk_create([
                AnalyticsEvent(session_id=f'{days_ago}/{i}', event_type='page_view') for i in range(size)
            ])
            AnalyticsEvent.objects.filter(session_id__startswith=f'{days_ago}/').update(created_at=when)
            self.event(f'{days_ago}/0', when)

        with self.assertNumQueries(3):
            daily = analytics_browsers()['daily']
        self.assertEqual(daily['started'], today.date() - timedelta(days=4))
        self.assertEqual([count for _, count in daily['trend']], [None, None, None, 101, 0, 100, 98])
        self.assertEqual(daily['goal_days'], 2)
        self.assertEqual(daily['measured_days'], 4)
        self.assertEqual(daily['today'], 102)
        self.assertEqual(daily['today_gap'], 0)
        self.assertEqual(daily['yesterday'], 98)
        self.assertEqual(daily['yesterday_gap'], 2)
        self.assertEqual(daily['change'], -2)
        rendered = Template('{% load dashboard_tags %}{% analytics_browsers %}').render(Context())
        self.assertIn('목표 100개 달성', rendered)
        self.assertIn('전일 대비 -2개', rendered)
        self.assertIn('2일 / 4일', rendered)
        self.assertIn('2개 부족', rendered)
        self.assertEqual(rendered.count('<progress '), 4)

    def test_inactive_site_after_collection_started_shows_zeroes(self) -> None:
        self.event('old', timezone.now() - timedelta(days=60))
        daily = analytics_browsers()['daily']
        self.assertEqual([count for _, count in daily['trend']], [0] * 7)
        self.assertEqual(daily['measured_days'], 7)
        self.assertEqual(daily['goal_days'], 0)
        self.assertEqual(daily['today_gap'], 100)
        self.assertEqual(daily['change'], 0)

    def test_first_day_has_no_comparison_and_no_completed_days(self) -> None:
        self.event('new', timezone.now())
        daily = analytics_browsers()['daily']
        self.assertEqual(daily['today'], 1)
        self.assertIsNone(daily['change'])
        self.assertIsNone(daily['yesterday'])
        self.assertIsNone(daily['yesterday_gap'])
        self.assertEqual(daily['measured_days'], 0)

    def test_batch_tracks_actions_without_account_or_page_details(self) -> None:
        client = APIClient()
        client.force_authenticate(user=get_user_model().objects.create_user(username='runner'))
        client.cookies['ehub_sid'] = 'browser'
        actions = ['guest_favorite_add', 'guest_favorite_import', 'calendar_expand_search', 'registration_schedule_click', 'register_click']
        payload: list[object] = [
            {'event_type': 'page_view', 'properties': {'page_path': '/private', 'section': 'race_detail'}},
            *[{'event_type': action, 'properties': {'item_id': '123', 'race_title': 'private'}} for action in actions],
            {'event_type': 'unknown'}, {'event_type': []}, None,
        ]
        # Run background saves on the test transaction's connection.
        with patch('core.analytics.threading') as worker:
            response = client.post('/api/v1/events/', payload, format='json')
            for call in worker.Thread.call_args_list:
                call.kwargs['target']()
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()['saved'], 1 + len(actions))
        events = AnalyticsEvent.objects.filter(session_id='browser')
        self.assertCountEqual(events.values_list('event_type', flat=True), ['page_view', *actions])
        for event in events:
            self.assertIsNone(event.user_id)
            self.assertEqual((event.ip_hash, event.item_id, event.item_type), ('', '', ''))
            self.assertEqual(event.properties, {'section': 'race_detail'} if event.event_type == 'page_view' else {})

    def test_race_actions_do_not_store_times_and_count_once_per_browser(self) -> None:
        from core.analytics import RACE_ACTIONS

        client = APIClient()
        client.cookies['ehub_sid'] = 'runner'
        self.event('runner', timezone.now())
        actions = [*RACE_ACTIONS, 'plan_result']
        with patch('core.analytics.threading') as worker:
            for start in range(0, len(actions), 10):
                batch = [{'event_type': name, 'properties': {'item_id': '23', 'time': '1:42:00'}}
                         for name in actions[start:start + 10]]
                response = client.post('/api/v1/events/', batch, format='json')
                self.assertEqual(response.json()['saved'], len(batch))
            for call in worker.Thread.call_args_list:
                call.kwargs['target']()
        events = AnalyticsEvent.objects.filter(event_type__in=RACE_ACTIONS)
        self.assertEqual(events.count(), len(actions))
        for event in events:
            self.assertEqual((event.properties, event.item_id, event.ip_hash, event.user_id), ({}, '', '', None))
        self.assertEqual(dict(analytics_browsers()['race_metrics']), dict.fromkeys(RACE_ACTIONS.values(), 1))

    def test_bot_and_blank_cookie_are_ignored(self) -> None:
        client = APIClient()
        with patch('core.analytics.threading') as worker:
            for sid, ua in [('browser', 'Googlebot'), (' ', 'Mozilla/5.0')]:
                client.cookies['ehub_sid'] = sid
                client.post('/api/v1/events/', {'event_type': 'page_view'}, format='json', HTTP_USER_AGENT=ua)
            worker.Thread.assert_not_called()

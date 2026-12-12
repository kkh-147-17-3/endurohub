from datetime import date, timedelta
from typing import Any
from unittest.mock import patch

from django.core.cache import cache
from rest_framework.test import APITestCase

from races.models import Race


class DiscoveryTests(APITestCase):
    today = date(2026, 12, 12)
    url = '/api/v1/races/'

    def setUp(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)
        for mock in (patch('races.models.timezone.localdate', return_value=self.today), patch('races.views.track')):
            mock.start()
            self.addCleanup(mock.stop)

    def race(self, slug: str, **fields: Any) -> Race:
        return Race.objects.create(
            slug=slug, title=fields.pop('title', slug), sport=fields.pop('sport', 'running'),
            race_date=fields.pop('race_date', self.today + timedelta(days=9)),
            location='공원', region='서울', registration_start=self.today,
            registration_end=self.today + timedelta(days=3), **fields,
        )

    def test_bad_filters_explain_the_error(self) -> None:
        for fields in ({'month_from': '2026-13'}, {'month_to': '2026-12-31'}, {'month_from': '0000-01'},
                       {'month_from': '2026-12', 'month_to': '2026-11'}, {'days': 'abc'}, {'per_page': '-2'}):
            with self.subTest(fields=fields):
                response = self.client.get(self.url, fields)
                self.assertEqual(response.status_code, 400)
                self.assertTrue(response.json())

    def test_course_meters_are_authoritative_for_filters_and_recommendations(self) -> None:
        full = self.race('full', distances=[{'name': '풀코스', 'distance_meter': 42195}])
        half = self.race('half', distances=[{'name': '하프', 'distance_meter': 21098}])
        name_only = self.race('other', distances=['가족 걷기'])
        legacy = self.race('legacy', distances=['10km'])
        swim = self.race('swim', sport='swimming', distances=[{'name': '일반부', 'distance_meter': 1501}])
        for category, event in [('short', legacy), ('full', full), ('half', half), ('special', name_only), ('long', swim)]:
            rows = self.client.get(self.url, {'sport': event.sport, 'distance_category': category}).json()['results']
            self.assertEqual([item['id'] for item in rows], [event.id])
        self.assertEqual(Race.detect_distance_category(full.distances, 'running'), 'full')

    def test_unconfirmed_dates_are_hidden_in_home_highlights_and_post_tags(self) -> None:
        self.race('check', schedule_under_review=True)
        self.race('confirmed')
        home = self.client.get('/api/v1/home/').json()
        self.assertEqual([race['slug'] for race in home['upcomingRaces']], ['confirmed'])
        self.assertEqual(home['sportCounts'], {'running': 1})
        option = self.client.get('/api/v1/posts/races/', {'search': 'check'}).json()['races'][0]
        self.assertTrue(option['scheduleUnderReview'])
        self.assertIsNone(option['raceDate'])

    def test_disputed_editions_are_not_listed_under_the_old_year(self) -> None:
        self.race('conflict', title='2027 대구 대회', schedule_under_review=True)
        self.race('same-year', title='2026 대구 대회', schedule_under_review=True)
        annual = self.client.get(self.url + 'year/2026/').json()
        monthly = self.client.get(self.url + 'calendar/', {'year': 2026, 'month': 12}).json()
        self.assertEqual(annual['totalCount'], 1)
        self.assertEqual([row['slug'] for row in annual['races']['12']], ['same-year'])
        self.assertEqual([row['slug'] for row in monthly['racesGrouped']['2026-12-21']], ['same-year'])

    def test_multiday_year_projection_includes_end_date(self) -> None:
        self.race('multi', race_date=date(2026, 12, 11), race_end_date=date(2026, 12, 13))
        row = self.client.get(self.url + 'year/2026/').json()['races']['12'][0]
        self.assertEqual(row['raceEndDate'], '2026-12-13')
        self.assertNotEqual(row['status'], 'finished')

    def test_announcement_title_and_database_filters_agree(self) -> None:
        for index, title in enumerate(('[대회 취소 안내]', '(대회취소 공지)', '한강런 (대회 취소 안내)', '【취소 공지】한강런')):
            race = self.race(f'한강런-{index}', title=title)
            self.assertEqual(race.computed_status, 'cancelled')
            self.assertTrue(Race.objects.by_status('cancelled').filter(pk=race.pk).exists())
            self.assertFalse(Race.objects.registration_open().filter(pk=race.pk).exists())
        for index, title in enumerate(('한강런 접수 취소 안내', '한강런 참가취소', '한강런 신청 취소 공지')):
            race = self.race(f'open-{index}', title=title)
            self.assertEqual(race.computed_status, 'registration_open')
            self.assertTrue(Race.objects.registration_open().filter(pk=race.pk).exists())

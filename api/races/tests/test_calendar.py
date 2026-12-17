from datetime import date, timedelta

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from races.listing_cache import invalidate_listings
from races.models import Race


@override_settings(CACHES={
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'race-calendar-tests',
    },
})
class RaceCalendarTests(APITestCase):
    def setUp(self) -> None:
        cache.clear()
        self.url = reverse('race-calendar')

    def tearDown(self) -> None:
        cache.clear()

    def create_race(self, race_date: date, slug: str) -> Race:
        return Race.objects.create(
            title=f'{race_date:%Y-%m} 테스트 대회',
            slug=slug,
            sport='running',
            race_date=race_date,
            location='서울',
            region='서울',
        )

    def test_month_and_year_navigation_only_include_populated_public_schedule_months(self) -> None:
        self.create_race(date(2024, 12, 4), 'outside-window')
        self.create_race(date(2025, 12, 8), 'last-year')
        self.create_race(date(2026, 3, 3), 'march')
        self.create_race(date(2026, 3, 4), 'same-month')
        self.create_race(date(2027, 1, 2), 'review')
        self.create_race(date(2027, 2, 3), 'invalid')
        self.create_race(date(2027, 6, 4), 'next-year')
        Race.objects.filter(slug='review').update(schedule_under_review=True)
        Race.objects.filter(slug='invalid').update(registration_end=date(2027, 3, 1))
        expected = ['2025-12', '2026-03', '2027-06']
        annual_url = reverse('race-yearly', kwargs={'year': 2026})
        self.assertEqual(self.client.get(annual_url).json()['publicMonths'], expected)
        for month in (2, 3):
            monthly = self.client.get(self.url, {'year': 2026, 'month': month, 'sport': 'swimming'})
            self.assertEqual(monthly.json()['publicMonths'], expected)
        Race.objects.filter(slug='review').update(schedule_under_review=False)
        invalidate_listings()
        refreshed = ['2025-12', '2026-03', '2027-01', '2027-06']
        self.assertEqual(self.client.get(annual_url).json()['publicMonths'], refreshed)
        self.assertEqual(self.client.get(self.url, {'year': 2026, 'month': 3}).json()['publicMonths'], refreshed)

    def test_rejects_noncanonical_or_invalid_year_and_month(self) -> None:
        invalid_queries = (
            {'year': '2026foo', 'month': '1'},
            {'year': '02026', 'month': '1'},
            {'year': '+2026', 'month': '1'},
            {'year': '2026', 'month': '09'},
            {'year': '2026', 'month': '0'},
            {'year': '2026', 'month': '13'},
            {'year': '2026', 'month': 'abc'},
        )

        for query in invalid_queries:
            with self.subTest(query=query):
                response = self.client.get(self.url, query)
                self.assertEqual(response.status_code, 404)

    def test_empty_database_only_serves_current_month_without_navigation(self) -> None:
        today = timezone.localdate()
        response = self.client.get(self.url, {
            'year': str(today.year),
            'month': str(today.month),
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['racesGrouped'], {})
        self.assertEqual(response.data['publicMonths'], [])
        self.assertIsNone(response.data['previousMonth'])
        self.assertIsNone(response.data['nextMonth'])

        other_month = date(today.year, today.month, 1) - timedelta(days=1)
        response = self.client.get(self.url, {
            'year': str(other_month.year),
            'month': str(other_month.month),
        })
        self.assertEqual(response.status_code, 404)

    def test_bounds_limit_navigation_and_allow_empty_months_between_them(self) -> None:
        today = timezone.localdate()
        middle_month = date(today.year, today.month, 1)
        first_month = (middle_month - timedelta(days=1)).replace(day=1)
        last_month = (middle_month + timedelta(days=32)).replace(day=1)
        self.create_race(first_month.replace(day=10), 'first-bound-race')
        self.create_race(last_month.replace(day=10), 'last-bound-race')

        first = self.client.get(self.url, {
            'year': str(first_month.year), 'month': str(first_month.month),
        })
        middle = self.client.get(self.url, {
            'year': str(middle_month.year), 'month': str(middle_month.month),
        })
        last = self.client.get(self.url, {
            'year': str(last_month.year), 'month': str(last_month.month),
        })

        self.assertEqual(first.status_code, 200)
        self.assertIsNone(first.data['previousMonth'])
        self.assertEqual(first.data['nextMonth'], {
            'year': middle_month.year, 'month': middle_month.month,
        })

        self.assertEqual(middle.status_code, 200)
        self.assertEqual(middle.data['racesGrouped'], {})
        self.assertEqual(middle.data['previousMonth'], {
            'year': first_month.year, 'month': first_month.month,
        })
        self.assertEqual(middle.data['nextMonth'], {
            'year': last_month.year, 'month': last_month.month,
        })

        self.assertEqual(last.status_code, 200)
        self.assertEqual(last.data['previousMonth'], {
            'year': middle_month.year, 'month': middle_month.month,
        })
        self.assertIsNone(last.data['nextMonth'])

        before_month = (first_month - timedelta(days=1)).replace(day=1)
        after_month = (last_month + timedelta(days=32)).replace(day=1)
        before = self.client.get(self.url, {
            'year': str(before_month.year), 'month': str(before_month.month),
        })
        after = self.client.get(self.url, {
            'year': str(after_month.year), 'month': str(after_month.month),
        })
        self.assertEqual(before.status_code, 404)
        self.assertEqual(after.status_code, 404)

    def test_current_month_remains_available_when_all_races_are_in_the_past(self) -> None:
        today = timezone.localdate()
        current_month = date(today.year, today.month, 1)
        previous_month = current_month - timedelta(days=1)
        self.create_race(previous_month.replace(day=10), 'past-only-race')

        response = self.client.get(self.url, {
            'year': str(current_month.year),
            'month': str(current_month.month),
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['racesGrouped'], {})
        self.assertEqual(response.data['previousMonth'], {
            'year': previous_month.year,
            'month': previous_month.month,
        })
        self.assertIsNone(response.data['nextMonth'])

    def test_current_month_remains_available_when_all_races_are_in_the_future(self) -> None:
        today = timezone.localdate()
        current_month = date(today.year, today.month, 1)
        next_month = (current_month + timedelta(days=32)).replace(day=1)
        self.create_race(next_month.replace(day=10), 'future-only-race')

        response = self.client.get(self.url, {
            'year': str(current_month.year),
            'month': str(current_month.month),
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['racesGrouped'], {})
        self.assertIsNone(response.data['previousMonth'])
        self.assertEqual(response.data['nextMonth'], {
            'year': next_month.year,
            'month': next_month.month,
        })

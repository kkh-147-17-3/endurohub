from datetime import date, timedelta
from typing import Any

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from races.models import Race


class SitemapRaceTests(APITestCase):
    def race(self, slug: str, **fields: Any) -> Race:
        return Race(
            slug=slug, title=fields.pop('title', '서울 시민 마라톤'), sport='running',
            race_date=fields.pop('race_date', timezone.localdate()),
            location='서울', region='서울', **fields,
        )

    def test_invalid_imports_neither_publish_detail_urls_nor_populate_calendar(self) -> None:
        # Reproduce old imported rows that bypassed the current slug validation.
        tomorrow = timezone.localdate() + timedelta(days=1)
        Race.objects.bulk_create([
            self.race('missing', title=''),
            self.race('blank', title='  \t'),
            self.race('placeholder', title=' 0 '),
            self.race(''),
            self.race('   '),
            self.race('invalid/path'),
            self.race('late-start', registration_start=tomorrow),
            self.race('late-end', registration_end=tomorrow),
            self.race('late-multiday', race_end_date=tomorrow,
                      registration_end=tomorrow + timedelta(days=1)),
        ])

        response = self.client.get(reverse('sitemap'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['races'], [])
        self.assertEqual(response.data['calendarMonths'], [])
        self.assertEqual(Race.objects.count(), 9)

        Race.objects.filter(slug='placeholder').update(title='공식 대회명')
        corrected = self.client.get(reverse('sitemap'))
        self.assertEqual([item['slug'] for item in corrected.data['races']], ['placeholder'])

    def test_missing_dates_same_day_and_multiday_registrations_are_valid(self) -> None:
        today = timezone.localdate()
        tomorrow = today + timedelta(days=1)
        Race.objects.bulk_create([
            self.race('unknown-dates', title='0에서 시작하는 러닝'),
            self.race('on-site', registration_start=today, registration_end=today),
            self.race('partial', registration_end=today),
            self.race('multi-day', race_end_date=tomorrow,
                      registration_start=tomorrow, registration_end=tomorrow),
            self.race('late', registration_start=tomorrow),
        ])

        response = self.client.get(reverse('sitemap'))
        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(
            [item['slug'] for item in response.data['races']],
            ['unknown-dates', 'on-site', 'partial', 'multi-day'],
        )
        self.assertEqual(set(response.data['races'][0]), {'slug', 'updatedAt'})
        self.assertEqual(response.data['calendarMonths'], [{'year': today.year, 'month': today.month}])

    def test_calendar_window_keeps_both_boundary_months_without_limiting_race_urls(self) -> None:
        today = timezone.localdate()
        Race.objects.bulk_create([
            self.race(f'race-{year}', race_date=date(year, today.month, 1))
            for year in (today.year - 2, today.year - 1, today.year + 1, today.year + 2)
        ])

        response = self.client.get(reverse('sitemap'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['races']), 4)
        self.assertEqual(response.data['calendarMonths'], [
            {'year': today.year - 1, 'month': today.month},
            {'year': today.year + 1, 'month': today.month},
        ])

    def test_unverified_or_malformed_schedules_do_not_populate_archives(self) -> None:
        today = timezone.localdate()
        yesterday = today - timedelta(days=1)
        Race.objects.bulk_create([
            self.race('under-review', schedule_under_review=True),
            self.race('bad-range', registration_start=today, registration_end=yesterday),
            self.race('backwards', race_end_date=yesterday),
            self.race('punctuation', title='.'),
        ])
        url = reverse('sitemap')
        result = self.client.get(url).data
        self.assertEqual(result['races'], [])
        self.assertEqual(result['calendarMonths'], [])
        Race.objects.filter(slug='under-review').update(schedule_under_review=False)
        result = self.client.get(url).data
        self.assertEqual([r['slug'] for r in result['races']], ['under-review'])
        self.assertEqual(result['calendarMonths'], [{'year': today.year, 'month': today.month}])

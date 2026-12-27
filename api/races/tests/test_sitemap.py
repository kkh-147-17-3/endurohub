from datetime import UTC, date, datetime, timedelta
from typing import Any
from unittest.mock import patch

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

    def test_calendar_lastmod_uses_all_valid_races_in_seoul_time(self) -> None:
        # Only November and December of 2025 are in the monthly window.
        at = datetime(2026, 11, 8, 6, tzinfo=UTC)
        with patch('django.utils.timezone.now', return_value=at):
            Race.objects.bulk_create([
                self.race('first', race_date=date(2025, 11, 4)),
                self.race('second', race_date=date(2025, 11, 17)),
                self.race('earlier-month', race_date=date(2025, 1, 8)),
                self.race('excluded', race_date=date(2025, 11, 7), schedule_under_review=True),
            ])
            for slug, day in [('first', 1), ('second', 2), ('earlier-month', 3)]:
                Race.objects.filter(slug=slug).update(updated_at=datetime(2026, 11, day, 15, 1, tzinfo=UTC))
            result = self.client.get(reverse('sitemap')).json()
            self.assertEqual(result['calendarMonths'], [{'year': 2025, 'month': 11}])
            self.assertEqual(result['calendarLastmod']['2025-11'], '2026-11-03')
            self.assertEqual(result['calendarLastmod']['2025'], '2026-11-04')

    def test_guide_revision_only_advances_older_races_and_their_calendar(self) -> None:
        Race.objects.bulk_create([
            self.race('guide', race_date=date(2027, 2, 13)),
            self.race('newer', race_date=date(2027, 3, 13)),
        ])
        old = datetime(2026, 12, 13, 7, tzinfo=UTC)
        Race.objects.filter(slug='guide').update(updated_at=old)
        Race.objects.filter(slug='newer').update(updated_at=old + timedelta(days=6))
        with patch('races.edition_guides.guide_last_modified', return_value=date(2026, 12, 17)):
            result = self.client.get(reverse('sitemap')).data
        rows = {row['slug']: row for row in result['races']}
        self.assertEqual(rows['guide']['updatedAt'], old)
        self.assertEqual(rows['guide']['lastmod'], '2026-12-17')
        self.assertNotIn('lastmod', rows['newer'])
        self.assertEqual(result['calendarLastmod']['2027-02'], '2026-12-17')
        self.assertEqual(result['calendarLastmod']['2027'], '2026-12-19')

    def test_detail_publication_advances_only_matching_older_details(self) -> None:
        old = datetime(2026, 12, 23, tzinfo=UTC)
        newer = datetime(2026, 12, 28, tzinfo=UTC)
        Race.objects.bulk_create([
            self.race('제16회-양천마라톤대회', pk=762, race_date=date(2027, 4, 10)),
            self.race('2026-incheon-night-race-2', pk=791, race_date=date(2026, 10, 31)),
            self.race('2027-서천마라톤', pk=806, race_date=date(2027, 4, 24)),
            self.race('other-edition', pk=800, race_date=date(2028, 4, 18)),
            self.race('제36회-진주마라톤', pk=567, race_date=date(2026, 12, 13)),
        ])
        Race.objects.all().update(updated_at=old)
        Race.objects.filter(pk=567).update(updated_at=newer)

        with patch('django.utils.timezone.now', return_value=newer):
            data = self.client.get(reverse('sitemap')).data
        rows = {r['slug']: r for r in data['races']}
        for slug in ('제16회-양천마라톤대회', '2026-incheon-night-race-2'):
            self.assertEqual(rows[slug].get('lastmod'), '2026-12-27')
            self.assertEqual(rows[slug]['updatedAt'], old)
        for slug in ('2027-서천마라톤', 'other-edition', '제36회-진주마라톤'):
            self.assertNotIn('lastmod', rows[slug])
        self.assertEqual(rows['제36회-진주마라톤']['updatedAt'], newer)
        self.assertEqual(data['calendarLastmod']['2027-04'], '2026-12-23')
        self.assertEqual(data['calendarLastmod']['2026-10'], '2026-12-23')

        with patch('django.utils.timezone.now', return_value=old):
            before = self.client.get(reverse('sitemap')).data
        self.assertFalse(any('lastmod' in row for row in before['races']))

    def test_organizer_event_disputes_follow_the_public_schedule_hold(self) -> None:
        today = timezone.localdate()
        previous_month = today.replace(day=1) - timedelta(days=1)
        Race.objects.bulk_create([
            self.race(key, race_date=previous_month, organizer_review={key: {}})
            for key in ('race_date', 'location', 'period_race')
        ] + [self.race('signup-only', organizer_review={'registration_end': {}})])
        result = self.client.get(reverse('sitemap')).data
        self.assertEqual([r['slug'] for r in result['races']], ['signup-only'])
        self.assertEqual(result['calendarMonths'], [{'year': today.year, 'month': today.month}])
        Race.objects.filter(slug='location').update(organizer_review={})
        restored = self.client.get(reverse('sitemap')).data
        self.assertEqual({r['slug'] for r in restored['races']}, {'location', 'signup-only'})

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

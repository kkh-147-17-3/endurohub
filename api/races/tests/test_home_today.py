from datetime import UTC, date, datetime, timedelta
from typing import Any
from unittest.mock import patch

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from races.models import Race, RaceFavorite, RacePendingChange


class HomeTodayTests(APITestCase):
    today = date(2026, 12, 31)

    def setUp(self) -> None:
        self.url = reverse('home-today')
        # Exactly midnight in Seoul, while it is still the previous day in UTC.
        clock = patch('django.utils.timezone.now', return_value=datetime(2026, 12, 30, 15, tzinfo=UTC))
        self.clock = clock.start()
        self.addCleanup(clock.stop)

    def race(self, slug: str, start: int = 0, close: int = 10, **changes: Any) -> Race:
        data = {
            'title': f'서울 {slug}', 'slug': slug, 'sport': 'running', 'region': '서울',
            'race_date': self.today + timedelta(days=30),
            'registration_start': self.today + timedelta(days=start),
            'registration_end': self.today + timedelta(days=close),
        }
        data.update(changes)
        return Race.objects.create(**data)

    def feed(self) -> dict[str, Any]:
        with self.assertNumQueries(1):
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return dict(response.json())

    def test_empty_feed_has_stable_keys(self) -> None:
        self.assertEqual(self.feed(), {
            'date': '2026-12-31', 'opening': [], 'closing': [], 'nextOpening': [], 'nextClosing': [],
        })

    def test_kst_rollover_and_seven_day_window_across_new_year(self) -> None:
        self.race('yesterday', -3, -1)
        self.race('start', 0, 8)
        self.race('end', -3, 0)
        self.race('week', 7, 7)
        self.race('tomorrow', 1, 3)
        self.race('later', 8, 9)
        with timezone.override('UTC'):
            data = self.feed()
        self.assertEqual(data['date'], '2026-12-31')
        self.assertEqual([r['slug'] for r in data['opening']], ['start'])
        self.assertEqual([r['slug'] for r in data['closing']], ['end'])
        self.assertEqual([r['slug'] for r in data['nextOpening']], ['tomorrow', 'week'])
        self.assertEqual([r['slug'] for r in data['nextClosing']], ['tomorrow', 'week'])
        self.assertEqual(data['opening'][0]['registrationStart'], '2026-12-31')
        self.assertEqual(data['closing'][0]['daysUntilRegistrationEnd'], 0)
        self.assertEqual(data['nextClosing'][0]['registrationEnd'], '2027-01-03')
        self.assertEqual(data['nextOpening'][0]['status'], 'upcoming')
        self.clock.return_value = datetime(2026, 12, 31, 15, tzinfo=UTC)
        refreshed = self.feed()
        self.assertEqual(refreshed['date'], '2027-01-01')
        self.assertEqual([r['slug'] for r in refreshed['opening']], ['tomorrow'])
        self.assertEqual(refreshed['closing'], [])
        self.assertEqual([r['slug'] for r in refreshed['nextOpening']], ['week', 'later'])
        self.assertEqual([r['slug'] for r in refreshed['nextClosing']], ['tomorrow', 'week', 'start'])

    def test_caps_and_orders_each_list_independently(self) -> None:
        for i in range(7, 0, -1):
            self.race(f'day-{i}', 0, 0, race_date=self.today + timedelta(days=i))
            self.race(f'start-{i}', i, 10)
            self.race(f'end-{i}', -1, i)
        data = self.feed()
        for key, prefix in [('opening', 'day'), ('closing', 'day'),
                            ('nextOpening', 'start'), ('nextClosing', 'end')]:
            self.assertEqual([r['slug'] for r in data[key]], [f'{prefix}-{i}' for i in range(1, 6)])

    def test_excludes_conflicts_unconfirmed_dates_and_cancellations(self) -> None:
        for status in ('registration_closed', 'cancelled', 'finished', 'upcoming', 'postponed'):
            self.race(status, 0, 3, status=status)
        self.race('open-too-soon', 2, 3, status='registration_open')
        self.race('review-today', 0, 0, schedule_under_review=True)
        self.race('review-next', 1, 3, schedule_under_review=True)
        self.race('notice', 0, 1, description='대회를 취소합니다.')
        self.race('cancelled-title', 1, 2, title='[취소] 한강 달리기')
        self.race('unknown-start', 0, 1, registration_start=None, status='registration_open')
        self.race('unknown-end', 1, 1, registration_end=None)
        self.race('reversed', 5, 1)
        self.race('after-race', 0, 3, race_date=self.today)
        self.race('finished-race', 0, 0, race_date=self.today - timedelta(days=1))
        self.race('bad-end-date', 0, 1, race_end_date=self.today + timedelta(days=2))
        self.race('bad-title', 0, 1, title=' 0 ')
        pending = self.race('pending', 0, 0)
        RacePendingChange.objects.create(race=pending, field_name='registration_end')
        allowed = self.race('on-site', 0, 0, race_date=self.today - timedelta(days=1),
                            race_end_date=self.today)
        RacePendingChange.objects.create(race=allowed, field_name='registration_end', status='rejected')
        RacePendingChange.objects.create(race=allowed, field_name='location')
        data = self.feed()
        self.assertEqual([r['slug'] for r in data['opening']], ['on-site'])
        self.assertEqual([r['slug'] for r in data['closing']], ['on-site'])
        self.assertEqual(data['nextOpening'], [])
        self.assertEqual(data['nextClosing'], [])

    def test_shared_feed_omits_account_and_contact_fields_and_does_not_increment_views(self) -> None:
        race = self.race('public', organizer_email='hidden@example.org', verified_by='moderator')
        user = User.objects.create_user(username='athlete')
        RaceFavorite.objects.create(user=user, race=race)
        guest = self.feed()
        self.client.force_authenticate(user)
        self.assertEqual(self.feed(), guest)
        row = guest['opening'][0]
        self.assertEqual(row['status'], 'registration_open')
        self.assertEqual(row['url'], '/races/public')
        self.assertTrue({'isFavorited', 'verifiedBy', 'organizerEmail', 'organizerContact'}.isdisjoint(row))
        race.refresh_from_db()
        self.assertEqual(race.view_count, 0)

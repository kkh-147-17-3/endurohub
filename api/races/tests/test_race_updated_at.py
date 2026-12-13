from datetime import UTC, date, datetime, timedelta, timezone as tz
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from races.models import Race


class RaceUpdateTimeTests(APITestCase):
    def test_database_wall_time_uses_connection_zone_not_request_zone(self) -> None:
        with timezone.override('America/Los_Angeles'):
            race = Race.from_db('default', ['updated_at'], [datetime(2026, 12, 13, 4, 34, 17)])
            self.assertEqual(race.updated_at, datetime(2026, 12, 13, 4, 34, 17, tzinfo=UTC))
        aware = datetime(2026, 12, 13, 13, 34, 17, tzinfo=tz(timedelta(hours=9)))
        self.assertIs(Race.from_db('default', ['updated_at'], [aware]).updated_at, aware)

    def test_deferred_timestamp_stays_deferred(self) -> None:
        race = self.make_race()
        with self.assertNumQueries(1):
            partial = Race.objects.only('title').get(pk=race.pk)
            self.assertIn('updated_at', partial.get_deferred_fields())
        with self.assertNumQueries(1):
            self.assertEqual(partial.updated_at, race.updated_at)

    def make_race(self) -> Race:
        return Race.objects.create(
            slug='race-time', title='서울 마라톤', race_date=date(2027, 2, 14),
            sport='running', location='서울', region='서울',
        )

    def check_api_times(self) -> None:
        self.enterContext(patch('races.views.track'))
        race = self.make_race()
        detail = reverse('race-detail', kwargs={'slug': race.slug})
        at = datetime(2026, 12, 13, 4, 34, 17, tzinfo=UTC)
        Race.objects.filter(pk=race.pk).update(updated_at=at)
        race.refresh_from_db()
        self.assertEqual(race.updated_at, at)
        response = self.client.get(detail)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['race']['updatedAt'], '2026-12-13T13:34:17+09:00')

        # A second update crosses midnight in Seoul. Its immediate response,
        # a later database read and the sitemap must represent the same instant.
        midnight = datetime(2026, 12, 13, 15, 0, 5, tzinfo=UTC)
        with override_settings(ADMIN_SECRET='race-time-test'), patch('django.utils.timezone.now', return_value=midnight):
            saved = self.client.patch(
                reverse('admin-race-detail', kwargs={'slug': race.slug}),
                {'location': '서울 잠실'}, format='json', HTTP_AUTHORIZATION='Bearer race-time-test',
            )
        self.assertEqual(saved.status_code, 200)
        expected = '2026-12-14T00:00:05+09:00'
        self.assertEqual(saved.json()['updatedAt'], expected)
        self.assertEqual(self.client.get(detail).json()['race']['updatedAt'], expected)
        sitemap = self.client.get(reverse('sitemap')).json()['races']
        timestamp = next(row['updatedAt'] for row in sitemap if row['slug'] == race.slug)
        self.assertEqual(datetime.fromisoformat(timestamp), midnight)

    def test_current_schema(self) -> None:
        self.check_api_times()

    @skipUnless(connection.vendor == 'postgresql', 'Requires a legacy PostgreSQL timestamp column.')
    def test_legacy_timestamp_without_time_zone(self) -> None:
        # PostgreSQL rolls this test-only schema change back with the test.
        with connection.cursor() as cursor:
            cursor.execute(
                "ALTER TABLE races ALTER COLUMN updated_at TYPE timestamp without time zone "
                "USING updated_at AT TIME ZONE 'UTC'"
            )
        self.check_api_times()

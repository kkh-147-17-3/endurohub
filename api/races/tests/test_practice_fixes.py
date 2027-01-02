from datetime import date, datetime, timedelta, timezone as dt_timezone
from io import StringIO
from typing import Any
from unittest.mock import patch

import httpx
from django.contrib.admin.sites import site
from django.contrib.auth.models import Permission, User
from django.core.management import call_command
from django.db.models.query import QuerySet
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from races.models import Race, RaceFavorite, RacePendingChange, Review
from races.serializers import ReviewSerializer
from races.services import MarathonCrawlerService
from races.services.reg_status import update_registration_status


def make_race(slug: str = 'race', **values: Any) -> Race:
    return Race.objects.create(**{
        'title': slug, 'slug': slug, 'sport': 'running', 'race_date': date(2099, 5, 10), **values,
    })


class PublicDataTests(APITestCase):
    def test_public_detail_does_not_reveal_the_staff_account_name(self) -> None:
        make_race(verified_by='staff-login', verified_at=timezone.now())
        response = self.client.get('/api/v1/races/race/')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('staff-login', response.content.decode())
        self.assertTrue(response.json()['race']['isVerified'])


class ReviewDateTests(SimpleTestCase):
    def test_review_written_after_korean_midnight_shows_that_day(self) -> None:
        review = Review(created_at=datetime(2027, 1, 1, 15, 30, tzinfo=dt_timezone.utc))
        self.assertEqual(ReviewSerializer().get_created_at_formatted(review), '2027.01.02')


class FavoriteDoubleClickTests(APITestCase):
    def test_a_favorite_saved_by_a_simultaneous_request_is_not_an_error(self) -> None:
        race, user = make_race(), User.objects.create_user(username='runner')
        RaceFavorite.objects.create(user=user, race=race)
        self.client.force_authenticate(user)
        first = QuerySet.first

        def missing(queryset: QuerySet[Any]) -> Any:
            return None if queryset.model is RaceFavorite else first(queryset)

        # The other request committed after this one checked for an existing favorite.
        with patch.object(QuerySet, 'first', missing):
            response = self.client.post('/api/v1/races/race/favorite/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'success': True, 'favorited': True})
        self.assertEqual(RaceFavorite.objects.count(), 1)


class AdminActionPermissionTests(TestCase):
    def actions(self, model: type[Race] | type[RacePendingChange], *codenames: str) -> set[str]:
        user = User.objects.create_user(username='-'.join(codenames), is_staff=True)
        user.user_permissions.set(Permission.objects.filter(codename__in=codenames))
        request = RequestFactory().get('/')
        request.user = user
        return set(site._registry[model].get_actions(request))

    def test_view_only_staff_cannot_run_actions_that_change_races(self) -> None:
        for model, name, actions in (
            (Race, 'race', {'review_schedules', 'verify_races', 'close_registration', 'cancel_races'}),
            (RacePendingChange, 'racependingchange', {'bulk_approve', 'bulk_reject'}),
        ):
            with self.subTest(model=name):
                self.assertFalse(actions & self.actions(model, f'view_{name}'))
                self.assertLessEqual(actions, self.actions(model, f'view_{name}', f'change_{name}'))


class WeatherUpdateTests(TestCase):
    def test_daily_forecast_does_not_look_like_an_edited_race(self) -> None:
        race = make_race(race_date=timezone.localdate() + timedelta(days=3), latitude=37.5, longitude=127.0)
        before = Race.objects.get(pk=race.pk).updated_at
        forecast = {'condition': '맑음', 'temp_low': 1, 'temp_high': 9, 'rain_prob': 0, 'wind': '북풍'}
        with patch('races.management.commands.fetch_weather.Command._fetch', return_value=forecast):
            call_command('fetch_weather', stdout=StringIO())
        race = Race.objects.get(pk=race.pk)
        self.assertEqual(race.weather_forecast, forecast)
        self.assertEqual(race.updated_at, before)


class CrawlIsolationTests(SimpleTestCase):
    rows = [{'race_no': str(number), 'title': f'대회 {number}'} for number in (1, 2, 3)]

    def crawl(self, service: MarathonCrawlerService) -> dict[str, Any]:
        with patch.object(service, '_fetch_races', return_value=[dict(row) for row in self.rows]), \
                patch('races.services.marathon_crawler.time.sleep'):
            return service.crawl_with_details(year=2027)

    def test_one_failed_detail_page_keeps_the_other_races(self) -> None:
        service = MarathonCrawlerService()
        for error in (httpx.ReadTimeout('slow'), ValueError('month must be in 1..12')):
            with (self.subTest(error=error),
                  patch.object(service, 'crawl_detail', side_effect=[{'location': '서울'}, error, {'location': '부산'}]),
                  patch.object(service, 'save_detailed_race', return_value={'status': 'skipped'}) as save):
                self.assertEqual(self.crawl(service)['total'], 3)
                saved = [call.args[0] for call in save.call_args_list]
                self.assertEqual([row.get('_detail_failed') for row in saved], [None, True, None])

    def test_one_race_that_cannot_be_saved_keeps_the_others_but_fails_the_run(self) -> None:
        service = MarathonCrawlerService()
        with (patch.object(service, 'crawl_detail', return_value={'location': '서울'}),
              patch.object(service, 'save_detailed_race',
                           side_effect=[{'status': 'skipped'}, ValueError('bad row'), {'status': 'skipped'}]) as save,
              self.assertRaisesRegex(ValueError, 'bad row')):
            self.crawl(service)
        self.assertEqual([call.args[0]['race_no'] for call in save.call_args_list], ['1', '2', '3'])


class RegistrationUrlTests(TestCase):
    def test_one_invalid_address_does_not_stop_the_remaining_races(self) -> None:
        with patch('django.utils.timezone.localdate', return_value=date(2026, 12, 12)):
            for slug, url in (('broken', 'https://example.com:port/'), ('fine', 'https://example.com/fine')):
                make_race(slug, race_date=date(2027, 2, 1), official_url=url, source='crawl',
                          registration_start=date(2026, 12, 1), registration_end=date(2027, 1, 5))
            with (patch('races.services.reg_status.httpx.Client.send', side_effect=httpx.ConnectError('offline')),
                  patch('races.services.reg_status._judge', return_value=None)):
                summary = update_registration_status()
        self.assertEqual((summary['total'], summary['errors']), (2, 2))


@override_settings(ADMIN_SECRET='test-editor')
class ImageEditRaceTests(APITestCase):
    def setUp(self) -> None:
        self.race = make_race(course_image_uploads=['a.jpg', 'b.jpg'])
        self.client.credentials(HTTP_AUTHORIZATION='Bearer test-editor')
        self.url = '/api/v1/admin/races/race/images/'

    def stale(self) -> Any:
        """Another editor appends an image just after this request first reads the race."""
        from races import admin_api
        original = admin_api._get_race

        def read(slug: str) -> Race:
            race = original(slug)
            Race.objects.filter(pk=race.pk).update(course_image_uploads=['a.jpg', 'b.jpg', 'new.jpg'])
            return race
        return patch('races.admin_api._get_race', side_effect=read)

    def test_deleting_an_image_keeps_one_added_meanwhile(self) -> None:
        with self.stale(), patch('races.admin_api.delete_upload') as remove, \
                self.captureOnCommitCallbacks(execute=True):
            response = self.client.delete(f'{self.url}?kind=course&path=a.jpg')
        self.assertEqual(response.status_code, 200)
        self.race.refresh_from_db()
        self.assertEqual(self.race.course_image_uploads, ['b.jpg', 'new.jpg'])
        remove.assert_called_once_with('a.jpg')

    def test_reordering_does_not_drop_an_image_added_meanwhile(self) -> None:
        with self.stale():
            response = self.client.put(self.url, {'kind': 'course', 'paths': ['b.jpg', 'a.jpg']}, format='json')
        self.assertEqual(response.status_code, 422)
        self.race.refresh_from_db()
        self.assertEqual(self.race.course_image_uploads, ['a.jpg', 'b.jpg', 'new.jpg'])

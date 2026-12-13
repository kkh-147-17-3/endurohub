from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from accounts.courses import race_course_options
from accounts.models import RaceRecord, UserProfile
from races.models import Race, RaceFavorite, RaceParticipation, Review


class SeasonIntegrityTests(APITestCase):
    def setUp(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)
        self.enterContext(patch('races.views.track'))
        self.today = timezone.localdate()
        self.user = User.objects.create_user(username='runner', email='runner@example.invalid')
        UserProfile.objects.create(user=self.user, email_verified=True, nickname='회원')
        self.client.force_authenticate(user=self.user)
        self.visitor = APIClient()
        self.race = Race.objects.create(
            title='한강 마라톤', slug='hanriver', sport='running',
            race_date=self.today - timedelta(days=1),
            distances=[{'name': '10km', 'distance_meter': 10000}],
        )
        self.result_url = '/api/v1/me/races/hanriver/result/'
        self.review_url = '/api/v1/races/hanriver/reviews/'
        self.detail_url = '/api/v1/races/hanriver/'
        self.result = {'course_code': '10K', 'hours': 1, 'minutes': 2, 'seconds': 3, 'is_public': True}
        self.review = {'rating': 5, 'comment': '다시 뛰고 싶은 코스예요.', 'race_record': self.result}

    def test_clear_favorite_discards_tentative_plan_but_keeps_confirmed_plan(self) -> None:
        url = self.detail_url + 'favorite/'
        participation = '/api/v1/me/races/hanriver/participation/'
        self.client.put(url)
        for status in ('confirmed_going', 'maybe'):
            self.client.put(participation, {'status': status}, format='json')
        self.assertFalse(self.client.post(url).json()['favorited'])
        self.assertFalse(RaceParticipation.objects.exists())
        self.client.put(url)
        self.client.put(participation, {'status': 'confirmed_going'}, format='json')
        self.client.post(self.result_url, self.result, format='json')
        self.client.post(url)
        self.assertEqual(RaceParticipation.objects.get().status, 'confirmed_going')
        self.assertTrue(RaceRecord.objects.filter(user=self.user).exists())

    def test_removal_keeps_planning_notes_out_of_timeline_and_mail_until_resaved(self) -> None:
        from accounts.notification_dispatch import _audience

        UserProfile.objects.filter(user=self.user).update(email_updates_opt_in=True, email_registration_open=True)
        url = self.detail_url + 'favorite/'
        participation = '/api/v1/me/races/hanriver/participation/'
        self.client.put(url)
        self.client.put(participation, {
            'status': 'confirmed_going', 'note': '강변 출발', 'planned_codes': ['10K'], 'main_goal': True,
        }, format='json')
        self.client.put(participation, {'status': 'maybe'}, format='json')
        self.assertTrue(_audience('registration_open', self.race).exists())
        for method in ('put', 'post', 'import'):
            self.client.post(url)
            plan = RaceParticipation.objects.get()
            self.assertEqual(plan.status, RaceParticipation.STATUS_ARCHIVED)
            self.assertFalse(_audience('registration_open', self.race).exists())
            self.assertFalse(self.client.get('/api/v1/me/season/', {'year': self.race.race_date.year}).json()['races'])
            if method == 'import':
                self.client.post('/api/v1/races/favorites/import/', {
                    'ids': [self.race.pk], 'account_id': self.user.pk,
                }, format='json')
            else:
                getattr(self.client, method)(url)
            plan.refresh_from_db()
            self.assertEqual(plan.status, 'maybe')
            self.assertEqual(plan.note, '강변 출발')
            self.assertEqual(plan.planned_codes, ['10K'])
            self.assertTrue(plan.main_goal)

    def test_complete_favorite_list_and_latest_season_include_older_saved_race(self) -> None:
        latest = self.today.year + 2
        self.race.race_date = date(latest, 1, 1)
        self.race.registration_end = self.today
        self.race.save()
        saved = RaceFavorite.objects.create(race=self.race, user=self.user)
        RaceFavorite.objects.filter(pk=saved.pk).update(created_at=timezone.now() - timedelta(days=5))
        for i in range(100):
            race = Race.objects.create(
                title=f'지난 대회 {i}', slug=f'past-{i}', sport='running', race_date=self.today - timedelta(days=7),
            )
            RaceFavorite.objects.create(race=race, user=self.user)
        url = '/api/v1/me/favorites/races/'
        self.assertEqual(len(self.client.get(url).json()['results']), 20)
        self.assertEqual(len(self.client.get(url, {'per_page': 100}).json()['results']), 100)
        all_rows = self.client.get(url, {'all': 1}).json()['results']
        self.assertEqual(len(all_rows), 101)
        self.assertEqual(all_rows[-1]['slug'], self.race.slug)
        self.assertEqual(all_rows[-1]['registrationEnd'], self.today.isoformat())
        self.assertEqual(all_rows[-1]['distances'][0]['distanceMeter'], 10000)
        self.assertGreater(all_rows[-1]['daysUntilRace'], 0)
        self.assertNotIn('description', all_rows[-1])
        self.assertEqual(self.client.get('/api/v1/me/season/').json()['latestYear'], latest)
        self.assertEqual(self.client.get('/api/v1/me/season/', {'year': latest}).json()['races'][0]['slug'], self.race.slug)

    def test_profile_freeform_edit_is_owner_only_and_cannot_overwrite_linked_result(self) -> None:
        response = self.client.post('/api/v1/auth/nickname/', {'nickname': '새이름'}, format='json')
        self.assertEqual(response.json()['user']['nickname'], '새이름')
        entry = {'sport': 'running', 'distance': '하프', 'minutes': 1, 'seconds': 45}
        url = '/api/v1/me/records/'
        self.assertEqual(self.client.post(url, [entry], format='json').status_code, 422)
        self.assertFalse(RaceRecord.objects.exists())
        entry.update(hours=1, minutes=45, seconds=0)
        created = self.client.post(url, [entry], format='json').json()['records'][0]
        self.assertEqual(created['durationSeconds'], 6300)
        self.assertFalse(created['isLinked'])
        free_url = url + str(created['id']) + '/'
        edited = self.client.put(free_url, {**entry, 'minutes': 44}, format='json').json()['record']
        self.assertEqual(edited['durationSeconds'], 6240)
        result = self.client.post(self.result_url, self.result, format='json').json()['record']
        self.assertTrue(result['isLinked'])
        self.assertEqual(self.client.put(url + str(result['id']) + '/', entry, format='json').status_code, 404)
        self.client.force_authenticate(user=User.objects.create_user(username='other'))
        self.assertEqual(self.client.put(free_url, entry, format='json').status_code, 404)

    def check_time(self, value: str | None) -> None:
        detail = self.visitor.get(self.detail_url).json()
        self.assertEqual(detail['reviews'][0]['completionTime'], value)
        home = self.visitor.get(reverse('home-community')).json()
        self.assertEqual(home['recentReviews'][0]['completionTime'], value)
        self.assertEqual(len(home['recentRecords']), int(value is not None))
        self.assertEqual(len(detail['seasonRecords']), int(value is not None))

    def test_public_review_uses_current_finish_and_consent_in_both_feeds(self) -> None:
        self.assertEqual(self.client.post(self.review_url, self.review, format='json').status_code, 201)
        self.check_time('1:02:03')
        self.client.post(self.result_url, {**self.result, 'minutes': 3}, format='json')
        self.check_time('1:03:03')
        self.client.post(self.result_url, {**self.result, 'is_public': False}, format='json')
        self.check_time(None)
        self.client.post(self.result_url, self.result, format='json')
        self.check_time('1:02:03')
        self.client.delete(self.result_url)
        self.check_time(None)

    def test_removed_account_never_reveals_a_withdrawn_review_time(self) -> None:
        self.client.post(self.review_url, self.review, format='json')
        self.client.delete(self.result_url)
        self.user.delete()
        self.check_time(None)
        self.assertEqual(self.visitor.get(self.detail_url).json()['reviews'][0]['nickname'], '익명')

    def test_schedule_revision_does_not_block_hiding_a_finished_record(self) -> None:
        self.client.post(self.review_url, self.review, format='json')
        Race.objects.filter(pk=self.race.pk).update(schedule_under_review=True)
        hidden = self.client.patch(self.result_url, {'is_public': False}, format='json')
        self.assertEqual(hidden.status_code, 200)
        self.check_time(None)
        self.assertEqual(self.client.patch(self.result_url, {'is_public': True}, format='json').status_code, 400)
        self.assertFalse(RaceRecord.objects.get().is_public)

    def test_only_confirmed_dates_through_final_day_accept_new_reviews_or_records(self) -> None:
        cases: list[dict[str, object]] = [
            {'status': 'cancelled'}, {'schedule_under_review': True},
            {'race_date': self.today + timedelta(days=10)}, {'race_end_date': self.today + timedelta(days=1)},
        ]
        for changes in cases:
            with self.subTest(changes=changes):
                Race.objects.filter(pk=self.race.pk).update(**changes)
                self.assertEqual(self.client.post(self.review_url, self.review, format='json').status_code, 400)
                self.assertEqual(self.client.post(self.result_url, self.result, format='json').status_code, 400)
                self.assertFalse(Review.objects.exists())
                self.assertFalse(RaceRecord.objects.exists())
                self.race.save()
        self.race.race_end_date = self.today
        self.race.save()
        self.assertEqual(self.client.post(self.review_url, self.review, format='json').status_code, 201)

    def test_short_course_identity_is_exact_and_duplicate_starts_survive_reordering(self) -> None:
        self.race.sport = 'swimming'
        rows = [{'name': f'{m}m', 'distance_meter': m} for m in (50, 100, 150, 250, 300)]
        for start in ('08:00', '11:00'):
            rows.append({'name': '500m', 'distance_meter': 500, 'start_time': start})
        self.race.distances = rows
        self.race.save()
        options = dict(race_course_options(self.race))
        self.assertEqual(len(options), 7)
        self.assertEqual(options['250M'], '250m')
        rejected = self.client.post(self.result_url, {**self.result, 'course_code': '0.3K'}, format='json')
        self.assertEqual(rejected.status_code, 400)
        for code, label in options.items():
            result = self.client.post(self.result_url, {**self.result, 'course_code': code}, format='json')
            self.assertEqual(result.json()['record']['distance'], label)
        self.race.distances = list(reversed(rows))
        self.assertEqual(dict(race_course_options(self.race)), options)

    def test_legacy_course_strings_match_the_web_and_never_rewrite_existing_results(self) -> None:
        self.race.sport = 'swimming'
        self.race.distances = ['250m', '300m', '1,500m', {'name': '2km', 'distance_meter': 2000}]
        self.race.save()
        self.assertEqual(race_course_options(self.race), [
            ('250M', '250m'), ('300M', '300m'), ('1.5K', '1,500m'), ('2K', '2km'),
        ])
        record = RaceRecord.objects.create(
            user=self.user, race=self.race, sport='swimming', course_code='0.3K', distance='300m',
            duration_seconds=240, is_public=True,
        )

        def season() -> dict:
            return dict(self.client.get('/api/v1/me/season/', {'year': self.race.race_date.year}).json()['races'][0])

        row = season()
        self.assertEqual(row['distances'][0], {'name': '250m', 'distanceMeter': 250})
        self.assertTrue(row['courseConfirmationRequired'])
        record.refresh_from_db()
        self.assertEqual((record.course_code, record.distance), ('0.3K', '300m'))
        self.assertEqual(self.client.post(self.result_url, {
            'course_code': '250M', 'minutes': 4,
        }, format='json').status_code, 201)
        self.assertEqual(RaceRecord.objects.get().pk, record.pk)
        record.refresh_from_db()
        self.assertTrue(record.is_public)
        self.assertEqual((record.course_code, record.distance), ('250M', '250m'))
        row = season()
        self.assertFalse(row['courseConfirmationRequired'])
        self.assertEqual(row['result']['pace'], '1′36″/100m')
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances[0], '250m')

    def test_season_detail_and_home_use_matching_sport_metrics(self) -> None:
        for sport, meters, seconds, expected in [
            ('cycling', 40000, 4800, '30.0 km/h'), ('swimming', 1500, 1908, '2′07″/100m'),
            ('running', 21097.5, 6600, '5′13″/km'),
        ]:
            with self.subTest(sport=sport):
                self.race.sport = sport
                self.race.distances = [{'name': '종목', 'distance_meter': meters}]
                self.race.save()
                code = race_course_options(self.race)[0][0]
                record, _ = RaceRecord.objects.update_or_create(
                    user=self.user, race=self.race, defaults={
                        'sport': sport, 'distance': '종목', 'duration_seconds': seconds,
                        'course_code': '21.1K' if sport == 'running' else code, 'is_public': True,
                    },
                )
                season = self.client.get('/api/v1/me/season/', {'year': self.race.race_date.year}).json()['races'][0]
                self.assertEqual(season['loggedCode'], code)
                self.assertEqual(season['result']['pace'], expected)
                self.assertEqual(self.visitor.get(self.detail_url).json()['seasonRecords'][0]['pace'], expected)
                self.assertEqual(self.visitor.get(reverse('home-community')).json()['recentRecords'][0]['metricValue'], expected)

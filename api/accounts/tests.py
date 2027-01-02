from datetime import timedelta
from typing import Any

from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from races.models import Race

from .models import RaceRecord, UserProfile


class RaceRecordDefaultsTests(APITestCase):
    def make_user(self) -> User:
        return User.objects.create_user(
            username='runner@example.com',
            email='runner@example.com',
        )

    def make_race(self) -> Race:
        return Race.objects.create(
            title='공개 설정 테스트 대회',
            slug='record-visibility-test',
            sport='running',
            race_date=timezone.localdate() - timedelta(days=1),
            distances=[{'name': '10km', 'distance_meter': 10000}],
        )

    def test_free_form_record_is_private_by_default(self) -> None:
        user = self.make_user()
        self.client.force_authenticate(user=user)

        response = self.client.post('/api/v1/me/records/', {
            'sport': 'running',
            'distance': '10K',
            'hours': 1,
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        record = RaceRecord.objects.get(user=user)
        self.assertFalse(record.is_public)
        self.assertFalse(response.data['records'][0]['is_public'])

    def test_record_list_resolves_measured_meters_without_guessing_or_per_record_queries(self) -> None:
        user = self.make_user()
        self.client.force_authenticate(user=user)
        for slug, lengths in (('measured', [12345]), ('ambiguous', [12341, 12345])):
            race = Race.objects.create(
                slug=slug, title=slug, sport='running', race_date=timezone.localdate() - timedelta(days=1),
                distances=[{'name': '일반부', 'distance_meter': meters} for meters in lengths],
            )
            RaceRecord.objects.create(
                user=user, name=slug, race=race, sport='running', distance='일반부',
                course_code='12.3K', duration_seconds=3600,
            )
        RaceRecord.objects.create(user=user, name='manual', sport='running', distance='하프', duration_seconds=6300)
        with self.assertNumQueries(2):
            rows = self.client.get('/api/v1/me/records/').json()['records']
        by_name = {row['name']: row for row in rows}
        self.assertEqual(by_name['measured']['courseCode'], '12.3K')
        self.assertEqual(by_name['measured']['distanceMeter'], 12345)
        self.assertIsNone(by_name['ambiguous']['distanceMeter'])
        self.assertIsNone(by_name['manual']['distanceMeter'])

    def test_linked_record_visibility_requires_an_explicit_public_choice(self) -> None:
        user = self.make_user()
        race = self.make_race()
        self.client.force_authenticate(user=user)
        url = f'/api/v1/me/races/{race.slug}/result/'
        payload = {
            'course_code': '10K',
            'hours': 1,
        }

        private_response = self.client.post(url, payload, format='json')
        self.assertEqual(private_response.status_code, status.HTTP_201_CREATED)
        self.assertFalse(RaceRecord.objects.get(user=user, race=race).is_public)

        public_response = self.client.post(
            url,
            {**payload, 'is_public': True},
            format='json',
        )
        self.assertEqual(public_response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(RaceRecord.objects.get(user=user, race=race).is_public)

        season_response = self.client.get(
            f'/api/v1/me/season/?year={race.race_date.year}',
        )
        self.assertEqual(season_response.status_code, status.HTTP_200_OK)
        self.assertTrue(season_response.data['races'][0]['result']['public'])

        revoke_response = self.client.post(
            url,
            {**payload, 'is_public': False},
            format='json',
        )
        self.assertEqual(revoke_response.status_code, status.HTTP_201_CREATED)
        self.assertFalse(RaceRecord.objects.get(user=user, race=race).is_public)

class OnboardingRegionTests(APITestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(username='region-runner')
        UserProfile.objects.create(user=self.user, preferred_regions=['서울'])
        self.client.force_authenticate(user=self.user)

    def test_explicit_nationwide_clears_existing_regions(self) -> None:
        response = self.client.post('/api/v1/auth/onboarding/', {'nationwide': True}, format='json')
        self.assertEqual(response.status_code, 200)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.preferred_regions, [])

    def test_nationwide_with_regions_is_rejected_without_changes(self) -> None:
        response = self.client.post('/api/v1/auth/onboarding/', {
            'nationwide': True, 'preferred_regions': ['경기'], 'preferred_sports': ['running'],
        }, format='json')
        self.assertEqual(response.status_code, 422)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.preferred_regions, ['서울'])
        self.assertFalse(self.user.profile.onboarding_completed)
        self.assertFalse(self.user.profile.preferred_sports)

    def test_empty_or_omitted_regions_preserve_existing_values(self) -> None:
        payloads: tuple[dict[str, Any], ...] = (
            {}, {'preferred_regions': []}, {'nationwide': False, 'preferred_regions': []},
        )
        for payload in payloads:
            response = self.client.post('/api/v1/auth/onboarding/', payload, format='json')
            self.assertEqual(response.status_code, 200)
            self.user.profile.refresh_from_db()
            self.assertEqual(self.user.profile.preferred_regions, ['서울'])

    def test_invalid_region_and_flag_are_rejected_without_changes(self) -> None:
        for payload in ({'preferred_regions': ['없는 지역']}, {'nationwide': 'invalid'}):
            response = self.client.post('/api/v1/auth/onboarding/', payload, format='json')
            self.assertEqual(response.status_code, 422)
            self.user.profile.refresh_from_db()
            self.assertEqual(self.user.profile.preferred_regions, ['서울'])
            self.assertFalse(self.user.profile.onboarding_completed)

    def test_specific_regions_replace_existing_values(self) -> None:
        response = self.client.post('/api/v1/auth/onboarding/', {'preferred_regions': ['경기']}, format='json')
        self.assertEqual(response.status_code, 200)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.preferred_regions, ['경기'])

from datetime import date
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from races.models import Race


@override_settings(ADMIN_SECRET='test-editor')
class AdminCourseEditTests(APITestCase):
    def setUp(self) -> None:
        self.race = Race.objects.create(
            title='일반부 대회', slug='course-edit', sport='running', race_date=date(2099, 1, 1),
            region='서울', location='한강', latitude=Decimal('37.5512'),
            distances=[{'name': '일반부', 'distance_meter': 12500, 'fee': 20000, 'start_time': '08:15'}],
        )
        self.url = reverse('admin-race-detail', kwargs={'slug': self.race.slug})
        self.client.credentials(HTTP_AUTHORIZATION='Bearer test-editor', HTTP_X_ENDUROHUB_EDITOR='admin')

    def test_distance_round_trip_after_fee_edit(self) -> None:
        course = self.client.get(self.url).json()['distances'][0]
        self.assertEqual((course['distanceMeter'], course['startTime']), (12500, '08:15'))
        updated = {'name': course['name'], 'fee': 25000, 'distance_meter': course['distanceMeter'],
                   'start_time': course['startTime']}
        response = self.client.patch(self.url, {'distances': [updated]}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['distances'], [{**course, 'fee': 25000}])
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances, [updated])
        self.assertTrue(self.race.is_field_locked('distances'))

    def test_coordinates_support_decimals_and_clearing_and_reject_out_of_range_values(self) -> None:
        response = self.client.patch(self.url, {'latitude': 37.5623, 'longitude': 0}, format='json')
        self.assertEqual(response.status_code, 200)
        for bad in ({'latitude': -90.01}, {'longitude': 181}):
            self.assertEqual(self.client.patch(self.url, bad, format='json').status_code, 422)
        self.race.refresh_from_db()
        self.assertEqual((self.race.latitude, self.race.longitude), (Decimal('37.5623'), Decimal('0')))
        self.assertEqual(self.client.patch(self.url, {'latitude': None}, format='json').status_code, 200)
        self.race.refresh_from_db()
        self.assertIsNone(self.race.latitude)

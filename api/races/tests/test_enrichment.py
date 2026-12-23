import json
from datetime import timedelta
from typing import Any
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.http.response import HttpResponseBase
from django.test import TestCase, override_settings
from django.utils import timezone

from races.models import Race


@override_settings(ADMIN_SECRET='test')
class EnrichmentTests(TestCase):
    def setUp(self) -> None:
        self.client.defaults['HTTP_AUTHORIZATION'] = 'Bearer test'
        self.race = Race.objects.create(
            slug='island', title='섬 트레일', sport='trail_running', region='제주',
            race_date=timezone.localdate() + timedelta(days=5), location='등대 광장',
            source='crawl', official_url='https://club.example/', schedule_under_review=True,
            distances=[{'name': '18km', 'start_time': '09:00'}], giveaways=['완주기념품'],
        )

    def submit(self, **values: Any) -> HttpResponseBase:
        target = self.target()
        return self.client.post('/api/v1/admin/races/island/enrichment/', {
            'identity': target.get('identity'), 'detailUrl': 'https://club.example/race/12',
            **values,
        }, content_type='application/json')

    def test_add_courses_and_replace_only_generic_gifts(self) -> None:
        self.race.giveaways = ['티셔츠', '완주기념품']
        self.race.save()
        for _ in range(2):
            response = self.submit(distances=[{'name': '18K', 'fee': 29800}, {'name': '10km', 'fee': 29800}],
                                   giveaways=['완주서예작품'])
            self.assertEqual(response.status_code, 200)
            self.race.refresh_from_db()
            self.assertEqual(self.race.giveaways, ['티셔츠', '완주서예작품'])
            self.assertEqual(self.race.distances, [
                {'name': '18km', 'start_time': '09:00', 'fee': 29800, 'distance_meter': 18000},
                {'name': '10km', 'fee': 29800, 'distance_meter': 10000},
            ])

    def test_conflicting_fee_queues_once_and_never_cross_matches_5_and_15(self) -> None:
        self.race.distances = [{'name': '15km', 'fee': 30000, 'cutoff': '3시간'}]
        self.race.save()
        before = self.race.distances
        for _ in range(2):
            self.submit(distances=[{'name': '5km', 'fee': 10000}, {'name': '15km', 'fee': 40000}])
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances, before)
        pending = self.race.pending_changes.get(status='pending', field_name='distances')
        self.assertEqual(json.loads(pending.new_value or 'null'), [
            {**before[0], 'fee': 40000}, {'name': '5km', 'fee': 10000},
        ])

    def test_publish_only_matched_fields_during_review_and_invalidate_after_edit(self) -> None:
        def check() -> Any:
            return self.client.get('/api/v1/races/island/').json()['race']
        self.submit(distances=[{'name': '18km', 'fee': 29800}])
        data = check()
        self.assertTrue(data['scheduleUnderReview'])
        self.assertEqual(data['officialConfirmation'], {
            'date': True, 'location': True, 'courses': [{'name': '18km', 'fee': 29800}],
            'url': 'https://club.example/race/12',
        })
        self.assertFalse(data['isRegistrationOpen'])
        Race.objects.filter(pk=self.race.pk).update(distances=[{'name': '3km'}])
        self.assertNotIn('courses', check()['officialConfirmation'])
        Race.objects.filter(pk=self.race.pk).update(location='다른 장소')
        self.assertNotIn('officialConfirmation', check())

    def test_image_upload_rechecks_identity_locks_and_existing_images(self) -> None:
        token = self.target()['identity']

        def upload() -> HttpResponseBase:
            return self.client.post('/api/v1/admin/races/island/images/', {
                'kind': 'giveaway', 'identity': token, 'detailUrl': 'https://club.example/race/12',
                'images': SimpleUploadedFile('image.jpg', b'test'),
            }, HTTP_X_ENDUROHUB_ENRICH='2')

        with (patch('races.admin_api.save_upload', return_value='races/giveaway/p.jpg') as save,
              patch('races.admin_api.process_image')):
            Race.objects.filter(pk=self.race.pk).update(locked_fields=['giveaway_images'])
            self.assertEqual(upload().status_code, 409)
            Race.objects.filter(pk=self.race.pk).update(locked_fields=[])
            self.assertEqual(upload().status_code, 201)
            self.assertEqual(upload().status_code, 409)
            Race.objects.filter(pk=self.race.pk).update(giveaway_image_uploads=[], title='다른 대회')
            self.assertEqual(upload().status_code, 409)
            save.assert_called_once()

    def test_existing_photo_stays_until_review_and_original_path_is_retained(self) -> None:
        paths = ['races/course/road.jpg', 'races/course/map.jpg']
        Race.objects.filter(pk=self.race.pk).update(course_image_uploads=paths)
        audit = self.target()['courseAudit']
        self.assertEqual(len(audit['urls']), 2)
        url = '/api/v1/admin/races/island/course-audit/'
        payload = {'token': audit['token'], 'exclude': [0]}
        self.assertEqual(self.client.post(url, payload, content_type='application/json').status_code, 200)
        self.assertNotIn('courseAudit', self.target())
        proposal = self.race.pending_changes.get(status='pending')
        self.race.refresh_from_db()
        self.assertEqual(self.race.course_image_uploads, paths)
        self.assertEqual(json.loads(proposal.old_value or 'null'), paths)
        self.assertTrue(proposal.approve('editor'))
        self.race.refresh_from_db()
        self.assertEqual(self.race.course_image_uploads, paths[1:])
        self.assertEqual(self.client.post(url, payload, content_type='application/json').status_code, 409)

    def test_official_full_marathon_fee_is_queued_for_the_existing_full_distance(self) -> None:
        self.race.distances = [{'name': '42.195km', 'fee': 40000}, {'name': '5km', 'fee': 40000}]
        self.race.save()
        self.submit(distances=[{'name': '풀코스', 'fee': 80000}, {'name': '5km', 'fee': 40000}])
        proposal = self.race.pending_changes.get(status='pending')
        self.assertEqual(json.loads(proposal.new_value or 'null'), [
            {'name': '42.195km', 'fee': 80000, 'distance_meter': 42195},
            {'name': '5km', 'fee': 40000, 'distance_meter': 5000},
        ])

    def test_rechecked_fee_supersedes_only_an_exact_duplicate_alias_proposal(self) -> None:
        self.race.schedule_under_review = False
        self.race.distances = [{'name': '42.195km', 'fee': 40000}, {'name': '5km', 'fee': 40000}]
        self.race.save()
        extra = {'name': '풀코스', 'fee': 80000}
        original = self.race.distances
        old = self.race.pending_changes.create(
            field_name='distances', source='official_verification',
            old_value=json.dumps(original), new_value=json.dumps([*original, extra]),
        )
        self.submit(distances=[{**extra, 'fee': 90000}])
        self.assertEqual(self.race.pending_changes.get(status='pending'), old)
        self.submit(distances=[extra, {'name': '5km', 'fee': 40000}])
        old.refresh_from_db()
        self.assertEqual(old.status, 'superseded')
        self.assertFalse(old.approve('editor'))
        current = self.race.pending_changes.get(status='pending')
        self.assertEqual(json.loads(current.new_value or 'null'), [{**original[0], 'fee': 80000}, original[1]])
        race = self.client.get('/api/v1/races/island/').json()['race']
        self.assertIsNone(race['distances'][0].get('fee'))
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances, original)

    def test_yearly_listing_hides_the_same_disputed_fee_as_detail(self) -> None:
        self.race.schedule_under_review = False
        self.race.distances = [{'name': '42.195km', 'fee': 40000}, {'name': '5km', 'fee': 40000}]
        self.race.save()
        self.submit(distances=[{'name': '풀코스', 'fee': 80000}, {'name': '5km', 'fee': 40000}])
        day = self.race.race_date
        rows = self.client.get(f'/api/v1/races/year/{day.year}/').json()['races'][str(day.month)]
        data = next(r for r in rows if r['slug'] == self.race.slug)
        self.assertIsNone(data['distances'][0].get('fee'))
        self.assertEqual(data['entryFee'], [{'distance': '5km', 'fee': '40000'}])

    def test_only_disputed_fee_is_hidden_until_the_editor_decides(self) -> None:
        self.race.schedule_under_review = False
        self.race.distances = [{'name': '42.195km', 'fee': 40000}, {'name': '5km', 'fee': 40000}]
        self.race.save()
        self.submit(distances=[{'name': '풀코스', 'fee': 80000}, {'name': '5km', 'fee': 40000}])
        url = '/api/v1/races/island/'
        data = self.client.get(url).json()['race']
        self.assertNotIn('scheduleUnderReview', data)
        self.assertIsNone(data['distances'][0].get('fee'))
        self.assertEqual(data['distances'][1]['fee'], 40000)
        self.assertEqual(data['entryFee'], [{'distance': '5km', 'fee': '40000'}])
        self.assertTrue(self.race.pending_changes.get().approve('editor'))
        self.assertEqual(self.client.get(url).json()['race']['distances'][0]['fee'], 80000)

    def target(self) -> Any:
        return self.client.get('/api/v1/admin/races/enrich-targets/?version=2').json()['targets'][0]

    def test_recheck_partial_official_data_and_respect_locks(self) -> None:
        target = self.target()
        self.assertEqual(target['location'], '등대 광장')
        self.assertTrue(target['scheduleUnderReview'])
        self.assertTrue({'distances', 'giveaways', 'course_images', 'giveaway_images'} <= set(target['missing']))
        self.race.locked_fields = ['distances', 'giveaway_images']
        self.race.giveaways = ['완주메달']
        self.race.save()
        self.assertEqual(self.target()['missing'], ['course_images'])
        self.race.auto_update_enabled = False
        self.race.save()
        self.assertEqual(self.client.get('/api/v1/admin/races/enrich-targets/?version=2').json()['targets'], [])

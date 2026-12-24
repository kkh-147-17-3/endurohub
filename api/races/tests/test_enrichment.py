import json
from datetime import timedelta
from typing import Any
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.http.response import HttpResponse, HttpResponseBase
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
            self.race.refresh_from_db()
            assert self.race.field_sources is not None
            self.assertEqual(self.race.field_sources['giveaway_image_uploads']['source'], 'official')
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

    def test_duplicate_protocol_on_kma_event_keeps_the_original_identity(self) -> None:
        event = 'https://mara1080.com/event/8f263431-f721-425d-b16a-e20727c3e11e'
        self.race.official_url = 'http://' + event
        self.race.save()
        self.assertEqual(self.target()['officialUrl'], event)
        self.assertEqual(self.submit(detailUrl=event, report={'distances': 'UNCHANGED'}).status_code, 200)
        different = event.replace('/8f26', '/9f26')
        self.assertEqual(self.submit(detailUrl=different, report={'distances': 'SAVED'}).status_code, 409)
        self.race.refresh_from_db()
        self.assertEqual(self.race.official_url, 'http://' + event)
        self.assertEqual((self.race.collection_report or {})['url'], event)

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

    def test_general_options_and_half_alias(self) -> None:
        self.race.distances = [{'name':'21.0975km','start_time':'10:00'}]
        self.race.save()
        options = [{'name':'군민','price':15000,'general':False},
                   {'name':'티셔츠','price':50000,'general':True,'giveaways':['긴팔 티셔츠']},
                   {'name':'마라톤화','price':99000,'general':True}]
        for _ in range(2):
            result = self.submit(distances=[{'name':'Half','feeOptions':options}])
            self.assertEqual(result.status_code, 200)
        self.race.refresh_from_db()
        course, = self.race.distances
        self.assertEqual(course['start_time'], '10:00')
        self.assertEqual(course['fee'], 50000)
        self.assertEqual(course['fee_options'], options)
        data = self.client.get('/api/v1/races/island/').json()['race']
        self.assertEqual(data['distances'][0]['feeOptions'], options)


    def test_no_general_option_requires_review(self) -> None:
        self.submit(distances=[{'name':'18km','fee':15000,'feeOptions':[
            {'name':'군민','price':15000,'general':False}]}])
        self.race.refresh_from_db()
        assert self.race.distances is not None
        self.assertNotIn('fee', self.race.distances[0])
        self.assertNotIn('fee_options', self.race.distances[0])
        self.assertTrue(self.race.pending_changes.filter(field_name='distances', status='pending').exists())


    def test_exact_cutoff_is_closed_in_search_and_detail(self) -> None:
        from datetime import datetime, time
        self.race.schedule_under_review = False
        self.race.registration_start = timezone.localdate() - timedelta(days=1)
        self.race.registration_end = timezone.localdate()
        self.race.save()
        self.submit(registrationEnd=str(timezone.localdate()), registrationEndTime='12:00')
        self.race.refresh_from_db()
        for t, expected in [(time(11,59,59),'registration_open'),(time(12),'registration_closed')]:
            now = timezone.make_aware(datetime.combine(self.race.registration_end, t))
            with patch('django.utils.timezone.now', return_value=now):
                self.assertEqual(self.race.computed_status, expected)
                self.assertTrue(Race.objects.by_status(expected).filter(pk=self.race.pk).exists())
                self.assertFalse(Race.objects.by_status('registration_open' if expected.endswith('closed') else
                                                       'registration_closed').filter(pk=self.race.pk).exists())


    def test_schedule_changes_hidden_until_approved(self) -> None:
        from datetime import time
        self.race.schedule_under_review = False
        self.race.registration_end = timezone.localdate() + timedelta(days=3)
        self.race.start_time = time(9)
        self.race.save()
        end = timezone.localdate() + timedelta(days=2)
        for _ in range(2):
            self.submit(registrationEnd=str(end), registrationEndTime='12:00', startTime='10:00', gatheringTime='09:00')
        self.race.refresh_from_db()
        self.assertEqual(self.race.start_time, time(9))
        self.assertEqual(self.race.pending_changes.filter(status='pending').count(), 2)
        public = self.client.get('/api/v1/races/island/').json()['race']
        self.assertFalse(public.get('registrationEnd'))
        self.assertFalse(public.get('startTime'))
        self.assertEqual(public['gatheringTime'][:5], '09:00')
        self.assertTrue(public['registrationReview'])
        for pending in self.race.pending_changes.all():
            self.assertTrue(pending.approve('admin'))
        self.race.refresh_from_db()
        self.assertEqual(self.race.registration_end_time, time(12))
        self.assertEqual(self.race.start_time, time(10))


    def test_registration_closed_or_reopened(self) -> None:
        self.race.schedule_under_review = False
        self.race.registration_start = timezone.localdate() - timedelta(days=2)
        self.race.registration_end = timezone.localdate() + timedelta(days=3)
        self.race.save()
        self.submit(registrationState='closed', notice='참가 신청 조기 마감 확정')
        self.race.refresh_from_db()
        self.assertEqual(self.race.computed_status, 'registration_closed')
        self.submit(registrationState='open', notice='추가 접수 재개')
        self.race.refresh_from_db()
        self.assertEqual(self.race.status, 'registration_closed')
        self.assertTrue(self.race.pending_changes.filter(field_name='status',status='pending').exists())


    def test_report_and_retry_do_not_mark_identity_as_saved(self) -> None:
        path = '/api/v1/admin/races/island/enrichment/'
        result = self.submit()
        assert isinstance(result, HttpResponse)
        self.assertEqual(json.loads(result.content)['changed'], [])
        response = self.client.post(path, dict(identity=self.target()['identity'],
            detailUrl=self.race.official_url, report={'course_images':'IMAGE_READ_FAILED',
            'distances':'UNCHANGED'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.race.refresh_from_db()
        assert self.race.collection_report is not None
        self.assertEqual(self.race.collection_report['fields']['course_images'], 'IMAGE_READ_FAILED')
        self.assertNotIn('SAVED', str(self.race.collection_report['fields']))


    def test_retry_selected_race_only(self) -> None:
        other = Race.objects.create(slug="elsewhere", title="타 대회", location="강원", sport="running",
            race_date=self.race.race_date, region='강원', official_url='https://club.example/other')
        targets = self.client.get('/api/v1/admin/races/enrich-targets/', {'version':'2','ids':str(other.pk)})
        self.assertEqual([r['id'] for r in targets.json()['targets']], [other.pk])
        from django.contrib import admin
        from django.test import RequestFactory
        from races.admin import RaceAdmin
        model_admin = admin.site._registry[Race]
        assert isinstance(model_admin, RaceAdmin)
        with patch('celery.current_app.send_task') as dispatch, patch.object(model_admin, 'message_user'):
            model_admin.retry_enrichment(RequestFactory().post('/'), Race.objects.filter(pk=other.pk))
            dispatch.assert_called_once_with('crawler.enrich', kwargs={'race_ids':[other.pk]}, queue='crawler')


    def test_event_uuid_binds_detail_and_notice(self) -> None:
        first = 'https://mara1080.com/event/2c881231-b5dd-4ae8-a587-c02d539566af'
        second = 'https://mara1080.com/event/3a1225a6-b473-4fb7-8f26-cda304cff617'
        self.race.official_url = first
        self.race.save()
        self.assertEqual(self.submit(detailUrl=second + '/guide/overview').status_code,409)
        self.assertEqual(self.submit(detailUrl=first,noticeUrl=second + '/notices/notice/other').status_code,409)
        self.assertEqual(self.submit(detailUrl=first + '/guide/overview').status_code,200)


    def test_notice_review_never_cancels_whole_race(self) -> None:
        for _ in range(2):
            self.submit(reviewNotices=['10km 3인 1조 단체전 시행 취소 안내'])
        self.race.refresh_from_db()
        self.assertNotEqual(self.race.computed_status,'cancelled')
        self.assertEqual(self.race.pending_changes.filter(status='pending',field_name='organizer_notices').count(),1)


    def test_rejected_time_does_not_reappear_and_deadline_hidden_in_filters(self) -> None:
        from datetime import time
        self.race.schedule_under_review = False
        self.race.registration_end = timezone.localdate()+timedelta(days=3)
        self.race.registration_start = timezone.localdate()-timedelta(days=1)
        self.race.start_time = time(9)
        self.race.save()
        values = dict(registrationEnd=str(timezone.localdate()+timedelta(days=2)), startTime='10:00')
        self.submit(**values)
        self.race.refresh_from_db()
        self.assertFalse(Race.objects.by_status('registration_open').filter(pk=self.race.pk).exists())
        for p in self.race.pending_changes.all():
            self.assertTrue(p.reject('admin'))
        self.submit(**values)
        self.race.refresh_from_db()
        self.assertIsNone(self.race.organizer_review)
        self.assertFalse(self.race.pending_changes.filter(status='pending').exists())
        self.assertEqual(self.race.computed_status, 'registration_open')

    def test_options_do_not_duplicate_existing_half_alias_pair(self) -> None:
        self.race.distances = [{'name':'21.0975km','fee':35000},{'name':'하프'}]
        self.race.save()
        self.submit(distances=[{'name':'Half','fee':45000}])
        self.assertEqual(self.race.pending_changes.filter(field_name='distances').count(),1)
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances[0]['fee'],35000)


    def test_status_refresh_can_run_after_fee_and_images_locked(self) -> None:
        self.race.schedule_under_review = False
        self.race.status = 'registration_closed'
        self.race.locked_fields = ['distances','giveaways','course_images','giveaway_images']
        self.race.save()
        response = self.client.get('/api/v1/admin/races/enrich-targets/',{'version':'2','schedule':'1'})
        self.assertIn('schedule', response.json()['targets'][0]['missing'])
        target = response.json()['targets'][0]
        result = self.client.post('/api/v1/admin/races/island/enrichment/', {
            'identity':target['identity'], 'detailUrl':self.race.official_url, 'startTime':'10:00',
        }, content_type='application/json')
        self.assertEqual(result.status_code, 200)
        self.race.refresh_from_db()
        self.assertEqual(str(self.race.start_time), '10:00:00')

import json
from datetime import timedelta
from typing import Any
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.http.response import HttpResponse, HttpResponseBase
from django.test import TestCase, override_settings
from django.utils import timezone

from races.listing_cache import invalidate_listings
from races.models import Race


@override_settings(ADMIN_SECRET='test')
class EnrichmentTests(TestCase):
    def setUp(self) -> None:
        # TestCase rolls back on_commit callbacks, including the yearly listing refresh.
        invalidate_listings()
        self.addCleanup(invalidate_listings)
        self.client.defaults['HTTP_AUTHORIZATION'] = 'Bearer test'
        self.race = Race.objects.create(
            slug='island', title='섬 트레일', sport='trail_running', region='제주',
            race_date=timezone.localdate() + timedelta(days=5), location='등대 광장',
            source='crawl', official_url='https://club.example/', schedule_under_review=True,
            distances=[{'name': '18km', 'start_time': '09:00'}], giveaways=['완주기념품'],
        )

    def test_same_organizer_after_idna_conversion_but_never_a_sibling_event(self) -> None:
        from races.services.enrichment import identity, matches_target

        self.race.official_url = 'http://www.경포마라톤.com'
        token = identity(self.race)
        self.assertTrue(matches_target(self.race, token, 'https://xn--289av7rnxbd06bmrc.com/page/info.php'))
        for path, other in [
            ('/comp/21523', '/comp/21524'),
            ('/competitions/one', '/competitions/two'),
            ('/?csno=123', '/info?csno=456'),
            ('/?wma=123', '/info?wma=123&wma=456'),
        ]:
            with self.subTest(path=path):
                self.race.official_url = 'https://organizer.example' + path
                token = identity(self.race)
                self.assertTrue(matches_target(self.race, token, self.race.official_url))
                self.assertFalse(matches_target(self.race, token, 'https://organizer.example' + other))

    def submit(self, **values: Any) -> HttpResponseBase:
        target = self.target()
        return self.client.post('/api/v1/admin/races/island/enrichment/', {
            'identity': target.get('identity'), 'detailUrl': 'https://club.example/race/12',
            **values,
        }, content_type='application/json')

    def test_cancelled_edition_blocks_old_guide_until_explicit_status_approval(self) -> None:
        before = self.race.status
        notice = '섬 트레일 대회 개최 취소 및 전액 환불'
        for _ in range(2):
            response = self.submit(cancellation=notice, noticeUrl='https://club.example/cancel',
                                   distances=[{'name': '10km'}], giveaways=['모자'])
            self.assertEqual(response.status_code, 200)
            assert isinstance(response, HttpResponse)
            self.assertIn('status', json.loads(response.content)['pending'])
        self.race.refresh_from_db()
        self.assertEqual(self.race.status, before)
        self.assertEqual(self.race.giveaways, ['완주기념품'])
        self.assertEqual(len(self.race.distances or []), 1)
        self.assertIsNone(self.race.official_evidence)
        change = self.race.pending_changes.get(status='pending', field_name='status')
        self.assertEqual(change.new_value, 'cancelled')
        self.assertEqual((change.organizer_data or {})['notice'], notice)
        self.assertTrue(change.approve('editor'))
        self.race.refresh_from_db()
        self.assertEqual(self.race.status, 'cancelled')

    def test_pending_cancellation_also_blocks_later_scrapes_and_new_photos(self) -> None:
        self.submit(cancellation='섬 트레일 대회 취소')
        self.submit(giveaways=['후드티'])
        self.race.refresh_from_db()
        self.assertEqual(self.race.giveaways, ['완주기념품'])
        self.assertIsNone(self.race.official_evidence)
        from races.services.enrichment import identity
        with patch('races.admin_api.save_upload') as save:
            response = self.client.post('/api/v1/admin/races/island/images/', {
                'kind': 'giveaway', 'identity': identity(self.race), 'detailUrl': 'https://club.example/race/12',
                'images': SimpleUploadedFile('image.jpg', b'test'),
            }, HTTP_X_ENDUROHUB_ENRICH='2')
            self.assertEqual(response.status_code, 409)
            save.assert_not_called()
        proposal = self.race.pending_changes.get(status='pending', field_name='status')
        proposal.reject('editor')
        self.submit(cancellation='섬 트레일 대회 취소')
        self.assertFalse(self.race.pending_changes.filter(status='pending').exists())
        self.submit(giveaways=['모자'])
        self.race.refresh_from_db()
        self.assertEqual(self.race.giveaways, ['모자'])

    def test_latest_official_venue_replaces_previous_value_with_history_and_new_proof(self) -> None:
        from races.services.enrichment import identity
        from races.services.field_sources import remember
        remember(self.race, ['location'], 'official', 'https://club.example/old')
        old_token = identity(self.race)
        official = '풀코스: 광화문광장(예정) / 10km코스: 잠실종합운동장(예정)'
        result = self.submit(location=official)
        self.race.refresh_from_db()
        self.assertEqual(self.race.location, official)
        assert isinstance(result, HttpResponse)
        token = json.loads(result.content)['identity']
        self.assertEqual(token, identity(self.race))
        self.assertNotEqual(token, old_token)
        self.assertEqual((self.race.official_evidence or {})['identity'], identity(self.race))
        self.submit(location=official)
        history = self.race.pending_changes.get(field_name='location', status='approved')
        self.assertEqual((history.old_value, history.new_value), ('등대 광장', official))
        self.assertEqual((history.organizer_data or {})['url'], 'https://club.example/race/12')
        self.assertEqual((self.race.field_sources or {})['location']['source'], 'official')
        self.assertEqual(self.submit(location='이전 위치', identity=old_token).status_code, 409)

    def test_protected_venue_difference_never_confirms_stored_location_or_removes_other_review(self) -> None:
        from races.services.field_sources import remember
        self.race.locked_fields = ['location']
        self.race.save()
        self.submit(location='수서역 6번 출구')
        self.race.refresh_from_db()
        self.assertEqual(self.race.location, '등대 광장')
        self.assertIsNone(self.race.official_evidence)
        self.race.locked_fields = []
        self.race.verified_at = timezone.now()
        self.race.save()
        self.submit(location='수서역 6번 출구')
        self.race.refresh_from_db()
        self.assertEqual(self.race.location, '등대 광장')
        self.race.verified_at = None
        self.race.save()
        remember(self.race, ['location'], 'admin')
        self.submit(location='수서역 6번 출구')
        self.race.refresh_from_db()
        self.assertEqual(self.race.location, '등대 광장')
        self.assertIsNone(self.race.official_evidence)
        self.assertFalse(self.race.pending_changes.filter(field_name='location', status='approved').exists())

    def test_report_preserves_bounded_attempts_without_changing_public_race(self) -> None:
        row = {'url': 'https://club.example/info', 'status': 200, 'length': 541, 'frames': 1,
               'reason': 'VENUE_MISSING', 'links': 3, 'posters': 1}
        response = self.submit(report={'distances': 'VENUE_MISSING'}, trace=[row])
        self.assertEqual(response.status_code, 200)
        self.race.refresh_from_db()
        report = self.race.collection_report or {}
        self.assertEqual(report.get('trace'), [row])
        self.assertIsNone(self.race.official_evidence)
        self.assertEqual(self.submit(report={}, trace=[row] * 33).status_code, 400)
        self.assertEqual(self.submit(report={}, trace=[{**row, 'url': 'javascript:x'}]).status_code, 400)
        from races.admin import RaceAdmin
        from django.contrib import admin
        details = RaceAdmin(Race, admin.site).collection_details(self.race)
        self.assertIn('장소 근거 부족', details)
        self.assertIn('https://club.example/info', details)
        self.assertIn('541', details)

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

    def test_calendar_detail_candidate_requires_a_match_for_this_day_and_title(self) -> None:
        self.race.official_url = 'http://runable.me'
        detail = 'https://runable.me/comp/21523'
        evidence = f'{self.race.title} · {self.race.race_date} · {self.race.location}'
        step = {'url': detail, 'reason': 'MATCHED', 'evidence': evidence}
        self.race.collection_report = {'url': detail, 'trace': [step]}
        self.race.save()
        self.assertEqual(self.target()['calendarDetail'], detail)
        for delta in [{'reason': 'TITLE_MISMATCH'}, {'url': 'https://runable.me/comp/21524'},
                      {'evidence': '다른 연도 · 2026-01-01 · 다른 장소'}]:
            self.race.collection_report = {'url': detail, 'trace': [{**step, **delta}]}
            self.race.save()
            self.assertFalse(self.target().get('calendarDetail'))
        for url in ['https://other.example/comp/21523', 'https://runable.me/comp/21523?another',
                    'https://runable.me/account/login', 'http://runable.me/comp/21523']:
            self.race.collection_report = {'url': url, 'trace': [dict(step, url=url)]}
            self.race.save()
            self.assertFalse(self.target().get('calendarDetail'))

    def test_public_courses_suppress_only_bare_placeholders_and_empty_course_suffixes(self) -> None:
        self.race.schedule_under_review = False
        self.race.distances = [
            {'name': '추후안내'}, {'name': '10km', 'fee': 35000, 'distance_meter': 10000},
            {'name': '10km코스', 'distance_meter': 10000}, {'name': '5km', 'distance_meter': 5000},
            {'name': '5km코스', 'distance_meter': 5000}, {'name': '5km 걷기'},
            {'name': '3km'}, {'name': '3km코스', 'start_time': '09:20'},
            {'name': '1km'}, {'name': '1km코스', 'fee': 5000},
            {'name': '8km'}, {'name': '8km코스', 'distance_meter': 8300},
        ]
        self.race.save()
        original = self.race.distances
        day = self.race.race_date
        year = self.client.get(f'/api/v1/races/year/{day.year}/').json()['races'][str(day.month)]
        detail = self.client.get('/api/v1/races/island/').json()['race']
        for data in [detail, next(r for r in year if r['slug'] == 'island')]:
            self.assertEqual([r['name'] for r in data['distances']],
                             ['10km', '5km', '5km 걷기', '3km', '3km코스', '1km', '1km코스', '8km', '8km코스'])
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances, original)

    def test_course_suffix_is_not_added_twice_and_conflicting_fee_stays_pending(self) -> None:
        self.race.schedule_under_review = False
        self.race.distances = [{'name': '10km', 'fee': 35000, 'distance_meter': 10000}]
        self.race.save()
        self.submit(distances=[{'name': '10km코스', 'fee': 35000}])
        self.race.refresh_from_db()
        self.assertEqual(len(self.race.distances or []), 1)
        self.submit(distances=[{'name': '10km코스', 'fee': 45000}])
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances, [{'name': '10km', 'fee': 35000, 'distance_meter': 10000}])
        self.assertTrue(self.race.pending_changes.filter(status='pending', field_name='distances').exists())
        self.assertIsNone(self.client.get('/api/v1/races/island/').json()['race']['distances'][0].get('fee'))

    def test_gift_only_exemption_excludes_changed_labels_amounts_and_eligibility(self) -> None:
        options = [
            {'name': '티셔츠', 'price': 50000, 'general': True, 'giveaways': ['티셔츠']},
            {'name': '운동화', 'price': 99000, 'general': True, 'giveaways': ['운동화']},
        ]
        changes: list[dict[str, Any]] = [{'general': False}, {'name': '일반'}, {'price': 110000}]
        self.race.distances = [{'name': f'{i}km', 'fee': 50000, 'fee_options': options} for i in range(1, 4)]
        self.race.save()
        response = self.submit(distances=[{'name': f'{i}km', 'feeOptions': [options[0], dict(options[1], **delta)]}
                                          for i, delta in enumerate(changes, 1)])
        self.assertEqual(response.status_code, 200)
        detail = self.client.get('/api/v1/races/island/').json()['race']
        for row in detail['distances'] + detail['officialConfirmation']['courses']:
            self.assertIsNone(row.get('fee'))
            self.assertIsNone(row.get('feeOptions'))
        self.assertIsNone(detail.get('entryFee'))

    def test_gift_only_option_change_keeps_verified_fees_while_review_stays_pending(self) -> None:
        self.race.schedule_under_review = False
        options = [
            {'name': '티셔츠', 'price': 50000, 'general': True, 'giveaways': ['티셔츠', '모바일 기록증']},
            {'name': '마라톤화', 'price': 99000, 'general': True, 'giveaways': ['마라톤화', '모바일 기록증']},
        ]
        self.race.distances = [{'name': '10km', 'fee': 50000, 'fee_options': options},
                               {'name': '5km', 'fee': 35000}]
        self.race.save()
        observed = [dict(o, giveaways=[o['name']]) for o in options]
        for _ in range(2):
            self.assertEqual(self.submit(distances=[{'name': '10K', 'feeOptions': observed},
                                                     {'name': '5km', 'fee': 40000}]).status_code, 200)
        original = self.race.distances
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances, original)
        proposal = self.race.pending_changes.get(status='pending', field_name='distances')
        self.assertEqual(json.loads(proposal.new_value or '[]')[0]['fee_options'], observed)
        day = self.race.race_date
        year = self.client.get(f'/api/v1/races/year/{day.year}/').json()['races'][str(day.month)]
        detailed = self.client.get('/api/v1/races/island/').json()['race']
        for data in [detailed, next(r for r in year if r['slug'] == 'island')]:
            self.assertEqual(data['entryFee'], [{'distance': '10km', 'fee': '50000'}])
            self.assertEqual(data['distances'][0]['feeOptions'], options)
            self.assertIsNone(data['distances'][1].get('fee'))
        self.assertTrue(self.race.pending_changes.filter(pk=proposal.pk, status='pending').exists())

    def test_gift_only_change_does_not_hide_a_confirmed_price_on_a_reviewed_schedule(self) -> None:
        saved = [{'name': '일반', 'price': 35000, 'general': True, 'giveaways': ['기록증', '메달']}]
        self.race.distances = [{'name': '5km', 'fee': 35000, 'fee_options': saved}]
        self.race.save()
        self.submit(distances=[{'name': '5km', 'feeOptions': [dict(saved[0], giveaways=['메달'])]}])
        detail = self.client.get('/api/v1/races/island/').json()['race']
        self.assertEqual(detail['officialConfirmation']['courses'][0]['fee'], 35000)
        self.assertEqual(detail['distances'][0]['feeOptions'], saved)
        self.assertTrue(self.race.pending_changes.filter(status='pending').exists())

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

    def test_venue_change_keeps_map_public_and_only_warns_admin(self) -> None:
        from django.contrib import admin
        from races.admin import RaceAdmin
        self.race.schedule_under_review = False
        self.race.address = '제주 등대로 7'
        self.race.latitude, self.race.longitude = '33.1100000', '126.1200000'
        self.race.locked_fields = ['address', 'latitude', 'longitude']
        self.race.save()
        path = '/api/v1/races/island/'
        before = self.client.get(path).json()['race']
        self.submit(location='수서역 6번 출구')
        self.submit(location='수서역 6번 출구')
        self.race.refresh_from_db()
        after = self.client.get(path).json()['race']
        self.assertEqual(after['location'], '수서역 6번 출구')
        for key in ('address', 'latitude', 'longitude'):
            self.assertIsNotNone(before[key])
            self.assertEqual(after[key], before[key])
        self.assertFalse(self.race.pending_changes.filter(status='pending').exists())
        view = RaceAdmin(Race, admin.site)
        html = view.source_details(self.race)
        for item in ('등대 광장', '수서역 6번 출구', '제주 등대로 7', '33.1100000', '126.1200000', '지도 정보 확인'):
            self.assertIn(item, html)
        self.assertNotIn('지도 정보 확인', json.dumps(after, ensure_ascii=False))
        self.race.address, self.race.latitude, self.race.longitude = '서울 새 주소', '37.1', '127.1'
        self.race.save()
        self.assertNotIn('지도 정보 확인', view.source_details(self.race))

    def test_provisional_day_does_not_confirm_a_review_or_supply_a_final_start(self) -> None:
        values = dict(provisionalDate=True, startTime='08:00', gatheringTime='07:00', giveaways=['완주메달'])
        response = self.submit(**values)
        self.assertEqual(response.status_code, 200)
        assert isinstance(response, HttpResponse)
        self.assertFalse(json.loads(response.content)['confirmed'])
        self.assertNotIn('officialConfirmation', self.client.get('/api/v1/races/island/').json()['race'])
        self.race.refresh_from_db()
        self.assertEqual(self.race.giveaways, ['완주메달'])
        self.race.schedule_under_review = False
        self.race.save()
        self.submit(**values)
        self.race.refresh_from_db()
        self.assertIsNone(self.race.start_time)
        self.assertIsNone(self.race.gathering_time)
        self.submit(startTime='08:00')
        self.race.refresh_from_db()
        self.assertEqual(str(self.race.start_time), '08:00:00')

    def test_venue_recheck_survives_image_only_backlog_but_respects_admin_locks(self) -> None:
        url = '/api/v1/admin/races/enrich-targets/?version=2&schedule=1'
        self.race.locked_fields = ['giveaways', 'distances', 'giveaway_images']
        self.race.save()
        row = self.client.get(url).json()['targets'][0]
        self.assertEqual(set(row['missing']), {'location', 'course_images'})
        self.race.locked_fields += ['location']
        self.race.save()
        row = self.client.get(url).json()['targets'][0]
        self.assertEqual(row['missing'], ['course_images'])
        self.race.locked_fields = []
        self.race.verified_at = timezone.now()
        self.race.save()
        self.assertNotIn('location', self.client.get(url).json()['targets'][0]['missing'])

    def test_admin_labels_distinguish_cancellation_and_unconfirmed_guides(self) -> None:
        from django.contrib import admin
        from races.admin import RaceAdmin
        url = 'https://club.example/guide'
        names = {'POSTER_UNCONFIRMED': '포스터 근거 부족', 'EDITION_MISSING': '회차 근거 부족',
                 'DATE_CONFLICT': '공식 자료 간 개최일 충돌', 'VIRTUAL_PERIOD': '비대면 누적형',
                 'PROVISIONAL_DATE': '개최일 예정', 'NAVIGATION_LIMIT': '탐색 한도 도달',
                 'FEE_CONFLICT': '공식 자료 간 참가비 충돌'}
        rows = [dict(url=url, reason=reason, length=420) for reason in names]
        response = self.submit(trace=rows, report={'distances': 'FEE_CONFLICT', 'schedule': 'PROVISIONAL_DATE'})
        self.assertEqual(response.status_code, 200)
        self.race.refresh_from_db()
        html = RaceAdmin(Race, admin.site).collection_details(self.race)
        for label in names.values():
            self.assertIn(label, html)
        self.assertIn('참가비 충돌', html.split('공식 페이지 탐색 기록')[0])

    def test_conflicting_official_lists_do_not_publish_an_old_fee_as_verified(self) -> None:
        self.race.schedule_under_review = False
        self.race.distances = [{'name': '33km', 'fee': 90000}, {'name': '5km', 'fee': 30000}]
        self.race.save()
        detail = 'https://club.example/race/12'
        values = dict(distances=[{'name': '33km'}], feeConflicts=['33km'],
                      reviewNotices=['33km 참가비 충돌 · 70,000원 / 120,000원'], sources=[detail])
        self.submit(**values)
        self.submit(**values)
        self.race.refresh_from_db()
        self.assertEqual((self.race.distances or [])[0]['fee'], 90000)
        item = self.race.pending_changes.get(status='pending', field_name='organizer_notices')
        self.assertEqual((item.organizer_data or {})['sources'], [detail])
        public = self.client.get('/api/v1/races/island/').json()['race']
        self.assertIsNone(public['distances'][0].get('fee'))
        self.assertEqual(public['entryFee'], [{'distance': '5km', 'fee': '30000'}])
        self.assertTrue(item.reject('editor'))
        public = self.client.get('/api/v1/races/island/').json()['race']
        self.assertEqual(public['distances'][0]['fee'], 90000)

    def test_urgent_cancellation_replaces_outdated_reopening(self) -> None:
        self.race.schedule_under_review = False
        self.race.status = 'registration_closed'
        self.race.save()
        self.submit(registrationState='open', notice='추가 접수 재개')
        prior = self.race.pending_changes.get(field_name='status', status='pending')
        self.assertEqual(prior.new_value, 'registration_open')
        for _ in range(2):
            self.submit(cancellation='섬 트레일 대회 전체 취소')
        prior.refresh_from_db()
        self.assertEqual(prior.status, 'superseded')
        self.assertFalse(prior.approve('editor'))
        self.race.refresh_from_db()
        urgent = self.race.pending_changes.get(field_name='status', status='pending')
        self.assertEqual(self.race.status, 'registration_closed')
        self.assertEqual((self.race.organizer_review or {})['status'], urgent.pk)
        self.assertTrue((urgent.organizer_data or {})['urgent'])
        self.assertTrue(urgent.approve('editor'))
        self.race.refresh_from_db()
        self.assertEqual(self.race.status, 'cancelled')

from datetime import date, timedelta
from typing import Any

from django.test import TestCase

from races import tasks
from races.models import Race, RacePendingChange


class VerificationTests(TestCase):
    def setUp(self) -> None:
        self.race = Race.objects.create(
            title='한강 마라톤', race_date=date(2037, 3, 7), region='서울', location='서울',
            slug='river', sport='running', source='crawl', official_url='http://rocknrun.kr/JTR',
            registration_start=date(2036, 12, 3),
        )

    def row(self, field: str, value: Any) -> dict[str, Any]:
        return dict(field=field, value=value, source='https://rocknrun.kr/info',
                    evidence=f'한강 마라톤 {field} {value}')

    def receive(self, *fields: dict[str, Any], **extra: Any) -> None:
        tasks.receive_verification(dict(
            id=self.race.pk, title=self.race.title, raceDate='2037-03-07', officialUrl=self.race.official_url,
        ), {**dict(pages=1, issues=[], events=[], fields=list(fields)), **extra})
        self.race.refresh_from_db()

    def test_short_distance_labels_do_not_duplicate_existing_winter_courses(self) -> None:
        courses = [{'name': '스노우트레일런 11K', 'fee': 80000}, {'name': '스노우트레일런 5K', 'fee': 50000},
                   {'name': '10.7km 트레킹', 'fee': 30000}, {'name': '키즈런 600m', 'fee': 30000},
                   {'name': '키즈런 1.2km', 'fee': 30000}]
        Race.objects.filter(pk=self.race.pk).update(distances=courses, locked_fields=['distances'])
        self.receive(self.row('distances', [{'name': '11K', 'fee': 80000}, {'name': '5K', 'fee': 50000}]))
        self.assertFalse(self.race.pending_changes.exists())
        self.assertEqual(self.race.distances, courses)
        run = self.race.verifications.get()
        self.assertIn('종목 또는 참가비 누락', str(run.issues))
        self.assertFalse(run.observations.filter(verified_at__isnull=False).exists())

    def test_full_alias_reviews_the_existing_fee_not_a_fourth_course(self) -> None:
        import json
        self.race.distances = [{'name': '42.195km', 'fee': 40000, 'start_time': '08:00'},
                               {'name': '10km', 'fee': 60000}, {'name': '5km', 'fee': 40000}]
        self.race.save()
        self.receive(self.row('distances', [{'name': '풀코스', 'fee': 80000}, {'name': '10K', 'fee': 60000}]))
        change = self.race.pending_changes.get()
        self.assertEqual(json.loads(change.new_value or 'null'),
                         [{**self.race.distances[0], 'fee': 80000}, *self.race.distances[1:]])
        self.assertEqual(self.race.distances[0]['fee'], 40000)

    def test_matching_field_tracks_each_check_without_marking_the_whole_race(self) -> None:
        before = self.race.updated_at
        row = self.row('registration_start', '2036-12-03')
        self.receive(row)
        self.receive(row)
        runs = self.race.verifications.order_by('pk')
        self.assertEqual(runs.count(), 2)
        latest = runs[1].observations.get()
        self.assertEqual((latest.field, latest.source, latest.evidence, latest.value),
                         ('registration_start', row['source'], row['evidence'], '2036-12-03'))
        self.assertEqual(latest.verified_at, runs[1].checked_at)
        self.assertIsNone(self.race.verified_at)
        self.assertEqual(self.race.updated_at, before)
        self.assertFalse(RacePendingChange.objects.exists())

    def test_registered_http_uses_the_same_auto_fill_and_verification_limits_as_https(self) -> None:
        url = 'http://rocknrun.kr/info'
        self.receive(dict(self.row('organizer', '한강시'), source=url),
                     dict(self.row('location', '새 공원'), source=url),
                     dict(self.row('address', '외부'), source='http://other.org/'),
                     dict(self.row('address', '비표준'), source='http://rocknrun.kr:8888/info'))
        self.assertEqual(self.race.organizer, '한강시')
        self.assertEqual(self.race.location, '서울')
        self.assertIsNone(self.race.address)
        run = self.race.verifications.get()
        self.assertEqual(run.observations.get(field='organizer').verified_at, run.checked_at)
        self.assertEqual(RacePendingChange.objects.get().field_name, 'location')
        self.receive(dict(self.row('organizer', '한강시'), source=url),
                     dict(self.row('address', '검토 필요'), source=url, review_only=True))
        run = self.race.verifications.latest('pk')
        self.assertEqual(run.observations.get(field='organizer').verified_at, run.checked_at)
        self.assertIsNone(self.race.address)
        self.assertTrue(RacePendingChange.objects.filter(field_name='address', status='pending').exists())
        self.race.official_url = 'https://rocknrun.kr/'
        self.race.save()
        self.receive(dict(self.row('organizer', '다른시'), source=url))
        self.assertFalse(self.race.verifications.latest('pk').observations.exists())

    def test_registered_korean_http_domain_accepts_its_encoded_sources_only(self) -> None:
        self.race.official_url = 'http://경포마라톤.kr/'
        self.race.save()
        host = '경포마라톤.kr'.encode('idna').decode()
        self.receive(dict(self.row('organizer', '한강시'), source=f'http://{host}/info'),
                     dict(self.row('address', '서울 공원'), source=f'https://{host}/guide'),
                     dict(self.row('start_time', '09:00'), source=f'http://{host}.other.kr/'))
        self.assertEqual(self.race.organizer, '한강시')
        self.assertEqual(self.race.address, '서울 공원')
        self.assertIsNone(self.race.start_time)

    def test_registered_http_event_requires_manual_review(self) -> None:
        event = dict(kind='refund', day='2037-03-05', source='http://rocknrun.kr/notice',
                     evidence='환불 마감 2037년 3월 5일')
        self.receive(events=[event, dict(event, source='http://other.org/notice', day='2037-03-01')])
        pending = self.race.timeline_events.get()
        self.assertEqual((pending.state, pending.source), ('pending', event['source']))
        self.assertIsNone(self.race.registration_end)

    def test_registered_http_rechecks_an_approved_event_without_publishing_changes(self) -> None:
        from races.services.timeline import decide
        event = dict(kind='refund', day='2037-03-05', source='http://rocknrun.kr/notice',
                     evidence='환불 마감 2037년 3월 5일')
        self.receive(events=[event])
        pending = self.race.timeline_events.get()
        decide(pending.pk, 'staff', True)
        pending.refresh_from_db()
        before = pending.checked_at - timedelta(days=1)
        self.race.timeline_events.filter(pk=pending.pk).update(checked_at=before)
        self.receive(events=[event])
        pending.refresh_from_db()
        self.assertGreater(pending.checked_at, before)
        self.assertEqual(self.race.timeline_events.count(), 1)

    def test_merge_preserves_verification_history(self) -> None:
        from races.services.merge_races import merge_races
        self.receive(self.row('location', '서울'))
        other = Race.objects.create(title='한강', race_date=self.race.race_date, region='서울',
                                    location='서울', slug='river2', sport='running')
        merge_races(self.race.pk, other.pk, apply=True)
        self.assertEqual(other.verifications.get().observations.get().value, '서울')

    def test_conflicting_date_has_one_review_with_source_and_rejection_history(self) -> None:
        row = self.row('registration_start', '2036-12-02')
        self.receive(row)
        self.receive(row)
        self.assertEqual(self.race.registration_start, date(2036, 12, 3))
        change = RacePendingChange.objects.get()
        self.assertEqual((change.old_value, change.new_value), ('2036-12-03', '2036-12-02'))
        self.assertEqual(change.observations.count(), 2)
        self.assertTrue(change.reject('staff'))
        self.receive(row)
        self.assertFalse(RacePendingChange.objects.filter(status='pending').exists())

    def test_correct_only_the_auto_filled_goseong_organizer(self) -> None:
        from django.apps import apps
        from django.db import connection
        from importlib import import_module

        migration = import_module('races.migrations.0022_correct_goseong_organizer')
        original = '대한철인3종협회 승인 WTC'
        race = Race.objects.create(
            title='2027 고성 아이언맨 70.3 대회', slug='2027-고성-아이언맨-703-대회', race_date=date(2027, 6, 11),
            region='경남', location='고성', sport='triathlon', source='crawl', organizer=original,
            official_url='https://triathlon.or.kr/events/tour/overview/?mode=overview&tourcd=2134',
        )
        target = Race.objects.filter(pk=race.pk)
        migration.correct_organizer(apps, connection.schema_editor())
        self.assertEqual(target.get().organizer, original)
        run = race.verifications.create(completed=True, pages=1, scheduled_on=date(2026, 12, 24))
        assert race.official_url is not None
        run.observations.create(field='organizer', source=race.official_url, value=original,
                                evidence='주최 ' + original, verified_at=run.checked_at)
        target.update(locked_fields=['organizer'])
        migration.correct_organizer(apps, connection.schema_editor())
        self.assertEqual(target.get().organizer, original)
        target.update(locked_fields=[])
        migration.correct_organizer(apps, connection.schema_editor())
        self.assertEqual(target.get().organizer, '대한철인3종협회')
        self.assertEqual(run.observations.get(verified_at__isnull=False).value, '대한철인3종협회')

    def test_disputed_opening_blocks_partial_auto_fill_of_closing_date(self) -> None:
        self.receive(self.row('registration_start', '2036-12-02'), self.row('registration_end', '2037-02-12'))
        self.assertIsNone(self.race.registration_end)
        self.assertEqual(RacePendingChange.objects.filter(status='pending').count(), 2)

    def test_stale_official_change_cannot_be_approved_after_cancellation(self) -> None:
        self.receive(self.row('registration_start', '2036-12-02'))
        Race.objects.filter(pk=self.race.pk).update(status='cancelled')
        change = RacePendingChange.objects.get()
        self.assertFalse(change.approve('staff'))
        self.race.refresh_from_db()
        self.assertEqual(self.race.registration_start, date(2036, 12, 3))
        self.assertIsNone(change.observations.get().verified_at)

    def test_roadrun_cannot_overwrite_officially_verified_fields(self) -> None:
        from races.services import MarathonCrawlerService
        Race.objects.filter(pk=self.race.pk).update(external_id='555')
        self.receive(self.row('organizer', '서울시'))
        MarathonCrawlerService().save_detailed_race(dict(
            title=self.race.title, race_date=self.race.race_date, region='서울', location='서울',
            external_id='555', organizer='다른 단체',
        ))
        self.race.refresh_from_db()
        self.assertEqual(self.race.organizer, '서울시')
        self.assertFalse(RacePendingChange.objects.filter(status='pending').exists())
        self.assertEqual(self.race.source_conflicts.get(field_name='organizer').incoming_value, '다른 단체')

    def test_verified_deadline_replaces_roadrun_request(self) -> None:
        Race.objects.filter(pk=self.race.pk).update(registration_end=date(2037, 2, 1))
        old = self.race.pending_changes.create(source='roadrun', field_name='registration_end',
                                                old_value='2037-02-01', new_value='2037-02-02')
        self.receive(self.row('registration_end', '2037-02-03'))
        self.assertFalse(old.approve())
        self.assertEqual(self.race.pending_changes.get(status='pending').source, 'official_verification')


    def test_only_allowed_empty_values_are_filled(self) -> None:
        Race.objects.filter(pk=self.race.pk).update(registration_start=None)
        self.receive(self.row('address', '서울 영등포구 여의공원로 68'), self.row('organizer', '서울시'),
                     self.row('start_time', '08:30'), self.row('registration_start', '2036-12-02'),
                     self.row('registration_end', '2037-02-12'),
                     self.row('distances', [{'name': '10km', 'fee': 40000}]))
        self.assertEqual(self.race.registration_start, date(2036, 12, 2))
        self.assertEqual(self.race.registration_end, date(2037, 2, 12))
        self.assertEqual((self.race.address, self.race.organizer, str(self.race.start_time)),
                         ('서울 영등포구 여의공원로 68', '서울시', '08:30:00'))
        self.assertIsNone(self.race.distances)
        self.assertEqual(RacePendingChange.objects.get().field_name, 'distances')
        self.assertEqual(self.race.verifications.get().observations.filter(verified_at__isnull=False).count(), 5)

    def test_unsafe_inputs_never_change_a_race_or_create_approvable_proposals(self) -> None:
        self.receive(dict(self.row('address', '서울'), source='https://other.org/'),
                     self.row('organizer', '미정'), self.row('registration_end', '2037-02-30'),
                     self.row('start_time', '25:00'), self.row('source', 'manual'))
        self.assertIsNone(self.race.address)
        self.assertIsNone(self.race.organizer)
        self.assertFalse(RacePendingChange.objects.exists())
        self.assertEqual(len(self.race.verifications.get().issues), 5)

    def test_conflicting_pages_and_protected_fields_are_never_auto_filled(self) -> None:
        self.receive(self.row('address', '서울'), self.row('address', '인천'))
        self.assertIsNone(self.race.address)
        for protection in ({'locked_fields': ['organizer']}, {'verified_at': self.race.created_at},
                           {'auto_update_enabled': False}, {'source': 'manual'}):
            Race.objects.filter(pk=self.race.pk).update(**{
                'locked_fields': [], 'verified_at': None, 'source': 'crawl', 'auto_update_enabled': True,
                **protection,
            })
            self.receive(self.row('organizer', '서울시'))
            self.assertIsNone(self.race.organizer)

    def test_date_review_does_not_duplicate_timeline_and_preserves_time_on_approval(self) -> None:
        row = self.row('registration_start', '2036-12-02')
        event = dict(kind='open', day=row['value'], at='08:00', source=row['source'], evidence=row['evidence'])
        self.receive(row, events=[event, dict(event, phase='추가', day='2037-01-03')])
        self.assertEqual(self.race.timeline_events.get().phase, '추가')
        change = RacePendingChange.objects.get()
        self.assertTrue(change.approve('staff'))
        self.race.refresh_from_db()
        self.assertEqual(self.race.registration_start, date(2036, 12, 2))
        self.assertIsNotNone(change.observations.get().verified_at)
        self.assertEqual(str(self.race.timeline_events.get(phase='').at), '08:00:00')

    def test_admin_shows_evidence_link_and_failures(self) -> None:
        from django.contrib.auth.models import User
        from django.urls import reverse
        self.client.force_login(User.objects.create_superuser(username='reviewer'))
        row = self.row('registration_start', '2036-12-02')
        self.receive(row, issues=[{'message': 'TimeoutError'}])
        change = RacePendingChange.objects.get()
        page = self.client.get(reverse('admin:races_racependingchange_change', args=[change.pk]))
        self.assertContains(page, row['source'])
        self.assertContains(page, row['evidence'])
        self.assertContains(self.client.get(reverse('admin:races_raceverification_changelist')), 'TimeoutError')
        self.assertContains(self.client.get(reverse('admin:races_raceobservation_changelist')), '접수시작일')

    def test_callback_rechecks_identity_cancellation_and_manual_review_flag(self) -> None:
        row = self.row('address', '서울')
        Race.objects.filter(pk=self.race.pk).update(title='바뀐 대회명')
        self.receive(row)
        self.assertIsNone(self.race.address)
        self.assertTrue(self.race.verifications.get().issues)
        Race.objects.filter(pk=self.race.pk).update(status='cancelled')
        self.receive(row)
        self.assertIsNone(self.race.address)
        self.assertFalse(RacePendingChange.objects.exists())
        Race.objects.filter(pk=self.race.pk).update(status=None, schedule_under_review=True)
        self.receive(self.row('race_date', '2037-03-14'), row)
        self.assertIsNone(self.race.address)
        self.assertEqual(RacePendingChange.objects.get().field_name, 'race_date')

    def test_course_fee_review_preserves_other_courses_and_start_groups(self) -> None:
        courses = [{'name': '10km', 'fee': 10000, 'start_time': '09:00'}, {'name': '하프', 'fee': 20000}]
        Race.objects.filter(pk=self.race.pk).update(distances=courses)
        row = self.row('distances', [{'name': '10km', 'fee': 40000}])
        self.receive(row)
        self.assertEqual(self.race.distances, courses)
        self.assertTrue(RacePendingChange.objects.get().approve('staff'))
        self.race.refresh_from_db()
        assert isinstance(self.race.distances, list)
        self.assertEqual(len(self.race.distances), 2)
        self.assertEqual(self.race.distances[0]['start_time'], '09:00')
        self.assertEqual(self.race.distances[0]['fee'], 40000)
        self.receive(row)
        self.assertFalse(RacePendingChange.objects.filter(status='pending').exists())

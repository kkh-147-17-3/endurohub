from datetime import date, time
from typing import Any
from unittest.mock import patch

from django.test import TestCase

from races.models import Race
from races.services.enrichment import hide_disputed_fees, merge_official
from races.services.marathon_crawler import MarathonCrawlerService


class SourcePriorityTests(TestCase):
    def setUp(self) -> None:
        self.service = MarathonCrawlerService()
        self.row: dict[str, Any] = dict(
            title='서울 봄 마라톤', location='서울광장', region='서울', race_date=date(2099, 3, 1),
            external_id='9001', source_url='http://www.roadrun.co.kr/schedule/view.php?no=9001',
            official_url='https://club.example/', distances=[dict(name='10km', distance_meter=10000, fee=40000)],
        )
        self.race: Race = self.service.save_detailed_race(self.row)['race']
        self.guide = 'https://club.example/guide'
        self.pending = self.race.pending_changes.filter(status='pending')

    @property
    def sources(self) -> dict[str, Any]:
        data = self.race.field_sources
        assert isinstance(data, dict)
        return data

    def official(self, **values: Any) -> list[str]:
        return merge_official(self.race, dict(detail_url=self.guide, **values), {'distances', 'giveaways'})

    def crawl(self, **changes: Any) -> dict[str, Any]:
        result = self.service.save_detailed_race({**self.row, **changes})
        self.race.refresh_from_db()
        return result

    def test_approved_postponement_blocks_whole_old_listing(self) -> None:
        self.crawl(race_date=date(2099, 4, 1))
        self.assertTrue(self.pending.get(field_name='race_date').approve('admin'))
        self.race.refresh_from_db()
        before = Race.objects.values().get()
        result = self.crawl(
            registration_start=date(2099, 1, 1), registration_end=date(2099, 2, 28),
            address='옛 출발지', start_time=time(7), description='연기 전 접수 안내',
        )
        self.assertEqual(result['status'], 'skipped')
        self.assertEqual(Race.objects.values().get(), before)
        self.assertFalse(self.pending.exists())
        self.assertTrue(self.race.source_conflicts.filter(field_name='race_date').exists())

    def test_official_start_survives_hourly_refresh(self) -> None:
        self.official(start_time=time(10))
        self.crawl(start_time=time(9))
        self.assertEqual(self.race.start_time, time(10))
        self.assertFalse(self.pending.exists())
        source = self.sources['start_time']
        self.assertEqual((source['source'], source['url']), ('official', self.guide))
        self.assertTrue(source['verified_at'])

    def test_roadrun_cannot_end_an_official_fee_review(self) -> None:
        self.official(distances=[dict(name='10km', fee=60000)])
        proposal = self.pending.get()
        for raw in ('10km 출발 09:00', '10km', '10km 09:30'):
            self.crawl(distances=self.service.parse_distances(raw))
            self.assertEqual(self.pending.get(), proposal)
            assert self.race.distances is not None
            public: dict[str, Any] = {'distances': [self.race.distances[0].copy()]}
            hide_disputed_fees(self.race, public)
            self.assertEqual(public['distances'][0].get('fee'), 40000)
        self.assertEqual(proposal.source, 'organizer')
        self.assertEqual(proposal.organizer_data['url'], self.guide)
        self.assertTrue(proposal.approve('admin'))
        self.race.refresh_from_db()
        assert self.race.distances is not None
        self.assertEqual(self.race.distances[0]['fee'], 60000)

    def test_freeze_pending_until_review_even_if_roadrun_reverts(self) -> None:
        self.crawl(registration_end=date(2099, 1, 20))
        self.crawl(registration_end=date(2099, 1, 21))
        proposal = self.pending.get()
        for day in (22, 22, 20):
            self.crawl(registration_end=date(2099, 1, day))
            self.assertEqual(self.pending.get(), proposal)
            self.assertEqual(self.race.registration_end, date(2099, 1, 20))
        self.assertEqual(proposal.source, 'roadrun')
        conflict = self.race.source_conflicts.get(incoming_value='2099-01-22')
        self.assertEqual((conflict.review_id, conflict.count), (proposal.pk, 2))
        self.assertEqual(conflict.kept_value, '2099-01-20')
        self.assertEqual(conflict.source_url, self.row['source_url'])
        self.assertEqual(conflict.source, 'roadrun')

    def test_official_notice_supersedes_only_lower_priority_proposal(self) -> None:
        self.crawl(registration_end=date(2099, 1, 20))
        self.crawl(registration_end=date(2099, 1, 21))
        previous = self.pending.get()
        notice = 'https://club.example/news/1'
        self.official(registration_end=date(2099, 1, 23), registration_end_time=time(12),
                      notice='최종 접수 마감', notice_url=notice)
        current = self.pending.get()
        self.assertEqual((current.source, current.new_value), ('organizer', '2099-01-23'))
        self.assertFalse(previous.approve())
        self.assertFalse(previous.reject())
        previous.refresh_from_db()
        self.assertEqual(previous.status, 'superseded')
        self.crawl(registration_end=date(2099, 1, 20))
        self.assertEqual(self.race.registration_end, date(2099, 1, 20))
        self.assertTrue(self.race.registration_review)
        self.assertTrue(current.approve('admin'))
        self.crawl(registration_end=date(2099, 1, 24))
        self.assertEqual((self.race.registration_end, self.race.registration_end_time), (date(2099, 1, 23), time(12)))
        self.assertFalse(self.pending.exists())
        self.assertFalse(self.race.registration_review)
        self.assertEqual(self.sources['registration_end']['source'], 'admin')

    def test_field_provenance_handles_confirmation_missing_values_and_disagreement(self) -> None:
        self.crawl(start_time=time(10))
        self.assertEqual(self.sources['start_time']['source'], 'roadrun')
        self.official(start_time=time(10), gathering_time=time(9), registration_end=date(2099, 1, 20),
                      registration_end_time=time(12), notice_url='https://club.example/notice',
                      giveaways=['완주메달'], distances=[dict(name='10km', fee=40000)])
        first = self.sources['start_time']
        self.crawl(start_time=time(10))
        self.assertEqual(self.sources['start_time']['source'], 'official')
        self.assertGreater(self.sources['start_time']['last_matched_at'], first['verified_at'])
        self.crawl(start_time=None, official_url=None, distances=[])
        self.assertFalse(self.race.source_conflicts.exists())
        self.crawl(title='타 대회', official_url='https://different.example/', start_time=time(8),
                   registration_end=date(2099, 1, 25), distances=[dict(name='5km')])
        self.assertFalse(self.race.schedule_under_review)
        self.assertEqual(self.race.official_url, self.row['official_url'])
        self.assertFalse(self.pending.exists())
        self.assertEqual(set(self.race.source_conflicts.values_list('field_name', flat=True)),
                         {'title', 'official_url', 'start_time', 'registration_end', 'distances'})
        for name in ('title', 'location', 'race_date', 'official_url', 'start_time', 'gathering_time',
                     'giveaways', 'distances'):
            self.assertEqual(self.sources[name]['source'], 'official')
        for name in ('registration_end', 'registration_end_time'):
            self.assertEqual(self.sources[name]['source'], 'official_notice')
        self.crawl(organizer_contact='02-1234-5678')
        self.assertEqual(self.race.organizer_contact, '02-1234-5678')
        self.assertEqual(self.sources['organizer_contact']['source'], 'roadrun')

    def test_official_fee_takes_over_an_unrelated_roadrun_course_proposal(self) -> None:
        self.crawl(distances=self.service.parse_distances('10km 출발 09:00'))
        previous = self.pending.get()
        self.official(distances=[dict(name='10km', fee=60000)])
        current = self.pending.get()
        self.assertEqual(current.source, 'organizer')
        self.assertFalse(previous.approve())
        assert self.race.official_evidence is not None
        self.assertEqual(self.race.official_evidence['proposal'], current.pk)
        self.assertTrue(current.approve())
        self.crawl(distances=self.service.parse_distances('10km 출발 09:00'))
        assert self.race.distances is not None
        self.assertEqual(self.race.distances[0]['fee'], 60000)
        self.assertFalse(self.pending.exists())

    def test_new_race_only_enqueues_after_commit_with_official_url(self) -> None:
        with patch('celery.current_app.send_task') as dispatch:
            with self.captureOnCommitCallbacks(execute=True):
                row = dict(self.row, title='신규 대회', external_id='700', source_url='https://roadrun.example/700')
                race = self.service.save_detailed_race(row)['race']
                self.service.save_detailed_race(row)
                self.service.save_detailed_race(dict(row, title='미공개 대회', external_id='701',
                                                     source_url='https://roadrun.example/701', official_url=None))
                dispatch.assert_not_called()
            dispatch.assert_called_once_with('crawler.enrich', kwargs={'race_ids': [race.pk]}, queue='crawler')

    def test_legacy_official_proof_keeps_its_fee_review_and_url(self) -> None:
        from importlib import import_module
        from django.apps import apps
        from django.db import connection

        self.official(distances=[dict(name='10km', fee=60000)])
        pending = self.pending.get()
        self.pending.update(source='crawler', organizer_data=None)
        Race.objects.filter(pk=self.race.pk).update(field_sources=None, start_time=time(10))
        migration = import_module('races.migrations.0026_race_field_sources')
        migration.backfill(apps, connection.schema_editor())
        self.crawl(start_time=time(9), official_url='https://other.example/',
                   distances=self.service.parse_distances('5km'))
        self.assertEqual(self.race.official_url, self.row['official_url'])
        self.assertEqual(self.race.start_time, time(10))
        pending.refresh_from_db()
        self.assertEqual((pending.source, pending.status), ('organizer', 'pending'))
        self.assertTrue(pending.approve())

    def test_guide_cannot_replace_latest_notice_or_create_a_lower_priority_deadline_review(self) -> None:
        notice = 'https://club.example/news'
        self.official(registration_end=date(2099, 1, 20))
        self.official(registration_end=date(2099, 1, 21))
        older = self.pending.get()
        self.official(registration_end=date(2099, 1, 23), notice_url=notice, notice='최종 마감 공지')
        latest = self.pending.get()
        self.assertEqual(latest.new_value, '2099-01-23')
        self.assertEqual(latest.organizer_data['source'], 'official_notice')
        self.assertFalse(older.approve())
        self.assertTrue(latest.reject())
        self.official(registration_end=date(2099, 1, 20), notice_url=notice, notice='마감 공지')
        self.official(registration_end=date(2099, 1, 25))
        self.assertFalse(self.pending.exists())
        self.assertEqual(self.race.source_conflicts.get(source='official').incoming_value, '2099-01-25')

    def test_admin_can_compare_values_sources_and_repeated_observations(self) -> None:
        from django.contrib import admin
        self.official(start_time=time(10))
        for _ in range(2):
            self.crawl(start_time=time(9))
        from races.admin import RaceAdmin
        model_admin = admin.site._registry[Race]
        assert isinstance(model_admin, RaceAdmin)
        self.assertIn('source_details', model_admin.readonly_fields)
        body = str(model_admin.source_details(self.race))
        for text in ('Roadrun', '공식 요강', '출발시간', '09:00', '10:00', '2회', self.guide):
            self.assertIn(text, body)

    def test_confirmed_existing_deadline_invalidates_lower_priority_approval_link(self) -> None:
        self.crawl(registration_end=date(2099, 1, 20))
        self.crawl(registration_end=date(2099, 1, 21))
        old = self.pending.get()
        self.official(registration_end=date(2099, 1, 20), notice_url='https://club.example/latest')
        self.assertFalse(self.pending.exists())
        self.assertFalse(old.approve())
        self.race.refresh_from_db()
        self.assertEqual(self.race.registration_end, date(2099, 1, 20))
        self.assertFalse(self.race.registration_review)

    def test_editor_becomes_source_and_automatic_changes_stay_disabled(self) -> None:
        self.official(start_time=time(10))
        with self.settings(ADMIN_SECRET='test-editor'):
            response = self.client.patch(
                f'/api/v1/admin/races/{self.race.slug}/', {'startTime': '11:00'}, content_type='application/json',
                HTTP_X_ENDUROHUB_EDITOR='admin', HTTP_AUTHORIZATION='Bearer test-editor',
            )
        self.assertEqual(response.status_code, 200)
        self.crawl(start_time=time(8))
        self.assertEqual(self.race.start_time, time(11))
        self.assertEqual(self.sources['start_time']['source'], 'admin')
        self.assertTrue(self.race.is_field_locked('start_time'))
        self.assertFalse(self.pending.exists())
        Race.objects.filter(pk=self.race.pk).update(auto_update_enabled=False)
        before = self.race.source_conflicts.count()
        self.crawl(start_time=time(7), organizer='다른 주최사')
        self.assertEqual(self.race.source_conflicts.count(), before)
        self.assertIsNone(self.race.organizer)

    def test_legacy_worker_cannot_bypass_review_or_provenance_with_bearer_patch(self) -> None:
        self.official(start_time=time(10), distances=[dict(name='10km', fee=60000)])
        with self.settings(ADMIN_SECRET='old-worker'):
            for payload in ({'startTime': '08:00'}, {'distances': [{'name': '5km'}]}):
                response = self.client.patch(
                    f'/api/v1/admin/races/{self.race.slug}/', payload, content_type='application/json',
                    HTTP_AUTHORIZATION='Bearer old-worker',
                )
                self.assertEqual(response.status_code, 409)
        self.race.refresh_from_db()
        self.assertEqual(self.race.start_time, time(10))
        assert self.race.distances is not None
        self.assertEqual(self.race.distances[0]['name'], '10km')
        self.assertEqual(self.pending.get().source, 'organizer')

    def test_review_report_links_to_the_proposal_source(self) -> None:
        from races.tasks import _pending_review_report

        self.official(distances=[dict(name='10km', fee=60000)])
        self.crawl(registration_start=date(2099, 1, 1))
        self.crawl(registration_start=date(2099, 1, 2))
        links = {next(iter(item['changes'])): item['source_url'] for item in _pending_review_report()['pending']}
        self.assertEqual(links, {'distances': self.guide, 'registration_start': self.row['source_url']})

    def test_roadrun_listing_cannot_be_used_as_its_own_official_confirmation(self) -> None:
        from races.services.enrichment import identity, matches_target
        self.race.official_url = self.row['source_url']
        self.race.save(update_fields=['official_url'])
        self.assertFalse(matches_target(self.race, identity(self.race), self.race.official_url))
        with self.settings(ADMIN_SECRET='test'):
            targets = self.client.get('/api/v1/admin/races/enrich-targets/', {'version': '2'},
                                      HTTP_AUTHORIZATION='Bearer test').json()['targets']
            self.assertFalse(any(t['identity'] for t in targets))

    def test_new_meeting_point_replaces_older_official_notice_and_survives_roadrun(self) -> None:
        from races.services.field_sources import remember
        self.race.location = '수서역 7번 출구'
        self.race.save()
        remember(self.race, ['location'], 'official_notice', 'https://club.example/news/1')
        self.official(location='수서역 6번 출구')
        self.crawl(location='수서역 7번 출구')
        self.assertEqual(self.race.location, '수서역 6번 출구')
        self.assertEqual(self.sources['location']['url'], self.guide)
        self.assertEqual(self.sources['location']['source'], 'official')
        row = self.race.pending_changes.get(field_name='location', status='approved')
        self.assertEqual(row.old_value, '수서역 7번 출구')
        self.assertEqual((row.organizer_data or {})['previous']['url'], 'https://club.example/news/1')
        self.assertFalse(self.pending.filter(field_name='location').exists())

    def test_urgent_cancellation_blocks_old_listing_until_review(self) -> None:
        self.official(cancellation="서울 봄 마라톤 대회 개최 취소", notice_url=self.guide)
        change = self.pending.get(field_name='status', new_value='cancelled')
        result = self.crawl(location='이전 대회장', description='종전 안내', registration_end=date(2099, 2, 28))
        self.assertEqual(result['status'], 'skipped')
        self.assertEqual(self.pending.get(), change)
        self.assertIsNone(self.race.registration_end)
        self.assertEqual(self.race.location, '서울광장')
        self.assertTrue(self.race.source_conflicts.filter(field_name='location', review_id=change.pk).exists())
        self.assertTrue(change.approve('editor'))
        self.race.refresh_from_db()
        self.assertEqual(self.race.status, 'cancelled')

    def test_unnumbered_poster_does_not_resolve_pending_title_or_official_link(self) -> None:
        for field, value in [('title', '다른 회차'), ('official_url', 'https://club.example/unverified')]:
            self.race.pending_changes.create(field_name=field, source='roadrun',
                                            old_value=getattr(self.race, field), new_value=value)
        self.official(corroborating_url='https://club.example/notice', location=self.race.location)
        self.assertEqual(set(self.pending.values_list('field_name', flat=True)), {'title', 'official_url'})
        self.assertEqual(self.sources['race_date']['source'], 'official')

    def test_stale_window_holds_both_ends_against_roadrun(self) -> None:
        from races.services.organizer_reviews import queue_checks

        self.race.registration_start = date(2098, 2, 1)
        self.race.registration_end = date(2098, 9, 30)
        self.race.save()
        queue_checks(self.race, [{'code': 'STALE_REGISTRATION', 'start': '2098-02-01', 'end': '2098-09-30',
                                  'summary': '이전 요강과 같은 기간', 'sources': [self.guide]}])
        check = self.pending.get()
        self.crawl(registration_start=date(2099, 1, 1), registration_end=date(2099, 2, 14))
        self.assertEqual(list(self.pending), [check])
        self.assertEqual(self.race.registration_start, date(2098, 2, 1))
        self.assertEqual(self.race.registration_end, date(2098, 9, 30))
        self.assertEqual(set(self.race.source_conflicts.values_list('field_name', flat=True)),
                         {'registration_start', 'registration_end'})

    def test_admin_or_pending_generic_gift_is_not_replaced(self) -> None:
        self.race.giveaways = ['대회 기념품']
        self.race.save()
        self.race.pending_changes.create(field_name='giveaways', source='organizer', new_value='["완주메달"]')
        self.official(giveaways=['티셔츠'])
        self.assertEqual(self.race.giveaways, ['대회 기념품'])
        self.pending.update(status='rejected')
        self.race.field_sources = {'giveaways': {'source': 'admin'}}
        self.race.save()
        self.official(giveaways=['티셔츠'])
        self.assertEqual(self.race.giveaways, ['대회 기념품'])

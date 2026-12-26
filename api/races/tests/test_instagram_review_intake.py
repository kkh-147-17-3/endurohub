from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
import json
from threading import Barrier
from typing import Any
from unittest import skipUnless

from django.core import mail
from django.core.cache import cache
from django.core.management.base import CommandError
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from races.models import InstagramRaceReview, Race
from races.services.instagram_review_intake import link_instagram_reviews
from races.services.official_import import import_scheduled, process_entry
from races.tasks import notify_race_review


@override_settings(CRAWL_REPORT_EMAIL='owner@example.test', APP_URL='https://races.example.test')
class InstagramReviewIntakeTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)
        day = (timezone.localdate() + timedelta(days=30)).isoformat()
        self.post = 'https://www.instagram.com/reel/post123/'
        official = 'https://www.hugrun.kr/'
        self.item: dict[str, Any] = {
            'source_url': official, 'sources': [official, self.post + '?igsh=tracking'],
            'reporters': ['runner'], 'organizer': '주최사',
            'event': {
                'title': '허그런', 'discipline': 'marathon', 'event_date': day,
                'region': '서울', 'location': '한강공원', 'amateur_evidence': '일반 참가',
                'event_evidence': '대회일 안내', 'registration_phase': 'general',
            },
            'changes': {}, 'matches': [],
        }
        self.report = {
            'source': 'official_organizers', 'checked_at': timezone.now().isoformat(),
            'status': 'ok', 'db_write': False, 'new': [], 'changes': [], 'review': [self.item],
        }

    def test_review_email_contains_admin_deep_link_and_writes_no_race(self) -> None:
        self.assertTrue(notify_race_review.run(self.report))
        review = InstagramRaceReview.objects.get()
        self.assertEqual(review.status, InstagramRaceReview.STATUS_PENDING)
        self.assertEqual(review.payload['instagram_posts'], [self.post])
        path = reverse('admin:races_instagramracereview_change', args=[review.pk])
        self.assertIn('https://races.example.test' + path, mail.outbox[0].body)
        self.assertIn('인스타그램 검토 대기', mail.outbox[0].body)
        self.assertFalse(Race.objects.exists())

    def test_retry_preserves_exclusion_and_filters_secrets(self) -> None:
        self.item['sources'].append('https://www.hugrun.kr/guide?access_token=not-for-mail')
        self.item['reason'] = 'token=do-not-persist'
        first = link_instagram_reviews(self.report)
        self.assertEqual(len(first['instagram_review']), 1)
        review = InstagramRaceReview.objects.get()
        self.assertNotIn('do-not-persist', repr(review.payload))
        self.assertNotIn('not-for-mail', repr(review.payload))
        review.status = InstagramRaceReview.STATUS_EXCLUDED
        review.save(update_fields=['status'])
        self.item['reason'] = '같은 수집 결과의 다른 설명'
        replayed = link_instagram_reviews(self.report)
        self.assertFalse(replayed['instagram_review'])
        self.assertEqual(InstagramRaceReview.objects.count(), 1)
        review.refresh_from_db()
        self.assertEqual(review.status, InstagramRaceReview.STATUS_EXCLUDED)

    def test_finds_matching_race_for_review_without_a_precomputed_match(self) -> None:
        race = Race.objects.create(title='허그런', sport='running', slug='hug',
                                   race_date=self.item['event']['event_date'])
        link_instagram_reviews(self.report)
        self.assertEqual(InstagramRaceReview.objects.get().payload['matches'][0]['id'], race.pk)

    def test_scheduled_or_command_approval_cannot_apply_instagram_candidate(self) -> None:
        serialized = json.dumps(['new', self.item], sort_keys=True, ensure_ascii=False).encode()
        approval = sha256(serialized).hexdigest()[:20]
        report = {**self.report, 'new': [{**self.item, 'approval_id': approval}], 'review': []}
        remaining = import_scheduled(report)
        self.assertEqual(remaining['new'], report['new'])
        with self.assertRaisesMessage(CommandError, '인스타그램 후보는 관리자 검토 화면에서 승인'):
            process_entry(report, approval, apply=True)
        self.assertFalse(Race.objects.exists())
        converted = link_instagram_reviews(remaining)
        self.assertFalse(converted['new'])
        self.assertEqual(len(converted['instagram_review']), 1)

    def test_reposts_refresh_one_card_without_invalidating_identical_retries(self) -> None:
        link_instagram_reviews(self.report)
        initial = InstagramRaceReview.objects.get()
        link_instagram_reviews(self.report)
        self.assertEqual(InstagramRaceReview.objects.get().payload, initial.payload)
        self.item['event']['event_evidence'] = 'DATE 2027'
        self.item['sources'] = ['https://www.instagram.com/p/other/']
        self.item['reporters'] = ['second']
        self.item['event']['registration_end'] = '2027-01-13'
        card, = link_instagram_reviews(self.report)['instagram_review']
        saved = InstagramRaceReview.objects.get()
        self.assertEqual(saved.pk, initial.pk)
        self.assertCountEqual(card['instagram_posts'], [self.post, *self.item['sources']])
        self.assertEqual(card['reporters'], ['runner', 'second'])
        self.assertEqual(card['event']['registration_end'], '2027-01-13')
        self.assertNotEqual(saved.payload['revision'], initial.payload['revision'])

    def test_link_error_attaches_to_notice_and_roundup_stays_separate(self) -> None:
        other = {**self.item, 'event': {**self.item['event'], 'title': '다른 대회'}}
        link = {'source_url': self.post, 'title': '공식 대회 링크 확인', 'reason': '조회 실패'}
        report = {**self.report, 'review': [link], 'new': [self.item, other]}
        cards = link_instagram_reviews(report)['instagram_review']
        self.assertEqual({c['event']['title'] for c in cards}, {'허그런', '다른 대회'})
        self.assertTrue(all('조회 실패' in c['reason'] for c in cards))
        self.assertEqual(InstagramRaceReview.objects.count(), 2)

    def test_decided_repost_ignores_wording_but_new_deadline_reopens(self) -> None:
        link_instagram_reviews(self.report)
        old = InstagramRaceReview.objects.get()
        old.status = old.STATUS_APPROVED
        old.save()
        self.item['event']['event_evidence'] = 'DATE 2027'
        self.item['sources'] = ['https://www.instagram.com/p/another/']
        self.assertFalse(link_instagram_reviews(self.report)['instagram_review'])
        self.item['event']['registration_end'] = '2027-01-13'
        self.assertEqual(len(link_instagram_reviews(self.report)['instagram_review']), 1)
        self.assertEqual(InstagramRaceReview.objects.count(), 2)
        self.assertEqual(InstagramRaceReview.objects.get(pk=old.pk).payload, old.payload)

    def test_only_substantive_updates_survive(self) -> None:
        day = self.item['event']['event_date']
        race = Race.objects.create(title='허그런', sport='running', slug='hug', region='서울',
                                   race_date=day, location='한강공원', registration_end=day,
                                   distances=[{'name': '10km', 'fee': 30000}, {'name': '5km', 'fee': 20000}])
        self.item['matches'] = [{'id': race.pk}]
        self.item['event'].update(title='HUG RUN', location='서울 한강 공원',
                                  distances=[{'name': '10K', 'fee': 30000}])
        self.item['registration_updates'] = [{'phase': 'general', 'end': day, 'source_url': self.post}]
        self.assertFalse(link_instagram_reviews(self.report)['instagram_review'])
        self.assertFalse(InstagramRaceReview.objects.exists())
        for update in ({'distances': [{'name': '10K', 'fee': 31000}]},
                       {'distances': [{'name': 'HALF', 'fee': 50000}]},
                       {'registration_phase': 'additional'}, {'event_evidence': '대회 취소'},
                       {'location': '새 경기장'}, {'registration_status': 'closed'},
                       {'event_end_date': (timezone.localdate() + timedelta(days=32)).isoformat()}):
            with self.subTest(update=update):
                item = {**self.item, 'event': {**self.item['event'], **update}}
                self.assertTrue(link_instagram_reviews({**self.report, 'review': [item]})['instagram_review'])
                InstagramRaceReview.objects.all().delete()
        race.refresh_from_db()
        self.assertEqual(race.location, '한강공원')

    def test_late_link_after_decision_does_not_create_another_review(self) -> None:
        link_instagram_reviews(self.report)
        InstagramRaceReview.objects.update(status='approved')
        link = {'source_url': self.post, 'title': '공식 대회 링크 확인', 'reason': '조회 실패'}
        report = {**self.report, 'review': [link]}
        self.assertFalse(link_instagram_reviews(report)['instagram_review'])
        self.assertEqual(InstagramRaceReview.objects.count(), 1)

    def test_same_race_keeps_official_details_and_conflicting_evidence(self) -> None:
        race = Race.objects.create(title='허그런', sport='running', slug='hug',
                                   race_date=self.item['event']['event_date'])
        self.item['matches'] = [{'id': race.pk}]
        other = {**self.item, 'source_url': self.post,
                 'event': {**self.item['event'], 'title': 'HUG RUN', 'location': '다른 장소'}}
        card, = link_instagram_reviews({**self.report, 'review': [self.item, other]})['instagram_review']
        self.assertEqual(card['event']['location'], '한강공원')
        self.assertIn('다른 장소', card['reason'])
        self.assertEqual(card['matches'][0]['id'], race.pk)


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL advisory lock required')
class ConcurrentIntakeTests(TransactionTestCase):
    def test_concurrent_reposts_create_one_pending_row(self) -> None:
        barrier = Barrier(2)
        day = (timezone.localdate() + timedelta(days=20)).isoformat()

        def collect(post: str) -> None:
            try:
                barrier.wait(timeout=10)
                link_instagram_reviews({'source': 'instagram_business_discovery', 'review': [{
                    'source_url': f'https://www.instagram.com/p/{post}/', 'title': '서울 마라톤',
                    'event_date': day, 'discipline': 'marathon',
                }]})
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(collect, ['one', 'two']))
        self.assertEqual(len(InstagramRaceReview.objects.get().payload['instagram_posts']), 2)

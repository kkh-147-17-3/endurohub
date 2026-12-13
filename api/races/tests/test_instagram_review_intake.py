from datetime import timedelta
from hashlib import sha256
import json
from typing import Any

from django.core import mail
from django.core.cache import cache
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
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

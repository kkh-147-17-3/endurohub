from datetime import date
from io import StringIO
import json
from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from races.emails import send_crawl_report_email
from races.models import Race, RacePendingChange
from races.review_mail import ReviewMailError
from races.services import MarathonCrawlerService
from races.services.triathlon_source import CollectionIssue, CollectionResult, TriathlonEvent
from races.tasks import crawl_marathon_task, notify_race_review, preview_triathlon_task


@override_settings(
    APP_URL='https://www.example.com',
    CRAWL_REPORT_EMAIL='admin@example.com',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    EMAIL_HOST_USER='test',
)
class ReviewTaskTests(TestCase):
    def test_roadrun_metrics_count_saved_trail_classification(self) -> None:
        self.race.sport = 'trail_running'
        results = [{'status': 'created', 'race': self.race}, {'status': 'pending', 'race': self.race}]
        with self.assertLogs('races', 'INFO') as logs:
            MarathonCrawlerService()._persist_races([{}, {}], lambda _: results.pop(0), 'saved')
        self.assertIn('sport=trail_running found=2 created=1 updated=0 review=1', ' '.join(logs.output))

    def test_federation_metrics_after_import(self) -> None:
        url = 'https://triathlon.or.kr/events/tour/overview/?mode=overview&tourcd=2134'
        collection = CollectionResult(events=[TriathlonEvent(
            '2134', '고성 아이언맨 70.3', date(2027, 6, 11), date(2027, 6, 13), '고성', url, url, '생활체육',
        )])
        with patch(self.collector, return_value=collection), self.assertLogs('races', 'INFO') as logs:
            preview_triathlon_task()
        self.assertIn('sport=triathlon found=1 created=1 updated=0 review=0 errors=0', ' '.join(logs.output))

    def test_official_metrics_distinguish_inserts_replay_and_deferral(self) -> None:
        from races.services.official_import import import_scheduled

        entries = [{'approval_id': str(i), 'event': {'discipline': 'cycling'}} for i in range(3)]
        outcomes = [('new', self.race, None), ('new', self.race, []), ValueError()]
        with patch('races.services.official_import.process_entry', side_effect=outcomes):
            with self.assertLogs('races.services.official_import', 'INFO') as logs:
                remaining = import_scheduled({'new': entries})
        self.assertEqual(remaining['new'], entries[2:])
        self.assertIn('sport=cycling created=1 updated=0 unchanged=1 deferred=1', ' '.join(logs.output))

    collector = 'races.management.commands.preview_triathlon.collect_events'

    def setUp(self) -> None:
        self.enterContext(patch('django.utils.timezone.localdate', return_value=date(2026, 12, 12)))
        cache.clear()
        self.addCleanup(cache.clear)
        self.enterContext(patch.object(notify_race_review, 'delay', side_effect=notify_race_review.run))
        self.race = Race.objects.create(
            title='봄 달리기', slug='spring', sport='running', race_date=date(2027, 3, 4),
            region='서울', location='서울', source_url='https://www.example.com/view.php?no=1',
        )

    def test_hourly_sweep_finds_pending_only_and_images_without_writing(self) -> None:
        self.assertFalse(notify_race_review())
        item = RacePendingChange.objects.create(
            race=self.race, field_name='registration_end', old_value='2027-01-01', new_value='2027-01-02',
        )
        RacePendingChange.objects.create(race=self.race, field_name='image_path', new_value='spring.jpg')
        for status in ('approved', 'rejected'):
            RacePendingChange.objects.create(race=self.race, field_name='title', status=status, new_value='과거 요청')
        self.assertTrue(notify_race_review())
        self.assertFalse(notify_race_review())
        [message] = mail.outbox
        self.assertEqual(message.to, ['admin@example.com'])
        self.assertIn('2027-01-01 → 2027-01-02', message.body)
        self.assertIn('대표 이미지', message.body)
        self.assertNotIn('과거 요청', message.body)
        url = settings.APP_URL + reverse('admin:races_racependingchange_change', args=[item.pk])
        self.assertIn(url, message.body)
        self.assertEqual(RacePendingChange.objects.filter(status='pending').count(), 2)
        item.new_value = '2027-01-03'
        item.save()
        self.assertTrue(notify_race_review())
        self.assertIn('2027-01-03', mail.outbox[-1].body)
        self.assertNotIn('대표 이미지', mail.outbox[-1].body)

    def test_mixed_crawl_summary_only_reports_applied_fields(self) -> None:
        send_crawl_report_email({'updated': 1, 'updatedRaces': [{
            'race': self.race,
            'applied_changes': {'description': {'old': '', 'new': '적용된 설명'}},
            'pending_changes': {'title': {'old': '봄 달리기', 'new': '미승인 대회명'}},
        }]})
        message = mail.outbox[0]
        assert isinstance(message, mail.EmailMultiAlternatives)
        html = str(message.alternatives[0][0])
        self.assertIn('적용된 설명', html)
        self.assertNotIn('미승인 대회명', html)

    def test_invalid_period_reported_even_if_only_skipped(self) -> None:
        row = {
            'title': self.race.title, 'location': '서울', 'region': '서울', 'race_no': 1,
            'race_date': self.race.race_date, 'source_url': self.race.source_url,
        }
        with (
            patch.object(MarathonCrawlerService, '_fetch_races', return_value=[row]),
            patch.object(MarathonCrawlerService, 'crawl_detail', return_value={
                'registration_start': date(2027, 1, 22), 'registration_end': date(2026, 12, 12),
            }),
            patch('races.services.marathon_crawler.time.sleep'),
            patch('races.tasks.send_crawl_report_email'),
            self.assertLogs('races.services.marathon_crawler', level='WARNING'),
        ):
            call_command('crawl_marathon', '--year', '2027', '--with-details', '--dry-run', stdout=StringIO())
            self.assertFalse(mail.outbox)
            crawl_marathon_task(year=2027)
            crawl_marathon_task(year=2027)
        self.race.refresh_from_db()
        self.assertIsNone(self.race.registration_start)
        self.assertIsNone(self.race.registration_end)
        self.assertFalse(RacePendingChange.objects.filter(field_name__startswith='registration_').exists())
        [message] = mail.outbox
        self.assertIn('접수 마감일(2026-12-12)', message.body)
        self.assertIn('시작일(2027-01-22)', message.body)
        self.assertIn('view.php?no=1', message.body)

    def test_manual_preview_and_untrusted_daily_candidate_are_read_only(self) -> None:
        url = 'https://www.triathlon.or.kr/events/tour/?tourcd=3'
        collection = CollectionResult(events=[TriathlonEvent(
            '3', '부산 듀애슬론', date(2027, 4, 5), None, '부산', url, url, '동호인부', discipline='duathlon',
        )], issues=[CollectionIssue('uncertain', '호수 아쿠아슬론 · 아쿠아슬론 부문 확인', url,
                                    race_date=date(2027, 5, 4), race_end_date=date(2027, 5, 5))])
        with patch(self.collector, return_value=collection):
            call_command('preview_triathlon', stdout=StringIO())
            self.assertFalse(mail.outbox)
            preview_triathlon_task()
            [message] = mail.outbox
            self.assertIn('부산 듀애슬론', message.body)
            self.assertIn('아쿠아슬론 부문 확인', message.body)
            self.assertIn('[확인 필요] 호수 아쿠아슬론', message.body)
            self.assertIn('2027-05-04 ~ 2027-05-05', message.body)
            cache.clear()
            output = StringIO()
            call_command('preview_triathlon', '--notify-admin', '--format', 'json', stdout=output)
            self.assertEqual(json.loads(output.getvalue())['counts']['new'], 1)
            self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(Race.objects.count(), 1)
        self.assertFalse(RacePendingChange.objects.exists())

    def test_daily_federation_import_can_be_disabled_and_only_reviews_unresolved_entries(self) -> None:
        url = 'https://triathlon.or.kr/events/tour/overview/?mode=overview&tourcd=2134'
        collection = CollectionResult(events=[TriathlonEvent(
            '2134', '고성 아이언맨 70.3', date(2027, 6, 11), date(2027, 6, 13), '고성', url, url, '생활체육',
        )])
        with patch(self.collector, return_value=collection):
            with self.settings(RACE_AUTO_IMPORT_ENABLED=False):
                preview_triathlon_task()
            self.assertFalse(Race.objects.filter(source='triathlon').exists())
            self.assertIn('고성 아이언맨', mail.outbox[0].body)
            cache.clear()
            preview_triathlon_task()
            self.assertEqual(Race.objects.filter(source='triathlon').count(), 1)
            self.assertEqual(len(mail.outbox), 1)

    def test_daily_preview_error_is_safe_and_visible(self) -> None:
        with patch(self.collector, side_effect=RuntimeError('PRIVATE')), self.assertRaises(RuntimeError) as raised:
            preview_triathlon_task()
        self.assertNotIn('PRIVATE', str(raised.exception))
        [message] = mail.outbox
        self.assertIn('대한철인3종협회', message.body)
        self.assertNotIn('PRIVATE', message.body)

    def test_transient_mail_error_retries(self) -> None:
        with patch('races.tasks.send_review_report', side_effect=[ReviewMailError('일시 오류'), True]) as send:
            result = notify_race_review.apply(args=[{'review': [{'title': '봄 달리기'}]}])
        self.assertTrue(result.successful())
        self.assertEqual(send.call_count, 2)

    def test_beat_schedules(self) -> None:
        schedules = settings.CELERY_BEAT_SCHEDULE
        self.assertEqual(schedules['race-review-hourly']['task'], notify_race_review.name)
        self.assertEqual(schedules['race-review-hourly']['schedule'].minute, {20})
        self.assertEqual(schedules['triathlon-preview-daily']['task'], preview_triathlon_task.name)
        self.assertEqual(schedules['triathlon-preview-daily']['schedule'].hour, {10})
        self.assertEqual(schedules['triathlon-preview-daily']['schedule'].minute, {35})

from copy import deepcopy
from datetime import date
from typing import Any
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from races.review_mail import ReviewMailError, send_review_report


@override_settings(
    CRAWL_REPORT_EMAIL='admin@example.com',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
)
class ReviewMailTests(SimpleTestCase):
    def setUp(self) -> None:
        self.enterContext(patch('races.review_mail.timezone.localdate', return_value=date(2026, 12, 12)))
        cache.clear()
        self.addCleanup(cache.clear)
        self.pending: dict[str, Any] = {
            'title': '서울 기부런', 'pending_id': 17, 'event_date': '2027-04-01', 'discipline': 'running',
            'admin_url': 'https://www.endurohub.kr/admin/races/racependingchange/17/change/',
            'changes': {'registration_end': {'old': '2027-02-01', 'new': '2027-02-03'}},
        }

    def test_all_decisions_and_repeated_errors_in_one_admin_email(self) -> None:
        event = {'discipline': 'trail_running', 'title': '봄 트레일', 'event_date': '2027-04-02',
                 'amateur_evidence': '동호인', 'registration_status': 'open',
                 'distances': [{'name': '10K', 'fee': 35000}]}
        self.assertTrue(send_review_report({
            'source': 'official_organizers', 'checked_at': '2026-12-12T03:00:00Z',
            'to': ['intruder@example.com'], 'pending': [self.pending],
            'new': [{'event': event, 'approval_id': 'aaad12', 'sources': ['https://www.instagram.com/p/abc/']}],
            'changes': [{'event': event, 'changes': {'raceDate': {'old': '2027-04-01', 'new': '2027-04-02'}}}],
            'review': [{'title': '봄 대회 <script>alert(1)</script>', 'reason': '접수일 불일치'}],
            'duplicates': [{'event': event, 'matches': [{'id': 78, 'title': '봄 축제', 'raceDate': '2027-04-02'}]}],
            'issues': [{'username': x, 'message': '인증 오류 190'} for x in ('abc', 'def')],
            'unchanged': [{'title': '변경 없음'}], 'excluded': [{'title': '선발전'}],
        }))
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.subject, '[엔듀로허브] 대회 검토 대기 5건 · 수집 오류 1건')
        self.assertEqual(message.recipients(), ['admin@example.com'])
        assert isinstance(message, mail.EmailMultiAlternatives)
        html = str(message.alternatives[0][0])
        for content in (message.body, html):
            for value in ['서울 기부런', self.pending['admin_url'], '접수마감일', '2027-02-01 → 2027-02-03',
                          '2026.12.12 12:00 KST', '10K 35,000원', '트레일러닝', '동호인', '접수 중', 'aaad12', 'instagram.com/p/abc/', '대회일',
                          '접수일 불일치', '기존 대회 #78', '봄 축제', '@abc', '@def']:
                self.assertIn(value, content)
            self.assertEqual(content.count('인증 오류 190'), 1)
            self.assertNotIn('선발전', content)
            self.assertNotIn('변경 없음', content)
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)

    def test_triathlon_issues_and_overview_links(self) -> None:
        send_review_report({
            'issues': [{'kind': 'filtered', 'message': '선수 전용'},
                       {'kind': 'uncertain', 'message': '자격 확인'}, {'kind': 'error', 'message': '수집 실패'}],
            'new': [{'event': {'title': '아침', 'discipline': 'aquathlon', 'race_date': '2027-05-01',
                               'source_url': 'https://triathlon.or.kr/events/tour/overview/?tourcd=99',
                               'evidence_url': 'https://triathlon.or.kr/rule', 'evidence': '일반인 누구나'}}],
        })
        body = mail.outbox[0].body
        for text in ('자격 확인', '수집 실패', '아쿠아슬론', '2027-05-01', 'tourcd=99', '/rule', '일반인 누구나'):
            self.assertIn(text, body)
        self.assertNotIn('선수 전용', body)

    def test_extra_registration_and_attribution(self) -> None:
        send_review_report({
            'notice': '회차 안내', 'review': [{
                'event': {'title': '서울 트레일', 'registration_phase': 'additional', 'registration_end': '2027-01-15'},
                'reporters': ['runner', 'team'], 'source_url': 'http://www.roadrun.co.kr/view?no=12',
                'registration_updates': [{'phase': 'general', 'end': '2027-01-12', 'status': 'sold_out',
                                          'source_url': 'https://www.instagram.com/p/new/'}],
            }],
        })
        body = mail.outbox[0].body
        for text in ('회차 안내', '@runner', '@team', '추가 접수', '일반 접수', '정원 마감', '2027-01-12', '2027-01-15',
                     'roadrun.co.kr/view?no=12', 'instagram.com/p/new/'):
            self.assertIn(text, body)

    def test_skip_empty_and_unchanged(self) -> None:
        self.assertFalse(send_review_report({'issues': [{'kind': 'filtered'}], 'unchanged': [self.pending]}))
        self.assertFalse(mail.outbox)

    def test_historical_candidates_are_omitted_without_changing_the_report(self) -> None:
        old = {'title': '종료 대회', 'race_date': '2026-12-09', 'race_end_date': '2026-12-11'}
        for source in ('official_organizers', 'instagram_business_discovery', 'triathlon',
                       'triathlon_federation', 'marathon_crawler'):
            with self.subTest(source=source):
                report = {
                    'source': source, 'new': [{'event': old}],
                    'review': [{'title': '로드런', 'event_date': '2026-12-11'}],
                    'changes': [{'event': old, 'matches': [{'race_date': '2026-12-10'}]}],
                    'duplicates': [{'event': old, 'matches': [{'raceDate': '2026-12-10'}]}],
                    'issues': [{'kind': 'uncertain', 'message': '종료 대회 · 자격 확인', **old}],
                }
                original = deepcopy(report)
                self.assertFalse(send_review_report(report))
                self.assertEqual(report, original)
        self.assertFalse(mail.outbox)
        self.assertTrue(send_review_report({'source': 'other', 'review': [old]}))

    def test_pending_errors_and_open_or_uncertain_dates_stay_in_the_digest(self) -> None:
        old = {'event_date': '2026-12-10', 'event_end_date': '2026-12-11'}
        self.assertTrue(send_review_report({
            'source': 'triathlon_federation', 'pending': [{**self.pending, **old}],
            'review': [
                {**old, 'title': '종료 대회'},
                {'title': '날짜 미정', 'event_end_date': '2026-12-10'},
                {'title': '날짜 오류', 'race_date': '2026-11-31'},
                {'title': '종료일 오류', 'race_date': '2026-12-01', 'race_end_date': '오류'},
                {'title': '기간 역전', 'event_date': '2026-12-10', 'event_end_date': '2026-12-09'},
            ],
            'new': [{'event': {'title': '오늘 개최', 'race_date': '2026-12-12'}}],
            'issues': [
                {'kind': 'uncertain', 'message': '오늘 종료 · 확인', 'race_date': '2026-12-10',
                 'race_end_date': '2026-12-12'},
                {'kind': 'error', 'message': '조회 오류', **old},
            ],
        }))
        [message] = mail.outbox
        self.assertEqual(message.subject, '[엔듀로허브] 대회 검토 대기 7건 · 수집 오류 1건')
        self.assertNotIn('종료 대회', message.body)
        for name in ('서울 기부런', '날짜 미정', '날짜 오류', '종료일 오류', '기간 역전', '오늘 개최', '오늘 종료', '조회 오류'):
            self.assertIn(name, message.body)

    def test_past_proposal_cannot_hide_an_active_or_undated_match(self) -> None:
        event = {'title': '지난 행사', 'event_date': '2026-12-10'}
        for match in ({'raceDate': '2026-12-13'}, {'race_date': '2026-12-12'},
                      {'raceDate': '2026-12-11', 'raceEndDate': '2026-12-12'}, {'id': 1}):
            with self.subTest(match=match):
                self.assertTrue(send_review_report({
                    'source': 'official_organizers', 'duplicates': [
                        {'event': event, 'matches': [{'raceDate': '2026-12-10'}, match]},
                    ],
                }))
        self.assertTrue(send_review_report({
            'source': 'triathlon_federation', 'changes': [{
                'event': event, 'matches': [{'race_date': '2026-12-10'}],
                'changes': {'race_end_date': {'old': '2026-12-13', 'new': None}},
            }],
        }))

    def test_no_private_or_credentialed_links(self) -> None:
        send_review_report({'review': [{
            'sources': ['http://127.0.0.1/a', 'javascript:alert(1)', 'https://u:pass@example.org/',
                        'https://api.internal/abc', 'https://example.org/event?access_token=PRIVATE&idx=1'],
            'reason': 'authorization: Bearer PRIVATE', 'raw': 'PRIVATE',
        }]})
        message = mail.outbox[0]
        assert isinstance(message, mail.EmailMultiAlternatives)
        for content in (message.body, str(message.alternatives[0][0])):
            for value in ('PRIVATE', 'javascript:', '127.0.0.1', 'u:pass', 'api.internal', 'access_token'):
                self.assertNotIn(value, content)
            self.assertIn('https://example.org/event?idx=1', content)

    def test_dedup_within_and_between_batches_and_force_resend(self) -> None:
        report: dict[str, Any] = {'pending': [self.pending, self.pending]}
        self.assertTrue(send_review_report(report))
        self.assertEqual(mail.outbox[0].body.count('서울 기부런'), 1)
        self.assertFalse(send_review_report(dict(report, checked_at='later')))
        report['pending'].append(dict(self.pending, pending_id=18, title='부산 기부런'))
        self.assertTrue(send_review_report(report))
        self.assertIn('부산 기부런', mail.outbox[1].body)
        self.assertNotIn('서울 기부런', mail.outbox[1].body)
        self.assertTrue(send_review_report(report, force=True))
        self.assertIn('서울 기부런', mail.outbox[2].body)
        with self.settings(CRAWL_REPORT_EMAIL='new@example.com'):
            self.assertTrue(send_review_report(report))

    def test_retry_after_failure_and_concurrent_dispatch(self) -> None:
        report = {'pending': [self.pending]}
        with patch('races.review_mail.cache.add', return_value=False):
            with self.assertRaises(ReviewMailError):
                send_review_report(report)
        with patch('races.review_mail.EmailMultiAlternatives.send', side_effect=OSError('PRIVATE')):
            with self.assertRaises(ReviewMailError) as caught:
                send_review_report(report)
            self.assertNotIn('PRIVATE', str(caught.exception))
        self.assertTrue(send_review_report(report))
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend', EMAIL_HOST_USER='')
    def test_missing_email_config_does_not_mark_sent(self) -> None:
        with patch('races.review_mail.EmailMultiAlternatives.send') as send, self.assertRaises(ReviewMailError):
            send_review_report({'review': [self.pending]})
        send.assert_not_called()

from datetime import timedelta
from urllib.parse import quote

from bs4 import BeautifulSoup
from django.template.loader import render_to_string
from django.test import SimpleTestCase
from django.utils import timezone

from races.models import Race


APP_URL = 'https://mail.example.com'


def render_email(template: str, **context: object) -> BeautifulSoup:
    html = render_to_string(f'emails/{template}.html', {'app_url': APP_URL, **context})
    return BeautifulSoup(html, 'html.parser')


def links(message: BeautifulSoup) -> list[str]:
    return [str(a['href']) for a in message.select('a[href]')]


class EmailTemplateTests(SimpleTestCase):
    def setUp(self) -> None:
        self.race = Race(
            title='한강 <봄> & 달리기', slug='한강-달리기', sport='running',
            race_date=timezone.localdate() + timedelta(days=30),
            region='서울', location='여의도', distances=[{'name': '10km'}],
        )
        self.detail_url = f'{APP_URL}/races/{quote(self.race.slug)}'

    def test_verification_preserves_leading_zero_and_request_details(self) -> None:
        url = f'{APP_URL}/auth/onboarding'
        message = render_email(
            'verification_code', code='012345', verify_url=url, account_email='runner@example.com',
            expires_at_label='14:30', requested_at='12.12 14:20', device_label='Safari · iOS',
        )
        text = message.get_text(' ', strip=True)
        for value in ('012345', '14:30', 'Safari · iOS', 'runner@example.com'):
            self.assertIn(value, text)
        self.assertRegex(text, r'10\s*분')
        self.assertIn(url, links(message))

    def test_welcome_does_not_claim_subscription_and_escapes_user_content(self) -> None:
        message = render_email(
            'welcome', nickname='<b>봄날</b>', recommended_races=[self.race], closing_soon_races=[],
        )
        text = message.get_text(' ', strip=True)
        self.assertIn('<b>봄날</b>', text)
        self.assertIn(self.race.title, text)
        self.assertNotRegex(text, r'수신\s*동의')
        self.assertIn(f'{self.detail_url}?utm_source=email&utm_medium=welcome', links(message))

    def test_weekly_digest_keeps_navigation_with_and_without_races(self) -> None:
        for races in ([], [self.race]):
            with self.subTest(count=len(races)):
                message = render_email(
                    'weekly_digest', nickname='봄날', week_label='12.7', new_races=races,
                    new_races_count=len(races), closing_soon_races=[], closing_soon_count=0,
                    recommended_races=[],
                )
                urls = links(message)
                self.assertIn(f'{APP_URL}/mypage?section=email-settings#email-settings', urls)
                self.assertIn(f'{APP_URL}/races?utm_source=email&utm_medium=weekly', urls)
                self.assertEqual(f'{self.detail_url}?utm_source=email&utm_medium=weekly' in urls, bool(races))
                self.assertFalse(any('/races/?' in url for url in urls))

    def test_one_new_race_links_title_and_action_to_encoded_detail(self) -> None:
        message = render_email('new_races_alert', nickname='봄날', new_races=[self.race], race_count=1)
        self.assertGreaterEqual(links(message).count(f'{self.detail_url}?utm_source=email&utm_medium=new_race'), 2)

    def test_multiple_races_link_to_list_and_mark_cancelled_race(self) -> None:
        cancelled = Race(
            title='강변 러닝', slug='riverside', sport='running',
            race_date=self.race.race_date, status='cancelled',
        )
        message = render_email('new_races_alert', nickname='봄날', new_races=[self.race, cancelled], race_count=2)
        self.assertIn(f'{APP_URL}/races?utm_source=email&utm_medium=new_race', links(message))
        self.assertIn(cancelled.title, message.get_text())
        self.assertIn('취소', message.get_text())

    def test_registration_state_is_not_inferred_from_a_missing_deadline(self) -> None:
        for status, label in [('registration_closed', '접수 마감'), ('upcoming', '일정 확인')]:
            with self.subTest(status=status):
                self.race.status = status
                text = render_email('new_races_alert', new_races=[self.race], race_count=1).get_text(strip=True)
                self.assertIn(label, text)
                self.assertNotIn('접수 중', text)
                if status == 'registration_closed':
                    self.assertNotIn('마감 미정', text)

    def test_deadline_badge_distinguishes_today_and_seven_day_window(self) -> None:
        self.race.status = 'registration_open'
        for days, label in [(0, '오늘 마감'), (7, '마감 D-7'), (8, '접수 중')]:
            with self.subTest(days=days):
                self.race.registration_end = timezone.localdate() + timedelta(days=days)
                message = render_email('welcome', nickname='봄날', recommended_races=[self.race])
                self.assertIn(label, message.get_text(strip=True))

    def test_crawl_report_leaves_pending_changes_to_the_review_email(self) -> None:
        item = {
            'race': self.race,
            'applied_changes': [{'field_label': '장소', 'old_value': '잠실', 'new_value': '상암'}],
            'pending_changes': [{'field_label': '참가비', 'old_value': '30000', 'new_value': '35000'}],
        }
        context = {'result': {'total': 1, 'updated': 1, 'createdRaces': []}, 'updated_items': [item]}
        html = render_to_string('emails/crawl_report.html', context)
        text = BeautifulSoup(html, 'html.parser').get_text(' ', strip=True)
        for value in ('장소', '잠실', '상암', '반영 완료'):
            self.assertIn(value, text)
        for value in ('검토 대기', '참가비', '30000', '35000'):
            self.assertNotIn(value, text)

    def test_review_email_keeps_its_header_label(self) -> None:
        message = render_email('race_review', summary='검토 1건', cards=[])
        self.assertIn('대회 검토 대기', message.get_text(' ', strip=True))

    def test_empty_crawl_report(self) -> None:
        message = render_email('crawl_report', result={'createdRaces': []}, updated_items=[])
        self.assertIn('변경 없음', message.get_text(' ', strip=True))

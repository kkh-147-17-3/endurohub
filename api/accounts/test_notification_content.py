from datetime import date, time, timedelta
from urllib.parse import quote

from bs4 import BeautifulSoup
from django.contrib.auth.models import User
from django.core.mail import EmailMultiAlternatives
from django.test import SimpleTestCase, override_settings

from accounts.models import UserProfile
from accounts.notification_content import build_notification
from races.models import Race


@override_settings(APP_URL='https://example.com', DEFAULT_FROM_EMAIL='sender@example.com', TIME_ZONE='Asia/Seoul')
class NotificationContentTests(SimpleTestCase):
    today = date(2027, 1, 1)

    def setUp(self) -> None:
        self.profile = UserProfile(user=User(email='member@example.com'))
        self.race = Race(
            title='서울 <겨울> & 달리기', slug='서울-달리기', sport='running',
            race_date=self.today + timedelta(days=1), location='서울숲', start_time=time(8, 30),
        )

    def check_parts(self, message: EmailMultiAlternatives, *values: str) -> BeautifulSoup:
        self.assertEqual(message.to, ['member@example.com'])
        self.assertEqual(message.from_email, 'sender@example.com')
        html, mime = message.alternatives[0]
        self.assertEqual(mime, 'text/html')
        doc = BeautifulSoup(str(html), 'html.parser')
        for value in values:
            self.assertIn(value, message.body)
            self.assertIn(value, doc.get_text(' ', strip=True))
        self.assertIn('/mypage?section=email-settings#email-settings', message.body)
        self.assertIsNotNone(doc.select_one('a[href="https://example.com/mypage?section=email-settings#email-settings"]'))
        return doc

    def test_opening_day_and_eve_have_accurate_subjects_and_encoded_links(self) -> None:
        for offset, when in [(1, '내일'), (0, '오늘')]:
            with self.subTest(offset=offset):
                self.race.registration_start = self.today + timedelta(days=offset)
                msg = build_notification('registration_open', self.profile, self.race, today=self.today)
                self.assertIn(when, msg.subject)
                doc = self.check_parts(msg, self.race.title, '접수 시작', when)
                url = f'https://example.com/races/{quote(self.race.slug)}'
                self.assertIn(url, msg.body)
                self.assertIsNotNone(doc.select_one(f'a[href^="{url}"]'))

    def test_closing_includes_deadline(self) -> None:
        self.race.registration_end = self.today + timedelta(days=3)
        self.race.race_date = self.today + timedelta(days=30)
        msg = build_notification('registration_closing', self.profile, self.race, today=self.today)
        self.check_parts(msg, '3일', '1월 4일', '접수 마감')

    def test_official_homepage_is_secondary_to_detail_on_race_notifications(self) -> None:
        for kind in ('registration_open', 'registration_closing', 'race_changes', 'race_eve'):
            with self.subTest(kind=kind):
                url = 'https://host.example.org/notice?r=12&v=1'
                self.race.official_url = url
                msg = build_notification(kind, self.profile, self.race, today=self.today)
                doc = self.check_parts(msg, '주최 측 홈페이지', '대회 상세 보기')
                self.assertIn(url, msg.body)
                self.assertIsNotNone(doc.find('a', href=url))
                self.assertIsNotNone(doc.select_one('a[href^="https://example.com/races/"]'))
        self.race.official_url = 'http://host.example.org/'
        msg = build_notification('race_eve', self.profile, self.race, today=self.today)
        self.assertIn(self.race.official_url, msg.body)
        msg = build_notification('record_reminder', self.profile, self.race, today=self.today)
        self.assertNotIn(self.race.official_url, msg.body)
        self.assertNotIn(self.race.official_url, str(msg.alternatives[0][0]))

    def test_private_malformed_and_credentialed_links_are_not_shown(self) -> None:
        for url in (
            'not a url', 'ftp://host.example.org/', 'javascript:void(0)', '//host.example.org',
            'http://localhost', 'https://race.local/', 'http://127.0.0.1/', 'http://[::1]/',
            'https://user:pass@host.example.org/', 'https://user@host.example.org/', 'https://@host.example.org/',
            'https://host.example.org:70000/', 'https://host.example.org/\nline',
        ):
            with self.subTest(url=url):
                self.race.official_url = url
                msg = build_notification('race_eve', self.profile, self.race, today=self.today)
                self.assertNotIn('주최 측 홈페이지', msg.body)
                self.assertNotIn('주최 측 홈페이지', str(msg.alternatives[0][0]))

    def test_eve_includes_only_selected_current_courses_address_and_recent_changes(self) -> None:
        self.race.address = '서울 성동구 뚝섬로 273'
        self.race.distances = [
            {'name': '10km 일반', 'distance_meter': 10000},
            {'name': '5km 가족', 'distance_meter': 5000},
            {'name': '하프코스', 'distance_meter': 21098},
        ]
        changes = [{'field_label': '집결 시각', 'old_value': '06:45', 'new_value': '07:15'}]
        msg = build_notification(
            'race_eve', self.profile, self.race, today=self.today, changes=changes,
            planned_codes=['10K', '10K', '21.1K', 'REMOVED'],
        )
        doc = self.check_parts(
            msg, '10km 일반', '하프코스', '서울숲', self.race.address,
            '최근 7일간 변경 사항', '집결 시각', '06:45', '07:15',
        )
        for text in (msg.body, doc.get_text()):
            self.assertNotIn('5km 가족', text)
            self.assertNotIn('REMOVED', text)
            self.assertEqual(text.count('10km 일반'), 1)

    def test_eve_skips_sport_fallback_unknown_courses_and_empty_updates(self) -> None:
        for distances in ([], ['10km'], [{'name': '5km', 'distance_meter': 5000}], [{'distance_meter': 'bad'}]):
            with self.subTest(distances=distances):
                self.race.distances = distances
                msg = build_notification(
                    'race_eve', self.profile, self.race, today=self.today, planned_codes=['RUN', '10K'],
                )
                for text in (msg.body, str(msg.alternatives[0][0])):
                    self.assertNotIn('참가 예정 코스', text)
                    self.assertNotIn('최근 7일간', text)

    def test_cancelled_race_shows_only_applied_changes_and_escapes_values(self) -> None:
        self.race.status = 'cancelled'
        changes = [
            {'field_label': '대회 상태', 'old_value': '예정', 'new_value': '대회 취소'},
            {'field_label': '제목', 'old_value': '<i>겨울</i>', 'new_value': '겨울 달리기'},
        ]
        msg = build_notification('race_changes', self.profile, self.race, today=self.today, changes=changes)
        self.assertIn('취소', msg.subject)
        doc = self.check_parts(msg, '대회 상태', '예정', '대회 취소', '<i>겨울</i>', '겨울 달리기')
        self.assertNotIn('검토 대기', doc.get_text())

    def test_race_eve_prefers_fresh_local_start_window_including_zeroes(self) -> None:
        self.race.weather_forecast = {
            'fetched_at': '2026-12-31T21:30:00+00:00', 'temp_high': 24, 'temp_low': 4,
            'wind': '북풍 7.2 m/s',
            'race_window': {'start_time': '08:00', 'end_time': '11:00', 'condition': '맑음',
                            'temp_min': 0, 'temp_max': 8.5, 'rain_prob_max': 0, 'wind': '서풍 2.1 m/s'},
        }
        msg = build_notification('race_eve', self.profile, self.race, today=self.today)
        doc = self.check_parts(msg, '08:30', '서울숲', '08:00~11:00', '맑음', '0~8.5°C', '0%', '06:30', '서풍 2.1 m/s')
        self.assertNotIn('북풍', doc.get_text())
        self.assertNotIn('북풍', msg.body)

    def test_window_without_wind_labels_daily_wind_separately(self) -> None:
        self.race.weather_forecast = {
            'fetched_at': '2027-01-01T06:30:00+09:00', 'wind': '북풍 7.2 m/s',
            'race_window': {'start_time': '08:00', 'end_time': '11:00', 'wind': None, 'temp_min': 1, 'temp_max': 3},
        }
        msg = build_notification('race_eve', self.profile, self.race, today=self.today)
        self.check_parts(msg, '08:00~11:00', '1~3°C', '하루 최대 풍속 북풍 7.2 m/s')

    def test_race_eve_daily_forecast_without_start_time_or_place(self) -> None:
        self.race.start_time, self.race.location = None, '미정'
        self.race.weather_forecast = {
            'fetched_at': '2027-01-01T06:30:00+09:00', 'temp_high': 4, 'temp_low': -2, 'rain_prob': 50,
            'wind': '동풍 3.5 m/s',
        }
        msg = build_notification('race_eve', self.profile, self.race, today=self.today)
        doc = self.check_parts(msg, '-2~4°C', '50%', '동풍 3.5 m/s')
        self.assertNotIn('대회 장소', doc.get_text())
        self.assertNotIn('출발 시간', doc.get_text())

    def test_unconfirmed_and_stale_weather_is_omitted(self) -> None:
        for stamp in (None, 'invalid', '2026-12-31T06:30:00+09:00', '2027-01-01T06:30:00'):
            with self.subTest(stamp=stamp):
                self.race.weather_forecast = {'condition': '흐림', 'wind': '동풍 3.5 m/s', 'fetched_at': stamp}
                msg = build_notification('race_eve', self.profile, self.race, today=self.today)
                self.assertNotIn('흐림', msg.body)
                self.assertNotIn('날씨 예보', str(msg.alternatives[0][0]))

    def test_record_prompt_does_not_assume_completion_and_links_to_race_year(self) -> None:
        self.race.race_date, self.race.race_end_date = date(2026, 12, 30), date(2026, 12, 31)
        msg = build_notification('record_reminder', self.profile, self.race, today=self.today)
        doc = self.check_parts(msg, '완주하셨다면', '12월 31일')
        self.assertIsNotNone(doc.select_one('a[href="https://example.com/timeline?year=2026"]'))
        self.assertIn('/timeline?year=2026', msg.body)

    def test_season_recap_counts_only_saved_results_and_self_marked_pbs(self) -> None:
        msg = build_notification(
            'season_recap', self.profile, None, today=self.today, year=2026, count=7, personal_bests=0,
        )
        doc = self.check_parts(msg, '2026년', '완주 기록', '7건', '직접', 'PB', '0건')
        self.assertIsNotNone(doc.select_one('a[href="https://example.com/timeline?year=2026"]'))
        self.assertIn('/timeline?year=2026', msg.body)

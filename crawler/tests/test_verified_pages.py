from unittest import TestCase
from unittest.mock import patch

from bs4 import BeautifulSoup

from crawler import timeline_sources as sources


class OfficialPageTests(TestCase):
    root = 'https://www.miryangmarathon.com/'

    @patch('crawler.timeline_sources.OfficialFetcher.__call__')
    def test_empty_landing_page_follows_only_safe_immediate_refresh(self, fetch):
        for target in ('home.php', 'https://example.org/', '/admin', 'http://www.miryangmarathon.com/'):
            with self.subTest(target=target):
                fetch.reset_mock()
                fetch.side_effect = [
                    BeautifulSoup(f'<meta http-equiv="Refresh" content="0; url={target}">', 'html.parser'),
                    BeautifulSoup('제23회 밀양마라톤', 'html.parser'),
                ]
                docs = list(sources.collect(self.root, []))
                if target == 'home.php':
                    self.assertEqual(docs, [(self.root + 'home.php', '제23회 밀양마라톤', ())])
                else:
                    self.assertEqual((docs, fetch.call_count), ([], 1))

    @patch('crawler.verification.collect')
    def test_mixed_race_listing_is_not_location_evidence(self, collect):
        from crawler.verification import verify
        race = dict(title='한강 마라톤', raceDate='2027-03-07', officialUrl=self.root)
        for body in ('한강 마라톤 장소 서울공원 코스 하프 2027.03.07 금강 대회 장소 세종시 2027.04.17',
                     '한강 마라톤 일시 2027.03.07 장소 서울공원 금강 대회 일시 2027.04.17 장소 세종시'):
            collect.return_value = [(self.root, body, ())]
            self.assertFalse([f for f in verify(race)['fields'] if f['field'] == 'location'])

    def test_location_is_one_venue_not_a_heading_or_other_column(self):
        from crawler.verification import labelled
        def locations(text):
            return [v for k, v, evidence in labelled(text) if k == 'location']
        for text in ('집결 시간 및 장소 ★ 시 간 : 2027.03.07 09:00', '장소 및 오시는 길',
                     '장소 대회 홈페이지에서 확인', '장소 셔틀버스 운행 주차장 안내',
                     '집결 시간 및 장소 * 풀코스 - 집결 시간 08:00',
                     '집결 장소 광화문광장(예정) * 10km코스 - 집결 시간 08:00'):
            self.assertEqual(locations(text), [], text)
        for suffix in ('대회종목 10km', '주최/주관 위원회', '탈의 및 물품 보관소 운영',
                       '접수일정 총 500명', '카카오톡 문의하기', '대회일정/참가신청'):
            self.assertEqual(locations('장소 · 서울공원 ' + suffix), ['서울공원'])

    @patch('crawler.timeline_sources.OfficialFetcher.__call__')
    def test_large_bucheon_home_uses_the_linked_overview_with_the_same_limit(self, fetch):
        fetch.return_value = BeautifulSoup('부천국제 10km 로드레이스', 'html.parser')
        docs = list(sources.collect('http://bskrun.co.kr/', []))
        self.assertEqual(docs[0][0], 'https://bskrun.co.kr/outline.php')
        self.assertEqual(sources.official_root('https://bskrun.co.kr/events'), 'https://bskrun.co.kr/events')

    @patch('crawler.verification.collect')
    def test_course_specific_meeting_points_do_not_replace_race_location(self, collect):
        from crawler.verification import verify
        race = dict(title='서울마라톤', raceDate='2027-03-21', officialUrl=self.root)
        body = ('서울마라톤 집결 시간 및 장소 * 풀코스 - 집결 시간 2027.03.21 - 집결 장소 광화문광장 '
                '* 10km코스 - 집결 시간 2027.03.21 - 집결 장소 잠실종합운동장 ■ 집결 안내')
        collect.return_value = [(self.root, body, ())]
        self.assertFalse([f for f in verify(race)['fields'] if f['field'] == 'location'])

    def test_tls_diagnostics_distinguish_ca_hostname_and_weak_server_without_leaking_urls(self):
        import requests
        from crawler.official_source import OfficialFetcher
        with requests.Session() as session:
            for error, label in [('Hostname mismatch', '인증서 호스트 불일치'),
                                 ('self-signed certificate', '자체 서명 인증서'),
                                 ('DH_KEY_TOO_SMALL', '서버 TLS 설정 오류')]:
                issues = []
                fetch = OfficialFetcher(session, {'www.miryangmarathon.com'}, issues)
                with patch.object(session, 'get', side_effect=requests.exceptions.SSLError(error + ' private')) as get:
                    fetch(self.root)
                self.assertEqual(issues, [dict(source_url=self.root, message='SSLError: ' + label)])
                get.assert_called_once()

    @patch('crawler.verification.collect')
    def test_official_cancellation_notice_prevents_reusing_old_application_details(self, collect):
        from crawler.verification import verify
        race = dict(title='코리아 시즌 레이스', raceDate='2026-12-26', officialUrl=self.root)
        details = '대회명 코리아 시즌 레이스 대회일 2026.12.26 주최 위원회 접수기간 2026.10.01 ~ 2026.11.01'
        collect.return_value = [(self.root, '코리아시즌 레이스 대회 개최 취소 안내', ()),
                                (self.root + 'info/', details, ())]
        result = verify(race)
        self.assertEqual((result['pages'], result['fields'], result['events']), (2, [], []))
        self.assertIn('취소', result['issues'][0]['message'])
        collect.return_value = [(self.root, details + ' 참가 취소 안내', ())]
        self.assertTrue(verify(race)['fields'])

    def test_reviewed_race_hosts_do_not_allow_unrelated_tenants(self):
        for host in ('k-run.kr', 'sunmoonrun2027.imweb.me'):
            self.assertEqual(sources.official_root('http://' + host), 'https://' + host + '/')
        self.assertIsNone(sources.official_root('https://unreviewed.imweb.me'))
        self.assertIsNone(sources.official_root('https://k-run.kr.example.com'))

    def test_race_guidance_sentences_are_not_organizer_names(self):
        from crawler.verification import labelled
        for body in ('주최 측에서는 책임지지 않습니다.', '주최 측이 부담합니다.', '주최 측은 경기 중'):
            self.assertFalse(list(labelled(body)))
        self.assertEqual(list(labelled('주최 부천시 주관 체육회')), [('organizer', '부천시', '주최 부천시')])

    @patch('crawler.verification.collect')
    def test_pending_schedule_uses_date_directly_after_matching_event_name_for_review_only(self, collect):
        from crawler.verification import verify
        race = dict(title='아산 희망나눔 마라톤', raceDate='2027-12-31', scheduleUnderReview=True, officialUrl=self.root)
        text = '대회명 아산 희망나눔 마라톤 일시 2027년 5월 16일(일) 장소 선문대학교'
        collect.return_value = [(self.root, text, ())]
        self.assertEqual(verify(race)['fields'], [
            dict(field='race_date', value='2027-05-16', evidence='일시 2027년 5월 16일',
                 review_only=True, source=self.root),
        ])
        collect.return_value = [(self.root, text.replace('일시', '접수 일시'), ())]
        self.assertFalse(verify(race)['fields'])

    def test_venue_retains_miryang_course_and_assembly_point(self):
        from crawler.verification import labelled
        venue = '밀양시 대한육상연맹공인마라톤 코스 일원 (집결장소 : 밀양종합운동장)'
        body = '대회장소 ' + venue + ' 참가종목 하프'
        self.assertEqual(list(labelled(body)), [('location', venue, '대회장소 ' + venue)])

    def test_close_button_is_not_part_of_bucheon_address(self):
        from crawler.verification import labelled
        address = '(14547) 경기도 부천시 원미구 길주로210'
        self.assertEqual(list(labelled('주소 : ' + address + ' ✕')), [('address', address, '주소 : ' + address)])

    @patch('crawler.timeline_sources.OfficialFetcher.__call__')
    def test_maintenance_placeholder_is_not_a_successful_race_page(self, fetch):
        fetch.return_value = BeautifulSoup(
            '<title>시스템 점검 중입니다</title><h1>시스템 점검 중입니다.</h1>다시 접속하기',
            'html.parser',
        )
        issues = []
        self.assertEqual(list(sources.collect(self.root, issues)), [])
        self.assertEqual(issues, [dict(source_url=self.root, message='공식 사이트 점검 중')])
        fetch.return_value = BeautifulSoup('<title>대회 안내</title>시스템 점검 중입니다', 'html.parser')
        self.assertTrue(list(sources.collect(self.root, [])))

    def test_permit_refund_clause_does_not_name_a_venue(self):
        from crawler.verification import labelled
        text = '장소 사용 불허로 대회를 개최할 수 없는 경우 참가비는 환불되지 않습니다.'
        self.assertFalse(list(labelled(text)))

    def test_venue_stops_before_navigation_assembly_clock_and_directions(self):
        from crawler.verification import labelled
        for venue, suffix in (
                ('서천종합운동장 일원', '집결 08:00까지'),
                ('여의도 한강공원 물빛광장', '참가신청 참가 신청하기 사진'),
                ('안양천 해마루축구장', '오목교 아래 해마루축구장에서 출발합니다. 대회종목 하프')):
            with self.subTest(venue=venue):
                text = '장소 ' + venue + ' ' + suffix
                self.assertEqual(list(labelled(text)), [('location', venue, '장소 ' + venue)])

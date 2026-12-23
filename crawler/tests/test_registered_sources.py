from unittest import TestCase
from unittest.mock import patch

from bs4 import BeautifulSoup

from crawler import timeline_sources as sources
from crawler.verification import verify


class RegisteredSourcesTests(TestCase):
    race = dict(id=3, title='서울 달리기', raceDate='2027-03-07', officialUrl='http://new-race.kr/')
    body = '대회명 서울 달리기 대회일 2027.03.07 주최 서울시 접수기간 2027.01.02 ~ 2027.02.02'

    @patch('crawler.timeline_sources.OfficialFetcher.__call__')
    def test_db_host_only_supplies_its_own_public_pages(self, fetch):
        fetch.return_value = BeautifulSoup(self.body + '<a href="https://other.kr/guide">대회안내</a>', 'html.parser')
        report = verify(self.race)
        self.assertEqual(report['pages'], 1)
        fetch.assert_called_once_with('https://new-race.kr/')
        self.assertFalse(report['fields'][0]['review_only'])
        self.assertIsNone(sources.official_root('https://new-race.kr/'))
        for url in ('http://localhost', 'http://127.0.0.1/', 'https://user@new-race.kr/',
                    'http://https://example.org', 'https://foo.kr:8000/', 'http://new-race.kr/admin/'):
            fetch.reset_mock()
            self.assertFalse(verify(dict(self.race, officialUrl=url))['pages'])
            fetch.assert_not_called()

    @patch('socket.getaddrinfo')
    def test_checked_address_is_used_for_the_actual_connection_and_unsafe_dns_is_rejected(self, dns):
        import urllib3
        ip = '93.184.216.34'
        dns.return_value = [(2, 1, 6, '', (ip, 443))]
        seen = []

        def connection(pool, *args, **kwargs):
            seen.append((pool.host, pool.assert_hostname, pool.conn_kw.get('server_hostname'), kwargs['headers'].get('Host')))
            raise urllib3.exceptions.SSLError('untrusted')

        with patch('urllib3.connectionpool.HTTPSConnectionPool.urlopen', autospec=True, side_effect=connection):
            self.assertEqual(verify(self.race)['pages'], 0)
        self.assertEqual(seen, [(ip, 'new-race.kr', 'new-race.kr', 'new-race.kr')])
        for blocked in ('10.0.0.1', '169.254.169.254', '127.0.0.1', '::1', '224.0.0.1'):
            dns.return_value = [(2, 1, 6, '', (ip, 443)), (2, 1, 6, '', (blocked, 443))]
            with patch('urllib3.connectionpool.HTTPSConnectionPool.urlopen') as send:
                self.assertFalse(verify(self.race)['pages'])
                send.assert_not_called()

    @patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('93.184.216.34', 443))])
    def test_http_only_for_registered_plain_site_on_unavailable_connection(self, dns):
        from urllib3 import HTTPResponse
        from urllib3.exceptions import (ConnectTimeoutError, MaxRetryError, ProtocolError,
                                        ReadTimeoutError, SSLError)
        from io import BytesIO

        def reply(*args, **kwargs):
            return HTTPResponse(body=BytesIO((self.body + '<a href="http://else.kr/notice">공지</a>').encode()),
                                status=200, headers={'Content-Type': 'text/html'}, preload_content=False)

        for error, url, expected in (
                (MaxRetryError(None, '/', ConnectTimeoutError()), 'http://new-race.kr/', 1),
                (ProtocolError('reset'), 'http://new-race.kr/', 1),
                (MaxRetryError(None, '/', ConnectTimeoutError()), 'https://new-race.kr/', 0),
                (SSLError('certificate verification failed'), 'http://new-race.kr/', 0),
                (ReadTimeoutError(None, '/', 'read timeout'), 'http://new-race.kr/', 0)):
            with self.subTest(url=url, error=error), \
                    patch('urllib3.connectionpool.HTTPSConnectionPool.urlopen', side_effect=error), \
                    patch('urllib3.connectionpool.HTTPConnectionPool.urlopen', side_effect=reply) as send:
                report = verify(dict(self.race, officialUrl=url))
                self.assertEqual((report['pages'], send.call_count), (expected, expected))
                if expected:
                    self.assertTrue(report['fields'])
                    self.assertTrue(all(f['review_only'] and f['source'] == url for f in report['fields']))
                    self.assertTrue(any('HTTP' in i['message'] for i in report['issues']))
                else:
                    self.assertFalse(report['fields'] or report['events'])

    def test_public_asp_guide_keeps_menu_number_without_accepting_registration_forms(self):
        root = 'https://new-race.kr/run/'
        for path in ('9000.asp?T=1', 'daeheread.asp?T=2'):
            self.assertEqual(sources.public_link(root + path, {'new-race.kr'}), root + path)
        for path in ('1100.asp?T=3&wgu=1', '9000.asp?T=admin', '9000.asp?T=1&delete=1'):
            self.assertIsNone(sources.public_link(root + path, {'new-race.kr'}))

    @patch('crawler.verification.collect')
    def test_address_search_button_is_not_a_postal_address(self, collect):
        collect.return_value = [('https://new-race.kr/', self.body + ' 주소 검색', ())]
        self.assertFalse([r for r in verify(self.race)['fields'] if r['field'] == 'address'])

    @patch('crawler.verification.collect')
    def test_schedule_table_matches_only_the_named_row_and_the_race_day_not_deadline(self, collect):
        race = dict(self.race, title='2027 대구 붕어빵트레일', scheduleUnderReview=True)
        url = 'http://new-race.kr/run/daeheread.asp?T=2'
        body = ('대회명 참가종목 대회일 마감일 서울 산길 10km 20270418 20270417 '
                '대구 붕어빵트레일 22km 10km 20270214 20270213 경주 산길 18km 20261227 20261226')
        collect.return_value = [(url, body, ())]
        self.assertEqual(verify(race)['fields'], [
            dict(field='race_date', value='2027-02-14', source=url,
                 evidence='대구 붕어빵트레일 22km 10km 20270214 20270213', review_only=True),
        ])
        for changed in (body.replace('대구', '부산'), body.replace('20270214', '20270230'),
                        body.replace('대회일 마감일', '마감일 대회일'), body.replace('20270214','20260214')):
            collect.return_value = [(url, changed, ())]
            self.assertFalse(verify(race)['fields'])

    @patch('crawler.verification.collect')
    def test_office_footer_and_next_bullet_are_not_race_facts(self, collect):
        body = ('○ 대회명 서울 달리기 ○ 대회일 2027.03.07 ○ 장소 서울공원 ○ 주최 서울시 ○ 주관 협회 '
                'Copyright(c) 대회사무국 All rights reserved. 주소 : 사무실 2층 | HOME | TOP |')
        collect.return_value = [('http://new-race.kr/', body, ())]
        facts = verify(self.race)['fields']
        self.assertEqual({f['field']: f['value'] for f in facts},
                         dict(title='서울 달리기', race_date='2027-03-07', location='서울공원', organizer='서울시'))
        self.assertTrue(all(f['evidence'] in body for f in facts))

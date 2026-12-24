from unittest import TestCase
from unittest.mock import patch

from bs4 import BeautifulSoup

from crawler import timeline_sources as sources
from crawler.verification import verify


class RegisteredSourcesTests(TestCase):
    race = dict(id=3, title='서울 달리기', raceDate='2027-03-07', officialUrl='http://new-race.kr/')
    body = '대회명 서울 달리기 대회일 2027.03.07 주최 서울시 접수기간 2027.01.02 ~ 2027.02.02'

    secure = dict(race, officialUrl='https://new-race.kr/')

    @patch('crawler.timeline_sources.OfficialFetcher.__call__')
    def test_db_host_only_supplies_its_own_public_pages(self, fetch):
        fetch.return_value = BeautifulSoup(self.body + '<a href="https://other.kr/guide">대회안내</a>', 'html.parser')
        report = verify(self.secure)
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
            self.assertEqual(verify(self.secure)['pages'], 0)
        self.assertEqual(seen, [(ip, 'new-race.kr', 'new-race.kr', 'new-race.kr')])
        for blocked in ('10.0.0.1', '169.254.169.254', '127.0.0.1', '::1', '224.0.0.1'):
            dns.return_value = [(2, 1, 6, '', (ip, 443)), (2, 1, 6, '', (blocked, 443))]
            with patch('urllib3.connectionpool.HTTPSConnectionPool.urlopen') as send:
                self.assertFalse(verify(self.secure)['pages'])
                send.assert_not_called()

    @patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('93.184.216.34', 443))])
    def test_registered_http_is_fetched_directly_and_can_confirm_a_matching_edition(self, dns):
        race = dict(self.race, officialUrl='http://new-race.kr/info?no=7')
        html = self.body + '<a href="http://else.kr/notice">공지</a>'
        reply = self.html(html)
        with patch('urllib3.connectionpool.HTTPSConnectionPool.urlopen', side_effect=AssertionError('unexpected HTTPS')), \
                patch('urllib3.connectionpool.HTTPConnectionPool.urlopen', return_value=reply) as send:
            report = verify(race)
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs['url'], '/info?no=7')
        self.assertEqual(report['pages'], 1)
        self.assertTrue(report['fields'])
        self.assertTrue(all(f['source'] == race['officialUrl'] for f in report['fields']))
        eligible = {f['field'] for f in report['fields'] if not f['review_only']}
        self.assertTrue({'organizer', 'registration_start', 'registration_end'} <= eligible)
        self.assertTrue(any('HTTP' in i['message'] for i in report['issues']))

    @patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('93.184.216.34', 443))])
    def test_https_failure_never_retries_over_http(self, dns):
        from urllib3.exceptions import ConnectTimeoutError, MaxRetryError, ProtocolError, ReadTimeoutError, SSLError

        for error in (MaxRetryError(None, '/', ConnectTimeoutError()), ProtocolError('reset'),
                      SSLError('certificate verification failed'), ReadTimeoutError(None, '/', 'read timeout')):
            with self.subTest(error=error), \
                    patch('urllib3.connectionpool.HTTPSConnectionPool.urlopen', side_effect=error), \
                    patch('urllib3.connectionpool.HTTPConnectionPool.urlopen') as send:
                report = verify(self.secure)
                send.assert_not_called()
                self.assertEqual(report['pages'], 0)
                self.assertFalse(report['fields'] or report['events'])

    @staticmethod
    def redirect(target):
        from io import BytesIO
        from urllib3 import HTTPResponse
        return HTTPResponse(body=BytesIO(), status=301, headers={'Location': target}, preload_content=False)

    @patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('93.184.216.34', 443))])
    def test_same_host_upgrade_validates_tls_and_does_not_fall_back(self, dns):
        from urllib3.exceptions import SSLError

        for reply in (SSLError('untrusted'), self.redirect('http://new-race.kr/again')):
            with self.subTest(reply=reply), \
                    patch('urllib3.connectionpool.HTTPConnectionPool.urlopen',
                          return_value=self.redirect('https://new-race.kr/guide')) as plain, \
                    patch('urllib3.connectionpool.HTTPSConnectionPool.urlopen', side_effect=[reply]) as tls:
                report = verify(self.race)
                plain.assert_called_once()
                tls.assert_called_once()
                self.assertEqual(tls.call_args.kwargs['url'], '/guide')
                self.assertFalse(report['pages'] or report['fields'] or report['events'])
                self.assertTrue(report['issues'])

    @staticmethod
    def html(text):
        from io import BytesIO
        from urllib3 import HTTPResponse
        return HTTPResponse(body=BytesIO(text.encode()), status=200,
                            headers={'Content-Type': 'text/html'}, preload_content=False)

    @patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('93.184.216.34', 443))])
    def test_upgraded_page_resolves_links_from_https_destination_and_blocks_http(self, dns):
        html = ('<a href="guide">요강</a><a href="http://new-race.kr/notice">공지</a>'
                '<a href="https://other.kr/schedule">일정</a>')
        with patch('urllib3.connectionpool.HTTPConnectionPool.urlopen',
                   side_effect=[self.redirect('https://new-race.kr/info/index'),
                                self.html('unexpected HTTP'), self.html('unexpected HTTP')]) as plain, \
                patch('urllib3.connectionpool.HTTPSConnectionPool.urlopen',
                      side_effect=[self.html(self.body + html), self.html(self.body)]) as tls:
            report = verify(self.race)
        plain.assert_called_once()
        self.assertEqual([call.kwargs['url'] for call in tls.call_args_list], ['/info/index', '/info/guide'])
        self.assertEqual(report['pages'], 2)
        self.assertTrue(report['fields'])
        self.assertEqual({f['source'] for f in report['fields'] if not f['review_only']},
                         {'https://new-race.kr/info/index', 'https://new-race.kr/info/guide'})
        self.assertFalse(any('등록 HTTP' in i['message'] for i in report['issues']))

    @patch('crawler.timeline_sources.read_document', return_value=('대회 요강', ()))
    @patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('93.184.216.34', 80))])
    @patch('crawler.verification.read_notice')
    def test_http_optional_media_is_same_host_only_and_requires_review(self, notice, dns, read):
        from io import BytesIO
        from urllib3 import HTTPResponse
        from crawler.verification import OfficialNotice
        notice.return_value = OfficialNotice(title=self.race['title'], race_date=self.race['raceDate'],
                                             events=[], fields=[dict(field='address', value='서울', evidence='서울 달리기')])
        page = self.html(self.body + '<a href="/guide.pdf">요강</a><a href="http://else.kr/info.pdf">요강</a>')
        pdf = HTTPResponse(body=BytesIO(b'doc'), status=200, headers={'Content-Type': 'application/pdf'},
                           preload_content=False)
        with patch('urllib3.connectionpool.HTTPConnectionPool.urlopen', side_effect=[page, pdf]) as send:
            report = verify(dict(self.race, llm=True))
        self.assertEqual([call.kwargs['url'] for call in send.call_args_list], ['/', '/guide.pdf'])
        read.assert_called_once_with('pdf', b'doc')
        self.assertEqual(report['pages'], 2)
        self.assertEqual([r['review_only'] for r in report['fields'] if r['field'] == 'address'], [True])

    @patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('93.184.216.34', 80))])
    def test_http_redirect_stays_on_public_registered_host_and_protocol_port(self, dns):
        for target in ('http://other.kr/', 'https://other.kr/', 'http://new-race.kr:443/',
                       'http://user@new-race.kr/', 'http://new-race.kr:8080/'):
            with self.subTest(target=target), \
                    patch('urllib3.connectionpool.HTTPConnectionPool.urlopen',
                          side_effect=[self.redirect(target), self.html(self.body)]) as plain, \
                    patch('urllib3.connectionpool.HTTPSConnectionPool.urlopen') as tls:
                report = verify(self.race)
                plain.assert_called_once()
                tls.assert_not_called()
                self.assertFalse(report['pages'])
        dns.return_value = [(2, 1, 6, '', ('10.0.0.1', 80))]
        with patch('urllib3.connectionpool.HTTPConnectionPool.urlopen') as send:
            self.assertFalse(verify(self.race)['pages'])
            send.assert_not_called()

    def test_registered_http_accepts_explicit_default_port_only(self):
        for port in (':443', ':8080'):
            self.assertIsNone(sources.official_root(f'http://new-race.kr{port}/info', registered=True))
        self.assertEqual(sources.official_root('http://new-race.kr:80/info', registered=True),
                         'http://new-race.kr/info')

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

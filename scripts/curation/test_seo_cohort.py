import hashlib
import io
import ipaddress
import json
import unittest
from concurrent.futures import Future
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import quote

import seo_daily as seo

START = datetime(2026, 12, 27, 9, 0, tzinfo=seo.KST)
URLS = ['/races/테스트-대회-' + str(i) for i in range(523)]


def key(path):
    return hashlib.sha256(path.encode()).hexdigest()


def inspect_now(urls, inspect, within_budget):
    """Skip the request spacing, which would take over a minute for the whole cohort."""
    for url in urls:
        future = Future()
        try:
            future.set_result(inspect(url))
        except Exception as error:
            future.set_exception(error)
        yield url, future


class PastRaceTracking(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifest = self.root / 'targets.json'
        self.manifest.write_text(json.dumps({
            'started': START.isoformat(), 'targets': [key(p) for p in URLS],
        }))
        for item in (
            patch.object(seo, 'STATE', self.root),
            patch.object(seo, 'COHORT_FILE', self.manifest, create=True),
            patch.object(seo, 'networks', return_value=[ipaddress.ip_network('192.0.2.0/24')]),
            patch.object(seo, 'access_token', side_effect=TimeoutError()),
            patch.object(seo, 'sitemap', return_value=[seo.BASE+'/']),
        ):
            item.start()
            self.addCleanup(item.stop)

    def row(self, offset=0, **fields):
        return dict(time=(START+timedelta(seconds=offset)).isoformat(), method='GET',
                    host='www.endurohub.kr', uri=quote(URLS[0]), status=200,
                    x_forwarded_for='192.0.2.5', user_agent='Googlebot/2.1') | fields

    def collect(self, rows, now=START+timedelta(hours=3), *, tick=False):
        with patch.object(seo.subprocess, 'Popen') as cmd:
            process = cmd.return_value.__enter__.return_value
            process.stdout = io.BytesIO(b''.join(json.dumps(row).encode()+b'\n' for row in rows))
            process.wait.return_value = 0
            if tick:
                seo.tick(now)
                return json.loads((self.root/f'{now.date()}.json').read_text())
            return seo.build_report(now)

    def test_first_get_includes_errors_once_from_the_cutover(self):
        log = [
            self.row(-1, uri=URLS[1]), self.row(5), self.row(0, status=500),
            self.row(1, uri=URLS[1]+'?ref=private'), self.row(1, uri=URLS[1], method='HEAD'),
            self.row(2, uri=URLS[1], user_agent='Google-InspectionTool/1.0'),
            self.row(3, uri=URLS[1], x_forwarded_for='192.0.2.5, 198.51.100.9'),
            self.row(4, uri=URLS[1], host='unrelated.invalid'), self.row(5, uri='/races/untracked'),
            self.row(6, uri=URLS[2], status=301), self.row(24*3600, uri=URLS[1]),
        ]
        report = self.collect(log)
        self.assertEqual(report['logs']['bots'], 0)  # Daily traffic still covers yesterday.
        self.assertEqual(report['cohort']['visits'], 2)
        self.assertEqual(report['cohort']['total'], 523)
        self.assertEqual(report['_cohort_state']['first_get'], {
            key(URLS[0]): START.isoformat(), key(URLS[2]): (START+timedelta(seconds=6)).isoformat(),
        })
        self.assertNotIn('private', str(report))
        self.assertNotIn('192.0.2', str(report))

    def test_many_slow_redirects_cannot_use_the_whole_daily_report_window(self):
        rows = [(i,i,URLS[i][7:],'등록-'+str(i)) for i in range(20)]
        with patch.object(seo,'race_renames',return_value=rows), \
             patch.object(seo,'redirect_matches',return_value=True) as verify, \
             patch.object(seo.time,'monotonic',side_effect=range(0,1000,6)):
            group = seo.load_cohort(START+timedelta(hours=2))
        self.assertTrue(group.rename_error)
        self.assertGreater(verify.call_count,0)
        self.assertLessEqual(verify.call_count,10)
        self.assertEqual(len(group.aliases),verify.call_count)

    def test_timed_out_redirect_does_not_hide_a_different_verified_race(self):
        rows = [(33,33,URLS[0][7:],'지연'), (630,630,URLS[1][7:],'정상')]
        with patch.object(seo,'race_renames', return_value=rows), \
             patch.object(seo,'redirect_matches',side_effect=[TimeoutError(),True]):
            data = self.collect([self.row(-1), self.row(1,uri='/races/지연'),self.row(2,uri='/races/정상')])
        self.assertEqual(data['cohort']['visits'],1)
        self.assertEqual(set(data['_cohort_state']['first_get']),{key(URLS[1])})
        self.assertIn('주소 변경 확인 실패',data['cohort_error'])
        self.assertTrue(data['cohort']['log_gap'])

    def test_only_an_exact_permanent_redirect_to_the_same_host_qualifies(self):
        with patch.object(seo.http.client, 'HTTPSConnection') as https:
            response = https.return_value.getresponse.return_value
            for code, location, allowed in (
                (301, '/races/%EB%82%A8%EC%82%B0', True),
                (301, seo.BASE + '/races/남산', True),
                (302, '/races/남산', False),
                (301, '//elsewhere.example/races/남산', False),
                (301, '/races/남산?ref=1', False),
                (301, '/races/부산', False),
                (301, None, False),
            ):
                response.status = code
                response.getheader.return_value = location
                self.assertEqual(seo.redirect_matches('/races/영도', '/races/남산'), allowed)
            self.assertEqual(https.return_value.close.call_count, 7)

    def test_unavailable_rename_data_does_not_break_delivery_or_drop_known_counts(self):
        now = START + timedelta(hours=3)
        with patch.object(seo,'deliver') as send:
            self.collect([self.row(0)],now,tick=True)
            with patch.object(seo,'race_renames',side_effect=seo.subprocess.CalledProcessError(1,'private')):
                report=self.collect([self.row(0),self.row(86403,uri=URLS[1])],now+timedelta(days=1),tick=True)
            self.assertEqual(report['cohort']['visits'],2)
            self.assertIn('주소 변경 확인 실패',send.call_args.args[0])
            self.assertNotIn('private',send.call_args.args[0])
            aliases=[(33,33,URLS[0][7:],'새주소')]
            with patch.object(seo,'race_renames',return_value=aliases), \
                 patch.object(seo,'redirect_matches',side_effect=TimeoutError()):
                data=self.collect([self.row(172800,uri='/races/새주소')],now+timedelta(days=2),tick=True)
            self.assertEqual(data['cohort']['visits'],2)
            self.assertIn('주소 변경 확인 실패',send.call_args.args[0])
            self.assertEqual(send.call_count,3)

    def test_intermediate_redirects_need_same_identity_and_verified_301(self):
        dest = '/races/두번째-변경'
        mid = '/races/첫번째-변경'
        aliases = [(33,33,mid[7:],dest[7:]), (33,33,URLS[0][7:],dest[7:]),
                   (382,33,'병합된-다른-대회',dest[7:]), (33,33,'검증실패',dest[7:]),
                   (382,630,URLS[1][7:],'합쳐진-대회'), (77,77,URLS[2][7:],'검증실패')]
        def verify(old,new):
            return new == dest and old != '/races/검증실패'
        log = [self.row(idx,uri=p) for idx,p in enumerate(
            ['/races/합쳐진-대회','/races/병합된-다른-대회','/races/검증실패',mid,dest,URLS[0]])]
        with patch.object(seo,'race_renames',return_value=aliases), \
             patch.object(seo,'redirect_matches',side_effect=verify):
            data = self.collect(log)
            group = seo.load_cohort(START+timedelta(hours=2))
        self.assertEqual(data['_cohort_state']['first_get'],{key(URLS[0]):(START+timedelta(seconds=3)).isoformat()})
        rows = [seo.BASE+quote(p) for p in (URLS[0],mid,dest,'/races/합쳐진-대회','/races/검증실패')]
        self.assertEqual(group.in_sitemap(rows,seo.BASE),{seo.BASE+quote(dest):key(URLS[0])})

    def test_verified_rename_maps_old_and_new_visits_and_only_current_inspection(self):
        dest = '/races/경주-남산트레일런'
        other = '/races/골드런-레이스'
        urls = [seo.BASE+quote(p) for p in (dest, other)]
        aliases = [(33,33,URLS[0][7:],dest[7:]), (630,630,URLS[1][7:],other[7:])]
        request = {'inspectionResult': {'indexStatusResult': {'verdict': 'PASS'}}}
        with patch.object(seo, 'race_renames', return_value=aliases, create=True), \
             patch.object(seo, 'redirect_matches', return_value=True, create=True) as verify, \
             patch.object(seo, 'sitemap', return_value=urls), patch.object(seo,'access_token',return_value='t'), \
             patch.object(seo, 'request_json', return_value=request) as api, \
             patch.object(seo, 'search_summary', return_value='ok'):
            data = self.collect([self.row(0,status=301), self.row(2,uri=quote(dest)),
                                 self.row(3,uri=quote(other)), self.row(4,uri=URLS[1],status=301)])
        self.assertEqual(data['cohort']['visits'],2)
        self.assertEqual(data['cohort']['current'],2)
        self.assertEqual(data['cohort']['converted'],2)
        self.assertEqual([data['cohort'][k] for k in ('listed','unknown')],[2,0])
        self.assertEqual(data['_cohort_state']['first_get'][key(URLS[0])], START.isoformat())
        self.assertEqual(data['_cohort_state']['first_get'][key(URLS[1])], (START+timedelta(seconds=3)).isoformat())
        self.assertEqual(set(data['_cohort_state']['first_indexed']),{key(URLS[0]),key(URLS[1])})
        self.assertCountEqual([c.args[1]['inspectionUrl'] for c in api.call_args_list], urls)
        self.assertEqual(verify.call_count,2)

    def test_missing_or_stale_history_cannot_silently_erase_measured_visits(self):
        now = START + timedelta(hours=3)
        with patch.object(seo, 'deliver') as send:
            self.collect([self.row(-1), self.row(20)], now, tick=True)
            history = self.root/'past-races-20261226.json'
            original = history.read_bytes()
            history.unlink()
            missing = self.collect([], now+timedelta(days=1), tick=True)
            self.assertIn('cohort_error', missing)
            self.assertNotIn('cohort', missing)
            self.assertFalse(history.exists())
            history.write_text(json.dumps(dict(through=START.isoformat(), first_get={}, first_indexed={})))
            stale = self.collect([], now+timedelta(days=2))
            self.assertIn('cohort_error', stale)
            self.assertEqual(send.call_count, 2)
            history.write_bytes(original)
            repaired = self.collect([self.row(86400,uri=URLS[1])], now+timedelta(days=2))
            self.assertEqual(repaired['cohort']['visits'], 2)

    def test_history_save_error_warns_without_blocking_regular_delivery(self):
        now = START + timedelta(hours=3)
        real_save = seo.save
        def save(path, data):
            if path.name == 'past-races-20261226.json':
                raise PermissionError()
            real_save(path, data)
        with patch.object(seo, 'save', side_effect=save), patch.object(seo, 'deliver') as send:
            data = self.collect([self.row(-1), self.row(2)], now, tick=True)
            self.assertEqual(data['cohort']['visits'], 1)
            self.assertIn('logs', data)
            self.assertNotIn('_cohort_state', data)
            send.assert_called_once()
            self.assertIn('누적 기록 저장 실패', send.call_args.args[0])
            self.assertNotIn(key(URLS[0]), send.call_args.args[0])

    def test_saved_visits_survive_rotation_and_retry_without_resending(self):
        now = START + timedelta(hours=3)
        with patch.object(seo, 'deliver') as send:
            day1 = self.collect([self.row(1, status=503)], now, tick=True)
            self.assertNotIn('_cohort_state', day1)
            self.assertEqual(day1['cohort']['visits'], 1)
            self.collect([], now, tick=True)
            send.assert_called_once()
            next_day = [self.row(86401, uri=URLS[1]), self.row(86406, uri=URLS[1])]
            day2 = self.collect(next_day, now+timedelta(days=1), tick=True)
            self.assertEqual(day2['cohort']['visits'], 2)
            self.assertEqual(day2['cohort']['new_visits'], 1)
            day3 = self.collect([self.row(172801)], now+timedelta(days=2), tick=True)
            self.assertEqual(day3['cohort']['visits'], 2)
            self.assertEqual(day3['cohort']['new_visits'], 0)
            self.assertEqual(send.call_count, 3)
        stored = json.loads((self.root/'past-races-20261226.json').read_text())
        self.assertEqual(stored['first_get'][key(URLS[0])], (START+timedelta(seconds=1)).isoformat())
        self.assertNotIn(URLS[0], str(stored))

    def test_inspections_reuse_sitemap_requests_and_keep_first_pass_after_loss(self):
        now = START + timedelta(hours=3)
        urls = [seo.BASE+quote(p) for p in URLS[:3]]
        root = seo.BASE+'/'
        unrelated = seo.BASE+'/about'
        calls = []
        status = {root:'PASS', unrelated:'PASS', urls[0]:'PASS', urls[1]:'PASS', urls[2]:'NEUTRAL'}
        def request(endpoint, payload, token):
            url = payload['inspectionUrl']
            calls.append(url)
            if status[url] == 'timeout':
                raise TimeoutError()
            return {'inspectionResult': {'indexStatusResult': {'verdict': status[url]}}}

        with patch.object(seo, 'access_token', return_value='token'), patch.object(seo, 'deliver'), \
             patch.object(seo, 'request_json', side_effect=request), patch.object(seo, 'time') as clock, \
             patch.object(seo, 'inspections', wraps=seo.inspections) as schedule, \
             patch.object(seo, 'search_summary', return_value='good'), \
             patch.object(seo, 'sitemap', return_value=[unrelated, urls[0], root, *urls]):
            clock.monotonic.return_value = 1
            first = self.collect([], now, tick=True)
            block = first['cohort']
            self.assertEqual([block[k] for k in ('converted','current','unknown','new_conversions')], [2,2,0,2])
            self.assertEqual(first['index']['indexed'], 4)
            self.assertEqual(first['index']['total'], 5)
            self.assertCountEqual(calls, [root, *urls, unrelated])
            # Workers can start out of order. Check the order passed to the scheduler.
            self.assertEqual(schedule.call_args.args[0], [root, *urls, unrelated])
            status.update({urls[0]:'NEUTRAL', urls[1]:'timeout', urls[2]:'PASS'})
            second = self.collect([], now+timedelta(days=1), tick=True)
            self.assertEqual([second['cohort'][k] for k in ('converted','current','unknown','new_conversions')],
                             [3,1,1,1])
            self.assertEqual(second['index']['unknown'], 1)
        stored = json.loads((self.root/'past-races-20261226.json').read_text())
        self.assertEqual(stored['first_indexed'][key(URLS[0])], '2026-12-27')
        self.assertEqual(stored['first_indexed'][key(URLS[2])], '2026-12-28')

    def test_digest_separates_first_visits_first_conversions_and_current_index(self):
        now = START + timedelta(hours=3)
        urls = [seo.BASE+quote(p) for p in URLS[:3]]
        values = {urls[0]:'PASS', urls[1]:'PASS', urls[2]:'NEUTRAL'}
        def request(endpoint, payload, token):
            return {'inspectionResult':{'indexStatusResult':{'verdict':values[payload['inspectionUrl']]}}}
        with patch.object(seo, 'sitemap', return_value=urls), patch.object(seo, 'access_token', return_value='t'), \
             patch.object(seo, 'request_json', side_effect=request), patch.object(seo, 'search_summary',return_value='ok'), \
             patch.object(seo, 'deliver') as send:
            self.collect([self.row(-1),self.row(0,status=500)], now, tick=True)
            values[urls[0]] = 'NEUTRAL'
            self.collect([self.row(-1),self.row(86401)], now+timedelta(days=1), tick=True)
            text = send.call_args.args[0]
        self.assertIn('Googlebot 최초 방문 1/523 (0.2%)', text)
        self.assertIn('누적 색인 전환 2/523 (0.4%)', text)
        self.assertIn('현재 색인 1/3 (33.3%) · 미확인 0개 · 사이트맵에서 빠짐 520개', text)
        self.assertIn('12/27 09:00', text)
        self.assertIn('Google 색인', text)
        self.assertNotIn(key(URLS[0]), text)
        self.assertLess(len(text), 4096)

    def test_targets_that_left_the_sitemap_do_not_count_as_unknown(self):
        now = START + timedelta(hours=3)
        urls = [seo.BASE+quote(p) for p in URLS]
        listed = urls[:231]
        def request(endpoint, payload, token):
            url = payload['inspectionUrl']
            if url == urls[2]:
                raise TimeoutError()
            return {'inspectionResult':{'indexStatusResult':{'verdict':'PASS' if url in urls[:2] else 'NEUTRAL'}}}
        with patch.object(seo, 'access_token', return_value='t'), patch.object(seo, 'request_json', side_effect=request), \
             patch.object(seo, 'search_summary', return_value='ok'), patch.object(seo, 'deliver') as send, \
             patch.object(seo, 'inspections', side_effect=inspect_now):
            with patch.object(seo, 'sitemap', return_value=urls):
                self.collect([self.row(0)], now, tick=True)
            self.assertIn('현재 색인 2/523 (0.4%) · 미확인 1개\n', send.call_args.args[0]+'\n')
            with patch.object(seo, 'sitemap', return_value=listed):
                report = self.collect([self.row(0)], now+timedelta(days=1), tick=True)
            text = send.call_args.args[0]
        self.assertEqual([report['cohort'][k] for k in ('total','listed','current','unknown')], [523,231,2,1])
        self.assertIn('현재 색인 2/231 (0.9%) · 미확인 1개 · 사이트맵에서 빠짐 292개', text)
        # Both history rates keep the original 523, so they stay comparable with earlier reports.
        self.assertIn('Googlebot 최초 방문 1/523 (0.2%)', text)
        self.assertIn('누적 색인 전환 2/523 (0.4%)', text)

    def test_failures_keep_known_totals_and_do_not_claim_zero_indexed_or_new_visits(self):
        now = START + timedelta(hours=3)
        url = seo.BASE+quote(URLS[0])
        reply = {'inspectionResult': {'indexStatusResult': {'verdict':'PASS'}}}
        with patch.object(seo, 'deliver') as send:
            with patch.object(seo,'sitemap',return_value=[url]), patch.object(seo, 'access_token',return_value='t'), \
                 patch.object(seo,'request_json',return_value=reply), patch.object(seo,'search_summary',return_value='ok'):
                self.collect([self.row(-1), self.row(3)], now, tick=True)
            with patch.object(seo, 'networks', return_value=()):
                report = self.collect([self.row(86400,uri=URLS[1])], now+timedelta(days=1), tick=True)
            self.assertEqual(report['cohort']['converted'], 1)
            self.assertEqual(report['cohort']['visits'], 1)
            self.assertEqual(report['cohort']['unknown'], 523)
            text = send.call_args.args[0]
            self.assertIn('누적 색인 전환 1/523', text)
            self.assertIn('현재 색인 확인 불가', text)
            self.assertIn('미확인 523개', text)
            self.assertIn('신규 방문 확인 불가', text)
            self.assertNotIn('현재 색인 0/', text)
            self.assertNotIn('신규 0개', text)
            with patch.object(seo,'sitemap',side_effect=TimeoutError()):
                self.collect([self.row(-1),self.row(86400,uri=URLS[1])], now+timedelta(days=2), tick=True)
            recovered = send.call_args.args[0]
            self.assertIn('Googlebot 최초 방문 2/523', recovered)
            self.assertIn('누적 색인 전환 1/523', recovered)
            self.assertIn('사이트맵 가져오기 실패', recovered)

    def test_log_coverage_tracks_gaps_independently_of_the_previous_calendar_day(self):
        now = START+timedelta(hours=3)
        with patch.object(seo,'deliver') as send:
            complete = self.collect([self.row(-1),self.row(1)],now,tick=True)
            self.assertTrue(complete['logs']['partial'])
            self.assertFalse(complete['cohort']['log_gap'])
            partial = self.collect([self.row(86400,uri=URLS[1])],now+timedelta(days=1),tick=True)
            self.assertTrue(partial['cohort']['log_gap'])
            self.assertIn('방문 로그 공백', send.call_args.args[0])
            next_day = self.collect([self.row(86400),self.row(172800)],now+timedelta(days=2),tick=True)
            self.assertTrue(next_day['cohort']['log_gap'])
            repaired = self.collect([self.row(-2),self.row(86400),self.row(172800)],now+timedelta(days=3),tick=True)
            self.assertFalse(repaired['cohort']['log_gap'])
            self.assertEqual(repaired['cohort']['visits'], 2)

    def test_damaged_history_does_not_reset_counts_or_cancel_the_regular_digest(self):
        broken = self.root/'past-races-20261226.json'
        broken.write_text('{"first_get":{"private": "torn')
        now = START + timedelta(hours=3)
        with patch.object(seo, 'deliver') as send:
            data = self.collect([self.row(-1),self.row(2)], now, tick=True)
            self.assertIn('logs', data)
            self.assertNotIn('cohort', data)
            text = send.call_args.args[0]
            self.assertIn('지난 대회 링크 집계 확인 필요', text)
            self.assertNotIn('private', text)
            self.assertIn('Google 색인', text)
            self.assertIn('torn', broken.read_text())
        for unsafe in ({'through': START.isoformat()}, {'through':START.isoformat(),'first_get':{'unknown':'time'},
                                                        'first_indexed':{}}):
            broken.write_text(json.dumps(unsafe))
            self.assertIn('cohort_error', self.collect([]))
        broken.unlink()
        manifest = json.loads(self.manifest.read_text())
        manifest['targets'][1] = manifest['targets'][0]
        self.manifest.write_text(json.dumps(manifest))
        data = self.collect([self.row(0)])
        self.assertIn('cohort_error', data)
        self.assertNotIn('cohort', data)

    def test_status_checks_targets_and_ack_without_telegram_writes_or_inspections(self):
        from contextlib import redirect_stdout
        schedule = seo.cron_config("0 0 * * * private-job\n",str(Path.cwd()))
        stream = io.StringIO()
        now = START+timedelta(hours=1)
        with patch.object(seo.subprocess,'check_output', return_value=schedule.encode()), \
             patch.object(seo, 'sitemap',return_value=[seo.BASE+quote(p) for p in URLS]), \
             patch.object(seo, 'deliver') as send, patch.object(seo,'access_token') as auth, \
             patch.object(seo.subprocess,'Popen') as cmd, redirect_stdout(stream):
            proc = cmd.return_value.__enter__.return_value
            proc.stdout = [json.dumps(self.row(-1)),json.dumps(self.row(0,status=500))]
            proc.wait.return_value = 0
            seo.status(now)
            send.assert_not_called()
            auth.assert_not_called()
            self.assertEqual(list(self.root.iterdir()),[self.manifest])
            self.assertIn('cron True',stream.getvalue())
            self.assertIn('targets 523/523',stream.getvalue())
            self.assertIn('first GET 1',stream.getvalue())
            self.assertIn('telegram False',stream.getvalue())
        now += timedelta(hours=2)
        with patch.object(seo,'deliver'):
            self.collect([self.row(-1),self.row(2)], now, tick=True)
        ready = self.root/f'{now.date()}.json'
        data = json.loads(ready.read_text())
        data['index'] = dict(indexed=12, excluded=817, unknown=3, total=832)
        data.pop('index_error',None)
        ready.write_text(json.dumps(data))
        stream = io.StringIO()
        with patch.object(seo.subprocess,'check_output',return_value=schedule.encode()), \
             patch.object(seo, 'sitemap') as sitemap, patch.object(seo,'deliver') as send, \
             patch.object(seo, 'access_token') as auth, redirect_stdout(stream):
            seo.status(now)
            auth.assert_not_called()
            send.assert_not_called()
            sitemap.assert_not_called()
        self.assertIn('telegram True',stream.getvalue())
        self.assertIn('SEO index 12/832 excluded 817 unknown 3', stream.getvalue())
        self.assertIn('history True', stream.getvalue())
        self.assertIn('Googlebot 최초 방문 1/523',stream.getvalue())
        self.assertNotIn('private-job',stream.getvalue())
        self.assertNotIn(key(URLS[0]),stream.getvalue())
        self.assertNotIn(URLS[0],stream.getvalue())

    def test_manual_status_uses_existing_workflow_and_the_frozen_cohort(self):
        workflow = Path('.github/workflows/seo-daily.yml').read_text()
        self.assertIn('          - status\n', workflow)
        self.assertRegex(workflow, r'status\)\s+systemctl is-active --quiet cron\s+bash scripts/curation/seo_daily.sh status ;;')
        self.assertIn("-p 'test_seo_*.py'", workflow)
        self.assertNotIn('schedule:', workflow)
        baseline = Path(__file__).with_name('past_races_20261226.json')
        data = json.loads(baseline.read_text())
        self.assertEqual(data['baseline'], '2026-12-26')
        self.assertEqual(data['started'], '2026-12-27T08:26:10+09:00')
        self.assertEqual(data['release'], 'a30a1dd1f08aae3d8259a8afa247480a771c4565')
        self.assertEqual(len(set(data['targets'])), 523)
        self.assertEqual(hashlib.sha256(('\n'.join(data['targets'])+'\n').encode()).hexdigest(),
                         '444b53f9fb1ddb9a7e902496480d2d9fdd506e249bbaf37f054343b29ed09dc8')

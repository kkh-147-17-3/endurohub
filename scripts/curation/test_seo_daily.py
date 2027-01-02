import io
import ipaddress
import json
import unittest
from datetime import datetime
from unittest.mock import patch
import google_crawl_summary as crawl


class DailyTest(unittest.TestCase):
    def test_inspection_window_stops_on_quota_and_deadline(self):
        import seo_daily as seo
        from urllib.error import HTTPError
        from threading import Event
        urls = [seo.BASE+'/races/'+str(i) for i in range(20)]
        started = []
        six = Event()

        def limited(url):
            started.append(url)
            if len(started) == 6:
                six.set()
            self.assertTrue(six.wait(3))
            with HTTPError('test', 429, 'limited', {}, io.BytesIO()) as error:
                raise error

        result = seo.scan(urls, limited, lambda: True)
        self.assertEqual(len(started), 6)
        self.assertEqual(result['unknown'], 20)
        self.assertEqual(result['excluded'], 0)
        started.clear()

        def success(url):
            started.append(url)
            return {'verdict':'PASS'}

        partial = seo.scan(urls, success, lambda: not started)
        self.assertEqual(partial['indexed'], 1)
        self.assertEqual(partial['unknown'], 19)

    def test_slow_inspections_overlap_in_priority_order(self):
        from threading import Event
        import seo_daily as seo
        second = Event()
        def inspect(url):
            if url == seo.BASE+'/':
                self.assertTrue(second.wait(2), 'next inspection must start before the slow one returns')
            else:
                second.set()
            return {'verdict': 'PASS'}
        result = seo.scan([seo.BASE+'/cycling', seo.BASE+'/'], inspect, lambda: True)
        self.assertEqual(result['indexed'], 2)
        self.assertEqual(list(result['pages']), ['/', '/cycling'])

    def test_revoked_consent_reports_reauthorization(self):
        import seo_daily as seo
        from urllib.error import HTTPError
        failure = HTTPError(seo.TOKEN, 400, 'bad', {}, io.BytesIO(
            b'{"error":"invalid_grant","error_description":"private"}'))
        with patch.object(seo, 'access_token', side_effect=failure):
            out = {}
            seo.collect_index(out, [], lambda: True)
            self.assertIn('재인증', out['index_error'])
            self.assertNotIn('private', str(out))

    def test_oauth_rejects_excess_or_missing_scope(self):
        import os
        import seo_daily as seo
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as temp, patch.object(seo, 'STATE', Path(temp)), \
             patch.dict(os.environ, ACTIVE_API='api-blue'), \
             patch.object(seo.subprocess, 'check_output', return_value=b'["client","secret"]'), \
             patch.object(seo, 'urlopen') as post, patch.object(seo, 'request_json') as api:
            (Path(temp)/'search-console-user.json').write_text('{"refresh_token":"private"}')
            for scope in ('', 'https://www.googleapis.com/auth/webmasters',
                          'https://www.googleapis.com/auth/webmasters.readonly email'):
                post.return_value.__enter__.return_value = io.StringIO(json.dumps(
                    dict(scope=scope, access_token='temporary', token_type='Bearer')))
                out = {}
                seo.collect_index(out, [seo.BASE+'/'], lambda: True)
                api.assert_not_called()
                self.assertIn('인증', out['index_error'])
                self.assertNotIn('private', str(out))

    def test_user_oauth_refresh(self):
        import os
        import seo_daily as seo
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from urllib.parse import parse_qs
        with TemporaryDirectory() as temp, patch.object(seo, 'STATE', Path(temp)), \
             patch.dict(os.environ, ACTIVE_API='api-green'), \
             patch.object(seo.subprocess, 'check_output', return_value=b'["client","secret"]') as client, \
             patch.object(seo, 'urlopen') as post:
            path = Path(temp)/'search-console-user.json'
            path.write_text(json.dumps(dict(refresh_token='refresh')))
            scope = 'https://www.googleapis.com/auth/webmasters.readonly'
            post.return_value.__enter__.return_value = io.StringIO(json.dumps(
                dict(scope=scope, access_token='temporary', token_type='Bearer')))
            self.assertEqual(seo.access_token(), 'temporary')
            self.assertIn('api-green', client.call_args.args[0])
            self.assertEqual(post.call_args.args[0], 'https://oauth2.googleapis.com/token')
            self.assertEqual(parse_qs(post.call_args.kwargs['data'].decode()), {
                'client_id': ['client'], 'client_secret': ['secret'],
                'grant_type': ['refresh_token'], 'refresh_token': ['refresh']})
            self.assertEqual(json.loads(path.read_text()), {'refresh_token': 'refresh'})

    def test_origin(self):
        now = datetime(2026, 12, 27, 12, tzinfo=crawl.KST)
        sample = dict(method='GET', time='2026-12-26T08:00:00+09:00', status=200,
                      uri='/cycling', user_agent='Googlebot/2.1', x_forwarded_for='192.0.2.1')
        rows = [dict(time='2026-12-25T23:59:59+09:00'), {},
                dict(uri='/sitemap.xml',status=503),dict(uri='/sitemap.xml',sitemap_source='snapshot'),
                dict(user_agent='Google-InspectionTool/1.0'),dict(x_forwarded_for='1.1.1.1'),
                dict(uri='/_app/immutable/private.js',status=404),
                dict(time='2026-12-27T00:00:00+09:00')]
        result = crawl.previous_day([b'partial']+[json.dumps({**sample,**r}) for r in rows],
                                    now,[ipaddress.ip_network('192.0.2.0/24')])
        self.assertEqual(result['bots'],4)
        self.assertEqual(result['inspection'],1)
        self.assertEqual(result['ua_only'],1)
        self.assertEqual(result['targets']['/cycling'],1)
        self.assertEqual([result[k] for k in ('errors','fallback','static_errors','sitemap_errors')],[1,1,1,1])
        self.assertFalse(result['partial'])
        self.assertNotIn('private',str(result))

    def test_inspection(self):
        import seo_daily as seo
        origin = 'https://www.endurohub.kr'
        urls = [origin+'/races/1',origin+'/cycling',origin+'/swimming',origin+'/races/1']
        seen = []
        def inspect(url):
            seen.append(url)
            if url.endswith('/1'):
                raise TimeoutError()
            return {'verdict':'PASS' if url.endswith('cycling') else 'NEUTRAL',
                    'coverageState':'제외됨','lastCrawlTime':'2026-12-26T00:12:00Z'}
        result = seo.scan(urls, inspect, lambda:True)
        self.assertEqual(seen, [urls[1],urls[2],urls[0]])
        self.assertEqual([result[k] for k in ('indexed','excluded','unknown','total')],[1,1,1,3])
        self.assertEqual(result['pages']['/cycling']['verdict'],'PASS')
        self.assertNotIn('/races/1',result['pages'])
        self.assertEqual(seo.scan(urls,inspect,lambda:False)['unknown'],3)


    def test_digest(self):
        import seo_daily as seo
        data = crawl.previous_day([],datetime.now(crawl.KST),[])
        msg = seo.render({'day':'2026-12-27','logs':data,'index_error':'권한 확인 필요'}, {})
        self.assertIn('권한 확인 필요', msg)
        self.assertIn('대역 확인 불가',msg)
        self.assertNotIn('색인 0',msg)
        self.assertIn('일부',msg)
        url = seo.BASE+'/cycling'
        s = seo.scan([url], lambda u:dict(verdict='PASS'), lambda:True)
        msg = seo.render(dict(day='2026-12-27',logs=data,index=s),dict(index=dict(indexed=0,unknown=0)))
        self.assertIn('1/1',msg)
        self.assertIn('+1',msg)
        self.assertIn('사이클',msg)
        self.assertLess(len(msg),4096)


    def test_google(self):
        import seo_daily as seo
        from urllib.error import HTTPError
        with patch.object(seo,'request_json') as call, patch.object(seo,'access_token',return_value='temporary'):
            call.side_effect = [{'inspectionResult':{'indexStatusResult':{'verdict':'PASS'}}},
                                HTTPError('hidden',403,'denied',{},None)]
            out = {}
            seo.collect_index(out, [seo.BASE+'/',seo.BASE+'/running'],lambda:True)
            self.assertEqual(out['index']['indexed'],1)
            self.assertEqual(out['index']['unknown'],1)
            self.assertIn('403',out['index_error'])
            self.assertNotIn('temporary',str(out))
            self.assertEqual(call.call_args_list[0].args[1]['siteUrl'],'sc-domain:endurohub.kr')
            self.assertEqual(call.call_args_list[0].args[1]['inspectionUrl'],seo.BASE+'/')
        with patch.object(seo,'access_token',side_effect=FileNotFoundError('secret')):
            out = {}
            seo.collect_index(out,[],lambda:True)
            self.assertIn('인증',out['index_error'])
            self.assertNotIn('secret',str(out))


    def test_schedule(self):
        import seo_daily as seo
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as temp, patch.object(seo,'STATE',Path(temp)), \
             patch.object(seo,'build_report',return_value={'day':'2026-12-27','index_error':'인증 설정 확인 필요'}) as build, \
             patch.object(seo,'deliver') as send:
            def tick(hour,minute):
                seo.tick(datetime(2026,12,27,hour,minute,tzinfo=crawl.KST))
            tick(11,30)
            send.assert_not_called()
            tick(12,0)
            tick(12,10)
            build.assert_called_once()
            send.assert_called_once()
            self.assertIn('인증 설정',send.call_args.args[0])
            self.assertTrue((Path(temp)/'2026-12-27.sent').is_file())


    def test_failed_delivery_does_not_mark_sent(self):
        import seo_daily as seo
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as temp, patch.object(seo,'STATE',Path(temp)), \
             patch.object(seo,'build_report',return_value={'day':'2026-12-27'}) as build, \
             patch.object(seo,'deliver',side_effect=[RuntimeError(),None]) as send:
            now=datetime(2026,12,27,12,tzinfo=crawl.KST)
            with self.assertRaises(RuntimeError):
                seo.tick(now)
            self.assertFalse((Path(temp)/'2026-12-27.sent').exists())
            seo.tick(now)
            self.assertEqual(send.call_count,2)
            build.assert_called_once()

    def test_search(self):
        import seo_daily as seo
        with patch.object(seo,'request_json', return_value={'rows':[{'keys':['2026-12-23'],'impressions':38,'clicks':2}]}) as call:
            result = seo.search_summary('token', datetime(2026,12,27,tzinfo=crawl.KST))
            self.assertIn('2026-12-23',result)
            self.assertIn('38',result)
            self.assertIn('2회',result)
            self.assertIn('sc-domain%3Aendurohub.kr',call.call_args.args[0])


    def test_crontab(self):
        import seo_daily as seo
        original = '# unrelated\n1 2 * * * /bin/true\n'
        changed = seo.cron_config(original, '/srv/our project')
        self.assertEqual(seo.cron_config(changed,'/srv/our project'), changed)
        self.assertTrue(changed.startswith(original))
        self.assertIn("cd '/srv/our project'",changed)
        self.assertIn('30 2 * * *',changed)
        self.assertIn('0,10,20,30,40,50 3,4 * * *',changed)
        self.assertNotIn('TELEGRAM',changed)


    def test_telegram_requires_real_ack(self):
        import seo_daily as seo
        import os
        import urllib.error
        import urllib.request
        with patch.dict(os.environ,TELEGRAM_CHAT_ID='fixed',TELEGRAM_BOT_TOKEN='fake-secret'), \
             patch('sys.stdin',io.StringIO('보고서')),patch.object(urllib.request,'urlopen') as post:
            post.return_value.__enter__.return_value = io.BytesIO(b'{"ok":false}')
            stderr = io.StringIO()
            with patch('sys.stderr', stderr), self.assertRaises(SystemExit):
                exec(seo.TELEGRAM,{})
            self.assertIn('invalid_ack', stderr.getvalue())
            self.assertNotIn('fake-secret', stderr.getvalue())
            self.assertEqual(json.loads(post.call_args.args[0].data),dict(chat_id='fixed',text='보고서',disable_web_page_preview=True))
            post.side_effect = urllib.error.HTTPError(
                'https://api.telegram.org/botfake-secret/sendMessage', 400, 'Bad Request', {}, io.BytesIO(b''))
            stderr = io.StringIO()
            with patch('sys.stderr', stderr), self.assertRaises(SystemExit):
                exec(seo.TELEGRAM,{})
            self.assertIn('HTTP 400', stderr.getvalue())
            self.assertNotIn('fake-secret', stderr.getvalue())
            post.side_effect = None
            post.return_value.__enter__.return_value = io.BytesIO(b'{"ok":true,"result":{"message_id":111}}')
            exec(seo.TELEGRAM,{})

    def test_directory_schedule(self):
        from pathlib import Path
        body=Path('.github/workflows/seo-daily.yml').read_text()
        self.assertIn("github.ref == 'refs/heads/master'",body)
        self.assertIn('seo_daily.sh install',body)
        self.assertIn('seo_daily.sh tick',body)
        self.assertNotIn('docker compose up',body)

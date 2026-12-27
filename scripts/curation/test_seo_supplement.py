import hashlib
import io
import json
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import quote

import seo_daily as seo
from seo_cohort import path_key

START = datetime(2026, 12, 27, 8, 26, 10, tzinfo=seo.KST)
DAY = '2026-12-27'
NOW = START.replace(hour=17, minute=5)
PATHS = ['/races/대회-' + str(i) for i in range(523)]
KEYS = [path_key(p) for p in PATHS]
URLS = [seo.BASE + quote(path) for path in PATHS]
NEW = seo.BASE + quote('/races/경주-남산트레일런')


class Supplement(unittest.TestCase):
    def test_rejected_quota_cannot_be_recorded_as_216_negatives(self):
        def blocked(*args):
            raise seo.HTTPError('hidden',429,'too many requests',{},None)
        seo.request_json.side_effect = blocked
        original = self.history.read_bytes()
        with self.assertRaisesRegex(RuntimeError,'HTTP 429'):
            seo.supplement(NOW,execute=True)
        self.assertEqual(self.history.read_bytes(), original)
        self.assertLessEqual(seo.request_json.call_count,6)
        seo.deliver.assert_not_called()

    def test_manual_recovery_uses_the_locked_existing_workflow_without_scheduled_runs(self):
        workflow = Path('.github/workflows/seo-daily.yml').read_text()
        for command in ('plan','complete'):
            self.assertIn('          - '+command+'\n',workflow)
            self.assertIn(command+') bash scripts/curation/seo_daily.sh '+command+' ;;',workflow)
        self.assertNotIn('schedule:',workflow)
        with patch.object(seo,'supplement') as recover, patch.object(seo,'tick') as tick:
            seo.main(['plan'])
            self.assertFalse(recover.call_args.kwargs['execute'])
            seo.main(['complete'])
            self.assertTrue(recover.call_args.kwargs['execute'])
            self.assertEqual(recover.call_count,2)
            tick.assert_not_called()

    def test_status_rereads_verified_persisted_results_and_previews_tomorrow_without_sending(self):
        seo.request_json.return_value = {'inspectionResult':{'indexStatusResult':{'verdict':'NEUTRAL'}}}
        seo.supplement(NOW,execute=True)
        ready = json.loads(self.ready.read_text())
        ready['cohort'].update(as_of=self.through, new_visits=1, new_conversions=0,
                               log_ok=True, log_gap=False)
        self.ready.write_text(json.dumps(ready))
        output = io.StringIO()
        state = self.history.read_bytes()
        with patch.object(seo.subprocess,'check_output',return_value=b''), redirect_stdout(output):
            seo.status(NOW+timedelta(minutes=3))
        self.assertIn('미확인 216개',output.getvalue())
        self.assertIn('SEO stored supplement 2026-12-27T17:05',output.getvalue())
        self.assertIn('전일 보완 검사 216/216개 · 색인 0개 · 미확인 0개',output.getvalue())
        self.assertNotIn(KEYS[310],output.getvalue())
        self.assertEqual(state,self.history.read_bytes())
        seo.access_token.assert_called_once()
        seo.deliver.assert_not_called()

    def test_malformed_supplement_must_not_cancel_the_following_report_or_erase_history(self):
        original = json.loads(self.history.read_bytes())
        for bad in ({'day':DAY}, {'day':DAY, 'total':216, 'results':{'private': False}},
                    {'day':DAY, 'total':216, 'results':{KEYS[320]: 'PASS'}}):
            self.history.write_text(json.dumps(dict(original,supplement=bad)))
            previous = self.history.read_bytes()
            with patch.object(seo, 'collect_logs'), patch.object(seo, 'access_token', side_effect=TimeoutError()):
                data = seo.build_report(NOW+timedelta(days=1))
            self.assertIn('cohort_error',data)
            self.assertNotIn('private',seo.render(data,{}))
            self.assertNotIn('_cohort_state',data)
            self.assertEqual(previous,self.history.read_bytes())

    def test_tomorrows_regular_message_only_shows_the_supplement_once_and_uses_fresh_current(self):
        passed = {NEW,URLS[307]}
        def inspect(endpoint,payload,token):
            if payload['inspectionUrl'] == URLS[317]:
                raise TimeoutError()
            status = 'PASS' if payload['inspectionUrl'] in passed else 'NEUTRAL'
            return {'inspectionResult':{'indexStatusResult':{'verdict':status}}}
        seo.request_json.side_effect = inspect
        seo.search_summary.return_value = 'ok'
        seo.supplement(NOW,execute=True)
        seo.deliver.assert_not_called()
        passed.remove(NEW)
        with patch.object(seo, 'collect_logs'):
            tomorrow = NOW.replace(hour=12)+timedelta(days=1)
            seo.tick(tomorrow)
            seo.tick(tomorrow+timedelta(minutes=10))
            seo.deliver.assert_called_once()
            message = seo.deliver.call_args.args[0]
            self.assertIn('전일 보완 검사 215/216개 · 색인 2개 · 미확인 1개', message)
            self.assertIn('누적 색인 전환 2/523 (0.4%)', message)
            self.assertIn('현재 색인 1/523 (0.2%) · 미확인 1개', message)
            self.assertNotIn(KEYS[307],message)
            self.assertNotIn('/races/',message)
            seo.tick(tomorrow+timedelta(days=1))
            self.assertEqual(seo.deliver.call_count,2)
            self.assertNotIn('전일 보완 검사',seo.deliver.call_args.args[0])
            self.assertEqual(json.loads(self.history.read_text())['first_indexed'][KEYS[-1]],DAY)

    def test_only_pending_once_saves_current_and_first_pass_without_changing_sent_report_or_log_boundary(self):
        snapshot = [p.read_bytes() for p in (self.ready,self.sent)]
        def result(endpoint,payload,token):
            self.assertIn('urlInspection',endpoint)
            verdict = 'PASS' if payload['inspectionUrl'] in (NEW,URLS[307]) else 'NEUTRAL'
            return {'inspectionResult':{'indexStatusResult':{'verdict':verdict}}}
        seo.request_json.side_effect = result
        output = io.StringIO()
        with redirect_stdout(output):
            seo.supplement(NOW,execute=True)
            saved = self.history.read_bytes()
            seo.supplement(NOW+timedelta(minutes=10),execute=True)
        self.assertIn('SEO supplement 216/216 indexed 2 unknown 0',output.getvalue())
        self.assertIn('already saved',output.getvalue())
        self.assertCountEqual([c.args[1]['inspectionUrl'] for c in seo.request_json.call_args_list],
                              [*URLS[307:-1],NEW])
        seo.access_token.assert_called_once()
        seo.search_summary.assert_not_called()
        seo.deliver.assert_not_called()
        self.assertEqual(snapshot, [p.read_bytes() for p in (self.ready,self.sent)])
        self.assertEqual(saved,self.history.read_bytes())
        state = json.loads(saved)
        self.assertEqual(state['first_get'],{KEYS[1]:START.isoformat()})
        self.assertEqual(state['through'],self.through)
        self.assertEqual(state['first_indexed'],{KEYS[307]:DAY,KEYS[-1]:DAY})
        self.assertEqual(state['supplement']['day'], DAY)
        self.assertEqual(set(state['supplement']['results']),set(KEYS[307:]))
        self.assertNotIn('/races/',str(state))

    def test_launch_manifest_selects_only_the_216_missing_from_the_noon_slice(self):
        config = json.loads(Path(__file__).with_name('past_races_20261226.json').read_text())
        recovery = config['recovery']
        self.assertEqual(recovery['day'],DAY)
        self.assertEqual(recovery['pending'], sorted(set(recovery['pending'])))
        self.assertEqual(len(recovery['pending']),216)
        selected = [config['targets'][i] for i in recovery['pending']]
        self.assertEqual(hashlib.sha256(('\n'.join(selected)+'\n').encode()).hexdigest(),
                         '8a9f5f73403c3a3380bd584e724a6b14c1956365546e66842fd0751f54f03625')

    def test_plan_refuses_unverified_missing_or_duplicate_selections(self):
        original = self.manifest.read_bytes()
        for bad in [-1, 523, 307, False]:
            config = json.loads(original)
            config['recovery']['pending'][-1] = bad
            self.manifest.write_text(json.dumps(config))
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                seo.supplement(NOW,execute=True)
        self.manifest.write_bytes(original)
        with patch.object(seo, 'redirect_matches', return_value=False), self.assertRaises(ValueError):
            seo.supplement(NOW, execute=True)
        with patch.object(seo, 'sitemap', return_value=self.urls[:-2]), self.assertRaises(ValueError):
            seo.supplement(NOW, execute=True)
        with patch.object(seo, 'sitemap', return_value=self.urls+[seo.BASE+PATHS[318]]), self.assertRaises(ValueError):
            seo.supplement(NOW, execute=True)
        seo.access_token.assert_not_called()
        seo.deliver.assert_not_called()

    def test_launch_only_after_quota_reset_and_only_for_the_confirmed_partial_digest(self):
        early = NOW.replace(hour=16, minute=59, second=59)
        for t in [early, NOW+timedelta(days=1)]:
            with self.assertRaises(ValueError):
                seo.supplement(t, execute=True)
        ready, sent, state = [path.read_bytes() for path in (self.ready,self.sent,self.history)]
        self.sent.unlink()
        with self.assertRaises(ValueError):
            seo.supplement(NOW, execute=True)
        self.sent.write_bytes(sent)
        self.history.unlink()
        with self.assertRaises(ValueError):
            seo.supplement(NOW, execute=True)
        self.history.write_bytes(state)
        for name,value in (('index_error','HTTP 403'), ('index.total',830), ('index.unknown',514),
                           ('cohort.unknown',215), ('cohort.current',1), ('cohort.converted',1),
                           ('cohort.started','stale'), ('cohort_error','log error')):
            data = json.loads(ready)
            parts = name.split('.')
            (data if len(parts)==1 else data[parts[0]])[parts[-1]] = value
            self.ready.write_text(json.dumps(data))
            with self.subTest(field=name), self.assertRaises(ValueError):
                seo.supplement(NOW,execute=True)
        self.ready.write_bytes(ready)
        seo.access_token.assert_not_called()
        seo.deliver.assert_not_called()
        self.assertEqual(state, self.history.read_bytes())

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifest = self.root / 'targets.json'
        self.manifest.write_text(json.dumps(dict(started=START.isoformat(), targets=KEYS,
            recovery=dict(day=DAY, pending=list(range(307,523))))))
        self.ready = self.root / (DAY + '.json')
        self.sent = self.root / (DAY + '.sent')
        self.history = self.root / seo.COHORT_STATE
        self.sent.write_text(json.dumps({'delivered': START.replace(hour=12).isoformat()}))
        self.ready.write_text(json.dumps(dict(day=DAY, index_error='HTTP 429 · API 권한 또는 할당량 확인 필요',
            index=dict(indexed=1, excluded=315, unknown=515, total=831),
            cohort=dict(started=START.isoformat(), total=523, visits=1, current=0, converted=0, unknown=216))))
        self.through = START.replace(hour=11,minute=30).isoformat()
        self.history.write_text(json.dumps(dict(first_get={KEYS[1]:START.isoformat()},
                                                through=self.through,first_indexed={})))
        self.urls = [seo.BASE+'/', *URLS[:-1], NEW, URLS[308]]
        for item in (
            patch.object(seo, 'STATE', self.root),
            patch.object(seo, 'COHORT_FILE', self.manifest),
            patch.object(seo, 'race_renames', return_value=[(33,33,PATHS[-1][7:],'경주-남산트레일런')]),
            patch.object(seo, 'redirect_matches', return_value=True),
            patch.object(seo, 'sitemap', return_value=self.urls),
            patch.object(seo, 'access_token', return_value='mock'),
            patch.object(seo, 'deliver'),
            patch.object(seo, 'request_json'),
            patch.object(seo, 'search_summary'),
            patch.object(seo.time, 'sleep'),
        ):
            item.start()
            self.addCleanup(item.stop)

    def test_plan_reconciles_verified_renames_and_only_the_unconfirmed_without_writes(self):
        before = {p:p.read_bytes() for p in self.root.iterdir()}
        output = io.StringIO()
        def logs(data, now, cohort):
            data['logs'] = {'ranges': True}
            cohort.overlap = True
            cohort.visit({'host':'www.endurohub.kr', 'uri':NEW[len(seo.BASE):]},now-timedelta(seconds=1))
        with redirect_stdout(output), patch.object(seo,'collect_logs',side_effect=logs):
            seo.supplement(NOW.replace(hour=12), execute=False)
        self.assertIn('523/523', output.getvalue())
        self.assertIn('aliases 1', output.getvalue())
        self.assertIn('pending 216', output.getvalue())
        self.assertIn('skipped 307', output.getvalue())
        self.assertIn('first GET 2 log_ok True log_gap False', output.getvalue())
        self.assertNotIn('대회-', output.getvalue())
        self.assertNotIn(KEYS[307], output.getvalue())
        seo.access_token.assert_not_called()
        seo.deliver.assert_not_called()
        self.assertEqual(before, {p:p.read_bytes() for p in self.root.iterdir()})

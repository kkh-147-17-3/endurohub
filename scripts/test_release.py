import json
import subprocess
import unittest
import blue_green as bg
from unittest.mock import Mock, patch
from pathlib import Path


class Release(unittest.TestCase):
    def test_stale_snapshot_blocks_cutover(self):
        with self.assertRaises(ValueError):
            bg.check_snapshot(b'<current/>','<stale/>')
        bg.check_snapshot(b'<current/>','<current/>')

    def test_worker_failure_recovers_old_image_and_route(self):
        record = dict(slot='green',sha='a'*40,workers='a'*40,crawler='a'*40)
        with patch.object(bg,'PENDING') as journal, patch.object(bg,'running_id'), \
             patch.object(bg,'verified'), patch.object(bg,'save_history'), \
             patch.object(bg,'stop_pair'), patch.object(bg,'worker_release') as restore:
            journal.read_text.return_value = json.dumps(dict(history=[record],workers_started=True,
                target='blue',celery=True,crawler=False))
            gateway = Mock()
            bg.recover(gateway)
            gateway.reload.assert_called_once_with('green')
            restore.assert_called_once_with(record,True,False)

    def test_legacy_rollback_reuses_original_containers(self):
        with patch.object(bg,'dc',return_value='a'*64) as dc, patch.object(bg,'run') as run, \
             patch.object(bg,'image_id',return_value='legacy-id'), \
             patch.object(bg.subprocess,'check_output',return_value='legacy-id'):
            release = bg.Deployment(Mock(), [dict(slot=s,sha=c*40,workers=c*40,crawler=c*40)
                                    for s,c in [('green','b'),('legacy','a')]], 'b'*40, True)
            release.launch('web','web')
            run.assert_called_once_with('docker','start','a'*64)
            self.assertEqual(release.web_url(), 'http://127.0.0.1:3000')

    def test_workflows_share_lock_and_release(self):
        deploy = Path('.github/workflows/deploy.yml').read_text(encoding='utf-8')
        for part in (
            'group: deploy-master',
            'cancel-in-progress: true',
            'flock -w 900 9',
            'scripts/deploy-release.sh deploy',
        ):
            self.assertIn(part, deploy[:2400])
        self.assertLess(deploy.index('flock -w 900 9'), deploy.index('pending-switch.json'))
        self.assertLess(deploy.index('pending-switch.json'), deploy.index('git merge --ff-only origin/master'))

        rollback = Path('.github/workflows/rollback.yml').read_text(encoding='utf-8')
        for part in (
            'group: deploy-production',
            'cancel-in-progress: false',
            'flock -n 9',
            'scripts/deploy-release.sh rollback',
        ):
            self.assertIn(part, rollback[:2400])

        for body in (deploy, rollback):
            self.assertNotIn('docker compose up', body)
            self.assertNotIn('git reset', body)
        self.assertIn('nohup python3', Path('scripts/deploy-release.sh').read_text(encoding='utf-8'))

    def test_workers_use_release_tags_and_do_not_duplicate_schedulers(self):
        import os
        tag = 'a' * 40
        cfg = json.loads(subprocess.check_output([
            'docker','compose','--env-file','.env.example','--profile','*','config','--format','json'
        ], env={**os.environ,'WORKER_SHA':tag, 'CRAWLER_SHA':tag}))['services']
        self.assertEqual([s for s in cfg if 'beat' in s], ['celery-beat'])
        for name in ('celery-worker','celery-beat'):
            self.assertEqual(cfg[name].get('image'), 'endurohub-api:'+tag)
        self.assertEqual(cfg['crawler-worker'].get('image'), 'endurohub-crawler:'+tag)

    def test_release_marker_does_not_change_the_image_on_a_docs_push(self):
        with patch.object(bg, 'HISTORY') as history, patch.object(bg, 'MARKER') as marker, patch.object(bg,'atomic') as save:
            bg.save_history([dict(slot='green', sha='a'*40, baseline='b'*40)])
            save.assert_called_with(marker, 'b'*40+'\n')
    def test_recovery_after_interruption(self):
        record = dict(slot='blue', sha='a'*40)
        with patch.object(bg, 'PENDING') as journal, patch.object(bg, 'running_id'), \
             patch.object(bg, 'running_slot', side_effect=OSError('broken gateway')), \
             patch.object(bg, 'verified'), patch.object(bg, 'save_history') as save, \
             patch.object(bg, 'stop_pair') as stop:
            journal.read_text.return_value = json.dumps(dict(history=[record], workers_started=False, target='green'))
            gateway = Mock()
            bg.recover(gateway)
            gateway.reload.assert_called_once_with('blue')
            save.assert_called_once_with([record])
            stop.assert_called_once_with('green')
            journal.unlink.assert_called_once()

    def test_retire_after_commit_only(self):
        host = Mock()
        host.active, host.target = 'green', 'blue'
        host.gateway.switch.side_effect = lambda slot, verify, rollback: verify()
        bg.rollout(host)
        self.assertEqual([call[0] for call in host.mock_calls],
                         ['build', 'prepare', 'journal', 'gateway.switch', 'verify', 'commit', 'retire'])
        host.reset_mock()
        host.verify.side_effect = RuntimeError('failed observation')
        with self.assertRaisesRegex(RuntimeError, 'failed observation'):
            bg.rollout(host)
        host.recover.assert_called_once()
        host.commit.assert_not_called()
        host.retire.assert_not_called()

    def test_no_switch_on_failed_build_or_readiness(self):
        for stage in ('build', 'prepare'):
            host = Mock()
            setattr(host, stage, Mock(side_effect=RuntimeError(stage)))
            with self.assertRaisesRegex(RuntimeError, stage):
                bg.rollout(host)
            host.gateway.switch.assert_not_called()
            host.commit.assert_not_called()
            host.retire.assert_not_called()

    def test_migration(self):
        # These are the operation names returned by Django's migration planner.
        import migration_gate
        from types import SimpleNamespace
        field = SimpleNamespace(null=True, unique=False, db_index=False, is_relation=False,
                                has_default=lambda:False, has_db_default=lambda:False)
        column = type("AddField", (), {"field":field})()
        self.assertTrue(migration_gate.compatible(column))
        field.null = False
        self.assertFalse(migration_gate.compatible(column))
        for name in ('RemoveField','DeleteModel','RenameField','RunSQL','RunPython','AlterField'):
            self.assertFalse(migration_gate.compatible(type(name, (), {})()))

    def test_only_the_reviewed_cancellation_expansion_is_compatible(self):
        import migration_gate
        from types import SimpleNamespace

        # The release checks run without Django on the deployment host.
        name = '0030_allow_cancelled_race_status'
        path = Path('api/races/migrations') / (name + '.py')
        function = SimpleNamespace(__module__='races.migrations.' + name, __name__='allow_cancelled',
                                   __code__=SimpleNamespace(co_filename=str(path)))
        operation = type('RunPython', (), {'code': function})()
        self.assertTrue(migration_gate.compatible(operation))
        with patch.object(Path, 'read_text', return_value='changed migration'):
            self.assertFalse(migration_gate.compatible(operation))
        function.__name__ = 'different_operation'
        self.assertFalse(migration_gate.compatible(operation))
        function.__name__ = 'allow_cancelled'
        function.__module__ = 'other.migrations.' + name
        self.assertFalse(migration_gate.compatible(operation))

    def test_existing_automation(self):
        for path in [*Path('.github/workflows').glob('*.yml'), *Path('scripts').glob('*.sh')]:
            text = path.read_text(encoding='utf-8')
            if path.name != 'deploy.yml':
                self.assertNotRegex(text, r'\bapi (?:python|mkdir)\b|\bcompose (?:ps -q api|cp "?api:)', path.name)
        self.assertEqual(bg.service('api', 'legacy'), 'api')
        self.assertEqual(bg.service('api', 'green'), 'api-green')
        with self.assertRaises(ValueError):
            bg.service('api', 'unknown')
    def test_response(self):
        for path, body in [('/', b'<html>error</html>'), ('/api/v1/races/', b'{}'),
                           ('/sitemap.xml', b'<html/>'), ('/robots.txt', b'Disallow: /')]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                bg.validate(path, body)
        bg.validate('/api/v1/races/', b'{"count":1,"results":[{"slug":"a"}]}')

    @patch('blue_green.time.sleep')
    def test_prepare(self, sleep):
        probe = Mock(side_effect=[True, True, ValueError('bad sitemap'), True, True, True])
        bg.wait_ready(probe, 180)
        self.assertEqual(probe.call_count, 6)
        with self.assertRaises(TimeoutError):
            bg.wait_ready(Mock(side_effect=OSError('API offline')), 0)

    def test_pairs(self):
        cfg = json.loads(subprocess.check_output([
            'docker','compose','--env-file','.env.example','--profile','*','config','--format','json'
        ]))['services']
        self.assertFalse(cfg['nginx'].get('depends_on'))
        self.assertEqual(cfg['crawler-worker']['environment']['CRAWLER_API_BASE'], 'http://nginx:8080')
        for slot in ('green', 'blue'):
            api, web = cfg['api-'+slot], cfg['web-'+slot]
            self.assertEqual(web['environment']['API_URL_INTERNAL'], f'http://api-{slot}:8000')
            self.assertIn('api-'+slot, api['environment']['DJANGO_ALLOWED_HOSTS'].split(','))
            self.assertEqual(api['environment']['PAST_RACE_NOINDEX_ENABLED'], 'false')
            self.assertEqual(web['environment']['SITEMAP_SNAPSHOT_DIR'], '/app/sitemap/'+slot)
            self.assertIn('mkdir -p', ' '.join(web.get('command') or []))
            self.assertIn('exec node --import ./otel.mjs build', ' '.join(web['command']))
            for service in (api,web):
                self.assertEqual(service['ports'][0]['host_ip'], '127.0.0.1')
                self.assertFalse(service.get('depends_on'))


if __name__ == '__main__':
    unittest.main()

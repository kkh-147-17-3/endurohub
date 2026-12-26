"""Run the production wrapper with fake commands, files and release markers only."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch


WRAPPER = Path(__file__).with_name("enrich-existing.sh").read_text(encoding="utf-8")
REVISION = "a" * 40
PARENT = "b" * 40
SAMPLE_DONE = "2026-12-26T12:16:37Z"


def invoke(subject, completed=True, parent=PARENT, collection=None, scope="sample"):
    bash = shutil.which("bash")
    if os.name == "nt":
        bash = str(Path(shutil.which("git")).resolve().parents[1] / "bin" / "bash.exe")
    stubs = """
git() {
    case "$*" in
        'rev-parse HEAD') echo "$TEST_REVISION" ;;
        'rev-parse HEAD^') echo "$TEST_PARENT" ;;
        'log -1 --format=%s') echo "$TEST_SUBJECT" ;;
        'log -1 --format=%H --fixed-strings --grep=[enrich-existing-20261224] HEAD^') echo "$TEST_COLLECTION" ;;
        *) return 1 ;;
    esac
}
docker() {
    case "$*" in
        *"COMPLETED_IDS=1"*) echo "794 812" ;;
        *"WAIT_FOR_DAILY=1"*) echo "597 794 812" ;;
        *) printf 'DOCKER'; printf '\\t%s' "$@"; printf '\\n' ;;
    esac
}
curl() { :; }
"""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        scripts = root / "scripts"
        scripts.mkdir()
        (scripts / "active-service.sh").write_text("ACTIVE_API=fake-api\n")
        for name in ("deploy-db-backup.sh", "report-enrichment.py", "check-roadrun-refresh.py"):
            (scripts / name).touch()
        (scripts / "curation").mkdir()
        (scripts / "curation" / "check_finished_notice.py").touch()
        state = root / ".deploy-backups"
        state.mkdir()
        (state / "last-successful-commit").write_text(REVISION)
        collection = collection or parent
        (state / f"enrichment-{collection}-sample").write_text(SAMPLE_DONE)
        if scope == "remaining":
            (state / f"enrichment-{REVISION}-sample").write_text(SAMPLE_DONE)
        if completed:
            (state / f"enrichment-{collection}-remaining").touch()
        (root / "test-wrapper.sh").write_bytes((stubs + WRAPPER).encode())
        result = subprocess.run(
            [bash, "--noprofile", "--norc", "test-wrapper.sh", REVISION, scope],
            cwd=tmp, capture_output=True, text=True, timeout=20,
            env={**os.environ, "TEST_PARENT": parent, "TEST_COLLECTION": collection,
                 "TEST_SUBJECT": subject, "TEST_REVISION": REVISION},
        )
        calls = [line.split("\t") for line in result.stdout.splitlines() if line.startswith("DOCKER")]
        return result, calls


class Retry(unittest.TestCase):
    subject = "[recheck-enrichment-sample] [identity-dialog-20261226]"

    def test_fee_pass_checks_the_worker_and_reuses_only_the_post_repair_receipts(self):
        for scope in ("sample", "remaining"):
            result, calls = invoke("[enrich-existing-20261224] [fee-audit-20261227]", scope=scope)
            self.assertEqual(result.returncode, 0, result.stderr)
            worker, = [row for row in calls if "crawler-worker" in row]
            self.assertIn("COMPLETED=794 812", worker)
            self.assertIn("RETRY=", worker)
            road, = [row for row in calls if "fake-api" in row and "SCOPE=" + scope in row]
            self.assertIn("SINCE=" + SAMPLE_DONE, road)
            if scope == "remaining":
                self.assertIn("COHORT=794 812", road)
                self.assertTrue(any("COHORT=794 812" in row and "FEE_REVIEWS=2501 2502" in row
                                    and "SINCE=" + SAMPLE_DONE in row
                                    and "SCOPE=remaining" not in row for row in calls))

    def test_worker_runs_only_the_missing_receipts_in_each_scope(self):
        program = WRAPPER.split(' -e COMPLETED="$completed" crawler-worker python -u - <<\'PY\'\n')[1]
        program = program.split('\nPY\n')[0]
        crawler = SimpleNamespace(config=MagicMock(), enrich=MagicMock())
        crawler.enrich.fetch_targets.return_value = [{'id': k} for k in [597, 714, 794, 812, 815]]
        crawler.enrich.run_targets.return_value = {'total': 1, 'errors': 0}
        with patch.dict(sys.modules, {'crawler': crawler}), redirect_stdout(StringIO()):
            for scope, expected in [('sample', 714), ('remaining', 815)]:
                env = dict(SCOPE=scope, RETRY='', COHORT='794 812', COMPLETED='597 794 812')
                with patch.dict(os.environ, env), patch('logging.basicConfig'):
                    exec(program, {})
                crawler.enrich.run_targets.assert_called_once_with([{'id': expected}], dry_run=False)
                crawler.enrich.run_targets.reset_mock()
            with patch.dict(os.environ, {**env, 'COMPLETED': '794 812 815'}), patch('logging.basicConfig'):
                exec(program, {})
            crawler.enrich.run_targets.assert_not_called()

    def test_worker_must_confirm_it_is_idle_before_collecting_gaps(self):
        program = WRAPPER.split("WAIT_FOR_DAILY=1 crawler-worker python -u - <<'PY'\n")[1].split('\nPY\n')[0]
        app, enrich = MagicMock(), MagicMock()
        inspector = app.control.inspect.return_value
        empty = {'celery@worker': []}
        busy = {'celery@worker': [{'name': 'crawler.enrich'}]}
        inspector.reserved.side_effect = [busy, empty, empty, empty]
        inspector.active.side_effect = [empty, busy, empty, None]
        enrich.fetch_targets.return_value = [{'id': 794}, {'id': 812}]
        modules = {'crawler': SimpleNamespace(enrich=enrich), 'crawler.celery_app': SimpleNamespace(app=app)}
        with patch.dict(sys.modules, modules), patch('socket.gethostname', return_value='worker'), \
                patch('time.sleep') as sleep, redirect_stdout(StringIO()) as output:
            exec(program, {})
            self.assertEqual(output.getvalue().strip(), '794 812')
            self.assertEqual(sleep.call_count, 2)
            with self.assertRaisesRegex(RuntimeError, 'did not confirm'):
                exec(program, {})
        enrich.fetch_targets.assert_called_once_with(1000)

    def test_browser_rollout_keeps_normal_batches_and_a_separate_read_only_check(self):
        subject = "[enrich-existing-20261224] [verify-browser]"
        for scope in ("sample", "remaining"):
            result, calls = invoke(subject, scope=scope)
            self.assertEqual(result.returncode, 0, result.stderr)
            workers = [row for row in calls if "crawler-worker" in row]
            normal = [row for row in workers if "SCOPE=" + scope in row]
            self.assertEqual(len(normal), 1)
            self.assertIn("RETRY=", normal[0])
            if scope == "remaining":
                self.assertIn("COHORT=716 804 624", normal[0])
                checks = [row for row in workers if "624" in row]
                self.assertEqual(len(checks), 1)
                self.assertEqual(checks[0][-1], "2026-코리아-시즌-레이스")
                self.assertTrue(any("COHORT=716 804 624" in row and "fake-api" in row
                                    and "SCOPE=remaining" not in row for row in calls))
            else:
                self.assertEqual(workers, normal)

    def test_limit_organizer_retry_and_recheck_the_original_cohort_read_only(self):
        result, calls = invoke(self.subject)
        self.assertEqual(result.returncode, 0, result.stderr)
        workers = [args for args in calls if "crawler-worker" in args]
        self.assertEqual(len(workers), 1)
        self.assertIn("RETRY=712", workers[0])
        self.assertIn("COHORT=712", workers[0])
        # Check against an already confirmed reference race in the Roadrun pass only.
        road = [args for args in calls if "fake-api" in args and "SCOPE=sample" in args]
        self.assertEqual(len(road), 1)
        self.assertIn("RETRY=712 597", road[0])
        self.assertIn("COHORT=712 597", road[0])
        reports = [args for args in calls if f"SINCE={SAMPLE_DONE}" in args]
        self.assertEqual(len(reports), 1)
        cohort = next(arg for arg in reports[0] if arg.startswith("COHORT="))
        self.assertEqual(len(set(cohort.split("=", 1)[1].split())), 61)
        self.assertIn("fake-api", reports[0])

    def test_never_overlap_an_incomplete_full_pass(self):
        result, calls = invoke(self.subject, completed=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any("crawler-worker" in args for args in calls))

    def test_recover_only_the_failed_report_before_one_targeted_retry(self):
        # A release of a different service may sit between the collection and its report.
        result, calls = invoke(self.subject, completed=False, collection="cae9db52d024877c3f9d4bf2de154189820bfaf2")
        self.assertEqual(result.returncode, 0, result.stderr)
        recovered = [args for args in calls if "REQUIRE_FRESH=1" in args]
        self.assertEqual(len(recovered), 1)
        self.assertIn(f"SINCE={SAMPLE_DONE}", recovered[0])
        self.assertIn("fake-api", recovered[0])
        group = next(arg[7:] for arg in recovered[0] if arg.startswith("COHORT="))
        self.assertEqual(len(set(group.split())), 99)
        workers = [args for args in calls if "crawler-worker" in args]
        self.assertEqual(len(workers), 1)
        self.assertIn("RETRY=712", workers[0])
        self.assertLess(calls.index(recovered[0]), calls.index(workers[0]))


if __name__ == "__main__":
    unittest.main()

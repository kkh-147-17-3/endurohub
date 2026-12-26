"""Run the production wrapper with fake commands, files and release markers only."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


WRAPPER = Path(__file__).with_name("enrich-existing.sh").read_text(encoding="utf-8")
REVISION = "a" * 40
PARENT = "b" * 40
SAMPLE_DONE = "2026-12-26T12:16:37Z"


def invoke(subject, completed=True, parent=PARENT, collection=None):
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
docker() { printf 'DOCKER'; printf '\\t%s' "$@"; printf '\\n'; }
curl() { :; }
"""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        scripts = root / "scripts"
        scripts.mkdir()
        (scripts / "active-service.sh").write_text("ACTIVE_API=fake-api\n")
        for name in ("deploy-db-backup.sh", "report-enrichment.py", "check-roadrun-refresh.py"):
            (scripts / name).touch()
        state = root / ".deploy-backups"
        state.mkdir()
        (state / "last-successful-commit").write_text(REVISION)
        collection = collection or parent
        (state / f"enrichment-{collection}-sample").write_text(SAMPLE_DONE)
        if completed:
            (state / f"enrichment-{collection}-remaining").touch()
        (root / "test-wrapper.sh").write_bytes((stubs + WRAPPER).encode())
        result = subprocess.run(
            [bash, "--noprofile", "--norc", "test-wrapper.sh", REVISION, "sample"],
            cwd=tmp, capture_output=True, text=True, timeout=20,
            env={**os.environ, "TEST_PARENT": parent, "TEST_COLLECTION": collection,
                 "TEST_SUBJECT": subject, "TEST_REVISION": REVISION},
        )
        calls = [line.split("\t") for line in result.stdout.splitlines() if line.startswith("DOCKER")]
        return result, calls


class Retry(unittest.TestCase):
    subject = "[recheck-enrichment-sample] [identity-dialog-20261226]"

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

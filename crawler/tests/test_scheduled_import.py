import os
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from crawler.celery_app import official_preview_task, queue_review_report


class ScheduledImportTests(unittest.TestCase):
    @patch("crawler.celery_app.queue_review_report")
    @patch("crawler.official_preview.run")
    def test_metrics_for_empty_and_failed_sources(self, run, queue):
        run.return_value = {
            "status": "partial", "counts": {}, "review": [],
            "issues": [{"discipline": "cycling", "message": "private"}],
            "discovery": {"swimming": {"found": 15, "in_period": 0}, "cycling": {"found": 2, "in_period": 2}},
            "discipline_counts": {"cycling": {"new": 1, "review": 1}, "swimming": {}},
        }
        with TemporaryDirectory() as directory, patch.dict(os.environ, OFFICIAL_RACE_REPORT_DIR=directory):
            with self.assertLogs("crawler.celery_app", "INFO") as logs:
                official_preview_task.run()
        summary = " ".join(logs.output)
        self.assertIn("sport=swimming found=15 active=0 new=0 changes=0 review=0 errors=0", summary)
        self.assertIn("sport=cycling found=2 active=2 new=1 changes=0 review=1 errors=1", summary)
        self.assertNotIn("private", summary)

    @patch("crawler.celery_app.queue_review_report")
    @patch("crawler.official_preview.run")
    def test_saturated_account_warns_until_previous_check_is_covered(self, run, queue):
        with TemporaryDirectory() as directory, patch.dict(os.environ, OFFICIAL_RACE_REPORT_DIR=directory,
                                                           OFFICIAL_RACE_INSTAGRAM_POSTS="5"):
            for day, oldest, expected in [(5, 1, 1), (6, 4, 0), (12, 8, 1)]:
                run.return_value = {
                    "status": "ok", "counts": {}, "review": [], "issues": [],
                    "checked_at": f"2026-12-{day:02}T12:00:00+09:00",
                    "instagram_accounts": [{"username": "race", "posts": 5,
                                            "oldest": f"2026-12-{oldest:02}T12:00:00+09:00"},
                                           {"username": "quiet", "posts": 3}],
                }
                official_preview_task.run()
                warnings = queue.call_args.args[0]["issues"]
                self.assertEqual([w["username"] for w in warnings], ["race"] * expected)

    @patch("crawler.celery_app.queue_review_report")
    @patch("crawler.official_preview.run")
    def test_scheduled_post_budget(self, run, queue):
        run.return_value = {"status": "ok", "counts": {}, "review": [], "issues": []}
        with TemporaryDirectory() as directory, patch.dict(os.environ, OFFICIAL_RACE_REPORT_DIR=directory):
            os.environ.pop("OFFICIAL_RACE_INSTAGRAM_POSTS", None)
            official_preview_task.run()
            self.assertEqual(run.call_args.kwargs["instagram_posts"], 5)
            os.environ["OFFICIAL_RACE_INSTAGRAM_POSTS"] = "0"
            official_preview_task.run()
            self.assertEqual(run.call_args.kwargs["instagram_posts"], 0)

    @patch("crawler.celery_app.app.send_task")
    @patch("crawler.official_preview.run")
    def test_only_scheduled_successful_previews_dispatch_the_import_job(self, run, send):
        report = {
            "source": "official_organizers", "db_write": False, "status": "partial", "checked_at": "today",
            "new": [{"approval_id": "one"}], "counts": {}, "review": [], "issues": [{"message": "partial"}],
            "to": "discard", "excluded": [{"title": "skip"}],
        }
        run.return_value = report
        with TemporaryDirectory() as directory, patch.dict(os.environ, OFFICIAL_RACE_REPORT_DIR=directory):
            official_preview_task.run()
        self.assertEqual(send.call_args.args[0], "races.tasks.process_official_races")
        payload = send.call_args.kwargs["args"][0]
        self.assertIs(payload["db_write"], False)
        self.assertEqual(payload["new"], report["new"])
        self.assertEqual(payload["changes"], [])
        self.assertNotIn("to", payload)
        self.assertNotIn("excluded", payload)
        for options, scheduled in [({}, False), ({"source": "instagram_business_discovery"}, True),
                                   ({"status": "failed"}, True), ({"db_write": True}, True)]:
            queue_review_report({**report, **options}, scheduled=scheduled)
            self.assertEqual(send.call_args.args[0], "races.tasks.notify_race_review")

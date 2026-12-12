import os
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from crawler.celery_app import official_preview_task, queue_review_report


class ScheduledImportTests(unittest.TestCase):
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

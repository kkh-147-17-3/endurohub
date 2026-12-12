import unittest
from unittest.mock import MagicMock, patch

from crawler import race_crawler as crawler
from crawler.models import RecipeBuildFailed, SiteConfig


class StagedReviewTests(unittest.TestCase):
    def setUp(self):
        self.site = SiteConfig(id=7, base_url="https://race.example/",
                               sample_url="https://race.example/sample", list_url="https://race.example/list")
        self.row = {"name": "시민 마라톤", "date": "2027-02-21", "location": "서울", "fee": "3만 원",
                    "reg_open": "2027-01-03", "reg_close": "2027-02-01", "register_url": "https://race.example/7"}
        self.load = self.enterContext(patch.object(crawler, "load_recipe"))
        self.build = self.enterContext(patch.object(crawler, "build_recipe"))
        self.enterContext(patch.object(crawler, "save_recipe"))
        self.execute = self.enterContext(patch.object(crawler, "execute_recipe"))
        self.stage = self.enterContext(patch.object(crawler, "stage_for_review"))
        self.queue = self.enterContext(patch("crawler.celery_app.queue_review_report"))

    def test_queues_only_staged_rows_after_successful_recovery(self):
        rows = [{**self.row, "unrequested": "not included"}]
        self.execute.side_effect = [[], rows]
        calls = MagicMock()
        calls.attach_mock(self.stage, "stage")
        calls.attach_mock(self.queue, "queue")
        with self.assertLogs(crawler.logger, "WARNING"):
            crawler.scrape_site(self.site)
        self.stage.assert_called_once_with(7, rows)
        self.queue.assert_called_once()
        self.assertEqual([c[0] for c in calls.mock_calls], ["stage", "queue"])
        report = self.queue.call_args.args[0]
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["review"], [{
            "title": "시민 마라톤", "event_date": "2027-02-21", "location": "서울",
            "source_url": self.site.list_url, "registration_url": "https://race.example/7",
            "registration_start": "2027-01-03", "registration_end": "2027-02-01", "reason": "참가비  3만 원",
        }])
        self.assertIn("staged/7.jsonl", report["notice"])

    def test_failed_validation_after_recovery_queues_issues_even_without_rows(self):
        self.execute.return_value = []
        with self.assertLogs(crawler.logger, "ERROR"):
            crawler.scrape_site(self.site)
        self.queue.assert_called_once()
        report = self.queue.call_args.args[0]
        self.assertEqual(report["review"], [])
        self.assertIn("0건", report["issues"][0]["message"])

    def test_recipe_failure_requests_review_without_leaking_error_or_hiding_failure(self):
        self.load.return_value = None
        self.build.side_effect = RecipeBuildFailed("private raw exception")
        with self.assertRaises(RecipeBuildFailed):
            crawler.scrape_site(self.site)
        self.stage.assert_not_called()
        self.queue.assert_called_once()
        report = self.queue.call_args.args[0]
        self.assertTrue(report["issues"])
        self.assertNotIn("private raw exception", str(report))

    def test_unsaved_rows_are_not_announced(self):
        self.execute.return_value = [self.row]
        self.stage.side_effect = OSError("disk full")
        with self.assertRaises(OSError):
            crawler.scrape_site(self.site)
        self.queue.assert_not_called()

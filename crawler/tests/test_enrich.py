from contextlib import nullcontext
import unittest
from unittest.mock import MagicMock, patch

from crawler import enrich
from crawler.models import DistanceFee, EnrichExtraction


class EnrichDryRunTests(unittest.TestCase):
    @patch.dict("os.environ", OPENAI_API_KEY="old", clear=True)
    @patch.object(enrich.config, "ADMIN_SECRET", "test-secret")
    @patch.object(enrich, "fetch_targets", return_value=[])
    @patch.object(enrich, "sync_playwright")
    def test_missing_shared_key_stops_before_fetching_targets(self, browser, fetch):
        with self.assertRaisesRegex(RuntimeError, "LLM_API_KEY"):
            enrich.run()
        fetch.assert_not_called()
        browser.assert_not_called()

    @patch.dict("os.environ", LLM_API_KEY="shared", LLM_PROVIDER="openai")
    def test_dry_run_uses_both_extractors_without_saving_fields_or_images(self) -> None:
        race = {
            "slug": "example-race",
            "title": "테스트 마라톤",
            "sportLabel": "런닝",
            "raceDate": "2027-01-03",
            "officialUrl": "https://race.example/",
            "missing": ["distances", "giveaways", "course_images"],
        }
        playwright = MagicMock()
        browser = playwright.chromium.launch.return_value
        context = browser.new_context.return_value
        page = context.new_page.return_value
        poster = MagicMock()
        poster.screenshot.return_value = b"test-poster"
        text = "종목 10km " + "대회 안내 " * 40
        extraction = EnrichExtraction(distances=[DistanceFee(name="10km", fee=20000)])

        with (
            patch.object(enrich.config, "ADMIN_SECRET", "test-secret"),
            patch.object(enrich, "fetch_targets", return_value=[race]) as fetch_targets,
            patch.object(enrich, "sync_playwright", return_value=nullcontext(playwright)),
            patch.object(enrich, "_goto"),
            patch.object(enrich, "_page_text", return_value=text),
            patch.object(enrich, "_pick_image_el", return_value=poster) as pick_image,
            patch.object(enrich, "extract_text", return_value=extraction) as extract_text,
            patch.object(enrich, "extract_poster", return_value="완주메달") as extract_poster,
            patch.object(enrich, "_course_image_urls", return_value=["https://race.example/course.png"]),
            patch.object(enrich, "_download_image", return_value=("course.png", b"test-map", "image/png")),
            patch.object(enrich, "_patch") as save_fields,
            patch.object(enrich, "_upload_course_images") as save_images,
            self.assertLogs(enrich.logger.name, level="INFO") as logs,
        ):
            summary = enrich.run(limit=1, dry_run=True)

        fetch_targets.assert_called_once_with(1)
        extract_text.assert_called_once()
        self.assertIn("종목 10km", extract_text.call_args.args[1])
        extract_poster.assert_called_once()
        self.assertEqual(extract_poster.call_args.args[0], b"test-poster")
        pick_image.assert_called_once_with(page, "img")
        save_fields.assert_not_called()
        save_images.assert_not_called()
        poster.screenshot.assert_called_once()
        context.close.assert_called_once()
        browser.close.assert_called_once()
        self.assertEqual(summary, {"total": 1, "filled": 1, "unfilled": 0, "errors": 0})
        report = "\n".join(logs.output)
        for value in ("10km", "20000", "완주메달", "course_images(1)"):
            self.assertIn(value, report)

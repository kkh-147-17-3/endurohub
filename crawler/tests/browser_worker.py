"""Run explicitly in the Linux worker image with --network none and mounted local fixtures."""
from contextlib import contextmanager
import os
import unittest
from urllib.parse import urldefrag

from crawler import organizer_browser
from crawler.tests.browser_replay import BrowserReplay, CASES, verify_capture
from crawler.tests.identity_replay import replay_browser


class WorkerReplay(BrowserReplay):
    def serve_route(self, route):
        request = route.request
        status, headers, body = self.response(urldefrag(request.url).url, request.resource_type.title())
        route.fulfill(status=status, headers=headers, body=body)

    @contextmanager
    def ordinary_page(self, original):
        self.retries += 1
        self.documents = self.ordinary
        with organizer_browser.ordinary_page(original) as page:
            browser = page.context.browser
            assert browser != original.context.browser and not page.context.cookies()
            page.context.set_offline(True)
            # This context already has Playwright routes. A second CDP interceptor
            # would serve the DOM without emitting the worker's image response events.
            page.route("**/*", self.serve_route)
            yield page
        assert not browser.is_connected()


class WorkerTest(unittest.TestCase):
    def test_real_browser_retry_with_local_responses(self):
        display = os.environ.get("DISPLAY")
        with replay_browser("resources-browser.zip") as bundle:
            for number, row in CASES.items():
                with self.subTest(number=number):
                    session = WorkerReplay(*bundle)
                    payload, files = session.crawl(number, fields=row["missing"])
                    verify_capture(session, number, payload, files)
                    self.assertEqual(os.environ.get("DISPLAY"), display)

import io
import ipaddress
import json
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from urllib.parse import quote

from google_crawl_summary import KST, TARGETS, summarize


class SummaryTest(unittest.TestCase):
    def test_sitemap_incidents_can_be_compared_to_rollouts_without_exposing_clients(self):
        now = datetime(2026, 12, 26, 11, tzinfo=KST)
        sample = dict(method='GET', time='2026-12-26T10:26:31+09:00',
                      user_agent='normal', uri='/sitemap.xml?private', status=500)
        lines = [json.dumps({**sample, **changes}) for changes in (
            {}, {'status': 200, 'sitemap_source': 'snapshot'},
            {'uri': '/races/private'}, {'status': 200},
            {'time': '2026-12-18T10:26:31+09:00'},
        )]
        buf = io.StringIO()
        with redirect_stdout(buf):
            summarize(lines, now, ())
        self.assertEqual(buf.getvalue().splitlines()[1:], [
            'SITEMAP_KST 2026-12-26T10:26:31 200 snapshot 1',
            'SITEMAP_KST 2026-12-26T10:26:31 500 error 1',
        ])

    def test_fixed_labels_and_last_get_only(self):
        now = datetime(2026, 12, 17, 18, tzinfo=KST)
        path = quote(next(key for key, name in TARGETS.items() if name == 'muju'))
        sample = dict(method='GET', time=now.isoformat(), user_agent='Googlebot/2.1', uri=path,
                      status=200, x_forwarded_for='192.0.2.1')
        lines = [b'incomplete', b'{}', b'[]']
        for change in ({}, {'method': 'HEAD'}, {'user_agent': 'normal'}, {'uri': path + '?private'},
                       {'user_agent': 'Google-InspectionTool/1.0'}, {'time': '2026-12-01T09:00:00+00:00'},
                       {'uri': '/_app/immutable/old.js', 'status': 404, 'referer': 'https://example.org' + path + '?private'},
                       {'x_forwarded_for': '192.0.2.1, 203.0.113.1'}, {'uri': '/private'}):
            lines.append(json.dumps({**sample, **change}).encode())
        buf = io.StringIO()
        with redirect_stdout(buf):
            summarize(lines, now, (ipaddress.ip_network('192.0.2.0/24'),))
        report = buf.getvalue()
        for agent in ('inspection-ua', 'bot-ua-only', 'bot-in-range'):
            self.assertIn('TARGET ' + agent + ' muju 200 1 ', report)
        self.assertIn('TOTAL bot-in-range immutable 404 1', report)
        self.assertIn('FAILURE bot-in-range 2026-12-17T18:00 404 muju script 1', report)
        for value in ('private', '192.0.2', '203.0.113', 'old.js', path):
            self.assertNotIn(value, report)

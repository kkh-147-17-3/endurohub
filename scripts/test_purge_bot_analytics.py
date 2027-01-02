"""Deletion candidates may only come from log lines that carry the real client address."""
from pathlib import Path
import re
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import purge_bot_analytics as purge

ROOT = Path(__file__).resolve().parent.parent
COMBINED = '172.18.0.9 - - [01/Jan/2027:09:00:00 +0900] "GET /races/a HTTP/1.1" 200 512 "{referer}" "{ua}"'
GOOGLEBOT = 'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)'
CHROME = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140.0 Safari/537.36'


def collect(*lines):
    with patch.object(purge.subprocess, 'run', return_value=SimpleNamespace(stdout='\n'.join(lines), stderr='')):
        return purge.collect_bot_ips('nginx')


class PurgeBotAnalytics(unittest.TestCase):
    def test_bot_pattern_is_the_one_used_by_the_api(self):
        source = (ROOT / 'api/core/utils.py').read_text(encoding='utf-8')
        body = re.search(r'_BOT_UA_RE = re\.compile\((.*?)re\.IGNORECASE', source, re.S)[1]
        self.assertEqual(purge.BOT_UA_RE.pattern, ''.join(re.findall(r"r'([^']*)'", body)))

    def test_only_addresses_seen_exclusively_with_bot_agents_are_selected(self):
        line = COMBINED + ' "{xff}"'
        found = collect(
            line.format(referer='-', ua=GOOGLEBOT, xff='66.249.66.1, 172.18.0.1'),
            line.format(referer='-', ua=GOOGLEBOT, xff='203.0.113.7'),
            line.format(referer='-', ua=CHROME, xff='203.0.113.7'),
            line.format(referer='https://robot.example/', ua=CHROME, xff='203.0.113.8'),
        )
        self.assertEqual(found, ({'66.249.66.1'}, 1, 1))

    def test_combined_lines_never_turn_an_agent_into_a_client_address(self):
        # A referer containing "bot" used to be read as the agent, and the agent as the address.
        with self.assertRaisesRegex(SystemExit, 'X-Forwarded-For'):
            collect(COMBINED.format(referer='https://robot.example/', ua='203.0.113.8'),
                    COMBINED.format(referer='-', ua=GOOGLEBOT))


if __name__ == '__main__':
    unittest.main()

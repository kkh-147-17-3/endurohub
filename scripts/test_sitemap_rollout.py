"""Exercise the production nginx location against a disposable failing web service."""
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class SitemapRollout(unittest.TestCase):
    def compose(self, *args):
        return subprocess.check_output(
            ['docker', 'compose', '-p', self.project, *args], cwd=self.root, text=True
        ).strip()

    def setUp(self):
        self.project = 'sitemap' + uuid.uuid4().hex[:12]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        conf = Path(__file__).resolve().parents[1] / 'nginx/conf.d/default.conf'
        (self.root / 'default.conf').write_bytes(conf.read_bytes())
        (self.root / 'snapshot').mkdir()
        (self.root / 'web.conf').write_text(
            'server { listen 3000; location / { return 500 "unavailable"; } }'
        )
        (self.root / 'compose.yml').write_text("""
services:
  web:
    image: nginx:alpine
    volumes:
      - ./web.conf:/etc/nginx/conf.d/default.conf:ro
  nginx:
    image: nginx:alpine
    ports:
      - "127.0.0.1::80"
    volumes:
      - ./default.conf:/etc/nginx/conf.d/default.conf:ro
      - ./snapshot:/var/www/sitemap:ro
""")
        self.addCleanup(self.compose, 'down')
        self.compose('up', '-d')
        self.compose('exec', '-T', 'nginx', 'nginx', '-t')
        self.base = 'http://' + self.compose('port', 'nginx', '80')

    def get(self, path):
        try:
            return urlopen(Request(self.base + path, headers={'User-Agent': 'EnduroHub rollout check'}), timeout=12)
        except HTTPError as error:
            return error

    def test_api_error_returns_last_good_xml_only_for_sitemap(self):
        xml = b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://www.endurohub.kr/</loc></url></urlset>'
        (self.root / 'snapshot/sitemap.xml').write_bytes(xml)
        with self.get('/sitemap.xml') as result:
            self.assertEqual(result.status, 200)
            self.assertEqual(result.headers.get_content_type(), 'application/xml')
            self.assertEqual(result.read(), xml)
        with self.get('/races') as result:
            self.assertEqual(result.status, 500)

        self.compose('stop', 'web')
        with self.get('/sitemap.xml') as result:
            self.assertEqual(result.status, 200)
            self.assertEqual(result.headers['X-Sitemap-Source'], 'snapshot')
            self.assertEqual(result.headers['Cache-Control'], 'no-store')
            self.assertEqual(result.read(), xml)
        (self.root / 'snapshot/sitemap.xml').unlink()
        with self.get('/sitemap.xml') as result:
            self.assertEqual(result.status, 503)


if __name__ == '__main__':
    unittest.main()

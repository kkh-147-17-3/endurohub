"""Test the Compose proxy, or set ENDUROHUB_TEST_HELM=helm to test the production chart."""
import os
import shutil
import subprocess
import tempfile
import unittest
import uuid
from http.client import HTTPConnection
from pathlib import Path


def write_proxy_config(directory):
    repo = Path(__file__).resolve().parents[1]
    directory.mkdir()
    if helm := os.environ.get('ENDUROHUB_TEST_HELM'):
        import yaml

        chart = repo / 'infra/charts/endurohub'
        rendered = subprocess.check_output([
            helm, 'template', 'endurohub', chart, '-f', chart / 'values.prod.yaml',
            '--show-only', 'templates/nginx-configmap.yaml',
        ])
        config = yaml.safe_load(rendered)['data']
        for name in ('default.conf', 'cdn.conf'):
            (directory / name).write_text(config[name], encoding='utf-8')
    else:
        for source in (repo / 'nginx/conf.d').glob('*.conf'):
            shutil.copy(source, directory)


class ImageHotlinking(unittest.TestCase):
    poster = '/storage/races/poster.WeBp?v=2'
    uploads = ('/storage/posts/1/photo.jfif', '/storage/popups/banner.apng')
    web_images = (
        '/images/home-hero.jpg', '/brand/endurohub-logo-color.svg', '/icons/lucide/info.svg',
        '/favicon.ico', '/apple-touch-icon.png', '/_app/immutable/assets/photo.avif',
        '/_app/immutable/assets/cached.png', '/static/races/poster.WeBp', '/og/races/spring-run?v=4',
    )
    external = {'Referer': 'https://outside.invalid/', 'Sec-Fetch-Site': 'cross-site'}

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        write_proxy_config(root / 'conf')
        fixtures = {
            'races/poster.WeBp': b'poster data',
            'guide.pdf': b'guide',
            '_app/immutable/assets/cached.png': b'web data',
            'images/home-hero.jpg': b'cdn data',
            **{path.removeprefix('/storage/'): b'photo data' for path in cls.uploads},
        }
        for path, contents in fixtures.items():
            file = root / 'files' / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(contents)
        (root / 'web.conf').write_text('server { listen 3000; listen 8000; return 200 "web data"; }')
        (root / 'compose.yml').write_text("""
services:
  web:
    image: nginx:alpine
    networks:
      default:
        aliases: [api]
    volumes: ["./web.conf:/etc/nginx/conf.d/default.conf:ro"]
  nginx:
    image: nginx:alpine
    depends_on: [web]
    ports: ["127.0.0.1::80"]
    volumes:
      - ./conf:/etc/nginx/conf.d:ro
      - ./files:/var/www/media:ro
      - ./files:/var/www/static:ro
      - ./files:/var/www/web-assets:ro
      - ./files:/var/www/cdn:ro
""")
        project = 'images' + uuid.uuid4().hex[:12]

        def compose(*args):
            return subprocess.check_output(
                ['docker', 'compose', '-p', project, *args], cwd=root, text=True
            ).strip()

        cls.addClassCleanup(compose, 'down')
        compose('up', '-d')
        compose('exec', '-T', 'nginx', 'nginx', '-t')
        cls.addr = compose('port', 'nginx', '80')

    def get(self, path, host='www.endurohub.kr', **headers):
        client = HTTPConnection(self.addr, timeout=10)
        try:
            client.request('GET', path, headers={'Host': host, 'X-Forwarded-Proto': 'https', **headers})
            response = client.getresponse()
            return response.status, response.headers, response.read()
        finally:
            client.close()

    def test_external_sites_cannot_embed_the_poster(self):
        for referer in ('https://outside.invalid/', 'https://www.endurohub.kr.outside.invalid/',
                        'https://endurohub.kr@outside.invalid/', 'https://outside.invalid/endurohub.kr/'):
            with self.subTest(referer=referer):
                status, _, body = self.get(self.poster, Referer=referer)
                self.assertEqual(status, 403)
                self.assertNotIn(b'poster data', body)

    def test_cross_site_embed_without_referer_is_still_blocked(self):
        status, _, body = self.get(self.poster, **{
            'Sec-Fetch-Site': 'cross-site', 'Sec-Fetch-Dest': 'image', 'Sec-Fetch-Mode': 'no-cors',
        })
        self.assertEqual(status, 403)
        self.assertNotIn(b'poster data', body)

    def test_uploads_with_original_image_extensions_are_protected(self):
        for path in self.uploads:
            with self.subTest(path=path):
                status, _, body = self.get(path)
                self.assertEqual((status, body), (200, b'photo data'))
                status, _, body = self.get(path, **self.external)
                self.assertEqual(status, 403)
                self.assertNotIn(b'photo data', body)

    def test_site_images_cannot_be_embedded_on_external_pages(self):
        for path in self.web_images:
            with self.subTest(path=path):
                status, _, body = self.get(path, **self.external)
                self.assertEqual(status, 403)
                self.assertNotIn(b'web data', body)
                self.assertNotIn(b'poster data', body)

    def test_first_party_direct_and_preview_requests_keep_working(self):
        for headers in (
            {'Referer': 'https://www.endurohub.kr/races/spring-run', 'Sec-Fetch-Site': 'same-origin'},
            {'Referer': 'https://endurohub.kr/'},
            {'Referer': 'https://blog.endurohub.kr/', 'Sec-Fetch-Site': 'same-site'},
            {'Sec-Fetch-Site': 'none', 'Sec-Fetch-Dest': 'document'},
            {'User-Agent': 'EnduroHub preview'},
        ):
            with self.subTest(headers=headers):
                status, _, body = self.get(self.poster, **headers)
                self.assertEqual((status, body), (200, b'poster data'))

    def test_cached_images_restrict_browser_embedding_to_the_same_site(self):
        for path in (self.poster, *self.uploads, *self.web_images):
            with self.subTest(path=path):
                status, headers, _ = self.get(path, Referer='https://blog.endurohub.kr/')
                self.assertEqual(status, 200)
                self.assertEqual(headers.get_all('Cross-Origin-Resource-Policy'), ['same-site'])

    def test_cdn_and_non_image_urls_remain_public(self):
        status, headers, body = self.get('/images/home-hero.jpg', host='cdn.endurohub.kr', **self.external)
        self.assertEqual((status, body), (200, b'cdn data'))
        self.assertEqual(headers['Access-Control-Allow-Origin'], '*')
        self.assertIsNone(headers['Cross-Origin-Resource-Policy'])
        for path in ('/storage/guide.pdf', '/races/spring-run?file=poster.jpg',
                     '/_app/immutable/app.js', '/api/v1/races/'):
            with self.subTest(path=path):
                status, headers, _ = self.get(path, **self.external)
                self.assertEqual(status, 200)
                self.assertIsNone(headers['Cross-Origin-Resource-Policy'])


if __name__ == '__main__':
    unittest.main()

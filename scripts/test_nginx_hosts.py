"""Check host routing on a loopback port with the production proxy and a fake web app."""
import subprocess
import tempfile
import unittest
import uuid
from http.client import HTTPConnection
from pathlib import Path


class HostRouting(unittest.TestCase):
    def test_only_configured_hosts_can_serve_the_homepage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            conf = Path(__file__).resolve().parents[1] / 'nginx/conf.d'
            (root / 'web.conf').write_text('server { listen 3000; return 200 "home"; }')
            (root / 'compose.yml').write_text(f"""
services:
  web:
    image: nginx:alpine
    volumes: ["./web.conf:/etc/nginx/conf.d/default.conf:ro"]
  nginx:
    image: nginx:alpine
    depends_on: [web]
    ports: ["127.0.0.1::80"]
    volumes: ["{conf.as_posix()}:/etc/nginx/conf.d:ro"]
""", encoding='utf-8')
            project = 'hosts' + uuid.uuid4().hex[:12]

            def compose(*args):
                return subprocess.check_output(
                    ['docker', 'compose', '-p', project, *args], cwd=root, text=True
                ).strip()

            try:
                compose('up', '-d')
                compose('exec', '-T', 'nginx', 'nginx', '-t')
                addr = compose('port', 'nginx', '80')

                def request(host, proto='https'):
                    conn = HTTPConnection(addr, timeout=10)
                    try:
                        conn.request('GET', '/', headers={'Host': host, 'X-Forwarded-Proto': proto})
                        response = conn.getresponse()
                        return response.status, response.getheader('Location'), response.read()
                    finally:
                        conn.close()

                for host in ('www.endurohub.kr', 'localhost', '127.0.0.1', 'nginx'):
                    self.assertEqual(request(host), (200, None, b'home'), host)
                self.assertEqual(request('cdn.endurohub.kr')[0], 404)
                for host in ('outside.invalid', 'www.endurohub.kr.outside.invalid'):
                    for proto in ('https', 'http'):
                        with self.subTest(host=host, proto=proto):
                            status, location, body = request(host, proto)
                            self.assertEqual((status, location), (421, None), body[:80])
            finally:
                compose('down')


if __name__ == '__main__':
    unittest.main()

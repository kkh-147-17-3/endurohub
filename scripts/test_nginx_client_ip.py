"""Check on a loopback port that visitors cannot choose the address used for rate limits."""
import subprocess
import tempfile
import time
import unittest
import uuid
from http.client import HTTPConnection, HTTPException
from pathlib import Path

ECHO = 'return 200 "$http_x_forwarded_for|$http_x_real_ip";'


class ClientAddress(unittest.TestCase):
    def test_upstreams_receive_only_the_address_cloudflare_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            conf = Path(__file__).resolve().parents[1] / 'nginx/conf.d'
            (root / 'app.conf').write_text(f'server {{ listen 3000; listen 8000; {ECHO} }}')
            (root / 'compose.yml').write_text(f"""
services:
  web:
    image: nginx:alpine
    networks: {{default: {{aliases: [api]}}}}
    volumes: ["./app.conf:/etc/nginx/conf.d/default.conf:ro"]
  nginx:
    image: nginx:alpine
    depends_on: [web]
    ports: ["127.0.0.1::80"]
    volumes: ["{conf.as_posix()}:/etc/nginx/conf.d:ro"]
""", encoding='utf-8')
            project = 'clientip' + uuid.uuid4().hex[:12]

            def compose(*args):
                return subprocess.check_output(
                    ['docker', 'compose', '-p', project, *args], cwd=root, text=True
                ).strip()

            try:
                compose('up', '-d')
                compose('exec', '-T', 'nginx', 'nginx', '-t')
                addr = compose('port', 'nginx', '80')

                def seen(path, **headers):
                    conn = HTTPConnection(addr, timeout=10)
                    try:
                        conn.request('GET', path, headers={
                            'Host': 'www.endurohub.kr', 'X-Forwarded-Proto': 'https',
                            **{key.replace('_', '-'): value for key, value in headers.items()},
                        })
                        return conn.getresponse().read().decode().split('|')
                    finally:
                        conn.close()

                # Compose returns when the containers start, before nginx accepts requests.
                deadline = time.monotonic() + 30
                while True:
                    try:
                        if len(seen('/')) == 2:
                            break
                    except (HTTPException, OSError):
                        pass
                    self.assertLess(time.monotonic(), deadline, 'nginx did not become ready')
                    time.sleep(.1)

                for path in ('/', '/api/v1/posts/', '/dj-admin/'):
                    with self.subTest(path=path):
                        # Cloudflare appends to a forged X-Forwarded-For but replaces CF-Connecting-IP.
                        self.assertEqual(seen(
                            path, X_Forwarded_For='1.2.3.4, 203.0.113.9', CF_Connecting_IP='203.0.113.9',
                        ), ['203.0.113.9'] * 2)
                        forwarded, real = seen(path, X_Forwarded_For='1.2.3.4')
                        self.assertEqual(forwarded, real)
                        self.assertNotIn('1.2.3.4', forwarded)
            finally:
                compose('down')


if __name__ == '__main__':
    unittest.main()

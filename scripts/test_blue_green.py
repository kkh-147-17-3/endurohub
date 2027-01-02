"""Integration checks on a private Compose network with no production dependencies."""
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from http.client import HTTPConnection, HTTPException

ROOT = Path(__file__).resolve().parents[1]


class Routing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.project = 'bg' + uuid.uuid4().hex[:10]
        conf = cls.root / 'nginx/conf.d'
        conf.mkdir(parents=True)
        shutil.copy(ROOT / 'nginx/conf.d/default.conf', conf)
        services = """services:
  nginx:
    image: nginx:alpine
    ports: ["127.0.0.1::80"]
    volumes: ["./nginx/conf.d:/etc/nginx/conf.d:ro"]
"""
        for slot in ('legacy', 'green', 'blue'):
            name = '' if slot == 'legacy' else '-' + slot
            for kind, port in [('api', 8000), ('web', 3000)]:
                service = kind + name
                (cls.root / (service + '.conf')).write_text(
                    f'server {{ listen {port}; return 200 "{service}"; }}')
                services += f"""  {service}:
    image: nginx:alpine
    volumes: ["./{service}.conf:/etc/nginx/conf.d/default.conf:ro"]
"""
        (cls.root / 'compose.yml').write_text(services)
        cls.old = os.getcwd()
        os.chdir(cls.root)
        cls.addClassCleanup(os.chdir, cls.old)
        cls.addClassCleanup(cls.dc, 'down')
        cls.dc('up', '-d')
        cls.addr = cls.dc('port', 'nginx', '80')
        # Compose returns when the containers start, before nginx accepts requests.
        deadline = time.monotonic() + 30
        while True:
            try:
                reply = cls.page('/')
            except (HTTPException, OSError) as error:
                reply = error
            if reply == (200, 'web'):
                break
            if time.monotonic() > deadline:
                raise AssertionError(f'nginx did not become ready: {reply!r}')
            time.sleep(.1)

    @classmethod
    def dc(cls, *args):
        return subprocess.check_output(['docker','compose','-p',cls.project,*args],
                                       text=True, stderr=subprocess.STDOUT).strip()

    @classmethod
    def page(cls, path):
        client = HTTPConnection(cls.addr, timeout=4)
        try:
            client.request('GET', path)
            reply = client.getresponse()
            return reply.status, reply.read().decode()
        finally:
            client.close()

    def test_change(self):
        self.assertEqual(self.page('/'), (200,'web'))
        conf = self.root / 'nginx/conf.d'
        (conf/'active-slot.inc').write_text('set $slot green; set $django http://api-green:8000; set $sveltekit http://web-green:3000;')
        self.dc('exec','-T','nginx','nginx','-s','reload')
        for _ in range(30):
            if self.page('/') == (200, 'web-green'):
                break
            time.sleep(.05)
        for path in ('/', '/sitemap.xml', '/_app/immutable/missing.js', '/api/v1/races/', '/dj-admin/'):
            expected = 'api-green' if path.startswith(('/api/', '/dj-admin/')) else 'web-green'
            self.assertEqual(self.page(path), (200, expected), path)

    def test_inflight_response_survives_switch(self):
        from blue_green import Gateway
        gateway = Gateway('http://' + self.addr, self.dc)
        gateway.switch('green')
        client = HTTPConnection(self.addr, timeout=12)
        self.addCleanup(client.close)
        client.putrequest('POST','/api/slow')
        client.putheader('Content-Length','6')
        client.putheader('Expect','100-continue')
        client.endheaders()
        self.assertEqual(client.sock.recv(1024),b'HTTP/1.1 100 Continue\r\n\r\n')
        client.send(b'abc')
        gateway.switch('blue')
        self.assertEqual(self.page('/'), (200,'web-blue'))
        self.assertFalse(gateway.drained(0))
        client.send(b'def')
        reply = client.getresponse()
        self.assertEqual(reply.status, 200)
        self.assertEqual(reply.read(), b'api-green')
        self.assertTrue(gateway.drained(8))

    def test_invalid_config_leaves_current_pair_live(self):
        from blue_green import Gateway
        gateway = Gateway('http://' + self.addr, self.dc)
        gateway.switch('green')
        invalid = self.root / 'nginx/conf.d/broken.conf'
        invalid.write_text('this_is_invalid;')
        self.addCleanup(invalid.unlink)
        with self.assertRaises(subprocess.CalledProcessError):
            gateway.reload('blue')
        self.assertIn('api-green',Path('nginx/conf.d/active-slot.inc').read_text())
        self.assertEqual(self.page('/'), (200,'web-green'))

    def test_rollback(self):
        from blue_green import Gateway
        gateway = Gateway('http://' + self.addr, self.dc)
        gateway.switch('green')
        done = threading.Event()
        observed = []
        def poll():
            while not done.is_set():
                try:
                    observed.append(self.page('/'))
                except Exception:
                    observed.append((0, 'disconnected'))
                done.wait(.05)
        def reject():
            self.assertEqual(self.page('/api/v1/races/'), (200,'api-blue'))
            raise RuntimeError('unhealthy candidate')
        watcher = threading.Thread(target=poll)
        watcher.start()
        try:
            with self.assertRaisesRegex(RuntimeError, 'unhealthy candidate'):
                gateway.switch('blue', verify=reject, rollback='green')
        finally:
            done.set()
            watcher.join()
        self.assertEqual(self.page('/'), (200,'web-green'))
        self.assertEqual(self.page('/api/'), (200,'api-green'))
        self.assertTrue(observed)
        self.assertEqual({s for s,_ in observed}, {200})
        print('rollback samples', len(observed))

    def test_switch_back(self):
        # Run the same transition as the production script; no backend faults.
        from blue_green import Gateway
        gateway = Gateway('http://' + self.addr, self.dc)
        for slot in ('green', 'blue', 'green'):
            gateway.switch(slot)
            self.assertEqual(self.page('/'), (200, 'web-' + slot))
            self.assertEqual(self.page('/api/v1/races/'), (200, 'api-' + slot))
            self.assertEqual(self.dc('exec','-T','nginx','wget','-qO-',
                                     'http://127.0.0.1:8080/api/v1/races/'), 'api-' + slot)
            self.assertTrue(gateway.drained(5))


if __name__ == '__main__':
    unittest.main()

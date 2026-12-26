"""Single-host, journaled blue/green rollout. Run under scripts/deploy-release.sh's lock."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

STATE = Path('.deploy-backups')
ROUTE = Path('nginx/conf.d/active-slot.inc')
UA = 'Mozilla/5.0 (EnduroHub deploy-healthcheck)'


def atomic(path, text, mode=0o600):
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(f.name, mode)
    os.replace(f.name, path)


def service(kind, slot):
    if slot not in ('legacy', 'blue', 'green'):
        raise ValueError('Unknown slot')
    return kind if slot == 'legacy' else kind + '-' + slot


def fetch(base, path, timeout=10):
    request = Request(base + path, headers={'User-Agent': UA, 'Host': 'www.endurohub.kr'})
    with urlopen(request, timeout=timeout) as resp:
        if resp.status != 200 or resp.url != request.full_url:
            raise ValueError('Bad response at ' + path)
        return resp.headers, resp.read()


def validate(path, body):
    if path == '/sitemap.xml':
        root = ET.fromstring(body)
        ns = '{http://www.sitemaps.org/schemas/sitemap/0.9}'
        if root.tag == ns+'urlset' and root.findtext(ns+'url/'+ns+'loc') == 'https://www.endurohub.kr/':
            return
    elif path == '/robots.txt':
        if b'Sitemap: https://www.endurohub.kr/sitemap.xml' in body:
            return
    elif path.startswith('/api/'):
        data = json.loads(body)
        if isinstance(data, dict) and isinstance(data.get('count'), int) and isinstance(data.get('results'), list):
            return
    else:
        head = body.partition(b'</head>')[0]
        canonical = ('rel="canonical" href="https://www.endurohub.kr' + path + '"').encode()
        if canonical in head and b'noindex' not in head.lower() and b'<main' in body:
            return
    raise ValueError('Invalid body for ' + path[:80])


def wait_ready(check, seconds):
    end = time.monotonic() + seconds
    good = 0
    while time.monotonic() < end:
        try:
            check()
            good += 1
            if good == 3 and time.monotonic() <= end:
                return
        except (OSError, ValueError, ET.ParseError, subprocess.CalledProcessError) as exc:
            good = 0
            print('Not ready:', type(exc).__name__, str(exc)[:140], flush=True)
        time.sleep(3)
    raise TimeoutError('Candidate did not pass three consecutive checks')


def rollout(host):
    host.build()
    try:
        host.prepare()
    except BaseException:
        host.discard()
        raise
    host.journal()
    try:
        host.gateway.switch(host.target, verify=host.verify, rollback=host.active)
        host.commit()
    except BaseException:
        host.recover()
        raise
    host.retire()


class Gateway:
    def __init__(self, base, dc):
        self.base = base
        self.dc = dc
        self.pending = set()

    def nginx(self, *args):
        return self.dc('exec', '-T', 'nginx', *args)

    def workers(self):
        return set(self.nginx('cat', '/proc/1/task/1/children').split())

    def switch(self, slot, verify=None, rollback=None):
        try:
            self.reload(slot)
            if verify:
                verify()
        except BaseException:
            if rollback:
                print('ROLLBACK', rollback, flush=True)
                self.reload(rollback)
            raise

    def reload(self, slot):
        pair = f"set $slot {slot};\nset $django http://{service('api', slot)}:8000;\n" \
               f"set $sveltekit http://{service('web', slot)}:3000;\n"
        previous = ROUTE.read_text() if ROUTE.exists() else ''
        self.pending = self.workers()
        atomic(ROUTE, pair, 0o644)
        try:
            self.nginx('nginx', '-t')
        except Exception:
            atomic(ROUTE, previous, 0o644)
            raise
        self.nginx('nginx', '-s', 'reload')
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if fetch(self.base, '/robots.txt', 3)[0].get('X-Enduro-Slot') == slot:
                print('ROUTING', slot, flush=True)
                return
            time.sleep(.2)
        raise RuntimeError('Nginx did not select ' + slot)

    def drained(self, seconds):
        deadline = time.monotonic() + seconds
        while self.pending.intersection(self.workers()):
            if time.monotonic() >= deadline:
                return False
            time.sleep(.5)
        return True

ORIGIN = 'http://127.0.0.1'
API = '/api/v1/races/'
MARKER = STATE / 'last-successful-commit'
HISTORY = STATE / 'releases.json'
PENDING = STATE / 'pending-switch.json'


def dc(*args, **kwargs):
    return subprocess.check_output(['docker', 'compose', *args], text=True, **kwargs).strip()


def run(*args):
    subprocess.run(args, check=True)


def running_id(name):
    cid = dc('ps', '-q', name)
    if not re.fullmatch('[0-9a-f]{12,64}', cid):
        raise RuntimeError('Not running: ' + name)
    return cid


def revision(value):
    if not re.fullmatch('[0-9a-f]{40}', value):
        raise ValueError('Bad revision')
    return value


def image_id(name):
    return subprocess.check_output(['docker','inspect','-f','{{.Image}}',running_id(name)], text=True).strip()


def capacity(api):
    mem = int(re.search(r'MemAvailable:\s+(\d+)', Path('/proc/meminfo').read_text())[1]) // 1024
    disk = min(shutil.disk_usage(p).free for p in ('.','/var/lib/docker')) // 2**20
    load = os.getloadavg()[0]
    print('CAPACITY available MiB', mem, 'disk MiB', disk, 'load', round(load, 2))
    if mem < 3072 or disk < 8192 or load > 2 * (os.cpu_count() or 1):
        raise RuntimeError('Insufficient capacity to run both versions')
    dc('exec', '-T', api, 'python', '-c', """
import django
django.setup()
from django.db import connection
with connection.cursor() as c:
    c.execute("select current_setting(%s)::int - count(*) from pg_stat_activity", ['max_connections'])
    if c.fetchone()[0] < 16:
        raise SystemExit('Low DB connection headroom')
""")


def application_check(api):
    data = dc('exec', '-T', api, 'python', '-c', """
import django
django.setup()
from django.templatetags.static import static
from django.db import connection
from django.core.cache import cache
with connection.cursor() as c:
    c.execute('SELECT 1')
cache.get('endurohub:deploy:readiness')
print(static('core/admin.css'), static('unfold/js/alpine/alpine.focus.js'))
""")
    for path in data.splitlines()[-1].split():
        if not path.startswith('/static/') or not fetch(ORIGIN, path)[1]:
            raise ValueError('Missing admin asset')


def verified(base, path, slot=None):
    headers, body = fetch(base, path)
    if headers.get('X-Sitemap-Source') == 'snapshot':
        raise ValueError('Sitemap fallback in use')
    if slot and headers.get('X-Enduro-Slot') != slot:
        raise ValueError('Wrong gateway slot for ' + path)
    validate(path, body)
    return body


def check_snapshot(xml, saved):
    if saved.encode() != xml:
        raise ValueError('Sitemap snapshot differs from generator output')


def check_host():
    try:
        with urlopen(Request(ORIGIN+'/',headers={'Host':'outside.invalid','User-Agent':UA}),timeout=5):
            pass
    except HTTPError as exc:
        if exc.code == 421:
            return
        raise
    raise ValueError('Gateway accepted unknown host')


def assets(html):
    paths = re.findall(rb'[/](_app/immutable/[^"\'<>\s?]+\.(?:js|css))', html)
    if not paths:
        raise ValueError('Missing immutable assets in HTML')
    return sorted({'/' + path.decode() for path in paths})


class Monitor:
    """Probe the actual gateway, not the candidate's private ports."""
    def __init__(self, paths):
        self.paths = paths
        self.done = threading.Event()
        self.counts = Counter()
        self.errors = []
        self.thread = threading.Thread(target=self.sample, daemon=True)

    def sample(self):
        while True:
            for path in self.paths:
                if self.done.is_set():
                    return
                try:
                    verified(ORIGIN, path)
                    self.counts[path] += 1
                except Exception as exc:
                    print('PROBE ERROR', path, str(exc)[:100])
                    self.errors.append(path)
                self.done.wait(.45)

    def check(self):
        if self.errors:
            raise RuntimeError('Gateway probe failed: ' + self.errors[0])

    def finish(self):
        self.done.set()
        if self.thread.ident:
            self.thread.join(12)
        print('PROBES 200', dict(self.counts), 'errors', len(self.errors), flush=True)


def port_url(name, port):
    value = dc('port', name, str(port))
    if not re.fullmatch(r'127\.0\.0\.1:\d+', value):
        raise RuntimeError('Expected loopback binding for ' + name)
    return 'http://' + value


def read_history():
    if HISTORY.exists():
        return json.loads(HISTORY.read_text())
    sha = revision(MARKER.read_text().strip())
    return [dict(slot='legacy', sha=sha, workers=sha, crawler=sha)]


def save_history(records):
    atomic(HISTORY, json.dumps(records[:3]) + '\n')
    atomic(MARKER, revision(records[0].get('baseline',records[0]['sha'])) + '\n')


def running_slot():
    live = fetch(ORIGIN, '/robots.txt')[0].get('X-Enduro-Slot')
    if not live and not ROUTE.exists():
        return 'legacy'
    if live not in ('blue','green','legacy'):
        raise RuntimeError('Could not determine serving slot')
    return live


def stop_pair(slot):
    # No down, orphan removal, network or volume cleanup.
    dc('stop','-t','45', service('web',slot),service('api',slot))


def worker_release(record, celery, crawler):
    os.environ.update(WORKER_SHA=revision(record['workers']), CRAWLER_SHA=revision(record['crawler']))
    names = []
    if celery:
        names += ['celery-worker','celery-beat']
    if crawler:
        names.append('crawler-worker')
    for name in names:
        dc('up','-d','--no-build','--no-deps','--timeout','90',name)
        running_id(name)


def recover(gateway):
    # A journal always refers to the last confirmed pair. Never stop either pair
    # when reloading or verification fails. A later run retries this recovery.
    pending = json.loads(PENDING.read_text())
    records = pending['history']
    current = records[0]
    old = current['slot']
    for kind in ('api', 'web'):
        running_id(service(kind, old))
    # Do not depend on an HTTP response from a failed candidate for recovery.
    gateway.reload(old)
    verified(ORIGIN, '/', old)
    verified(ORIGIN, API, old)
    if pending['workers_started']:
        worker_release(current, pending['celery'], pending['crawler'])
    save_history(records)
    if not gateway.drained(300):
        raise RuntimeError('Pending requests after rollback; both pairs retained')
    stop_pair(pending['target'])
    PENDING.unlink()
    print('RECOVERED', old, current['sha'])


def tag_running(name, image):
    run('docker','tag',image_id(name),image)


def publish(slot):
    subprocess.run(['python3','-B','scripts/publish_web_assets.py'],check=True,
                   env={**os.environ,'ASSET_SERVICE':service('web',slot)})


def old_api_url():
    address = subprocess.check_output(['docker','inspect','-f',
        '{{(index .NetworkSettings.Networks "endurohub_default").IPAddress}}',
        running_id('api')], text=True).strip()
    if not re.fullmatch(r'[0-9.]+', address):
        raise RuntimeError('Missing legacy network')
    return 'http://' + address + ':8000'


def diff_paths(previous, sha):
    return subprocess.check_output(['git','diff','--name-only',revision(previous),revision(sha)],
                                   text=True).splitlines()


class Deployment:
    def __init__(self, gateway, history, sha, rollback=False):
        self.gateway, self.history = gateway, history
        current = history[0]
        self.active = current['slot']
        self.manual = rollback
        if rollback:
            if len(history) < 2:
                raise RuntimeError('No previous release')
            self.new = history[1].copy()
        else:
            changed = diff_paths(current['sha'], sha)
            common = self.active == 'legacy' or 'docker-compose.yml' in changed
            self.new = dict(slot='blue' if self.active == 'green' else 'green', sha=sha,
                workers=sha if common or any(p.startswith('api/') for p in changed) else current['workers'],
                crawler=sha if common or any(p.startswith('crawler/') for p in changed) else current['crawler'])
        self.target = self.new['slot']
        if self.target == self.active:
            raise RuntimeError('Refusing to replace the serving pair')
        self.api, self.web = (service(kind,self.target) for kind in ('api','web'))
        self.celery = self.new['workers'] != current['workers']
        self.crawler = self.new['crawler'] != current['crawler']
        os.environ.update(RELEASE_SHA=revision(self.new['sha']), WORKER_SHA=revision(self.new['workers']),
                          CRAWLER_SHA=revision(self.new['crawler']))
        self.monitor = None
        self.started = False
        print('RELEASE', self.active, '->', self.target, self.new['sha'])

    def build(self):
        active_api = service('api',self.active)
        if running_slot() != self.active or MARKER.read_text().strip() != self.history[0].get('baseline',self.history[0]['sha']):
            raise RuntimeError('Live routing and success records disagree')
        self.gateway.nginx('nginx','-t')
        capacity(active_api)
        self.old_assets = assets(verified(ORIGIN,'/'))
        publish(self.active)
        if self.manual:
            return
        if self.active == 'legacy':
            sha = self.history[0]['sha']
            for kind in ('api','web'):
                tag_running(kind, 'endurohub-' + kind + ':' + sha)
            tag_running('crawler-worker', 'endurohub-crawler:' + sha)
        builds = [self.api,self.web]
        if self.crawler:
            builds.append('crawler-worker')
        run('docker','compose','build',*builds)
        capacity(active_api)
        one = ['run','--rm','--no-deps','-T']
        plan = dc(*one,self.api,'python','-',input=Path('scripts/migration_gate.py').read_text())
        match = re.search(r'PENDING_MIGRATIONS (\d+)',plan)
        if not match:
            raise RuntimeError('Migration plan not available')
        if int(match[1]):
            run('bash','scripts/deploy-db-backup.sh',str(STATE),self.new['sha'])
            dc(*one,'-e','PGOPTIONS=-c lock_timeout=10s -c statement_timeout=300s',
               self.api,'python','manage.py','migrate','--noinput')
        dc(*one,self.api,'python','manage.py','collectstatic','--noinput')

    def launch(self, name, kind):
        if self.target == 'legacy':
            cid = dc('ps','-a','-q',name)
            if not re.fullmatch('[0-9a-f]{12,64}', cid):
                raise RuntimeError('Missing original container ' + name)
            run('docker','start',cid)
        else:
            dc('up','-d','--no-deps','--no-build','--force-recreate',name)
        expected = subprocess.check_output(['docker','image','inspect','-f','{{.Id}}',
                    'endurohub-' + kind + ':' + self.new['sha']],text=True).strip()
        if image_id(name) != expected:
            raise RuntimeError('Unexpected image for ' + name)

    def web_url(self):
        return 'http://127.0.0.1:3000' if self.target == 'legacy' else port_url(self.web,3000)

    def prepare(self):
        self.started = True
        self.launch(self.api,'api')
        api_base = old_api_url() if self.target == 'legacy' else port_url(self.api,8000)
        dc('exec','-T',self.api,'python','manage.py','migrate','--check')
        application_check(self.api)
        wait_ready(lambda: verified(api_base,API),180)
        self.launch(self.web,'web')
        web_base = self.web_url()
        publish(self.target)

        def check():
            verified(api_base,API)
            xml = verified(web_base,'/sitemap.xml')
            folder = '' if self.target == 'legacy' else self.target + '/'
            saved = self.gateway.nginx('cat','/var/www/sitemap/' + folder + 'sitemap.xml')
            check_snapshot(xml,saved)
            locs = [el.text for el in ET.fromstring(xml).iterfind('{*}url/{*}loc')]
            years = [x.split('.kr',1)[1] for x in locs if '/races/year/' in x]
            race = next((x.split('.kr',1)[1] for x in locs if re.search(r'/races/[^/?]+$',x)),None)
            if not race or not years:
                raise ValueError('Missing year or race in sitemap')
            self.paths = ['/', '/races', max(years), API, '/sitemap.xml','/robots.txt']
            for path in ['/', '/races', max(years), '/robots.txt',race]:
                body = verified(web_base,path)
                if path == '/':
                    self.new_assets = assets(body)
        wait_ready(check,180)
        for path in set(self.new_assets + self.old_assets):
            if not fetch(ORIGIN,path)[1]:
                raise ValueError('Empty asset ' + path)
        print('READY', self.target, len(self.new_assets), 'assets', self.paths)
        self.monitor = Monitor(self.paths)
        self.monitor.thread.start()
        for path in self.paths:
            verified(ORIGIN,path)
        self.monitor.check()

    def journal(self, workers=False):
        atomic(PENDING, json.dumps(dict(history=self.history,target=self.target,celery=self.celery,
                                       crawler=self.crawler,workers_started=workers)))

    def verify(self):
        start = time.monotonic()
        check_host()
        for path in self.paths:
            verified(ORIGIN,path,self.target)
        # The crawler can now be moved off the original api:8000 hostname.
        self.gateway.nginx('wget','-T','10','-qO','/dev/null','http://127.0.0.1:8080/api/v1/races/')
        self.monitor.check()
        while time.monotonic() - start < 60:
            self.monitor.check()
            time.sleep(1)
        self.journal(workers=True)
        worker_release(self.new,self.celery,self.crawler)
        for path in self.paths:
            verified(ORIGIN,path,self.target)
        for name in ('celery-worker','celery-beat','crawler-worker'):
            running_id(name)
        self.monitor.check()
        if not self.gateway.drained(300):
            raise TimeoutError('Waiting for previous nginx workers')
        self.monitor.check()

    def discard(self):
        if self.started and running_slot() == self.active:
            stop_pair(self.target)

    def recover(self):
        recover(self.gateway)

    def commit(self):
        records = [self.new] + [r for r in self.history if r['sha'] != self.new['sha']]
        save_history(records)
        PENDING.unlink()
        print('COMMITTED', self.target, self.new['sha'])

    def retire(self):
        stop_pair(self.active)
        for path in self.paths:
            verified(ORIGIN,path,self.target)
        print('RETIRED',self.active)
        if len(self.history) == 3:
            keep = {r[k] for r in read_history() for k in ('sha','workers','crawler')}
            for name,key in [('api','sha'),('web','sha'),('crawler','crawler'),('api','workers')]:
                tag = revision(self.history[-1][key])
                if tag not in keep:
                    subprocess.run(['docker','image','rm','endurohub-'+name+':'+tag],check=False)


def main():
    os.environ.update(COMPOSE_PROFILES='legacy,blue,green', COMPOSE_REMOVE_ORPHANS='0')
    gateway = Gateway(ORIGIN,dc)
    if PENDING.exists():
        recover(gateway)
    if sys.argv[1] == 'recover':
        return
    history = read_history()
    sha = revision(subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip())
    manual = sys.argv[1] == 'rollback'
    if not manual:
        changed = diff_paths(history[0].get('baseline',history[0]['sha']),sha)
        if any((p.startswith('monitoring/') and p != 'monitoring/README.md')
               or p == 'docker-compose.observability.yml' for p in changed):
            run('docker','compose','-f','docker-compose.observability.yml','up','-d','--force-recreate')
        if history[0]['slot'] != 'legacy' and not any(p.startswith(
                ('api/','web/','crawler/','nginx/','docker-compose.yml','scripts/blue_green',
                 '.github/workflows/deploy.yml')) for p in changed):
            # Keep image revisions exact while advancing the automation baseline.
            print('No application changes')
            history[0]['baseline'] = sha
            save_history(history)
            return
    deploy = Deployment(gateway,history,sha,manual)
    try:
        rollout(deploy)
    finally:
        if deploy.monitor:
            deploy.monitor.finish()


if __name__ == '__main__':
    main()

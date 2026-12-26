"""Fixed, path-based measurements for the December past-race links."""
import hashlib
import json
import re
from datetime import date, datetime
from urllib.parse import unquote

from google_crawl_summary import KST


def path_key(path):
    return hashlib.sha256(unquote(path).encode()).hexdigest()


class PastRaces:
    def __init__(self, manifest, now, state):
        config = json.loads(manifest.read_text())
        self.start = datetime.fromisoformat(config['started'])
        self.targets = set(config['targets'])
        if (self.start.tzinfo is None or self.start > now or len(config['targets']) != 523
                or len(self.targets) != 523 or not all(re.fullmatch('[0-9a-f]{64}', k) for k in self.targets)):
            raise ValueError('Invalid tracking cohort')
        self.now = now
        if state is None:
            state = dict(through=self.start.isoformat(), first_get={}, first_indexed={})
        self.through = datetime.fromisoformat(state['through'])
        self.overlap = False
        self.first_get = state['first_get']
        self.first_indexed = state['first_indexed']
        if (not self.start <= self.through <= now
                or not (self.first_get.keys() | self.first_indexed.keys()) <= self.targets
                or not all(self.start <= datetime.fromisoformat(ts) <= now for ts in self.first_get.values())
                or not all(self.start.date() <= date.fromisoformat(d) <= now.date() for d in self.first_indexed.values())):
            raise ValueError('Invalid tracking history')
        self.visited_before = len(self.first_get)
        self.indexed_before = len(self.first_indexed)
        self.current = {}

    def visit(self, row, stamp):
        if row.get('host') != 'www.endurohub.kr' or '?' in row['uri']:
            return
        key = path_key(row['uri'])
        if key in self.targets:
            seen = stamp.astimezone(KST).isoformat()
            self.first_get[key] = min(seen, self.first_get.get(key, seen))

    def in_sitemap(self, urls, base):
        return {url: key for url in urls if url.startswith(base+'/races/')
                and (key := path_key(url[len(base):])) in self.targets}

    def inspect(self, key, verdict):
        self.current[key] = verdict == 'PASS'
        if verdict == 'PASS':
            self.first_indexed.setdefault(key, self.now.date().isoformat())

    def finish(self, report):
        # Only advance the continuous coverage boundary when the tail overlaps
        # the last complete read. A later read can repair a missed daily run.
        log_ok = bool(report.get('logs', {}).get('ranges'))
        if log_ok and self.overlap:
            self.through = self.now
        report['cohort'] = dict(started=self.start.isoformat(), as_of=self.now.isoformat(),
                                total=len(self.targets), visits=len(self.first_get),
                                log_ok=log_ok, log_gap=self.through < self.now,
                                new_visits=len(self.first_get)-self.visited_before,
                                converted=len(self.first_indexed), current=sum(self.current.values()),
                                new_conversions=len(self.first_indexed)-self.indexed_before,
                                unknown=len(self.targets)-len(self.current))
        report['_cohort_state'] = dict(first_get=self.first_get, first_indexed=self.first_indexed,
                                       through=self.through.isoformat())


def summary(data):
    total = data['total']
    start = datetime.fromisoformat(data['started']).astimezone(KST)
    through = datetime.fromisoformat(data['as_of']).astimezone(KST)

    def rate(n):
        return f'{n}/{total} ({n/total:.1%})'

    visits = f"신규 {data['new_visits']}개" if data['log_ok'] else '신규 방문 확인 불가'
    inspected = data['unknown'] < total
    indexed = f"신규 {data['new_conversions']}개" if inspected else '신규 전환 확인 불가'
    current = rate(data['current']) if inspected else '확인 불가'
    lines = [
        f'지난 대회 링크 · {start:%m/%d %H:%M} 배포 이후 {through:%m/%d %H:%M}까지',
        f"Googlebot 최초 방문 {rate(data['visits'])} · {visits}",
        f"누적 색인 전환 {rate(data['converted'])} · {indexed}",
        f"현재 색인 {current} · 미확인 {data['unknown']}개",
    ]
    if data['log_gap']:
        lines.append('⚠ 방문 로그 공백이 있어 확인된 방문만 집계했습니다.')
    return lines

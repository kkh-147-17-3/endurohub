"""Fixed, path-based measurements for the December past-race links."""
import hashlib
import json
import re
from datetime import date, datetime, timedelta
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
        # Until today's sitemap is read, every target is still expected in it.
        self.listed = self.targets
        self.now = now
        if state is None:
            state = dict(through=self.start.isoformat(), first_get={}, first_indexed={})
        self.through = datetime.fromisoformat(state['through'])
        self.overlap = False
        self.first_get = state['first_get']
        self.first_indexed = state['first_indexed']
        self.supplement = state.get('supplement')
        if (not self.start <= self.through <= now
                or not (self.first_get.keys() | self.first_indexed.keys()) <= self.targets
                or not all(self.start <= datetime.fromisoformat(ts) <= now for ts in self.first_get.values())
                or not all(self.start.date() <= date.fromisoformat(d) <= now.date() for d in self.first_indexed.values())):
            raise ValueError('Invalid tracking history')
        if self.supplement is not None:
            batch = self.supplement
            results = batch['results']
            if (batch['day'] != self.start.date().isoformat()
                    or not self.start <= datetime.fromisoformat(batch['as_of']) <= now
                    or not 0 < len(results) <= batch['total'] <= len(self.targets)
                    or not results.keys() <= self.targets
                    or not all(type(v) is bool and (not v or k in self.first_indexed)
                               for k,v in results.items())):
                raise ValueError('Invalid supplementary inspection results')
        self.visited_before = len(self.first_get)
        self.indexed_before = len(self.first_indexed)
        self.current = {}
        self.aliases = {}
        self.intermediate = {}
        self.renamed = set()
        self.rename_error = False

    def renames(self, rows, verify):
        approved = {}
        for before, after, former, current in rows:
            old, new = '/races/'+former, '/races/'+current
            origin, destination = path_key(old), path_key(new)
            if (before == after and origin in self.targets and destination not in self.targets
                    and verify(old, new)):
                self.aliases[destination] = origin
                self.renamed.add(origin)
                approved[(after, current)] = origin
        for before, after, former, current in rows:
            origin = approved.get((after, current))
            old = '/races/'+former
            key = path_key(old)
            if (origin and before == after and key not in self.targets
                    and verify(old, '/races/'+current)):
                self.intermediate[key] = origin

    def visit(self, row, stamp):
        if row.get('host') != 'www.endurohub.kr' or '?' in row['uri']:
            return
        key = path_key(row['uri'])
        key = self.aliases.get(key, self.intermediate.get(key, key))
        if key in self.targets:
            seen = stamp.astimezone(KST).isoformat()
            self.first_get[key] = min(seen, self.first_get.get(key, seen))

    def in_sitemap(self, urls, base):
        result = {}
        for url in urls:
            if url.startswith(base+'/races/'):
                key = path_key(url[len(base):])
                if key in self.aliases:
                    result[url] = self.aliases[key]
                elif key in self.targets and key not in self.renamed:
                    result[url] = key
        self.listed = set(result.values())
        return result

    def inspect(self, key, verdict):
        self.current[key] = verdict == 'PASS'
        if verdict == 'PASS':
            self.first_indexed.setdefault(key, self.now.date().isoformat())

    def state(self):
        data = dict(first_get=self.first_get, first_indexed=self.first_indexed,
                    through=self.through.isoformat())
        if self.supplement:
            data['supplement'] = self.supplement
        return data

    def finish(self, report):
        # Only advance the continuous coverage boundary when the tail overlaps
        # the last complete read. A later read can repair a missed daily run.
        log_ok = bool(report.get('logs', {}).get('ranges'))
        if self.rename_error:
            report['cohort_error'] = '주소 변경 확인 실패 · 기존에 확인된 주소만 집계'
        if log_ok and self.overlap and not self.rename_error:
            self.through = self.now
        report['cohort'] = dict(started=self.start.isoformat(), as_of=self.now.isoformat(),
                                total=len(self.targets), visits=len(self.first_get),
                                log_ok=log_ok, log_gap=self.through < self.now,
                                new_visits=len(self.first_get)-self.visited_before,
                                converted=len(self.first_indexed), current=sum(self.current.values()),
                                new_conversions=len(self.first_indexed)-self.indexed_before,
                                listed=len(self.listed), unknown=len(self.listed)-len(self.current))
        if self.supplement and self.supplement['day'] == (self.now.date()-timedelta(days=1)).isoformat():
            report['cohort']['supplement'] = supplement_counts(self.supplement)
        report['_cohort_state'] = self.state()


def supplement_counts(record):
    results = record['results']
    return dict(confirmed=len(results), total=record['total'], indexed=sum(results.values()))


def supplement_message(counts):
    checked, total = counts['confirmed'], counts['total']
    return f"전일 보완 검사 {checked}/{total}개 · 색인 {counts['indexed']}개 · 미확인 {total-checked}개"


def summary(data):
    total = data['total']
    start = datetime.fromisoformat(data['started']).astimezone(KST)
    through = datetime.fromisoformat(data['as_of']).astimezone(KST)

    # A report saved before this field existed counted every target.
    listed = data.get('listed', total)

    def rate(n, total=total):
        return f'{n}/{total} ({n/total:.1%})'

    visits = f"신규 {data['new_visits']}개" if data['log_ok'] else '신규 방문 확인 불가'
    inspected = data['unknown'] < listed
    indexed = f"신규 {data['new_conversions']}개" if inspected else '신규 전환 확인 불가'
    if data.get('supplement') and inspected:
        indexed = '이번 검사 ' + indexed
    current = rate(data['current'], listed) if inspected else '확인 불가'
    removed = f' · 사이트맵에서 빠짐 {total-listed}개' if listed < total else ''
    lines = [
        f'지난 대회 링크 · {start:%m/%d %H:%M} 배포 이후 {through:%m/%d %H:%M}까지',
        f"Googlebot 최초 방문 {rate(data['visits'])} · {visits}",
        f"누적 색인 전환 {rate(data['converted'])} · {indexed}",
        f"현재 색인 {current} · 미확인 {data['unknown']}개{removed}",
    ]
    if data.get('supplement'):
        lines.append(supplement_message(data['supplement']))
    if data['log_gap']:
        lines.append('⚠ 방문 로그 공백이 있어 확인된 방문만 집계했습니다.')
    return lines

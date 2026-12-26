"""Report recent Google crawler traffic from an nginx JSON log without exposing request data."""
import ipaddress
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen

KST = timezone(timedelta(hours=9))
RANGES = 'https://developers.google.com/static/crawling/ipranges/common-crawlers.json'
TARGETS = {
    '/races/year/2026': 'year-2026',
    '/races/year/2027': 'year-2027',
    '/races/무주-베리-로드-트레일-덕유산': 'muju',
    '/races/2027-전마협-고흥-누리호-마라톤대회': 'goheung',
    '/races/2027-금산-인삼-웰빙-마라톤대회': 'geumsan',
    '/sitemap.xml': 'sitemap',
    '/robots.txt': 'robots',
    '/': 'home',
}


def networks():
    # Only request Google's public ranges. No log data leaves the host.
    try:
        with urlopen(RANGES, timeout=10) as response:
            prefixes = json.load(response)['prefixes']
        return tuple(ipaddress.ip_network(item.get('ipv4Prefix') or item['ipv6Prefix']) for item in prefixes)
    except (OSError, ValueError, KeyError):
        return ()


def group(ua, forwarded, ranges):
    if 'google-inspectiontool' in ua:
        return 'inspection-ua'
    if 'googlebot/' not in ua:
        return None
    # XFF is supporting evidence only. Do not trust arbitrary client-supplied prefixes.
    try:
        address = ipaddress.ip_address(forwarded.rsplit(',', 1)[-1].strip())
        if any(address in net for net in ranges):
            return 'bot-in-range'
    except ValueError:
        pass
    return 'bot-ua-only'


PAGES = {'/': '홈', '/races': '대회 목록', '/races/year/2026': '2026년',
         '/races/year/2027': '2027년', '/running': '러닝', '/trail-running': '트레일',
         '/cycling': '사이클', '/swimming': '수영', '/triathlon': '철인3종'}


def previous_day(lines, now, ranges, cohort=None):
    end = now.astimezone(KST).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=1)
    before = after = False
    result = dict(bots=0, inspection=0, ua_only=0, errors=0, fallback=0, static_errors=0,
                  sitemap_errors=0, sitemap_hits=0, targets=Counter(), statuses=Counter())
    for line in lines:
        try:
            row = json.loads(line)
            stamp = datetime.fromisoformat(row['time']).astimezone(KST)
            before |= stamp <= start
            after |= stamp >= end
            if cohort is not None and stamp <= cohort.through:
                cohort.overlap = True
            daily = start <= stamp < end
            track = cohort is not None and cohort.start <= stamp < now
            if row['method'] != 'GET' or not (daily or track):
                continue
            status = int(row['status'])
            raw = row['uri'].partition('?')[0]
            who = group(row['user_agent'].lower(), row.get('x_forwarded_for', ''), ranges)
            if track and who == 'bot-in-range':
                cohort.visit(row, stamp)
            if not daily:
                continue
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            continue
        if raw == '/sitemap.xml':
            result['sitemap_errors'] += int(status >= 500)
            result['fallback'] += int(row.get('sitemap_source') == 'snapshot')
        if who == 'bot-in-range':
            result['bots'] += 1
            result['statuses'][str(status)] += 1
            result['errors'] += int(status >= 500)
            result['sitemap_hits'] += int(raw == '/sitemap.xml')
            result['static_errors'] += int(raw.startswith('/_app/immutable/') and status >= 400)
            if row['uri'] in PAGES:
                result['targets'][raw] += 1
        elif who == 'inspection-ua':
            result['inspection'] += 1
        elif who == 'bot-ua-only':
            result['ua_only'] += 1
    result.update(partial=not (before and after), ranges=bool(ranges))
    return result


def summarize(lines, now, ranges):
    start = now - timedelta(days=7)
    oldest = newest = None
    totals, days, targets, failures = Counter(), Counter(), {}, Counter()
    sitemap_incidents = Counter()
    for line in lines:
        try:
            row = json.loads(line)
            stamp = datetime.fromisoformat(row['time']).astimezone(KST)
            if stamp > now:
                continue
            oldest = min(oldest or stamp, stamp)
            newest = max(newest or stamp, stamp)
            if stamp < start or row['method'] != 'GET':
                continue
            raw, query, _ = row['uri'].partition('?')
            status = int(row['status'])
            if not 100 <= status <= 599:
                continue
            # Correlate origin errors with deploy times, including non-bot probes.
            # Only emit fixed labels, never a URL, address or user-agent.
            if raw == '/sitemap.xml' and (status >= 500 or row.get('sitemap_source') == 'snapshot'):
                kind = 'error' if status >= 500 else 'snapshot'
                sitemap_incidents[stamp.strftime('%Y-%m-%dT%H:%M:%S'), status, kind] += 1
            who = group(row['user_agent'].lower(), row.get('x_forwarded_for', ''), ranges)
            if not who:
                continue
            path = unquote(raw)
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            continue
        name = TARGETS.get(path)
        if name and not query:
            key = (who, name, status)
            count, latest = targets.get(key, (0, stamp))
            targets[key] = (count + 1, max(latest, stamp))
        if path.startswith('/_app/immutable/'):
            category = 'immutable'
            if status >= 400:
                ref = row.get('referer', '')
                try:
                    source = TARGETS.get(unquote(urlsplit(ref).path), 'unknown')
                except (TypeError, ValueError):
                    source = 'unknown'
                kind = 'script' if path.endswith('.js') else 'style' if path.endswith('.css') else 'other'
                failures[who, stamp.strftime('%Y-%m-%dT%H:%M'), status, source, kind] += 1
        elif path in ('/robots.txt', '/sitemap.xml'):
            category = 'metadata'
        elif path.startswith(('/api/', '/storage/', '/images/', '/og/', '/fonts/', '/_app/')):
            category = 'resources'
        elif path.startswith('/auth/'):
            category = 'auth'
        elif query:
            category = 'query'
        elif path.startswith('/races/'):
            category = 'race'
        else:
            category = 'other'
        totals[who, category, status] += 1
        if category in ('race', 'other', 'query'):
            days[who, stamp.date().isoformat(), status] += 1

    print('RANGE_KST', oldest, newest, 'window_start', start, 'network_count', len(ranges))
    for key, count in sorted(sitemap_incidents.items())[-100:]:
        print('SITEMAP_KST', *key, count)
    for key, count in sorted(totals.items()):
        print('TOTAL', *key, count)
    for key, count in sorted(failures.items())[:100]:
        print('FAILURE', *key, count)
    for key, count in sorted(days.items()):
        print('DAY', *key, count)
    for key, (count, latest) in sorted(targets.items()):
        print('TARGET', *key, count, latest.isoformat())


if __name__ == '__main__':
    summarize(sys.stdin.buffer, datetime.now(KST), networks())

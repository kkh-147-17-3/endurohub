"""Server-side SEO digest. Store credentials and daily state outside version control."""
import http.client
import json
import os
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urljoin, urlsplit
from urllib.request import Request, urlopen

from google_crawl_summary import KST, PAGES, networks, previous_day
from seo_cohort import PastRaces, summary as cohort_summary, supplement_counts, supplement_message

BASE = 'https://www.endurohub.kr'
SITE = 'sc-domain:endurohub.kr'
STATE = Path('.deploy-backups/seo')
COHORT_FILE = Path(__file__).with_name('past_races_20261226.json')
COHORT_STATE = 'past-races-20261226.json'
TOKEN = 'https://oauth2.googleapis.com/token'


def inspections(urls, inspect, within_budget):
    # Keep only a small window in flight. Consume in priority order even
    # when Google replies out of order, and stop scheduling at the deadline.
    pending = deque()
    with ThreadPoolExecutor(max_workers=6) as pool:
        for url in urls:
            if not within_budget():
                break
            if pending:
                time.sleep(.16)
            if pending and pending[0][1].done():
                yield pending.popleft()
            if not within_budget():
                break
            pending.append((url, pool.submit(inspect, url)))
            if len(pending) == 6:
                yield pending.popleft()
        yield from pending


def scan(urls, inspect, within_budget, cohort=None):
    unique = set(urls)
    priority = [BASE + path for path in PAGES if BASE + path in unique]
    rest = sorted(unique.difference(priority))
    tracked = cohort.in_sitemap(rest, BASE) if cohort else {}
    # Use the same inspection for both summaries, after the nine key pages.
    if tracked:
        rest.sort(key=lambda url: url not in tracked)
    pages, reasons = {}, Counter()
    indexed = excluded = failures = 0
    for url, future in inspections((priority + rest)[:1500], inspect, within_budget):
        try:
            raw = future.result()
            verdict = raw['verdict']
            if verdict not in ('PASS','NEUTRAL','FAIL'):
                continue
        except (OSError, ValueError, KeyError, TypeError) as exc:
            failures += 1
            if getattr(exc,'code',0) in (401,403,429) or failures >= 4:
                break
            continue
        failures = 0
        if url in tracked:
            cohort.inspect(tracked[url], verdict)
        if verdict == 'PASS':
            indexed += 1
        else:
            excluded += 1
            reasons[raw.get('coverageState','기타')[:70]] += 1
        if url in priority:
            pages[url[len(BASE):]] = {k:raw.get(k) for k in (
                'verdict','lastCrawlTime','googleCanonical','coverageState')}
    return dict(indexed=indexed, excluded=excluded, total=len(unique),
                unknown=len(unique)-indexed-excluded, pages=pages, reasons=reasons)

def render(data, prior):
    date = datetime.fromisoformat(data['day'])
    lines = [f'엔듀로허브 검색 보고 · {date:%m/%d} KST',
             f'\nGooglebot · {date-timedelta(days=1):%m/%d} 하루, 원본 서버 GET']
    logs = data.get('logs')
    if logs:
        if logs['partial']:
            lines.append('⚠ 로그가 일부 시간대만 포함될 수 있습니다.')
        if logs['ranges']:
            change = ''
            prev = prior.get('logs') or {}
            if prev.get('ranges') and not (prev['partial'] or logs['partial']):
                change = f" (전일 대비 {logs['bots']-prev['bots']:+d})"
            lines.append(f"Google IP 대역 일치 {logs['bots']}건{change}")
            lines.append('HTTP ' + (' · '.join(f'{s} {n}건' for s,n in sorted(logs['statuses'].items())) or '방문 없음'))
            hits = [f'{v} {logs["targets"][k]}' for k,v in PAGES.items() if logs['targets'].get(k)]
            if hits:
                lines.append('주요 페이지 방문 · ' + ', '.join(hits))
            lines.append(f"사이트맵 방문 {logs['sitemap_hits']} · 정적 파일 오류 {logs['static_errors']}")
        else:
            lines.append('⚠ Google IP 대역 확인 불가')
        lines.extend([f"UA만 일치 {logs['ua_only']} · 수동 검사 {logs['inspection']}",
                      f"전체 사이트맵 요청 중 5xx {logs['sitemap_errors']} · 백업 응답 {logs['fallback']}"])
    else:
        lines.append('⚠ 원본 로그 조회 실패')
    lines.append('\nGoogle 색인 · 오늘 사이트맵 URL 검사')
    index = data.get('index')
    if index:
        prev = prior.get('index') or {}
        delta = ''
        if prev and not (prev['unknown'] or index['unknown']):
            delta = f" (전일 대비 {index['indexed']-prev['indexed']:+d})"
        lines.append(f"색인 {index['indexed']}/{index['total']}{delta} · 미색인 {index['excluded']} · 미확인 {index['unknown']}")
        for reason,count in Counter(index['reasons']).most_common(3):
            lines.append(f'• {reason} {count}개')
        for key,label in [('PASS','색인됨'),('NEUTRAL','제외됨'),('FAIL','오류'),(None,'미확인')]:
            names = [name for path,name in PAGES.items() if index['pages'].get(path,{}).get('verdict') == key]
            if names:
                lines.append(label + ' · ' + ', '.join(names))
        canonical = index['pages'].get('/',{}).get('googleCanonical')
        if canonical and canonical != BASE+'/':
            lines.append('⚠ Google이 다른 홈페이지 표준 URL을 선택했습니다.')
    if data.get('index_error'):
        lines.append('⚠ 색인 조회 ' + data['index_error'])
    if data.get('cohort'):
        lines.append('')
        lines.extend(cohort_summary(data['cohort']))
    if data.get('cohort_error'):
        lines.append('⚠ 지난 대회 링크 집계 확인 필요 · ' + data['cohort_error'])
    if data.get('search'):
        lines.append('\n검색 실적 · ' + data['search'])
    return '\n'.join(lines)[:3900]


def request_json(url, payload, token):
    req = Request(url, data=json.dumps(payload).encode(), headers={
        'Authorization':'Bearer ' + token, 'Content-Type':'application/json'})
    with urlopen(req,timeout=12) as resp:
        return json.load(resp)


def access_token():
    from urllib.parse import urlencode
    refresh = json.loads((STATE/'search-console-user.json').read_text())['refresh_token']
    client_id, secret = json.loads(subprocess.check_output([
        'docker', 'compose', 'exec', '-T', os.environ['ACTIVE_API'], 'python', '-c',
        "import json, os; print(json.dumps([os.environ['GOOGLE_CLIENT_ID'], os.environ['GOOGLE_CLIENT_SECRET']]))"
    ], timeout=15, stderr=subprocess.DEVNULL))
    form = dict(grant_type='refresh_token', refresh_token=refresh, client_id=client_id, client_secret=secret)
    with urlopen(TOKEN, data=urlencode(form).encode(), timeout=12) as resp:
        result = json.load(resp)
    if result.get('scope', '').split() != ['https://www.googleapis.com/auth/webmasters.readonly']:
        raise ValueError('Unexpected Search Console OAuth scope')
    return result['access_token']


def search_summary(token, now):
    result = request_json('https://www.googleapis.com/webmasters/v3/sites/sc-domain%3Aendurohub.kr/searchAnalytics/query',
                          dict(startDate=str(now.date()-timedelta(days=14)),endDate=str(now.date()-timedelta(days=1)),
                               dimensions=['date'],dataState='final'),token)
    rows = sorted(result.get('rows',[]),key=lambda r:r['keys'][0])
    if not rows:
        return '최근 14일 확정 데이터 없음'
    last = rows[-1]
    return f"{last['keys'][0]} PT · 노출 {int(last['impressions'])}회 · 클릭 {int(last['clicks'])}회"


def collect_index(data, urls, within_budget, cohort=None, *, include_search=True):
    try:
        token = access_token()
    except Exception as exc:
        data['index_error'] = '인증 설정 확인 필요' + (' HTTP ' + str(exc.code) if isinstance(exc, HTTPError) else '')
        if isinstance(exc, HTTPError) and exc.code == 400:
            try:
                with exc:
                    if json.load(exc).get('error') == 'invalid_grant':
                        data['index_error'] = 'Google 계정 재인증 필요 · OAuth 동의 만료 또는 철회'
            except (ValueError, OSError, AttributeError):
                pass
        return

    def inspect(url):
        try:
            reply = request_json('https://searchconsole.googleapis.com/v1/urlInspection/index:inspect',
                                 dict(siteUrl=SITE,inspectionUrl=url,languageCode='ko-KR'),token)
            return reply['inspectionResult']['indexStatusResult']
        except HTTPError as exc:
            exc.close()
            data['index_error'] = f'HTTP {exc.code} · API 권한 또는 할당량 확인 필요'
            raise

    data['index'] = scan(urls,inspect,within_budget,cohort)
    if data['index']['unknown']:
        data.setdefault('index_error','일부 결과 미확인 · 응답, 검사 시간 또는 일일 검사 한도 확인 필요')
    if include_search and (data['index']['indexed'] + data['index']['excluded']):
        try:
            data['search'] = search_summary(token,datetime.now(KST))
        except Exception:
            data['search'] = '확정 실적 조회 실패'


def sitemap():
    req = Request(BASE+'/sitemap.xml', headers={'User-Agent':'EnduroHub SEO report'})
    with urlopen(req,timeout=15) as resp:
        if resp.headers.get('X-Sitemap-Source') == 'snapshot':
            raise ValueError('snapshot')
        doc = ET.fromstring(resp.read(16*1024*1024))
    urls = [el.text for el in doc.findall('{*}url/{*}loc') if el.text and el.text.startswith(BASE+'/')]
    if BASE+'/' not in urls:
        raise ValueError('invalid sitemap')
    return urls


def race_renames(start):
    if not os.environ.get('ACTIVE_API'):
        return []
    query = """
import django, json, os, sys
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from races.models import RaceAlias
rows = RaceAlias.objects.filter(created_at__gte=sys.argv[1]).values_list(
    'source_race_id', 'race_id', 'alias', 'race__slug')
print(json.dumps(list(rows)))
"""
    return json.loads(subprocess.check_output([
        'docker', 'compose', 'exec', '-T', os.environ['ACTIVE_API'], 'python', '-c', query,
        start.isoformat()], timeout=20, stderr=subprocess.DEVNULL))


def redirect_matches(old, new):
    connection = http.client.HTTPSConnection(urlsplit(BASE).hostname, timeout=6)
    try:
        connection.request('HEAD', quote(old), headers={'User-Agent':'EnduroHub SEO report'})
        response = connection.getresponse()
        location = response.getheader('Location') or ''
        return response.status == 301 and unquote(urljoin(BASE+quote(old),location)) == BASE+new
    finally:
        connection.close()


def load_cohort(now):
    history = STATE / COHORT_STATE
    cohort = PastRaces(COHORT_FILE, now, json.loads(history.read_text()) if history.exists() else None)
    # Missing history is valid on first install. A later reset would turn repeat
    # visits and returning PASS results into false firsts.
    for path in sorted(STATE.glob('????-??-??.json'), reverse=True):
        if path.stem < cohort.start.date().isoformat():
            break
        previous = json.loads(path.read_text()).get('cohort')
        if previous and previous['started'] == cohort.start.isoformat():
            if previous['visits'] > cohort.visited_before or previous['converted'] > cohort.indexed_before:
                raise ValueError('Past-race history behind last report')
            break
    # Preserve the normal report window even if many former addresses time out.
    rename_deadline = time.monotonic() + 60

    def verify(old, new):
        if time.monotonic() >= rename_deadline:
            cohort.rename_error = True
            return False
        try:
            return redirect_matches(old, new)
        except (OSError, ValueError, http.client.HTTPException):
            cohort.rename_error = True
            return False

    try:
        cohort.renames(race_renames(cohort.start), verify)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        cohort.rename_error = True
    return cohort


def collect_logs(data, now, cohort):
    try:
        ranges = networks()
        with subprocess.Popen(['docker','compose','exec','-T','nginx','tail','-c','268435456',
                               '/var/log/nginx/access.json'], stdout=subprocess.PIPE) as proc:
            logs = previous_day(proc.stdout, now, ranges, cohort)
            if proc.wait() == 0:
                data['logs'] = logs
    except Exception:
        data['log_error'] = True


def build_report(now):
    data = {'day':now.date().isoformat()}
    deadline = time.monotonic() + 1450
    try:
        cohort = load_cohort(now)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        cohort = None
        data['cohort_error'] = '대상 목록 또는 누적 기록 읽기 실패'
    collect_logs(data, now, cohort)
    try:
        urls = sitemap()
    except Exception:
        data['index_error'] = '실시간 사이트맵 가져오기 실패'
    else:
        try:
            collect_index(data,urls,lambda:time.monotonic()<deadline,cohort)
        except Exception:
            data['index_error'] = 'API 응답 처리 실패'
    if cohort:
        cohort.finish(data)
    return data


# Read bot credentials inside the running service. Never expose them in host
# command lines, CI logs, the report cache or a traceback.
TELEGRAM = """
import sys, os, json, urllib.request, urllib.error
try:
    url = 'https://api.telegram.org/bot' + os.environ['TELEGRAM_BOT_TOKEN'] + '/sendMessage'
    body = dict(chat_id=os.environ['TELEGRAM_CHAT_ID'], text=sys.stdin.read(), disable_web_page_preview=True)
    req = urllib.request.Request(url,data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=20) as reply:
        out = json.load(reply)
        if out.get('ok') is not True or not out.get('result',{}).get('message_id'):
            print('SEO Telegram error: invalid_ack', file=sys.stderr)
            raise ValueError('invalid_ack')
except urllib.error.HTTPError as exc:
    print(f'SEO Telegram error: HTTP {exc.code}', file=sys.stderr)
    sys.exit(1)
except Exception as exc:
    print(f'SEO Telegram error: {type(exc).__name__}', file=sys.stderr)
    sys.exit(1)
"""


def deliver(message):
    subprocess.run(['docker','compose','exec','-T',os.environ['ACTIVE_API'],'python','-c',TELEGRAM],
                   input=message.encode(), check=True, timeout=40)


def save(path, obj):
    with tempfile.NamedTemporaryFile('w',dir=STATE,delete=False) as f:
        json.dump(obj,f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def tick(now):
    day = now.date().isoformat()
    sent = STATE/(day+'.sent')
    ready = STATE/(day+'.json')
    if sent.exists() or (now.hour,now.minute) < (11,30):
        return
    if not ready.exists():
        data = build_report(now)
        if '_cohort_state' in data:
            try:
                save(STATE / COHORT_STATE, data.pop('_cohort_state'))
            except OSError:
                data['cohort_error'] = '누적 기록 저장 실패 · 다음 집계에서 중복 또는 누락 가능'
        save(ready,data)
        print('SEO prepared',day,'logs',bool(data.get('logs')),'index',data.get('index',{}).get('indexed'),
              'reason',data.get('index_error','OK'),flush=True)
    if now.hour < 12:
        return
    data = json.loads(ready.read_text())
    previous = STATE/((now.date()-timedelta(days=1)).isoformat()+'.json')
    prior = json.loads(previous.read_text()) if previous.exists() else {}
    deliver(render(data,prior))
    save(sent,{'delivered':datetime.now(KST).isoformat()})
    print('SEO Telegram confirmed',day,flush=True)


def cron_config(existing, path):
    import shlex
    if any(c in path for c in '\n\r%'):
        raise ValueError('Unsupported path')
    tag = '# endurohub-seo-daily'
    keep = ''.join(line for line in existing.splitlines(True) if not line.rstrip().endswith(tag))
    if keep and not keep.endswith('\n'):
        keep += '\n'
    cmd = f'cd {shlex.quote(path)} && /bin/bash scripts/curation/seo_daily.sh >>.deploy-backups/seo/run.log 2>&1'
    return keep + ''.join(f'{schedule} {cmd} {tag}\n' for schedule in
                          ('30 2 * * *','0,10,20,30,40,50 3,4 * * *'))


def status(now):
    """Read-only production verification without spending inspection quota or sending messages."""
    day = now.date().isoformat()
    schedule = subprocess.check_output(['crontab', '-l'], timeout=10).decode()
    expected = cron_config('', str(Path.cwd())).splitlines()
    configured = [s for s in schedule.splitlines() if s.rstrip().endswith('# endurohub-seo-daily')]
    ready = STATE / (day+'.json')
    sent = STATE / (day+'.sent')
    print('SEO status', day, 'cron', sorted(expected) == sorted(configured),
          'prepared', ready.exists(), 'telegram', sent.exists(),
          'history', (STATE / COHORT_STATE).is_file(), 'service', os.environ.get('ACTIVE_API'))
    if ready.exists():
        data = json.loads(ready.read_text())
        index = data.get('index')
        if index:
            print('SEO index', f"{index['indexed']}/{index['total']}", 'excluded', index['excluded'],
                  'unknown', index['unknown'])
        if data.get('index_error'):
            print('SEO index warning', data['index_error'])
        if data.get('cohort_error'):
            print('SEO cohort warning', data['cohort_error'])
        if data.get('cohort'):
            print('\n'.join(cohort_summary(data['cohort'])))
        else:
            print('SEO cohort unavailable')
        if sent.exists():
            print('Telegram confirmed', datetime.fromisoformat(json.loads(sent.read_text())['delivered']).isoformat())
        history = STATE / COHORT_STATE
        if history.is_file():
            stored = PastRaces(COHORT_FILE, now, json.loads(history.read_text()))
            if stored.supplement and stored.supplement['day'] == day:
                print('SEO stored supplement', stored.supplement['as_of'],
                      'preview', supplement_message(supplement_counts(stored.supplement)))
        return
    cohort = load_cohort(now)
    tracked = cohort.in_sitemap(sitemap(), BASE)
    preview_logs(now, cohort, tracked)


def preview_logs(now, cohort, tracked):
    data = {}
    collect_logs(data, now, cohort)
    cohort.finish(data)
    print('SEO targets', f'{len(set(tracked.values()))}/{len(cohort.targets)}',
          'first GET', data['cohort']['visits'], 'log_ok', data['cohort']['log_ok'],
          'log_gap', data['cohort']['log_gap'], 'as_of', now.isoformat())


def supplement(now, *, execute):
    """Reconcile the missing part of the launch-day inspection without re-sending the digest."""
    config = json.loads(COHORT_FILE.read_text())
    recovery = config['recovery']
    day = recovery['day']
    if (day != '2026-12-27' or now.astimezone(KST).date().isoformat() != day
            or (execute and now.astimezone(KST).hour < 17)):
        raise ValueError('Outside launch-day verification window')
    if not all((STATE / name).is_file() for name in (day+'.json', day+'.sent', COHORT_STATE)):
        raise ValueError('Expected delivered report and original tracking state')
    report = json.loads((STATE / (day+'.json')).read_text())
    group = report['cohort']
    index = report['index']
    if (report['day'] != day or not report.get('index_error','').startswith('HTTP 429')
            or report.get('cohort_error') or group['started'] != config['started']
            or (index['total'],index['indexed'],index['excluded'],index['unknown']) != (831,1,315,515)
            or (group['total'],group['current'],group['converted'],group['unknown']) != (523,0,0,216)):
        raise ValueError('Unexpected delivered report, refusing to replay inspections')
    positions = recovery['pending']
    if (len(positions) != group['unknown'] or len(set(positions)) != len(positions)
            or not all(type(i) is int and 0 <= i < group['total'] for i in positions)):
        raise ValueError('Invalid selection for launch-day supplement')
    pending = {config['targets'][i] for i in positions}
    cohort = load_cohort(now)
    if cohort.supplement:
        print('SEO supplement already saved')
        return
    tracked = cohort.in_sitemap(sitemap(), BASE)
    if (cohort.rename_error or len(tracked) != len(cohort.targets)
            or set(tracked.values()) != cohort.targets):
        raise ValueError('Incomplete or ambiguous URL mapping for supplement')
    urls = [url for url, key in tracked.items() if key in pending]
    print('SEO plan', f'{len(set(tracked.values()))}/{len(cohort.targets)}',
          'aliases', len(cohort.aliases), 'pending', len(urls), 'skipped', len(cohort.targets - pending))
    if not execute:
        preview_logs(now, cohort, tracked)
        return
    data = {}
    deadline = time.monotonic() + 1450
    collect_index(data, urls, lambda: time.monotonic() < deadline, cohort, include_search=False)
    if not cohort.current:
        raise RuntimeError(data.get('index_error', 'No inspection results'))
    cohort.supplement = dict(day=day, as_of=now.isoformat(), total=len(pending), results=cohort.current)
    save(STATE / COHORT_STATE, cohort.state())
    print('SEO supplement', f'{len(cohort.current)}/{len(pending)}',
          'indexed', sum(cohort.current.values()), 'unknown', len(pending)-len(cohort.current))


def install():
    if subprocess.check_output(['date','+%z']).strip() != b'+0000':
        raise RuntimeError('Expected a UTC cron host')
    old = subprocess.run(['crontab','-l'],capture_output=True,text=True,env={**os.environ,'LC_ALL':'C'})
    if old.returncode and not (old.returncode == 1 and old.stderr.startswith('no crontab for ')):
        raise RuntimeError('Cannot read existing schedule')
    new = cron_config(old.stdout,str(Path.cwd()))
    if new != old.stdout:
        save(STATE/'prior-crontab.json',old.stdout)
        subprocess.run(['crontab','-'],input=new,text=True,check=True)
    if subprocess.check_output(['crontab','-l'],text=True) != new:
        raise RuntimeError('Crontab verification failed')
    print('SEO cron verified · 11:30 prepare, 12:00 KST deliver')


def main(args):
    if args == ['install']:
        install()
    elif args == ['tick']:
        tick(datetime.now(KST))
    elif args == ['status']:
        status(datetime.now(KST))
    elif args in (['plan'], ['complete']):
        supplement(datetime.now(KST), execute=args == ['complete'])
    elif args == ['check']:
        report = build_report(datetime.now(KST))
        print(render(report,{}))
        if not report.get('logs'):
            sys.exit(1)
    else:
        sys.exit('Expected install, tick, status, plan, complete or check')


if __name__ == '__main__':
    os.umask(0o077)
    STATE.mkdir(parents=True,exist_ok=True,mode=0o700)
    main(sys.argv[1:])

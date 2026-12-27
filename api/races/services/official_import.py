"""Validate and persist a proposal from a trusted official-organizer snapshot."""
from collections import Counter
from copy import deepcopy
from datetime import date, datetime
from difflib import SequenceMatcher
from hashlib import sha256
import json
import logging
import re
from typing import Any
from unicodedata import normalize
from urllib.parse import parse_qsl, urlsplit

from django.core.exceptions import ValidationError
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from races.constants import REGIONS
from races.listing_cache import batch_listing_changes
from races.models import Race, RaceAlias
from races.services.crawl_policy import REGISTRATION_FIELDS, can_fill_registration, lock_official_imports, title_year_mismatch
from races.services.field_sources import TRACKED, remember
from races.services.instagram_review_intake import is_instagram_entry

logger = logging.getLogger(__name__)


# The API image does not contain the crawler. Keep in sync with crawler/official_*.py.
HOSTS = {
    'trail_running': {'rocknrun.kr', 'ktra.kr', 'daegwallyeongrun.com'},
    'swimming': {'www.korswim.co.kr', 'www.kjaq.kr', 'akows.com'},
    'cycling': {'www.speedagency.kr', 'bikelife.cycling.or.kr', 'www.thebike.co.kr'},
}
# These routes are the full allowlist in crawler/instagram_official.py. No domain-wide access.
EVENT_URLS = {
    'marathon': {
        'https://fest.kakaopay.com/esg/longrun/offline', 'https://www.hugrun.kr/',
        'https://heartrun.co.kr/', 'https://runnershood.com/24', 'https://cngmarathon.co.kr/ko/sub1_2.html',
    },
    'trail_running': {
        'https://www.jejuoreumtrailrunning.com/', 'https://www.jejutrail.com/',
        'https://www.osk.run/46', 'https://www.osk.run/158',
        'https://korea50k.com/racescheduleinfo', 'https://korea50k.com/ccinfo',
    },
    'swimming': {'https://www.2000sf.or.kr/game/game.php'},
    'cycling': {'https://www.binggraegranfondo.com/sub/event.html', 'https://jtvplus.com/page/01.php'},
}
GUIDE_ROUTES = {
    'cycling': (r'https://www\.xcworks\.com/sub/race\.html\?type=view&wrNo=[1-9]\d{0,7}',),
    'swimming': (
        r'https://www\.gwswim\.or\.kr/bbs/board\.php\?bo_table=501&wr_id=\d{1,9}',
        r'https://ccswim\.or\.kr/_CONTENTS/index\.php\?Sm_uid=10&BOARD_PAGE=view&B_uid=\d{1,9}',
        r'https://ulsanswimming\.com/board/notice/\d{1,10}',
        r'https://www\.djswimming\.or\.kr/default/mp2/mp2_sub3\.php\?com_board_basic=read_form&com_board_idx=\d{1,9}&com_board_id=17',
    ),
}
FIELDS = {
    'raceDate': 'race_date', 'raceEndDate': 'race_end_date', 'location': 'location',
    'registrationStart': 'registration_start', 'registrationEnd': 'registration_end',
    'distances': 'distances', 'status': 'status',
}


def select_entry(report: dict[str, Any], approval: str) -> tuple[str, dict[str, Any], datetime]:
    checked = datetime.fromisoformat(report['checked_at'])
    if (report['source'] != 'official_organizers' or report['db_write'] is not False
            or report['status'] not in ('ok', 'partial') or timezone.is_naive(checked) or checked > timezone.now()):
        raise CommandError('공식 주최사 비교가 완료된 보고서만 사용할 수 있습니다.')
    choices = [(key, entry.copy()) for key in ('new', 'changes') for entry in report[key]
               if entry.get('approval_id') == approval]
    if len(choices) != 1:
        raise CommandError('신규 또는 변경 후보 한 건의 승인 ID를 지정하세요.')
    bucket, item = choices[0]
    item.pop('approval_id')
    data = json.dumps([bucket, item], sort_keys=True, ensure_ascii=False).encode()
    if sha256(data).hexdigest()[:20] != approval:
        raise CommandError('승인 ID와 후보 내용이 일치하지 않습니다.')
    return bucket, item, checked


def validate_dates(race: Race) -> None:
    end = race.race_end_date or race.race_date
    start, close = race.registration_start, race.registration_end
    if end < race.race_date or (start and start > (close or end)) or (close and close > end):
        raise CommandError('대회 기간 또는 접수 기간이 올바르지 않습니다.')


def candidate(item: dict[str, Any]) -> Race:
    event, url = item['event'], item['source_url']
    discipline = event['discipline']
    sport = 'running' if discipline == 'marathon' else discipline
    parts = urlsplit(url)
    trusted = (parts.hostname in HOSTS.get(discipline, set()) or url in EVENT_URLS.get(discipline, set())
               or any(re.fullmatch(pattern, url) for pattern in GUIDE_ROUTES.get(discipline, ())))
    if (parts.scheme != 'https' or not trusted
            or parts.port not in (443, None) or parts.username is not None or not isinstance(item['sources'], list)
            or re.search(r'[\s\\\x00-\x1f]', url) or url not in item['sources']):
        raise CommandError('종목별 공식 주최사 URL만 허용됩니다.')
    if (event.get('registration_phase', 'unknown') not in ('general', 'unknown')
            or any(update.get('phase') == 'additional' for update in item.get('registration_updates', []))):
        raise CommandError('추가 모집은 일반 접수 정보로 반영할 수 없습니다.')
    if (event['region'] not in REGIONS or not item['organizer'].strip()
            or event['amateur_evidence'].strip() == '참가 자격 미확인'
            or any(not event[key].strip() for key in ('title', 'location', 'amateur_evidence', 'event_evidence'))):
        raise CommandError('개최 정보와 아마추어 참가 근거가 필요합니다.')
    courses = event.get('distances')
    if courses is not None and not isinstance(courses, list):
        raise CommandError('코스 목록 형식을 확인하세요.')
    for course in courses or []:
        fee = course['fee']
        if (set(course) != {'name', 'fee'} or not course['name'].strip()
                or re.fullmatch(r'[\d\s]*:[\d:\s]*|km?|m', course['name'].strip(), re.I)
                or (fee is not None and (type(fee) is not int or not 0 <= fee <= 10_000_000))):
            raise CommandError('코스와 참가비를 확인하세요.')

    def optional_date(key: str) -> date | None:
        return date.fromisoformat(event[key]) if event.get(key) is not None else None

    race = Race(
        title=event['title'], sport=sport, location=event['location'], region=event['region'],
        race_date=date.fromisoformat(event['event_date']), race_end_date=optional_date('event_end_date'),
        registration_start=optional_date('registration_start'), registration_end=optional_date('registration_end'),
        # Race.save derives distance_meter in place. Keep the checksummed report immutable on retry.
        distances=deepcopy(courses), organizer=item['organizer'],
        source='official_organizer', source_url=url, official_url=url,
    )
    validate_dates(race)
    status = event['registration_status']
    if status not in ('open', 'closed', 'sold_out', 'unknown', 'upcoming'):
        raise CommandError('접수 상태를 확인하세요.')
    if status in ('closed', 'sold_out'):
        if not (event.get('registration_status_evidence') or '').strip():
            raise CommandError('마감 근거가 필요합니다.')
        if (race.race_end_date or race.race_date) >= timezone.localdate():
            race.status = 'registration_closed'
    return race


def url_key(url: str | None) -> tuple[Any, ...] | None:
    try:
        parts = urlsplit(url or '')
        if parts.hostname and parts.scheme in ('http', 'https'):
            query = sorted((k, v) for k, v in parse_qsl(parts.query) if not k.startswith('utm_'))
            return parts.hostname.removeprefix('www.'), parts.path.rstrip('/'), query
    except ValueError:
        pass
    return None


def same_title(proposal: Race, other: Race) -> bool:
    # Match the preview's title and edition/number checks, including older running records.
    def key(text: str) -> tuple[str, list[str]]:
        text = normalize('NFKC', text).casefold().strip()
        text = re.sub(r'\s*\(\s*(?:접수\s*)?마감\s*\)$', '', text).strip().removesuffix('대회').rstrip()
        text = re.sub(rf'^(?:{proposal.race_date.year}\s*년?\s+)|(?:\s+{proposal.race_date.year}\s*년?)$', '', text)
        return ''.join(c for c in text if c.isalnum()), re.findall(r'\d+(?:[.,]\d+)?', text)

    first, numbers = key(proposal.title)
    second, other_numbers = key(other.title)
    if not first or not second or numbers != other_numbers:
        return False
    return first == second or (
        min(len(first), len(second)) >= 12 and SequenceMatcher(None, first, second, autojunk=False).ratio() >= .93
    )


def matching(proposal: Race, *, automatic: bool = False) -> list[Race]:
    sports = [proposal.sport] + (['running'] if proposal.sport == 'trail_running' else [])
    if automatic and proposal.sport == 'running':
        sports.append('trail_running')
    start, end = proposal.race_date, proposal.race_end_date or proposal.race_date
    key = url_key(proposal.source_url)
    urls = RaceAlias.objects.exclude(source_url='').values_list('source_url', flat=True)
    if any(url_key(url) == key for url in urls):
        raise CommandError('이미 병합한 대회의 출처입니다.')
    window = (Q(race_date__year=start.year) | Q(race_date__range=(start, end))
              | Q(race_date__lte=end, race_end_date__gte=start))
    rows = Race.objects.filter(window, sport__in=sports).only(
        'title', 'race_date', 'race_end_date', 'source_url', 'official_url', 'sport', 'source',
    )
    matches = []
    for row in rows:
        overlap = row.race_date <= end and start <= (row.race_end_date or row.race_date)
        direct = key in (url_key(row.source_url), url_key(row.official_url))
        title_match = (automatic or direct or overlap) and same_title(proposal, row)
        if direct or title_match:
            if not direct or row.sport != proposal.sport or not title_match:
                raise CommandError('중복 가능성이 있는 기존 대회입니다.')
            matches.append(row)
    return matches


def current(race: Race, field: str) -> Any:
    value = getattr(race, field)
    if field == 'distances' and value:
        return [{k: v for k, v in course.items() if k != 'distance_meter'} for course in value]
    return value.isoformat() if isinstance(value, date) else value


def prepare(bucket: str, item: dict[str, Any], checked: datetime, apply: bool, *,
            automatic: bool = False) -> tuple[Race, list[str] | None]:
    proposal = candidate(item)
    changes, matches = item['changes'], item['matches']
    if bucket == 'new':
        proposal.slug = Race.generate_unique_slug(proposal.title)
    existing = matching(proposal, automatic=automatic)
    if bucket == 'new':
        if matches != [] or changes != {} or len(existing) > 1:
            raise CommandError('신규 후보의 대조 결과가 올바르지 않습니다.')
        if existing:
            row = existing[0]
            fields = [*FIELDS.values(), 'title', 'organizer', 'region', 'source', 'source_url', 'official_url']
            if any(current(row, field) != current(proposal, field) for field in fields):
                raise CommandError('기존 대회와 중복됩니다. 다시 비교하세요.')
            return row, []
        proposal.full_clean()
        return proposal, None

    if not changes or len(matches) != 1 or len(existing) != 1 or existing[0].pk != matches[0]['id']:
        raise CommandError('변경 대상이 고유하지 않거나 사라졌습니다.')
    rows = Race.objects.select_for_update() if apply else Race.objects.all()
    race = rows.get(pk=existing[0].pk)
    match = matches[0]
    if (race.title != match['title'] or race.slug != match['slug'] or race.sport != match['sport']
            or race.sport != proposal.sport or not same_title(proposal, race)
            or url_key(proposal.source_url) not in (url_key(race.source_url), url_key(race.official_url))):
        raise CommandError('비교 이후 대회 정보가 바뀌었습니다.')

    updates = []
    for name, diff in changes.items():
        field = FIELDS[name]
        desired = current(proposal, field)
        if desired is None or diff['new'] != desired or diff['old'] == desired:
            raise CommandError('승인 내용과 공식 정보가 다릅니다.')
        old = race.computed_status if field == 'status' else current(race, field)
        if old == desired:
            continue
        if (old != diff['old'] or (field == 'distances' and old)
                or (field == 'status' and old not in ('registration_open', 'upcoming'))):
            raise CommandError('변경 전 값이 다릅니다. 다시 비교하세요.')
        updates.append(field)
    if not updates:
        return race, []
    if (checked < race.updated_at or race.race_date.isoformat() != match['raceDate'] or len(updates) != len(changes)):
        raise CommandError('비교 이후 대회가 수정되었습니다. 다시 비교하세요.')
    if (not race.auto_update_enabled or race.verified_at or race.source == 'manual' or race.status
            or race.computed_status == 'cancelled' or set(updates).intersection(race.locked_fields or [])
            or (race.registration_phases and {'registration_start', 'registration_end'}.intersection(updates))):
        raise CommandError('수동 관리 또는 잠금 항목은 변경할 수 없습니다.')
    if automatic:
        dates = {field: getattr(proposal, field) for field in updates}
        if (race.race_date != proposal.race_date
                or (race.race_end_date or race.race_date) != (proposal.race_end_date or proposal.race_date)
                or any(getattr(proposal, field) not in (None, getattr(race, field))
                       for field in REGISTRATION_FIELDS.difference(dates))
                or not can_fill_registration(race, dates)):
            raise CommandError('기존 대회는 비어 있는 접수일만 자동으로 보완합니다.')
    for field in updates:
        setattr(race, field, getattr(proposal, field))
    validate_dates(race)
    race.full_clean()
    return race, updates


def _check_automatic(report: dict[str, Any], item: dict[str, Any], checked: datetime) -> None:
    event = item['event']
    today = timezone.localdate()
    if title_year_mismatch(event['title'], date.fromisoformat(event['event_date'])):
        raise CommandError('대회명과 개최 연도가 일치하지 않습니다.')
    if (timezone.localdate(checked) != today or item.get('reason')
            or date.fromisoformat(event.get('event_end_date') or event['event_date']) < today
            or re.search(r'취소|연기|미정|미확정|추가\s*(모집|접수)', event['title'])
            or re.search(r'미정|미확정|추후\s*(공지|안내)', event['location'])):
        raise CommandError('당일 확인된 확정 대회만 자동 반영합니다.')
    for update in item.get('registration_updates', []):
        if any(update.get(key) and event.get('registration_' + key)
               and update[key] != event['registration_' + key] for key in ('start', 'end')):
            raise CommandError('공식 안내와 게시물의 접수 날짜가 다릅니다.')
    # Different dates can put reports about one event in separate comparison buckets.
    key = url_key(item['source_url'])
    proposal = Race(title=event['title'], race_date=date.fromisoformat(event['event_date']))
    for bucket in ('new', 'changes', 'review', 'duplicates', 'issues'):
        for other in report.get(bucket, []):
            if other.get('approval_id') == item['approval_id']:
                continue
            fields = other.get('event') or other
            if (url_key(other.get('source_url')) == key
                    or (fields.get('discipline') == event['discipline'] and fields.get('title')
                        and same_title(proposal, Race(title=fields['title'])))):
                raise CommandError('같은 대회에 대한 다른 공지를 확인하세요.')


@transaction.atomic
def process_entry(report: dict[str, Any], approval: str, *, apply: bool,
                  automatic: bool = False) -> tuple[str, Race, list[str] | None]:
    bucket, item, checked = select_entry(report, approval)
    if (apply or automatic) and is_instagram_entry(item):
        raise CommandError('인스타그램 후보는 관리자 검토 화면에서 승인해 주세요.')
    if automatic:
        _check_automatic(report, {**item, 'approval_id': approval}, checked)
    if apply:
        lock_official_imports()
    race, fields = prepare(bucket, item, checked, apply, automatic=automatic)
    if apply and fields != []:
        race.save(update_fields=[*fields, 'updated_at'] if fields else None)
        observed = fields or [name for name in TRACKED if getattr(race, name, None) not in (None, '', [])]
        remember(race, observed, 'official', item['source_url'])
    return bucket, race, fields


@batch_listing_changes()
def import_scheduled(report: dict[str, Any]) -> dict[str, Any]:
    """Keep the saved report intact. Only successful imports leave the mail queue."""
    remaining = {**report, 'new': [], 'changes': []}
    metrics: dict[str, Counter[str]] = {}
    for bucket in ('new', 'changes'):
        for entry in report.get(bucket, []):
            totals = metrics.setdefault((entry.get('event') or {}).get('discipline', 'unknown'), Counter())
            if is_instagram_entry(entry):
                totals['deferred'] += 1
                remaining[bucket].append(entry)
                continue
            try:
                _, race, fields = process_entry(report, entry['approval_id'], apply=True, automatic=True)
            except (CommandError, ValidationError, Race.DoesNotExist, IntegrityError,
                    AttributeError, KeyError, TypeError, ValueError) as exc:
                logger.info('Official auto-import deferred: %s (%s)', entry.get('approval_id'), type(exc).__name__)
                totals['deferred'] += 1
                remaining[bucket].append(entry)
            else:
                totals['created' if fields is None else 'updated' if fields else 'unchanged'] += 1
                logger.info('Official auto-import %s race=%s approval=%s fields=%s',
                            bucket, race.pk, entry['approval_id'], fields)
    for sport, totals in metrics.items():
        logger.info('race_crawl source=official_db sport=%s created=%d updated=%d unchanged=%d deferred=%d',
                    sport, totals['created'], totals['updated'], totals['unchanged'], totals['deferred'])
    return remaining

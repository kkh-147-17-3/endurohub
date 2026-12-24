"""Admin-only digest of outstanding race decisions. Never accept a recipient from a report."""
from collections import Counter, defaultdict
from datetime import date, datetime
import hashlib
import json
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives, get_connection
from django.core.validators import URLValidator, validate_email
from django.template.loader import render_to_string
from django.utils import timezone

from .constants import SPORT_LABELS, STATUS_LABELS
from .models import RacePendingChange
from .pending_comparison import comparison_data


class ReviewMailError(RuntimeError):
    """Safe to log and retry without exposing SMTP or API credentials."""


_BUCKETS = {
    'pending': '변경 승인 대기', 'instagram_review': '인스타그램 검토 대기',
    'review': '확인 필요', 'duplicates': '중복 후보',
    'new': '신규 후보', 'changes': '변경 후보', 'issues': '수집 오류',
}
_SOURCES = {
    'official_organizers': '주최사·접수처 대회 수집',
    'instagram_business_discovery': '인스타그램 대회 수집',
    'triathlon': '대한철인3종협회',
    'triathlon_federation': '대한철인3종협회',
    'race_pending_changes': '관리자 변경 요청',
    'marathon_crawler': '로드런 마라톤 수집',
    'reg_status': '공식 페이지 마감 확인',
}
_CRAWL_SOURCES = {
    'official_organizers', 'instagram_business_discovery', 'triathlon', 'triathlon_federation', 'marathon_crawler',
}
_SPORTS = {**SPORT_LABELS, 'marathon': '마라톤', 'duathlon': '듀애슬론', 'aquathlon': '아쿠아슬론'}
_STATUS = {**STATUS_LABELS, 'open': '접수 중', 'closed': '접수 마감', 'sold_out': '정원 마감'}
_FIELDS = {**RacePendingChange.FIELD_LABELS, 'status': '상태', 'registration_status': '접수 상태'}
_VALIDATE_URL = URLValidator(schemes=['http', 'https'])
_SECRET = re.compile(
    r'(?i)(?:\bBearer\s+|(?:access_token|authorization|api[_-]?key|password|token|secret)\s*[:=]\s*|'
    r'\bsk-(?:proj-)?[a-z0-9_-]{12,}|\bEAA[a-z0-9]{20,})'
)
# Only preserve public navigation identifiers, never signed URL parameters.
_QUERY = {'tourcd', 'mode', 'game_code', 'r_idx', 'wr_id', 'bo_table', 'page', 'idx', 'sYear', 'id', 'no', 'submode', 'field'}
_SNOOZE = 7 * 24 * 60 * 60


def _public_link(value: Any) -> str:
    if not isinstance(value, str) or re.search(r'[\s\\\x00-\x1f]', value):
        return ''
    try:
        _VALIDATE_URL(value)
        parsed = urlsplit(value)
        host = (parsed.hostname or '').rstrip('.').lower()
        if (parsed.username is not None or parsed.port not in (None, 80, 443)
                or not re.fullmatch(r'[\w.-]+\.[a-z]{2,}', host)
                or host.endswith(('.localhost', '.internal', '.local', '.lan', '.home', '.invalid',
                                  '.fbcdn.net', '.cdninstagram.com'))
                or _SECRET.search(parsed.path)):
            return ''
        public_query = [(key, part) for key, part in parse_qsl(parsed.query)
                        if key in _QUERY and re.fullmatch(r'[\w.-]{1,50}', part) and not _SECRET.search(part)]
        return urlunsplit((parsed.scheme, host, parsed.path, urlencode(sorted(public_query)), ''))
    except (ValueError, ValidationError):
        return ''


def _text(value: Any) -> str:
    """Flatten untrusted fields for both formats. HTML escaping happens in the template."""
    if value is None or value == '':
        return '—'
    if isinstance(value, (list, dict)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    text = ' '.join(str(value).split())
    text = re.sub(r'https?://[^\s"<>]+', lambda m: _public_link(m[0]) or '[링크 생략]', text, flags=re.I)
    if _SECRET.search(text):
        return '[민감 정보 생략]'
    return text[:1000] + ('…' if len(text) > 1000 else '')


def _cell_text(header: str, value: str | None) -> str | None:
    if value is None:
        return None
    if _SECRET.search(header + '='):
        return '[민감 정보 생략]'
    if header == '참가비 옵션' and '\n' in value and not _SECRET.search(value):
        return '\n'.join(_text(line) for line in value.splitlines())[:1000]
    return _text(value)


def _comparison(field: str, label: str, diff: dict[str, Any]) -> dict[str, Any]:
    data = comparison_data(field, diff.get('old'), diff.get('new'))
    if data is None:
        return {'label': label, 'rows': [(label, '', [('', _text(diff.get('old')), _text(diff.get('new')))])]}
    if not data['rows']:
        message = '변경된 종목 없음' if field == 'distances' else '없음'
        return {'label': label, 'rows': [(label, '', [('', message, message)])]}
    rows = []
    for cells in data['rows']:
        title = label
        distance = ''
        values = []
        for header, (old, new) in zip(data['headers'], cells):
            if old == new == '—':
                continue
            if field == 'distances' and header == '종목':
                if old == new:
                    title = _text(old)
                    continue
                title = '종목 추가' if old is None else '종목 삭제'
            if field == 'distances' and header == '거리' and old == new:
                distance = _text(old)
                continue
            caption = '' if header in ('내용', '종목') else _text(header)
            values.append((caption, _cell_text(header, old), _cell_text(header, new)))
        rows.append((title, distance, values))
    return {'label': label, 'rows': rows}


def _card(bucket: str, entry: dict[str, Any]) -> dict[str, Any]:
    event = entry.get('event') or entry
    sport = _SPORTS.get(event.get('discipline', ''), '')
    title = _text(event.get('title') or entry.get('title') or '대회 정보 확인')
    start = event.get('event_date') or event.get('race_date')
    end = event.get('event_end_date') or event.get('race_end_date')
    details: list[str] = []
    changes = entry.get('changes', {})
    digest_only: set[int] = set()
    if start:
        period = _text(start) + (f' ~ {_text(end)}' if end and end != start else '')
        details.append(period + (f' · {_text(event["location"])}' if event.get('location') else ''))
    if entry.get('external_id'):
        details.append(f'대회 번호  {_text(entry["external_id"])}')
    if entry.get('username'):
        details.append(f'계정  @{_text(entry["username"])}')
    if entry.get('organizer'):
        details.append(f'주최·출처  {_text(entry["organizer"])}')
    if entry.get('reporters'):
        details.append('게시 계정  ' + ', '.join(sorted({'@' + _text(name).lstrip('@') for name in entry['reporters']})))
    if event.get('registration_start') or event.get('registration_end') or event.get('registration_phase') == 'additional':
        label = '추가 접수' if event.get('registration_phase') == 'additional' else '접수'
        details.append(f'{label}  {_text(event.get("registration_start"))} ~ {_text(event.get("registration_end"))}')
    if event.get('registration_status') in _STATUS:
        details.append(_STATUS[event['registration_status']])
    courses = []
    for course in event.get('distances') or []:
        if isinstance(course, dict):
            fee = course.get('fee')
            courses.append(_text(course.get('name')) + (f' {fee:,}원' if isinstance(fee, int) else ''))
    if courses:
        if 'distances' in changes:
            digest_only.add(len(details))
        details.append('종목  ' + ' · '.join(courses))
    if reason := entry.get('reason') or entry.get('message'):
        if entry.get('pending_id') and _public_link(entry.get('admin_url')) and any(
            reason == f'{RacePendingChange.FIELD_LABELS.get(key, key)} 변경을 승인하거나 거부해 주세요.'
            for key in changes
        ):
            digest_only.add(len(details))
        details.append(_text(reason))
    if evidence := event.get('amateur_evidence') or event.get('evidence'):
        details.append(f'참가 근거  {_text(evidence)}')
    for match in entry.get('matches', []):
        day = match.get('race_date') or match.get('raceDate')
        details.append(f'기존 대회 #{_text(match.get("id"))}  {_text(match.get("title"))} · {_text(day)}')
    comparisons = []
    for field, diff in sorted(changes.items()):
        key = re.sub(r'([A-Z])', r'_\1', field).lower()
        label = _FIELDS.get(key, _text(field))
        comparisons.append(_comparison(key, label, diff))
        digest_only.add(len(details))
        details.append(f'{label}  {_text(diff.get("old"))} → {_text(diff.get("new"))}')
    if entry.get('approval_id'):
        details.append(f'승인 ID  {_text(entry["approval_id"])}')
    if entry.get('pending_id'):
        if comparisons:
            digest_only.add(len(details))
        details.append(f'변경 요청 #{_text(entry["pending_id"])}')
    urls = [entry.get('source_url'), event.get('source_url'), event.get('evidence_url'),
            entry.get('verification_url'), event.get('registration_url'), *entry.get('sources', [])]
    for update in entry.get('registration_updates', []):
        phase = {'additional': '추가 접수', 'general': '일반 접수'}.get(update.get('phase', ''), '접수 공지')
        status = _STATUS.get(update.get('status', ''), '상태 미확인')
        details.append(f'{phase}  {_text(update.get("start"))} ~ {_text(update.get("end"))} · {status}')
        urls.append(update.get('source_url'))
    links = sorted({safe for url in urls if (safe := _public_link(url))})
    card: dict[str, Any] = {
        'category': _BUCKETS[bucket], 'title': f'[{sport}] {title}' if sport else title, 'details': details,
        'admin_url': _public_link(entry.get('admin_url')), 'links': links,
    }
    if comparisons:
        # Preserve the pre-redesign cache key so an update cannot resend pending requests.
        card['digest'] = _digest(card)
        card['details'] = [line for i, line in enumerate(details) if i not in digest_only]
        card['comparisons'] = comparisons
        if entry.get('pending_id'):
            card['request_id'] = _text(entry['pending_id'])
    return card


def _historical(entry: dict[str, Any], today: date) -> bool:
    """Skip a candidate only when both the proposal and every known DB match have ended."""
    event = entry.get('event') or entry
    try:
        for row in (event, *entry.get('matches', [])):
            start = row.get('event_date', row.get('race_date', row.get('raceDate')))
            end = row.get('event_end_date', row.get('race_end_date', row.get('raceEndDate')))
            first = date.fromisoformat(start)
            last = date.fromisoformat(end) if end is not None else first
            if not first <= last < today:
                return False
        # Match summaries may omit the old end date of a multi-day race.
        for field in ('raceDate', 'raceEndDate', 'race_date', 'race_end_date'):
            old = entry.get('changes', {}).get(field, {}).get('old')
            if old is not None and date.fromisoformat(old) >= today:
                return False
    except (TypeError, ValueError):
        return False  # Missing or invalid dates still need review.
    return True


def _cards(report: dict[str, Any]) -> list[dict[str, Any]]:
    today = timezone.localdate() if report.get('source') in _CRAWL_SOURCES else None
    cards = [_card(bucket, entry) for bucket in _BUCKETS if bucket != 'issues'
             for entry in report.get(bucket, [])
             if bucket == 'pending' or today is None or not _historical(entry, today)]
    failures: dict[str, set[str]] = defaultdict(set)
    for issue in report.get('issues', []):
        if issue.get('kind') == 'filtered':
            continue
        if issue.get('kind') == 'uncertain':
            if today is not None and _historical(issue, today):
                continue
            title, sep, reason = str(issue.get('message', '')).partition(' · ')
            if sep and not issue.get('title'):
                issue = {**issue, 'title': title, 'message': reason}
            cards.append(_card('review', issue))
        elif issue.get('username') and not issue.get('source_url'):
            failures[_text(issue.get('message'))].add('@' + _text(issue['username']))
        else:
            cards.append(_card('issues', issue))
    for message, accounts in failures.items():
        item = _card('issues', {'title': '인스타그램 계정 조회', 'message': message})
        item['details'].append(', '.join(sorted(accounts)))
        cards.append(item)
    if not cards and report.get('status') in ('failed', 'blocked'):
        cards.append(_card('issues', {'title': '대회 수집을 완료하지 못했습니다. 작업 로그를 확인하세요.'}))
    return cards


def _deliver(cards: list[dict[str, Any]], recipient: str, report: dict[str, Any]) -> None:
    smtp = settings.EMAIL_BACKEND == 'django.core.mail.backends.smtp.EmailBackend'
    if smtp and not (settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD):
        raise ReviewMailError('관리자 메일 SMTP 설정을 확인하세요.')
    source_key = _text(report.get('source') or '대회 수집')
    source = _SOURCES.get(source_key, source_key)
    checked = ''
    if report.get('checked_at'):
        checked = _text(report['checked_at'])
        try:
            stamp = datetime.fromisoformat(checked)
            if timezone.is_aware(stamp):
                checked = timezone.localtime(stamp).strftime('%Y.%m.%d %H:%M %Z')
        except ValueError:
            pass
    totals = Counter(c['category'] for c in cards)
    summary = ' · '.join(f'{name} {count}건' for name, count in totals.items())
    errors = totals[_BUCKETS['issues']]
    decisions = len(cards) - errors
    subjects = []
    if decisions:
        subjects.append(f'대회 검토 대기 {decisions}건')
    if errors:
        subjects.append(f'수집 오류 {errors}건')
    subject = '[엔듀로허브] ' + ' · '.join(subjects)
    lines = [subject, summary, source + (f' · {checked}' if checked else '')]
    notice = _text(report['notice']) if report.get('notice') else ''
    if notice:
        lines.append(notice)
    for item in cards:
        lines.extend(['', f"[{item['category']}] {item['title']}", *item['details']])
        if item.get('request_id'):
            lines.append(f"변경 요청 #{item['request_id']}")
        for change in item.get('comparisons', []):
            for title, distance, values in change['rows']:
                if distance:
                    title += f' ({distance})'
                parts = []
                for label, old, new in values:
                    value = new if old == new else f'{old or "—"} → {new or "—"}'
                    parts.append(f'{label} {value}' if label else value)
                lines.append(title + '  ' + ' · '.join(parts))
        if item['admin_url']:
            lines.append(f"관리자 검토  {item['admin_url']}")
        lines.extend(item['links'])
    html = render_to_string('emails/race_review.html', {
        'cards': cards, 'summary': summary, 'source': source, 'checked': checked, 'notice': notice,
        'heading': ' · '.join(subjects), 'header_meta': '운영 리포트', 'multiple_categories': len(totals) > 1,
    })
    message = EmailMultiAlternatives(
        subject=subject, body='\n'.join(lines), to=[recipient], from_email=settings.DEFAULT_FROM_EMAIL,
        connection=get_connection(timeout=30) if smtp else None,
    )
    message.attach_alternative(html, 'text/html')
    if message.send(fail_silently=False) != 1:
        raise ReviewMailError('관리자 검토 메일을 전송하지 못했습니다.')


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def send_review_report(report: dict[str, Any], *, force: bool = False) -> bool:
    """Send each decision once per week, including changed items in previously delivered reports."""
    try:
        cards = _cards(report)
        if not cards:
            return False
        recipient = settings.CRAWL_REPORT_EMAIL.strip()
        validate_email(recipient)
        prefix = 'race-review:' + _digest([recipient, report.get('source')]) + ':'
        keyed = {prefix + (card.get('digest') or _digest(card)): card for card in cards}
        lock, owner = prefix + 'lock', uuid4().hex
        if not cache.add(lock, owner, timeout=180):
            raise ReviewMailError('다른 작업에서 관리자 검토 메일을 전송 중입니다.')
        try:
            if not force:
                for key in cache.get_many(list(keyed)):
                    keyed.pop(key)
            if not keyed:
                return False
            _deliver(list(keyed.values()), recipient, report)
            cache.set_many(dict.fromkeys(keyed, True), timeout=_SNOOZE)
            return True
        finally:
            if cache.get(lock) == owner:
                cache.delete(lock)
    except ReviewMailError:
        raise
    except Exception:
        raise ReviewMailError('관리자 메일 전송에 실패했습니다. 수신자, 메일 서버와 캐시를 확인하세요.') from None

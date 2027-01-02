"""접수 마감상태 자동 갱신 — 마감 전 대회의 공식 페이지를 읽어 접수마감 여부를 판정하고 반영.

흐름:
  1. 마감 전(upcoming/registration_open) + official_url/source_url 있는 대회를 ORM으로 조회
  2. 페이지 텍스트 추출(httpx + BS4) → LLM 판정 (closed / reg_close / evidence)
  3. 원문에 있는 마감 근거를 확인한 뒤 일정이 충돌하지 않을 때만 마감 처리
     - 기존 마감일 변경은 검토 대기, 잘못된 기간은 알림만 전송

신뢰도 설계 (nl_search와 동일 원칙 — LLM 출력은 신뢰하지 않는다):
  - closed=true 는 evidence(원문 인용)가 페이지 텍스트에 실제로 존재할 때만 인정.
    환각 인용은 기계적으로 기각된다.
  - 확신이 없으면 closed=false 로 답하도록 지시 — 못 잡은 마감(false negative)은
    다음 날 재시도 + registration_end 기반 computed_status 가 자연 복구하므로
    false positive 억제에만 집중한다.
"""
import json
import logging
import re
from datetime import date, datetime
from typing import Any

import httpx
from bs4 import BeautifulSoup
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from races.models import Race, RacePendingChange, RaceQuerySet
from races.constants import SCHEDULE_REVIEW_FIELDS
from races.services.crawl_policy import SCHEDULE_FIELDS, can_fill_registration
from races.services.field_sources import is_roadrun, owner, remember, supersede_roadrun

logger = logging.getLogger(__name__)

PAGE_TEXT_LIMIT = 6000   # LLM에 넘길 페이지 텍스트 최대 길이
MIN_PAGE_TEXT = 200      # 이보다 짧으면 에러/빈 페이지로 보고 판정하지 않는다
MIN_EVIDENCE = 5         # 근거 인용문 최소 길이 (이보다 짧으면 근거로 인정 안 함)

_SYSTEM_PROMPT = (
    '너는 대회 접수 페이지를 읽고 참가신청(접수)이 마감되었는지 판정하는 검수자다. '
    "페이지 원문에 '접수마감', '신청마감', '마감되었습니다', '접수 종료', '조기 마감', "
    "'closed', 'sold out' 등 명시적 근거가 있을 때만 closed=true 로 판정한다. "
    "선착순 마감 '예고', 마감 '임박', 접수 기간이 아직 남은 경우는 closed=false. "
    'JSON 객체로만 응답하고 다른 텍스트는 출력하지 마라.\n'
    '출력 형식: {"closed": true|false, "reg_close": "YYYY-MM-DD 또는 null", "evidence": "근거 문구"}\n'
    '- closed=true 라면 근거가 된 문구를 evidence에 페이지 원문 그대로(수정 없이) 인용한다.\n'
    '- 페이지에서 접수 마감일을 확인할 수 있으면 reg_close에 적는다 (불명확하면 null).\n'
    '- 확신이 없으면 반드시 closed=false 로 답한다.'
)

_VERDICT_SCHEMA = {
    'type': 'object',
    'properties': {
        'closed': {'type': 'boolean'},
        'reg_close': {'type': ['string', 'null']},
        'evidence': {'type': 'string'},
    },
    'required': ['closed', 'reg_close', 'evidence'],
    'additionalProperties': False,
}


def fetch_page_text(url: str) -> str:
    """페이지의 정제된 텍스트를 반환한다."""
    resp = httpx.get(url, timeout=10, follow_redirects=True,
                     headers={'User-Agent': 'Mozilla/5.0 (compatible; EnduroHubBot/1.0)'})
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, 'html.parser')
    for t in soup(['script', 'style', 'noscript', 'svg']):
        t.decompose()
    return soup.get_text(' ', strip=True)[:PAGE_TEXT_LIMIT]


def _call_anthropic(system_prompt: str, user_message: str) -> str | None:
    try:
        import anthropic
    except ImportError:
        logger.warning('reg_status: anthropic SDK not installed')
        return None
    try:
        client = anthropic.Anthropic(api_key=settings.LLM_API_KEY).with_options(
            timeout=max(settings.LLM_TIMEOUT, 30)
        )
        resp = client.messages.create(
            model=settings.LLM_MODEL or 'claude-opus-4-8',
            max_tokens=400,
            system=system_prompt,
            messages=[{'role': 'user', 'content': user_message}],
        )
        for block in resp.content:
            if getattr(block, 'type', None) == 'text':
                block_text: str | None = getattr(block, 'text', None)
                if block_text:
                    return block_text
        return None
    except Exception as exc:  # noqa: BLE001
        logger.warning('reg_status Anthropic call failed: %s', exc)
        return None


def _call_openai(system_prompt: str, user_message: str) -> str | None:
    url = f'{settings.LLM_BASE_URL}/chat/completions'
    # gpt-5 계열은 max_tokens/temperature 를 거부한다 — max_completion_tokens 사용,
    # temperature 미전송. reasoning 토큰이 완성 한도를 잠식하므로 여유 있게 잡는다.
    payload = {
        'model': settings.LLM_MODEL or settings.DEFAULT_OPENAI_MODEL,
        'max_completion_tokens': 2048,
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_message},
        ],
    }
    if settings.LLM_JSON_MODE == 'json_schema':
        payload['response_format'] = {
            'type': 'json_schema',
            'json_schema': {'name': 'reg_close_verdict', 'strict': True, 'schema': _VERDICT_SCHEMA},
        }
    elif settings.LLM_JSON_MODE == 'json_object':
        payload['response_format'] = {'type': 'json_object'}
    headers = {
        'Authorization': f'Bearer {settings.LLM_API_KEY}',
        'Content-Type': 'application/json',
    }
    try:
        resp = httpx.post(url, json=payload, headers=headers,
                          timeout=max(settings.LLM_TIMEOUT, 20))
        resp.raise_for_status()
        data = resp.json()
        content: str = data['choices'][0]['message']['content']
        return content
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        body = getattr(getattr(exc, 'response', None), 'text', '')
        logger.warning('reg_status LLM call failed: %s %s', exc, body[:200])
        return None


def _parse_verdict(raw: str) -> dict[str, Any] | None:
    """LLM 응답에서 판정 JSON 추출. 코드펜스/잡텍스트 방어. 실패 시 None."""
    try:
        t = re.sub(r'^```(?:json)?|```$', '', raw.strip(), flags=re.IGNORECASE).strip()
        a, b = t.find('{'), t.rfind('}')
        if a == -1 or b == -1:
            return None
        obj = json.loads(t[a:b + 1])
    except (ValueError, TypeError):
        return None
    if not isinstance(obj, dict) or not isinstance(obj.get('closed'), bool):
        return None
    evidence = obj.get('evidence')
    raw_close = obj.get('reg_close')
    reg_close = _parse_close_date(raw_close) if isinstance(raw_close, str) else None
    return {
        'closed': obj['closed'],
        'evidence': evidence.strip() if isinstance(evidence, str) else '',
        'reg_close': reg_close,
        'invalid_reg_close': raw_close is not None and reg_close is None,
    }


def _parse_close_date(value: str) -> date | None:
    """YYYY-MM-DD 검증 + 상식 범위(오늘 기준 ±2년) 밖이면 버린다."""
    try:
        d = datetime.strptime(value.strip(), '%Y-%m-%d').date()
    except (ValueError, AttributeError):
        return None
    today = timezone.localdate()
    if abs((d - today).days) > 730:
        return None
    return d


_WS = re.compile(r'\s+')
_DAY = r'(?:\d{4}\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일|\d{4}\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2})(?!\d)'
_TIME = r'(?:\s*\([월화수목금토일](?:요일)?\))?(?:\s+\d{1,2}(?::\d{2}|시))?'
_DEADLINE = re.compile(
    rf'(?:참가\s*)?(?:접수|신청|등록|registration)\s*'
    rf'(?:(?:마감|종료)(?:일시?|시간)?|deadline|closes?|'
    rf'(?:기간|일정|period)?\s*[:：]?\s*(?P<start>{_DAY}){_TIME}\s*(?:[~∼〜–—-]|부터|to))'
    rf'\s*[:：]?\s*(?P<end>{_DAY})', re.I,
)
_OTHER_WINDOW = re.compile(r'(?:환불|취소|변경|추가|사전|대기|단체|\d+\s*차)\s*$')


def _evidence_in_page(evidence: str, page_text: str) -> bool:
    """근거 인용문이 페이지에 실제로 존재하는지 검증 — LLM 환각 인용을 기각하는 안전망."""
    ev = _WS.sub(' ', evidence).strip()
    if len(ev) < MIN_EVIDENCE:
        return False
    return ev in _WS.sub(' ', page_text)


def _confirmed_deadline(close: date, page_text: str) -> bool:
    """Require an explicit deadline or the end of a registration window, including the year."""
    def day(text: str) -> date:
        return date(*map(int, re.findall(r'\d+', text)))

    found = False
    for match in _DEADLINE.finditer(page_text):
        if _OTHER_WINDOW.search(page_text[:match.start()]):
            continue
        try:
            if day(match['end']) != close or (match['start'] and day(match['start']) > close):
                return False  # Conflicting deadlines or a reversed window.
        except ValueError:
            return False
        found = True
    return found


def _judge(race: Race, page_text: str) -> dict[str, Any] | None:
    """페이지 텍스트를 근거로 접수마감 여부를 LLM 판정. 실패 시 None."""
    user = (
        f'오늘 날짜: {timezone.localdate().isoformat()}\n'
        f'대회명: {race.title}\n'
        f'대회일: {race.race_date}\n'
        f'DB상 접수 마감일: {race.registration_end or "미상"}\n\n'
        f'--- 페이지 원문 ---\n{page_text}'
    )
    raw: str | None
    if settings.LLM_PROVIDER == 'anthropic':
        raw = _call_anthropic(_SYSTEM_PROMPT, user)
    else:
        raw = _call_openai(_SYSTEM_PROMPT, user)
    return _parse_verdict(raw) if raw else None


def _target_races() -> RaceQuerySet[Race]:
    """마감 전 + 아직 안 끝난 + 확인할 URL이 있는 대회들."""
    today = timezone.localdate()
    not_finished = Q(race_end_date__gte=today) | Q(race_end_date__isnull=True, race_date__gte=today)
    has_url = (
        (Q(official_url__isnull=False) & ~Q(official_url='')) |
        (Q(source_url__isnull=False) & ~Q(source_url=''))
    )
    return (
        Race.objects.by_status(['upcoming', 'registration_open'])
        .filter(not_finished, schedule_under_review=False, period_race__isnull=True)
        .exclude(organizer_review__has_any_keys=SCHEDULE_REVIEW_FIELDS)
        .filter(has_url)
        .order_by('race_date')
    )


def _invalid_period(race: Race, verdict: dict[str, Any]) -> str:
    if verdict.get('invalid_reg_close'):
        return '공식 페이지에서 판독한 접수 마감일의 형식이나 연도를 확인하세요.'
    start, end = race.registration_start, verdict['reg_close'] or race.registration_end
    if start and end and end < start:
        return f'접수 마감일({end})이 시작일({start})보다 빠릅니다.'
    last = end or start
    if last and last > race.race_date:
        return f'접수일({last})이 대회일({race.race_date})보다 늦습니다.'
    if race.race_end_date and race.race_end_date < race.race_date:
        return '대회 종료일이 시작일보다 빠릅니다.'
    return ''


@transaction.atomic
def _apply(
    snapshot: Race, verdict: dict[str, Any], page_text: str, dry_run: bool, review: list[dict[str, Any]],
) -> str:
    """Recheck the race after fetching the page, then lock its schedule requests."""
    race = Race.objects.select_for_update().filter(
        pk=snapshot.pk, updated_at=snapshot.updated_at, race_date=snapshot.race_date,
        registration_start=snapshot.registration_start, registration_end=snapshot.registration_end,
        official_url=snapshot.official_url, source_url=snapshot.source_url,
    ).first()
    if (race is None or not race.auto_update_enabled or race.event_review or race.registration_review
            or race.period_race or race.verified_at or race.source == 'manual'
            or race.status or race.registration_phases or race.computed_status not in ('upcoming', 'registration_open')
            or SCHEDULE_FIELDS.intersection(race.locked_fields or [])):
        return 'skipped_locked'

    close: date | None = verdict['reg_close']
    previous = race.registration_end
    reason = _invalid_period(race, verdict)
    if not reason and close and not _confirmed_deadline(close, page_text):
        reason = f'판독한 접수 마감일({close})이 공식 페이지의 마감일 또는 접수 기간과 일치하는지 확인하세요.'
    if reason:
        review.append({
            'title': race.title, 'discipline': race.sport, 'event_date': race.race_date.isoformat(),
            'source_url': race.official_url or race.source_url, 'reason': reason,
        })
        return 'invalid'

    history = RacePendingChange.objects.filter(race=race, field_name='registration_end')
    pending = RacePendingChange.objects.select_for_update().filter(
        race=race, field_name__in=SCHEDULE_FIELDS, status='pending',
    )
    if close:
        # A new reading may retire this job's proposal, never another source's decision.
        stale = pending.filter(source='reg_status', field_name='registration_end')
        if previous and close != previous:
            stale = stale.exclude(old_value=previous.isoformat(), new_value=close.isoformat())
        if dry_run:
            pending = pending.exclude(pk__in=stale.values('pk'))
        else:
            now = timezone.now()
            stale.update(status='superseded', reviewed_by='system', reviewed_at=now, updated_at=now)
    if close and previous and close != previous and race.official_url:
        if owner(race, 'registration_end') in {'admin', 'official_notice'}:
            return 'skipped_locked'
        pending = pending.exclude(source='roadrun', field_name='registration_end')
    if pending.exists() or race.pending_changes.filter(status='pending', field_name='status').exists():
        return 'skipped_locked'
    if close and previous and close != previous:
        pair = {'old_value': previous.isoformat(), 'new_value': close.isoformat()}
        if history.filter(status='rejected', **pair).exists():
            return 'skipped_locked'
        if not dry_run:
            if race.official_url:
                supersede_roadrun(race, 'registration_end')
            RacePendingChange.objects.create(
                race=race, field_name='registration_end', source='reg_status', **pair,
            )
        return 'pending'

    update_fields = ['status', 'updated_at']
    if close and not previous:
        if not can_fill_registration(race, {'registration_end': close}):
            return 'skipped_locked'
        race.registration_end = close
        update_fields.append('registration_end')
    if not dry_run:
        race.status = 'registration_closed'
        race.save(update_fields=update_fields)
        if race.official_url:
            remember(race, ['status', 'registration_end'] if close else ['status'], 'official', race.official_url)
    logger.info('reg_status: %s', 'would close' if dry_run else 'closed', extra={
        'slug': race.slug, 'evidence': verdict['evidence'][:100], 'registration_end': str(race.registration_end),
    })
    return 'closed'


def update_registration_status(dry_run: bool = False, limit: int | None = None) -> dict[str, int]:
    """잡 1회 실행. 요약 카운트를 반환한다."""
    summary = {'total': 0, 'checked': 0, 'closed': 0, 'pending': 0, 'invalid': 0,
               'rejected_evidence': 0, 'skipped_locked': 0, 'errors': 0}
    review: list[dict[str, Any]] = []
    races = _target_races()
    if limit:
        races = races[:limit]
    for race in races:
        summary['total'] += 1
        url = race.official_url or race.source_url
        if is_roadrun(url):
            summary['skipped_locked'] += 1
            continue
        if not url:
            summary['errors'] += 1
            continue
        try:
            page_text = fetch_page_text(url)
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
            logger.info('reg_status: page fetch failed', extra={'slug': race.slug, 'url': url, 'error': str(exc)})
            summary['errors'] += 1
            continue
        if len(page_text) < MIN_PAGE_TEXT:
            logger.info('reg_status: page text too short', extra={'slug': race.slug, 'length': len(page_text)})
            summary['errors'] += 1
            continue

        summary['checked'] += 1
        verdict = _judge(race, page_text)
        if verdict is None:
            summary['errors'] += 1
            continue
        if not verdict['closed']:
            continue
        if not _evidence_in_page(verdict['evidence'], page_text):   # 환각 인용 → 기각
            logger.warning('reg_status: evidence not found in page, rejected', extra={
                'slug': race.slug, 'evidence': verdict['evidence'][:100],
            })
            summary['rejected_evidence'] += 1
            continue
        summary[_apply(race, verdict, page_text, dry_run, review)] += 1

    if review and not dry_run:
        from races.tasks import notify_race_review

        notify_race_review.delay({
            'source': 'reg_status', 'checked_at': timezone.now().isoformat(), 'review': review,
        })

    logger.info('reg_status: run completed', extra=summary)
    return summary

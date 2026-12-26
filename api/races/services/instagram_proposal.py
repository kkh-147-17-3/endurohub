"""Normalize review proposals without treating missing Instagram fields as deletions."""

from hashlib import sha256
import json
import re
from typing import Any
from unicodedata import normalize

from accounts.courses import course_rows
from races.models import Race
from races.review_mail import _text

Payload = dict[str, Any]
_STATUS = {'registration_open': 'open', 'registration_closed': 'closed'}
_ALERT = re.compile(r'충돌|불일치|달라|불확실|비교 실패|후보가 많아|추가 접수|연기|대회 취소|취소 공지|삭제')
_SCHEDULE = re.compile(r'(?:대회|행사|개최|일정|레이스|마라톤)\s*(?:취소(?!분)|연기|변경)|postponed|cancelled', re.I)


def digest(value: Any) -> str:
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def compact(value: str) -> str:
    return ''.join(c for c in normalize('NFKC', value).casefold() if c.isalnum())


def event_key(payload: Payload) -> str:
    event = payload['event']
    matches = sorted(row['id'] for row in payload['matches'])
    if len(matches) == 1:
        return digest(['race', matches])
    day = event.get('event_date')
    if not day:
        return digest(['link', payload['instagram_posts']])
    title = re.sub(rf"^{day[:4]}년?\s+", '', event.get('title', '')).removesuffix('대회')
    return digest(['event', event.get('discipline'), day, compact(title), matches])


def _registration(payload: Payload) -> list[tuple[str, str, str, str]]:
    event = payload['event']
    notices = [*payload['registration_updates'], {
        'phase': event.get('registration_phase'), 'start': event.get('registration_start'),
        'end': event.get('registration_end'), 'status': event.get('registration_status'),
    }]
    values = set()
    for notice in notices:
        phase = 'additional' if notice.get('phase') == 'additional' else 'general'
        status = notice.get('status') or 'unknown'
        start, end = notice.get('start') or '', notice.get('end') or ''
        if start or end or status != 'unknown' or phase == 'additional':
            values.add((phase, start, end, status))
    return sorted(values)


def _courses(items: Any) -> list[tuple[str, str]]:
    from races.services.instagram_review_decision import course_key

    return sorted((course_key(str(row['name'])), str(row['fee']) if row.get('fee') is not None else '')
                  for row in course_rows(items) if row.get('name'))


def _alerts(payload: Payload) -> list[str]:
    event = payload['event']
    return sorted(set(_ALERT.findall(payload['reason']) + _SCHEDULE.findall(event.get('event_evidence', ''))))


def fingerprint(payload: Payload) -> str:
    event = payload['event']
    return digest([event_key(payload), event.get('event_date'), event.get('event_end_date'),
                   compact(event.get('location', '')), event.get('region'), _courses(event.get('distances')),
                   _registration(payload), _alerts(payload), payload['changes']])


def unchanged(payload: Payload, race: Race) -> bool:
    """Only suppress a single known race when all supplied facts agree."""
    event = payload['event']
    if not event.get('event_date') or payload['changes'] or _alerts(payload) or race.schedule_under_review:
        return False
    if event['event_date'] != str(race.race_date):
        return False
    if event.get('event_end_date') and event['event_end_date'] != str(race.race_end_date or race.race_date):
        return False
    if event.get('region') and event['region'] != race.region:
        return False
    if event.get('discipline') == 'trail_running' and race.sport == 'running':
        return False
    place = compact(event.get('location', ''))
    current = compact(race.location or '')
    if place and place != current:
        # Accept a region prefix or descriptive suffix, not arbitrary shared substrings.
        if not (race.region and place == compact(race.region) + current or
                len(place) >= 5 and current.startswith(place + '일대')):
            return False
    status = race.computed_status
    for phase, start, end, state in _registration(payload):
        if phase == 'additional' or start and start != str(race.registration_start) or end and end != str(race.registration_end):
            return False
        if state != 'unknown' and state != _STATUS.get(status, status):
            return False
    existing = _courses(race.distances)
    for name, fee in _courses(event.get('distances')):
        old = [value for key, value in existing if key == name]
        if len(old) != 1 or fee and fee != old[0]:
            return False
    return True


def merge(previous: Payload, incoming: Payload, *, evidence_only: bool = False) -> Payload:
    """Keep official details when adding link failures or less complete social evidence."""
    result = {**previous}
    for key in ('sources', 'instagram_posts', 'reporters'):
        result[key] = sorted(set(previous[key]) | set(incoming[key]))
    reasons = [previous['reason'], incoming['reason']]
    if not evidence_only:
        # Official data takes precedence over a social-only observation in either order.
        if previous['source_url'] not in previous['instagram_posts'] and incoming['source_url'] in incoming['instagram_posts']:
            previous, incoming = incoming, previous
        old, new = previous['event'], incoming['event']
        result['source_url'] = incoming['source_url']
        result['event'] = {**old, **new}
        result['changes'] = {**previous['changes'], **incoming['changes']}
        result['registration_updates'] = list(previous['registration_updates'])
        for update in incoming['registration_updates']:
            if update not in result['registration_updates']:
                result['registration_updates'].append(update)
        for key in ('verification_url', 'organizer'):
            result[key] = incoming[key] or previous[key]
        for key in ('event_date', 'event_end_date', 'registration_start', 'registration_end', 'location', 'distances'):
            if not old.get(key) or not new.get(key):
                continue
            if key == 'location' and compact(old[key]) == compact(new[key]):
                continue
            if key == 'distances' and _courses(old[key]) == _courses(new[key]):
                continue
            if old[key] != new[key]:
                reasons.insert(0, f"출처 간 정보 충돌 ({key}) {old[key]} / {new[key]}")
    parts = dict.fromkeys(part for reason in reasons for part in reason.split(' · ') if part)
    result['reason'] = _text(' · '.join(parts)) if parts else ''
    return result

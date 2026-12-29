"""Merge observations from one matched organizer page under the race row lock."""
import hashlib
import json
import re
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

from django.conf import settings
from django.db.models import QuerySet
from django.utils import timezone

from races.models import Race, RacePendingChange
from .course_labels import course_key as course_key
from .fee_reviews import (
    FeeVisibility, alias_repair, reviewed_prices, same_options, same_proposal, single_general,
)
from .field_sources import conflict, is_roadrun, owner, remember, supersede_roadrun


def identity(race: Race) -> str:
    return _identity_at(race, race.location)


def _identity_at(race: Race, location: str) -> str:
    key = [race.pk, race.title, str(race.race_date), location, race.official_url, race.sport]
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()


def _fee_history_matches(race: Race, token: Any) -> bool:
    """Trace only automatic official venue edits. Never authorize writes or confirm a venue here."""
    current = identity(race)
    if current == token:
        return True
    if not isinstance(token, str) or not token:
        return False
    location = race.location
    for change in race.pending_changes.filter(field_name='location', status='approved').order_by('-pk'):
        data = change.organizer_data or {}
        if (change.source != 'organizer' or change.reviewed_by != 'system' or not change.reviewed_at
                or not isinstance(data, dict) or data.get('source') != 'official' or data.get('identity') != current
                or change.new_value != location or change.old_value is None):
            break
        location = change.old_value
        current = _identity_at(race, location)
        if current == token:
            return True
    return False


def enrichment_url(race: Race) -> str | None:
    """Recover only the double prefix on a known event route. Keep the DB value for identity checks."""
    url = race.official_url
    if url and re.fullmatch(
        r'http://https://mara1080\.com/event/[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}/?', url
    ):
        return url.removeprefix('http://')
    return url


def calendar_detail(race: Race) -> str | None:
    """A previous verified page is only a navigation hint. Read the current edition again."""
    if not re.fullmatch(r'https?://(?:www\.)?runable\.me/?', race.official_url or ''):
        return None
    report = race.collection_report or {}
    url = report.get('url')
    if not isinstance(url, str) or not re.fullmatch(r'https://(?:www\.)?runable\.me/comp/[0-9]+', url):
        return None
    edition = f'{race.title} · {race.race_date} · '
    for step in report.get('trace') or []:
        if (isinstance(step, dict) and step.get('reason') == 'MATCHED' and step.get('url') == url
                and str(step.get('evidence')).startswith(edition)):
            return url
    return None


def same_registration(*urls: str) -> bool:
    """Shared rulebooks can omit an entry code. Explicit codes must be unique and consistent."""
    identifiers: dict[str, str] = {}
    for url in urls:
        for key, values in parse_qs(urlsplit(url).query, keep_blank_values=True).items():
            if key not in ('csno', 'opp', 'wma', 'race_id', 'event_id'):
                continue
            if len(values) != 1 or not values[0] or identifiers.setdefault(key, values[0]) != values[0]:
                return False
    return True


def matches_target(race: Race, token: str, url: str) -> bool:
    try:
        detail = urlsplit(url)
        root = urlsplit(enrichment_url(race) or '')
        host = root.hostname
        if is_roadrun(race.official_url) or not same_registration(root.geturl(), url):
            return False
        path = re.match(r'^/(?:comp|competitions)/[^/]+', root.path)
        if path and not (detail.path + '/').startswith(path[0] + '/'):
            return False
        root_ids, detail_ids = (parse_qs(p.query, keep_blank_values=True) for p in (root, detail))
        for key in ('csno', 'wma', 'race_id', 'event_id'):
            if key in root_ids and root_ids[key] != detail_ids.get(key):
                return False
        if host and host.removeprefix('www.') == 'mara1080.com':
            target = re.match(r'^/event/([a-f0-9-]{36})(?:/|$)', root.path)
            if target and not re.match(r'^/event/' + target[1] + r'(?:/|$)', detail.path):
                return False
        return bool(token == identity(race) and race.auto_update_enabled
                    and race.computed_status not in {'cancelled', 'finished'}
                    and host and detail.scheme in {'http', 'https'} and detail.hostname
                    and host.removeprefix('www.').encode('idna') == detail.hostname.removeprefix('www.').encode('idna'))
    except ValueError:
        return False


def conditional_event(race: Race, values: dict[str, Any]) -> bool:
    """Only an independently dated rulebook and its exact registration detail can omit a public price."""
    sources, rows = values.get('sources', []), values.get('distances', [])
    if (len(sources) < 2 or sources[0] != values['detail_url'] or not rows
            or any(not matches_target(race, values['identity'], url) for url in sources)):
        return False
    event, *books = [parse_qs(urlsplit(source).query, keep_blank_values=True) for source in sources]
    if (event.get('link') != ['event'] or event.get('einc') != ['eindex']
            or any(len(event.get(k, [])) != 1 or not event[k][0] for k in ('csno', 'opp'))
            or any(book.get('link') != ['docview'] or book.get('csno') != event['csno']
                   or not book.get('doc') or ('opp' in book and book['opp'] != event['opp']) for book in books)):
        return False
    groups = None
    for row in rows:
        options = row.get('fee_options', [])
        labels = {o['name'] for o in options}
        if ('fee' in row or len(labels) < 2 or len(labels) != len(options) or any(o['general'] for o in options)
                or any(not re.fullmatch('[가-힣]{1,10}', label) for label in labels)
                or (groups and groups != labels)):
            return False
        groups = labels
    return len({course_key(r['name']) for r in rows}) == len(rows)


def generic_gift(value: str) -> bool:
    return ''.join(value.split()) in {'완주기념품', '기념품', '사은품', '참가기념품', '완주품', '참가품', '대회기념품'}


def course_snapshot(race: Race) -> str | None:
    """Bind an observation to this edition and both parts of its displayed gallery."""
    if (not race.auto_update_enabled or race.organizer_event_review or not (race.course_images or race.course_image_uploads)
            or {'course_images', 'course_image_uploads'}.intersection(race.locked_fields or [])):
        return None
    paths = [identity(race), race.course_images, race.course_image_uploads]
    return hashlib.sha256(json.dumps(paths).encode()).hexdigest()


def course_audit(race: Race) -> dict[str, Any] | None:
    token = course_snapshot(race)
    if not token or token == race.course_audit_token:
        return None
    urls = [urljoin(settings.APP_URL, url) for url in race.course_image_srcs]
    if len(urls) != len(race.course_images or []) + len(race.course_image_uploads or []):
        return None
    return {'token': token, 'urls': urls}


def queue_image_review(race: Race, token: str, exclude: set[int]) -> bool:
    audit = course_audit(race)
    if (not audit or audit['token'] != token or not exclude.issubset(range(len(audit['urls'])))
            or race.computed_status in {'cancelled', 'finished'} or cancellation_pending(race)):
        return False
    offset = 0
    for field in ('course_images', 'course_image_uploads'):
        current = getattr(race, field) or []
        kept = [path for i, path in enumerate(current, offset) if i not in exclude]
        offset += len(current)
        if kept != current and not race.pending_changes.filter(field_name=field, status='pending').exists():
            RacePendingChange.objects.create(
                race=race, source='crawler', field_name=field,
                old_value=json.dumps(current, ensure_ascii=False), new_value=json.dumps(kept, ensure_ascii=False),
            )
    Race.objects.filter(pk=race.pk).update(course_audit_token=token)
    return True


def confirmed_fields(race: Race) -> dict[str, Any] | None:
    proof = race.official_evidence
    if not proof or proof.get('venue_conflict') or proof.get('provisional_date') or proof['identity'] != identity(race):
        return None
    result = {'date': True, 'location': True, 'url': proof['url']}
    if proof.get('corroborating_url'):
        result['corroborating_url'] = proof['corroborating_url']
        if (not race.registration_review and race.registration_end and race.registration_end_time
                and proof.get('registration_end') == str(race.registration_end)
                and proof.get('registration_end_time') == race.registration_end_time.strftime('%H:%M')):
            result.update(registration_end=proof['registration_end'], registration_end_time=proof['registration_end_time'])
    if proof.get('courses') and proof.get('snapshot') == race.distances:
        result['courses'] = _fee_visibility(race, proof).courses(proof['courses'])
    return result


def _fee_visibility(race: Race, proof: dict[str, Any]) -> FeeVisibility:
    """Apply the same per-course decision to ordinary and confirmed responses."""
    notice = proof.get('fee_review') or {}
    tickets = {item['proposal'] for item in (proof, notice) if item.get('proposal') and item.get('disputed')}
    active = race.pending_changes.filter(status='pending', pk__in=tickets).in_bulk() if tickets else {}
    visible = FeeVisibility({}, set())
    if change := active.get(proof.get('proposal')):
        pair = _review_rows(race, change, display=True)
        available = reviewed_prices(pair) if pair else {}
        for key in map(course_key, proof['disputed']):
            if key in available:
                visible.confirmed[key] = available[key]
            else:
                visible.hidden.add(key)
    if notice.get('proposal') in active:
        visible.hidden.update(map(course_key, notice['disputed']))
    return visible


def _review_rows(
    race: Race, change: RacePendingChange, *, approved: bool = False, display: bool = False,
) -> tuple[list[Any], list[Any]] | None:
    if (change.field_name != 'distances' or change.source != 'organizer'
            or not isinstance(change.organizer_data, dict) or change.organizer_data.get('check')):
        return None
    token = change.organizer_data.get('identity')
    if token != identity(race) and not (display and _fee_history_matches(race, token)):
        return None
    try:
        old = json.loads(change.old_value or '')
        new = json.loads(change.new_value or '')
    except (ValueError, TypeError):
        return None
    if (not isinstance(old, list) or not isinstance(new, list)
            or old != (race.official_evidence or {}).get('snapshot')
            or (new if approved else old) != race.distances):
        return None
    return old, new


def finish_fee_review(race: Race, change: RacePendingChange) -> None:
    """Keep the confirmed course subset tied to the editor's committed snapshot."""
    proof = dict(race.official_evidence or {})
    if proof.get('identity') != identity(race) or change.status not in {'approved', 'rejected'}:
        return
    if change.field_name == 'organizer_notices' and (proof.get('fee_review') or {}).get('proposal') == change.pk:
        del proof['fee_review']
    elif change.field_name == 'distances' and proof.get('proposal') == change.pk and proof.get('disputed'):
        approved = change.status == 'approved'
        pair = _review_rows(race, change, approved=approved)
        if not pair:
            return
        prices = reviewed_prices(pair, approved=approved)
        disputed = {course_key(k) for k in proof.pop('disputed')}
        del proof['proposal']
        proof['snapshot'] = race.distances
        visible = FeeVisibility({k: prices[k] for k in disputed if k in prices}, set())
        proof['courses'] = visible.courses(proof.get('courses', []))
    else:
        return
    race.official_evidence = proof
    race.save(update_fields=['official_evidence', 'updated_at'])


def alias_confirmation(race: Race, change: RacePendingChange) -> dict[str, Any] | None:
    """Validate the entire pending change, including the original course evidence."""
    proof = race.official_evidence or {}
    pair = _review_rows(race, change)
    if (not pair or change.status != 'pending' or change.race_id != race.pk
            or not isinstance(proof, dict) or proof.get('proposal') != change.pk
            or proof.get('snapshot') != race.distances or proof.get('fee_review')
            or proof.get('provisional_date') or proof.get('venue_conflict')
            or not isinstance(proof.get('url'), str) or proof['url'] != (change.organizer_data or {}).get('url')
            or not matches_target(race, proof.get('identity', ''), proof['url'])
            or race.source == 'manual' or race.verified_at or owner(race, 'distances') == 'admin'
            or race.organizer_event_review or race.period_race or cancellation_pending(race)):
        return None
    return alias_repair(proof, pair)


def retire_alias_review(race: Race, change: RacePendingChange, repaired: dict[str, Any]) -> None:
    """The race and proposal have been locked and checked together. Keep both snapshots."""
    change.status, change.reviewed_by, change.reviewed_at = 'superseded', 'system', timezone.now()
    change.save(update_fields=['status', 'reviewed_by', 'reviewed_at', 'updated_at'])
    race.official_evidence = repaired
    race.save(update_fields=['official_evidence', 'updated_at'])


def hide_disputed_fees(race: Race, data: dict[str, Any]) -> None:
    proof = race.official_evidence or {}
    if not (proof.get('disputed') or proof.get('fee_review')):
        return
    if proof.get('snapshot') != race.distances or not _fee_history_matches(race, proof.get('identity')):
        return
    disputed = _fee_visibility(race, proof).hidden
    if not disputed:
        return
    for row in data.get('distances') or []:
        if isinstance(row, dict) and course_key(row.get('name') or '') in disputed:
            row.pop('fee', None)
            row.pop('fee_options', None)
    if data.get('entry_fee'):
        data['entry_fee'] = [r for r in data['entry_fee'] if course_key(r['distance']) not in disputed] or None


def _alias_only(change: RacePendingChange, current: list[Any], corrected: list[dict[str, Any]]) -> bool:
    """Retire an old append-only proposal only if a fresh check confirms the same fee."""
    if change.source != 'official_verification' or len(corrected) != len(current):
        return False
    try:
        before = json.loads(change.old_value or 'null')
        after = json.loads(change.new_value or 'null')
    except ValueError:
        return False
    if (before != current or not isinstance(after, list) or len(after) != len(current) + 1
            or after[:-1] != current or not isinstance(after[-1], dict)):
        return False
    extra = after[-1]
    if set(extra) != {'name', 'fee'} or not isinstance(extra['name'], str):
        return False
    matches = [i for i, d in enumerate(current) if isinstance(d, dict)
               and course_key(d['name']) == course_key(extra['name'])]
    if len(matches) != 1:
        return False
    i = matches[0]
    expected = list(current)
    expected[i] = {**current[i], 'fee': extra['fee']}
    return current[i]['name'] != extra['name'] and expected == corrected


def merge_schedule(race: Race, values: dict[str, Any]) -> list[str]:
    from races.models import schedule_errors
    if race.verified_at or race.source == 'manual' or race.registration_phases:
        return []
    if race.schedule_under_review:
        # A second document can confirm a cutoff on the existing date. Never infer an open state.
        if (not values.get('corroborating_url') or race.registration_review or not race.registration_end
                or values.get('registration_end') != race.registration_end):
            return []
        values = {k: v for k, v in values.items() if k in {'registration_end', 'registration_end_time', 'detail_url'}}
    changed = []
    reviews = dict(race.organizer_review or {})
    locked = set(race.locked_fields or [])
    for field in ('registration_end', 'registration_end_time', 'start_time', 'gathering_time', 'race_end_date'):
        incoming = values.get(field)
        current = getattr(race, field)
        if incoming is None or current == incoming or field in locked or owner(race, field) == 'admin':
            continue
        if field.startswith('registration'):
            if {'registration_end', 'registration_end_time'} & locked:
                continue
            if field == 'registration_end_time' and values.get('registration_end') != race.registration_end:
                continue
            if field == 'registration_end' and schedule_errors(
                    race.race_date, race.race_end_date, race.registration_start, incoming):
                continue
        notice = field.startswith('registration') and bool(values.get('notice_url') or values.get('notice'))
        source = 'official_notice' if notice else 'official'
        url = values.get('notice_url', values['detail_url']) if notice else values['detail_url']
        history = race.pending_changes.filter(field_name=field)
        pending = history.filter(status='pending').exclude(source='roadrun')
        if not notice and owner(race, field) == 'official_notice':
            conflict(race, field, incoming, source, url)
            continue
        lower = pending.filter(source='organizer', organizer_data__source='official')
        protected = pending.exclude(pk__in=lower.values('pk')) if notice else pending
        if active := protected.first():
            if active.new_value != str(incoming):
                conflict(race, field, incoming, source, url, active.pk)
            continue
        pair = dict(old_value=str(current), new_value=str(incoming))
        if history.filter(status='rejected', **pair).exists():
            continue
        if notice:
            now = timezone.now()
            lower.update(status='superseded', reviewed_by='system', reviewed_at=now, updated_at=now)
        supersede_roadrun(race, field)
        if current is None:
            setattr(race, field, incoming)
            changed.append(field)
            continue
        data = {'identity': identity(race), 'url': url, 'source': source,
                'notice': values.get('notice', '') if notice else ''}
        if field == 'registration_end':
            data.update(previous_time=str(race.registration_end_time))
            if proposed := values.get('registration_end_time'):
                data['time'] = str(proposed)
        reviews[field] = RacePendingChange.objects.create(
            race=race, field_name=field, source='organizer', organizer_data=data, **pair,
        ).pk
    if (values.get('notice') and values.get('registration_state') and not reviews
            and not locked.intersection({'registration_start','registration_end','status','registration_end_time'})):
        race.registration_status_checked_at = timezone.now()
        changed.append('registration_status_checked_at')
        notice = values['notice']
        if (values['registration_state'] == 'closed' and race.computed_status != 'registration_closed'
                and re.search(r'(?:조기|신청|접수)\s*(?:조기\s*)?마감(?:되었습니다|됐습니다|완료|\s*확정|$)', notice)
                and not re.search('임박|예정|환불|변경|단체|추가|일부|부문', notice)):
            race.status = 'registration_closed'
            changed.append('status')
        elif values['registration_state'] == 'open' and race.computed_status == 'registration_closed':
            history = race.pending_changes.filter(field_name='status')
            if not history.filter(status__in=['pending','rejected'], new_value='registration_open').exists():
                reviews['status'] = RacePendingChange.objects.create(
                    race=race, field_name='status', source='organizer', old_value=race.status,
                    new_value='registration_open', organizer_data={'identity':identity(race), 'notice':notice},
                ).pk
    if reviews != (race.organizer_review or {}):
        race.organizer_review = reviews
        changed.append('organizer_review')
    return changed


def pending_cancellations() -> QuerySet[RacePendingChange]:
    return RacePendingChange.objects.filter(
        source='organizer', status='pending', field_name='status', new_value='cancelled',
    )


def cancellation_pending(race: Race) -> bool:
    return pending_cancellations().filter(race=race).exists()


def _queue_cancellation(race: Race, values: dict[str, Any]) -> list[str]:
    """A cancellation requires explicit approval, even when registration already closed."""
    url = values.get('notice_url') or values['detail_url']
    history = race.pending_changes.filter(field_name='status')
    if race.is_field_locked('status') or owner(race, 'status') == 'admin' or race.verified_at:
        conflict(race, 'status', 'cancelled', 'official_notice', url)
        return []
    # A notice cancelling this edition takes precedence over a proposed reopening.
    active = history.filter(status='pending').exclude(source='roadrun')
    reopening = active.filter(source='organizer', new_value='registration_open')
    pending = active.exclude(pk__in=reopening.values('pk')).first()
    if pending:
        if pending.new_value != 'cancelled':
            conflict(race, 'status', 'cancelled', 'official_notice', url, pending.pk)
        return []
    token = identity(race)
    if history.filter(status='rejected', source='organizer', new_value='cancelled',
                      organizer_data__identity=token, organizer_data__notice=values['cancellation']).exists():
        return []
    now = timezone.now()
    reopening.update(status='superseded', reviewed_by='system', reviewed_at=now, updated_at=now)
    supersede_roadrun(race, 'status')
    proposal = RacePendingChange.objects.create(
        race=race, field_name='status', source='organizer', old_value=race.status, new_value='cancelled',
        organizer_data={'identity': token, 'source': 'official_notice', 'notice': values['cancellation'],
                        'url': url, 'urgent': True},
    )
    race.organizer_review = {**(race.organizer_review or {}), 'status': proposal.pk}
    race.save(update_fields=['organizer_review', 'updated_at'])
    return ['organizer_review']


def venue_map(race: Race) -> dict[str, str]:
    """Snapshot the independently managed map details without modifying them."""
    fields = {}
    if race.address:
        fields['주소'] = race.address
    if race.latitude is not None and race.longitude is not None:
        fields['좌표'] = f'{race.latitude}, {race.longitude}'
    return fields


def _merge_venue(race: Race, location: str, url: str) -> list[str]:
    if location == race.location:
        return []
    pending = race.pending_changes.filter(field_name='location', status='pending').exclude(source='roadrun').first()
    if pending or owner(race, 'location') == 'admin' or race.verified_at or race.source == 'manual':
        conflict(race, 'location', location, 'official', url, pending.pk if pending else None)
        return []
    before = race.location
    previous = (race.field_sources or {}).get('location', {})
    supersede_roadrun(race, 'location')
    race.location = location
    RacePendingChange.objects.create(
        race=race, source='organizer', field_name='location', old_value=before, new_value=location,
        status='approved', reviewed_at=timezone.now(), reviewed_by='system',
        organizer_data={'identity': identity(race), 'url': url, 'source': 'official',
                        'previous': previous, 'previous_map': venue_map(race)},
    )
    return ['location']


def merge_official(race: Race, values: dict[str, Any], allowed: set[str]) -> list[str]:
    if values.get('cancellation'):
        return _queue_cancellation(race, values)
    if cancellation_pending(race) or race.organizer_event_review or race.period_race:
        return []
    changed = _merge_venue(race, values['location'], values['detail_url']) if values.get('location') else []
    if not values.get('provisional_date'):
        changed += merge_schedule(race, values)
    conflicting = {course_key(n) for n in values.get('fee_conflicts', [])}
    fee_review = None
    if values.get('review_notices') and not race.is_field_locked('organizer_notices'):
        notices = list(dict.fromkeys([*(race.organizer_notices or []), *values['review_notices']]))
        history = race.pending_changes.filter(field_name='organizer_notices')
        proposed = json.dumps(notices, ensure_ascii=False)
        if (not history.filter(status='pending').exists() and notices != race.organizer_notices
                and not history.filter(status='rejected', new_value=proposed).exists()):
            RacePendingChange.objects.create(
                race=race, field_name='organizer_notices', source='organizer',
                old_value=json.dumps(race.organizer_notices, ensure_ascii=False), new_value=proposed,
                organizer_data={'identity': identity(race), 'sources': values.get('sources', []),
                                'fee_conflicts': sorted(conflicting)},
            )
        if conflicting:
            fee_review = history.filter(source='organizer', status='pending',
                                        organizer_data__identity=identity(race)).first()
            if fee_review and fee_review.new_value != proposed:
                conflict(race, 'organizer_notices', notices, 'official', values['detail_url'], fee_review.pk)
    gifts = [g for g in values.get('giveaways', []) if not generic_gift(g)]
    if (gifts and 'giveaways' in allowed and owner(race, 'giveaways') != 'admin'
            and not race.pending_changes.filter(field_name='giveaways', status='pending').exclude(source='roadrun').exists()):
        kept = [g for g in (race.giveaways or []) if isinstance(g, str) and not generic_gift(g)]
        cleaned = list(dict.fromkeys(kept + gifts))
        if race.giveaways != cleaned:
            race.giveaways = cleaned
            changed.append('giveaways')

    rows = values.get('distances')
    rejected_offer = False
    proof: dict[str, Any] = {'identity': identity(race), 'url': values['detail_url']}
    if values.get('conditional_fees'):
        proof['sources'] = values['sources']
    if corroborating_url := values.get('corroborating_url'):
        proof['corroborating_url'] = corroborating_url
        if (race.registration_end and race.registration_end_time
                and values.get('registration_end') == race.registration_end
                and values.get('registration_end_time') == race.registration_end_time):
            proof.update(registration_end=str(race.registration_end),
                         registration_end_time=race.registration_end_time.strftime('%H:%M'))
    if rows and 'distances' in allowed:
        if conflicting:
            # An unresolved published price is not a new quote, even if the
            # incoming row also carries the model's guess or a fallback price.
            rows = [{'name': r['name']} if course_key(r['name']) in conflicting else r for r in rows]
        existing = race.distances or []
        disputed = set()
        schedule_disputes = set()
        merged = [dict(d) if isinstance(d, dict) else {'name': d} for d in existing]
        rows = [dict(row) for row in rows]
        for row in rows:
            options = row.get('fee_options') or []
            if options:
                row.pop('fee', None)
                eligible = [o['price'] for o in options if o['general']]
                if eligible:
                    row['fee'] = min(eligible)
                elif not values.get('conditional_fees'):
                    disputed.add(course_key(row['name']))
            key = course_key(row['name'])
            matching = [d for d in merged if course_key(d.get('name') or '') == key]
            if values.get('conditional_fees') and any(d.get('fee') for d in matching):
                disputed.add(key)
                for d in matching:
                    d.pop('fee', None)
            if not matching:
                merged.append(row)
            elif len(matching) > 1:
                # Never flatten multiple start waves. An existing duplicate alias
                # requires an explicit decision even if only one row has a fee.
                if row.get('fee') and any(d.get('fee') != row['fee'] for d in matching):
                    disputed.add(key)
                    for d in matching:
                        d['fee'] = row['fee']
                        if options:
                            d['fee_options'] = options
            else:
                current = matching[0]
                if options and 'fee' not in row:
                    # A restricted-only proposal has no general price, even after approval.
                    current.pop('fee', None)
                if options and same_options(current.get('fee_options'), options):
                    row['fee_options'] = current['fee_options']
                elif not options and row.get('fee') and single_general(current.get('fee_options')):
                    # A scalar quote updates the sole unrestricted choice in the proposal only.
                    row['fee_options'] = [{**current['fee_options'][0], 'price': row['fee']}]
                for field in ('start_time', 'waves', 'selectable_days', 'repeat_entry_allowed'):
                    if field not in row:
                        continue
                    if current.get(field) not in (None, row[field]):
                        schedule_disputes.add(key)
                    if field == 'waves' and current.pop('start_time', None):
                        schedule_disputes.add(key)
                    if field == 'start_time' and current.pop('waves', None):
                        schedule_disputes.add(key)
                    current[field] = row[field]
                for field in ('fee', 'fee_options', 'cutoff'):
                    if field not in row:
                        continue
                    if current.get(field) not in (None, row[field]):
                        if field == 'cutoff':
                            continue
                        disputed.add(key)
                    current[field] = row[field]
        proposals = race.pending_changes.filter(field_name='distances')
        outstanding = proposals.select_for_update().filter(status='pending').exclude(source='roadrun')
        pending = outstanding.first()
        # A prior label-only ticket must not occupy the slot for a genuine new
        # increase or decrease. Validate the complete old ticket independently.
        if (pending and not schedule_disputes and not conflicting
                and not values.get('provisional_date') and values.get('location', race.location) == race.location
                and outstanding.count() == 1 and (repaired := alias_confirmation(race, pending))):
            rechecked = [course_key(r['name']) for r in rows if r.get('fee_options') and r.get('fee')]
            if all(rechecked.count(course_key(k)) == 1 for k in (race.official_evidence or {})['disputed']):
                retire_alias_review(race, pending, repaired)
                pending = None
        if disputed or schedule_disputes:
            old, new = (json.dumps(v, ensure_ascii=False) for v in (existing, merged))
            if pending and _alias_only(pending, existing, merged) and outstanding.count() == 1:
                now = timezone.now()
                outstanding.filter(pk=pending.pk).update(
                    status='superseded', reviewed_by='system', reviewed_at=now, updated_at=now,
                )
                pending = None
            if not pending:
                rejected_offer = any(
                    ticket.new_value == new or (
                        ticket.source == 'organizer'
                        and (ticket.organizer_data or {}).get('identity') == proof['identity']
                        and same_proposal(ticket.new_value, merged)
                    )
                    for ticket in proposals.filter(status='rejected', old_value=old)
                )
            if not pending and not rejected_offer:
                supersede_roadrun(race, 'distances')
                pending = RacePendingChange.objects.create(
                    race=race, field_name='distances', source='organizer', old_value=old, new_value=new,
                    organizer_data={'identity': identity(race), 'url': values['detail_url']},
                )
            if pending and pending.old_value == old and pending.new_value == new:
                proof.update(disputed=sorted(disputed), proposal=pending.pk, snapshot=existing)
                proof['courses'] = [
                    {'name': r['name']} if course_key(r['name']) in disputed | schedule_disputes else r for r in rows
                    if any(course_key(d['name']) == course_key(r['name']) for d in merged[:len(existing)])
                ]
        elif not pending:
            supersede_roadrun(race, 'distances')
            if merged != existing:
                race.distances = merged
                changed.append('distances')
            proof['courses'] = [dict(row) for row in rows]
            for observed in proof['courses']:
                if observed.get('fee_options'):
                    observed.pop('fee', None)
                    fees = [o['price'] for o in observed['fee_options'] if o['general']]
                    if fees:
                        observed['fee'] = min(fees)
            race._fill_distance_meters()
            proof['snapshot'] = race.distances
    # A partial or differently worded reading must not silently drop an active
    # review, especially when the detail page relies on confirmed courses.
    previous = race.official_evidence or {}
    same_identity = previous.get('identity') == proof['identity']
    if (previous.get('snapshot') == race.distances and
            (same_identity or _fee_history_matches(race, previous.get('identity')))):
        if (same_identity and rejected_offer and rows and previous.get('courses') and previous.get('url') == proof['url']
                and not previous.get('venue_conflict') and not previous.get('provisional_date')):
            observed_keys = {course_key(r['name']) for r in rows}
            proof['courses'] = [r for r in previous['courses'] if course_key(r['name']) in observed_keys]
            proof['snapshot'] = race.distances
        if (previous.get('proposal') and 'proposal' not in proof
                and race.pending_changes.filter(pk=previous['proposal'], status='pending',
                                                field_name='distances', source='organizer').exists()):
            for key in ('proposal', 'disputed', 'snapshot'):
                if key in previous:
                    proof[key] = previous[key]
            if same_identity and 'courses' in previous:
                proof['courses'] = previous['courses']
            elif rows and previous.get('courses'):
                # Carry the restriction, not evidence about a course the new guide never listed.
                seen = {course_key(r['name']) for r in rows}
                proof['courses'] = [
                    r if r in rows else {'name': r['name']} for r in previous['courses']
                    if course_key(r['name']) in seen
                ]
        notice_review = previous.get('fee_review') or {}
        if (notice_review.get('proposal') and race.pending_changes.filter(
                pk=notice_review['proposal'], field_name='organizer_notices', status='pending').exists()):
            proof.update(fee_review=notice_review, snapshot=race.distances)
    if fee_review and rows and 'distances' in allowed:
        affected = conflicting.intersection(course_key(r['name']) for r in rows)
        if (prior := proof.get('fee_review')) and prior['proposal'] == fee_review.pk:
            affected.update(prior['disputed'])
        if affected:
            proof['fee_review'] = {'proposal': fee_review.pk, 'disputed': sorted(affected)}
            proof['snapshot'] = race.distances
    venue_matches = values.get('location', race.location) == race.location
    if values.get('provisional_date'):
        proof['provisional_date'] = True
    has_fee_review = 'disputed' in proof or 'fee_review' in proof
    if not venue_matches and has_fee_review:
        proof['venue_conflict'] = True
    if ((race.schedule_under_review and venue_matches) or has_fee_review) and proof != race.official_evidence:
        race.official_evidence = proof
        changed.append('official_evidence')
    if changed:
        race.save(update_fields=[*changed, 'updated_at'])
    guide = {'race_date', 'location'}
    if not values.get('corroborating_url'):
        guide.add('title')
    if not values.get('corroborating_url') and enrichment_url(race) == race.official_url:
        guide.add('official_url')
    if not venue_matches:
        guide.discard('location')
    for field in ('start_time', 'gathering_time', 'race_end_date'):
        if values.get(field) is not None and values[field] == getattr(race, field):
            guide.add(field)
    if gifts and 'giveaways' in allowed and all(g in (race.giveaways or []) for g in gifts):
        guide.add('giveaways')
    if proof.get('courses') and not proof.get('disputed') and not rejected_offer:
        guide.add('distances')
    notice = set()
    if values.get('registration_end') and values['registration_end'] == race.registration_end:
        notice.add('registration_end')
        if values.get('registration_end_time') and values['registration_end_time'] == race.registration_end_time:
            notice.add('registration_end_time')
    if 'status' in changed:
        notice.add('status')
    if values.get('notice_url') or values.get('notice'):
        remember(race, notice, 'official_notice', values.get('notice_url') or values['detail_url'])
    else:
        guide.update(notice)
    remember(race, guide, 'official', values['detail_url'], replaced_venue='location' in changed)
    return changed

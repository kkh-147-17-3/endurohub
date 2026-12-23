"""Merge observations from one matched organizer page under the race row lock."""
import hashlib
import json
import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from django.conf import settings
from django.utils import timezone

from races.models import Race, RacePendingChange


def identity(race: Race) -> str:
    key = [race.pk, race.title, str(race.race_date), race.location, race.official_url, race.sport]
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()


def matches_target(race: Race, token: str, url: str) -> bool:
    try:
        detail = urlsplit(url)
        host = urlsplit(race.official_url or '').hostname
        return bool(token == identity(race) and race.auto_update_enabled
                    and race.computed_status not in {'cancelled', 'finished'}
                    and host and detail.scheme in {'http', 'https'} and detail.hostname
                    and host.removeprefix('www.') == detail.hostname.removeprefix('www.'))
    except ValueError:
        return False


def generic_gift(value: str) -> bool:
    return ''.join(value.split()) in {'완주기념품', '기념품', '사은품', '참가기념품', '완주품', '참가품'}


def course_audit(race: Race) -> dict[str, Any] | None:
    if (not race.auto_update_enabled or not (race.course_images or race.course_image_uploads)
            or {'course_images', 'course_image_uploads'}.intersection(race.locked_fields or [])):
        return None
    paths = [identity(race), race.course_images, race.course_image_uploads]
    token = hashlib.sha256(json.dumps(paths).encode()).hexdigest()
    if token == race.course_audit_token:
        return None
    urls = [urljoin(settings.APP_URL, url) for url in race.course_image_srcs]
    if len(urls) != len(race.course_images or []) + len(race.course_image_uploads or []):
        return None
    return {'token': token, 'urls': urls}


def queue_image_review(race: Race, token: str, exclude: set[int]) -> bool:
    audit = course_audit(race)
    if not audit or audit['token'] != token or not exclude.issubset(range(len(audit['urls']))):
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


def course_key(name: str) -> str:
    value = ''.join(name.lower().split())
    if value in {'풀', '풀코스', '풀마라톤', 'full', 'fullcourse'}:
        return '42.195km'
    return re.sub(r'^(\d+(?:\.\d+)?)km?$', r'\1km', value)


def confirmed_fields(race: Race) -> dict[str, Any] | None:
    proof = race.official_evidence
    if not proof or proof['identity'] != identity(race):
        return None
    result = {'date': True, 'location': True, 'url': proof['url']}
    if proof.get('courses') and proof.get('snapshot') == race.distances:
        result['courses'] = proof['courses']
    return result


def hide_disputed_fees(race: Race, data: dict[str, Any]) -> None:
    proof = race.official_evidence or {}
    if (not proof.get('disputed') or proof['identity'] != identity(race)
            or proof['snapshot'] != race.distances
            or not race.pending_changes.filter(pk=proof['proposal'], status='pending').exists()):
        return
    disputed = set(proof['disputed'])
    for row in data.get('distances') or []:
        if isinstance(row, dict) and course_key(row.get('name') or '') in disputed:
            row.pop('fee', None)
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


def merge_official(race: Race, values: dict[str, Any], allowed: set[str]) -> list[str]:
    changed = []
    gifts = [g for g in values.get('giveaways', []) if not generic_gift(g)]
    if gifts and 'giveaways' in allowed:
        kept = [g for g in (race.giveaways or []) if isinstance(g, str) and not generic_gift(g)]
        race.giveaways = list(dict.fromkeys(kept + gifts))
        changed.append('giveaways')

    rows = values.get('distances')
    proof: dict[str, Any] = {'identity': identity(race), 'url': values['detail_url']}
    if rows and 'distances' in allowed:
        existing = race.distances or []
        disputed = set()
        merged = [dict(d) if isinstance(d, dict) else {'name': d} for d in existing]
        for row in rows:
            key = course_key(row['name'])
            matching = [d for d in merged if course_key(d.get('name') or '') == key]
            if not matching:
                merged.append(row)
            elif len(matching) == 1 and row.get('fee'):
                if matching[0].get('fee') not in (None, row['fee']):
                    disputed.add(key)
                matching[0]['fee'] = row['fee']
        proposals = race.pending_changes.filter(field_name='distances')
        outstanding = proposals.select_for_update().filter(status='pending')
        pending = outstanding.first()
        if disputed:
            old, new = (json.dumps(v, ensure_ascii=False) for v in (existing, merged))
            if pending and _alias_only(pending, existing, merged) and outstanding.count() == 1:
                now = timezone.now()
                outstanding.filter(pk=pending.pk).update(
                    status='superseded', reviewed_by='system', reviewed_at=now, updated_at=now,
                )
                pending = None
            if not pending and not proposals.filter(
                status='rejected', old_value=old, new_value=new,
            ).exists():
                pending = RacePendingChange.objects.create(
                    race=race, field_name='distances', source='crawler', old_value=old, new_value=new,
                )
            if pending and pending.old_value == old and pending.new_value == new:
                proof.update(disputed=sorted(disputed), proposal=pending.pk, snapshot=existing)
                proof['courses'] = [
                    {'name': r['name']} if course_key(r['name']) in disputed else r for r in rows
                    if any(course_key(d['name']) == course_key(r['name']) for d in merged[:len(existing)])
                ]
        elif not pending:
            if merged != existing:
                race.distances = merged
                changed.append('distances')
            proof['courses'] = rows
            race._fill_distance_meters()
            proof['snapshot'] = race.distances
    if (race.schedule_under_review or 'disputed' in proof) and proof != race.official_evidence:
        race.official_evidence = proof
        changed.append('official_evidence')
    if changed:
        race.save(update_fields=[*changed, 'updated_at'])
    return changed

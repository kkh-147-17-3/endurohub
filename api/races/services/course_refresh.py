"""Stage a complete set of verified organizer maps under the race lock."""
import hashlib
import json
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

from races.image_utils import process_image, save_upload
from races.models import Race


def _originals(race: Race) -> dict[str, str]:
    """Compare the original files, never their recompressed public previews."""
    root = Path(settings.MEDIA_ROOT).resolve()
    known = {}
    for name in race.course_image_uploads or []:
        try:
            path = (root / name).resolve()
            if path.is_relative_to(root):
                with path.open('rb') as original:
                    known[hashlib.file_digest(original, 'sha256').hexdigest()] = name
        except OSError:
            continue
    return known


def _retire_outdated(race: Race, snapshot: str, signature: str) -> None:
    """An earlier exclusion or replacement must not stay approvable beside newer evidence."""
    obsolete = []
    pending = race.pending_changes.filter(status='pending', field_name__in=('course_image_uploads', 'course_images'))
    for change in pending:
        data = change.organizer_data or {}
        if change.source == 'organizer' and data.get('course_snapshot'):
            if (data['course_snapshot'], data.get('map_signature')) != (snapshot, signature):
                obsolete.append(change.pk)
        elif change.source == 'crawler':
            # The older submissions API can also propose additions. Leave those alone.
            try:
                before = json.loads(change.old_value or 'null')
                after = json.loads(change.new_value or 'null')
            except ValueError:
                continue
            if (isinstance(before, list) and isinstance(after, list) and len(after) < len(before)
                    and all(item in before for item in after)):
                obsolete.append(change.pk)
    if obsolete:
        now = timezone.now()
        pending.filter(pk__in=obsolete).update(status='superseded', reviewed_by='system', reviewed_at=now, updated_at=now)


def review_course_maps(race: Race, values: dict[str, Any]) -> bool:
    photos: dict[str, UploadedFile] = {}
    for photo in values['images']:
        digest = hashlib.sha256()
        for chunk in photo.chunks():
            digest.update(chunk)
        photos.setdefault(digest.hexdigest(), photo)
    current = _originals(race)
    signature = hashlib.sha256(''.join(sorted(photos)).encode()).hexdigest()
    _retire_outdated(race, values['token'], signature)
    if race.course_audit_token != values['token']:
        Race.objects.filter(pk=race.pk).update(course_audit_token=values['token'])
    links = values.get('link_digests', [])
    if (len(links) == len(race.course_images or []) and len(current) == len(race.course_image_uploads or [])
            and set(current).union(links) == photos.keys()):
        return False
    previous = race.pending_changes.filter(
        field_name='course_image_uploads', source='organizer', status__in=('pending', 'rejected'),
        organizer_data__course_snapshot=values['token'], organizer_data__map_signature=signature,
    ).first()
    if previous:
        return previous.status == 'pending'
    paths = []
    for digest_key, photo in photos.items():
        if digest_key in current:
            paths.append(current[digest_key])
            continue
        path = save_upload(photo, subdir='races/course')
        process_image(path)
        paths.append(path)
    race.pending_changes.create(
        field_name='course_image_uploads', source='organizer',
        old_value=json.dumps(race.course_image_uploads or [], ensure_ascii=False),
        new_value=json.dumps(paths, ensure_ascii=False),
        organizer_data={'identity': values['identity'], 'url': values['detail_url'],
                        'course_snapshot': values['token'], 'previous_links': race.course_images or [],
                        'map_signature': signature},
    )
    return True

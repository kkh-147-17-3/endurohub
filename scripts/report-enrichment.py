"""Read-only confirmation of one enrichment pass. Never log page text, URLs or proposed values."""
import json
import os
from datetime import datetime

import django

django.setup()
from django.db.models import Prefetch, Q
from races.models import Race, RacePendingChange
from races.services.enrichment import confirmed_fields
from races.services.field_sources import TRACKED

CODES = set("""
    CANCELLATION_REVIEW DATE_AMBIGUOUS DATE_CONFLICT DATE_MISMATCH DATE_MISSING EDITION_MISMATCH
    EDITION_MISSING FEE_CONFLICT IDENTITY_INSUFFICIENT IDENTITY_MISMATCH IMAGE_READ_FAILED LOCKED
    MATCHED MENU_DISCOVERY_FAILED NAVIGATION_LIMIT NOT_ANNOUNCED NO_CANDIDATE OUT_OF_SCOPE PAGE_EMPTY
    PAGE_LOAD_FAILED PENDING_REVIEW POSTER_UNCONFIRMED PREVIOUS_EDITION PROVISIONAL_DATE
    RACE_DAY_UNCONFIRMED SAVED TITLE_MISMATCH UNCHANGED VENUE_MISMATCH VENUE_MISSING VIRTUAL_PERIOD
    STALE_REGISTRATION REFUND_DEADLINE START_CONFLICT KIT_SCOPE VENUE_CONFLICT OPTION_CONFLICT
    SEASON_MISMATCH IMAGE_DOWNLOAD_FAILED IMAGE_MODEL_FAILED IMAGE_DECODE_FAILED IMAGE_REJECTED COLLECTED
    TimeoutError ReadTimeout HTTPError ConnectionError ValidationError ValueError RuntimeError Error
""".split())
FIELDS = TRACKED | set(RacePendingChange.FIELD_LABELS) | {'schedule', 'error'}
REVIEW_SOURCES = {'organizer', 'crawler', 'roadrun', 'admin', 'official_verification', 'reg_status'}
SINCE = datetime.fromisoformat(os.environ['SINCE'].replace('Z', '+00:00'))


def recent(value):
    try:
        return datetime.fromisoformat(value) >= SINCE
    except (ValueError, TypeError):
        return False


def code(value):
    return value if value in CODES else 'OTHER'


def outcome(race):
    report = race.collection_report or {}
    fresh = recent(report.get('checked'))
    trace = report.get('trace', []) if fresh else []
    fields = report.get('fields', {}) if fresh else {}
    official = [k for k, v in (race.field_sources or {}).items() if k in FIELDS and
                v.get('source') in ('official', 'official_notice') and recent(v.get('verified_at'))]
    pending = race.report_pending
    proof = race.official_evidence or {}
    return {
        'id': race.pk, 'fresh': fresh, 'enabled': race.auto_update_enabled,
        'locked': sorted(FIELDS.intersection(race.locked_fields or [])),
        'fields': {k: code(v) for k, v in fields.items() if k in FIELDS},
        'http': [t['status'] for t in trace if isinstance(t.get('status'), int) and 100 <= t['status'] <= 599],
        'reasons': list(dict.fromkeys(code(t.get('reason')) for t in trace)),
        'official': sorted(official), 'confirmed': bool(confirmed_fields(race)),
        'provisional': bool(proof.get('provisional_date')), 'review': race.schedule_under_review,
        'urgent': any(p.field_name == 'status' and p.new_value == 'cancelled' and
                      (p.organizer_data or {}).get('urgent') for p in pending),
        'checks': list(dict.fromkeys(code(c.get('code')) for c in report.get('checks', []))) if fresh else [],
        'pending': sorted(p.source + '.' + p.field_name for p in pending),
        'new_pending': sorted(p.source + '.' + p.field_name for p in pending if p.in_window),
        'conflicts': sorted(set(race.source_conflicts.filter(
            source='roadrun', last_seen__gte=SINCE).values_list('field_name', flat=True)) & FIELDS),
    }


keys = list(dict.fromkeys(map(int, os.environ['COHORT'].split())))
if os.environ.get('COMPLETED_IDS') == '1':
    # An explicit review or a failed identity match is still a completed visit.
    rows = Race.objects.only('pk', 'collection_report').filter(pk__in=keys).order_by('pk')
    completed = []
    for race in rows.iterator():
        report = race.collection_report or {}
        fields = report.get('fields')
        if recent(report.get('checked')) and fields and 'error' not in fields:
            completed.append(race.pk)
    print(*completed)
else:
    # Use the same database cutoff as the queued totals. Legacy timestamp columns may
    # deserialize without a UTC offset even when the collection clock is UTC-aware.
    reviews = RacePendingChange.objects.filter(
        status='pending', field_name__in=FIELDS, source__in=REVIEW_SOURCES,
    ).annotate(in_window=Q(created_at__gte=SINCE))
    races = Race.objects.prefetch_related(
        Prefetch('pending_changes', queryset=reviews, to_attr='report_pending'),
    ).in_bulk(keys)
    for key in keys:
        row = outcome(races[key]) if key in races else {'id': key, 'missing': True}
        if os.environ.get('FEE_REVIEWS'):
            history = RacePendingChange.objects.filter(
                race_id=key, field_name='distances', source='organizer',
                pk__in=os.environ['FEE_REVIEWS'].split(),
            ).order_by('pk')
            row['fee_history'] = [
                [c.pk, c.status, c.reviewed_by == 'system' and c.reviewed_at is not None,
                 bool(c.old_value and c.new_value)] for c in history
            ]
        if os.environ.get('REQUIRE_FRESH') == '1' and (not row.get('fresh') or 'error' in row['fields']):
            raise RuntimeError(f'Incomplete collection for race {key}')
        print('REPORT cohort', json.dumps(row, separators=(',', ':')))

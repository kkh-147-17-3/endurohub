"""Refresh active Roadrun listings after an official pass and check protected DB fields."""
import logging
import os
import time
from collections import Counter
from copy import deepcopy
from datetime import datetime

import django
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

django.setup()
from races.models import Race
from races.services.marathon_crawler import MarathonCrawlerService
from races.services.field_sources import TRACKED, owner

logging.disable(logging.INFO)
sample = {597, 714, 725, 764}
probe = os.environ['SCOPE'] == 'sample'
since = datetime.fromisoformat(os.environ['SINCE'].replace('Z', '+00:00'))
service = MarathonCrawlerService()
totals = Counter()
outcomes = Counter()
missed = []
failed = []


def snapshot(race):
    official = {f for f in TRACKED if owner(race, f) in ('official', 'official_notice')}
    pending = list(race.pending_changes.filter(status='pending').order_by('pk').values_list(
        'pk', 'source', 'field_name', 'old_value', 'new_value'))
    fields = official | set(race.locked_fields or []) | {p[2] for p in pending}
    fields.update(('official_evidence', 'organizer_review'))
    values = {key: deepcopy(getattr(race, key)) for key in fields if key in TRACKED or key in (
        'official_evidence', 'organizer_review')}
    sources = {f: (race.field_sources or {})[f].get('source') for f in official if f in (race.field_sources or {})}
    return values, pending, sources, official


def check(key, row):
    with transaction.atomic():
        race = Race.objects.select_for_update().get(pk=key)
        if not race.auto_update_enabled or race.computed_status in ('cancelled', 'finished'):
            return
        before, pending, sources, official = snapshot(race)
        result = service.save_detailed_race(row)
        if not result.get('race') or result['race'].pk != key:
            raise RuntimeError('unexpected target')
        race.refresh_from_db()
        after, outstanding, new_sources, _ = snapshot(race)
        changed = [k for k in before if before[k] != after.get(k)]
        if changed or not set(pending).issubset(outstanding) or sources != new_sources:
            print('REPORT guarded rollback', key, changed)
            raise RuntimeError('protected data changed')
        totals['road_checked'] += 1
        totals['with_official'] += bool(official)
        totals['official_fields'] += len(official)
        totals['pending_preserved'] += len(pending)
        totals['conflicts'] += race.source_conflicts.filter(source='roadrun', last_seen__gte=since).count()
        totals[result['status']] += 1
        if key in sample:
            print('REPORT road sample', key, result['status'], 'protected', sorted(official),
                  'pending', len(pending), 'changed', changed)


races = Race.objects.filter(auto_update_enabled=True).filter(
    Q(race_end_date__gte=timezone.localdate()) |
    Q(race_end_date__isnull=True, race_date__gte=timezone.localdate()))
selected = {}
for race in races:
    if (race.pk in sample) != probe or race.computed_status in ('finished', 'cancelled'):
        continue
    report = race.collection_report or {}
    if report.get('checked') and datetime.fromisoformat(report['checked']) >= since:
        totals['reports'] += 1
        outcomes.update(report.get('fields', {}).values())
        if report.get('fields', {}).get('error'):
            failed.append(race.pk)
    if race.pk in sample:
        print('REPORT official sample', race.pk, report.get('fields'), 'fees',
              [(c.get('name'), c.get('fee')) for c in race.distances or [] if isinstance(c, dict)],
              'official', sorted(k for k in TRACKED if owner(race, k) in ('official', 'official_notice')),
              'review', sorted((race.organizer_review or {}).keys()))
    if race.source == 'crawl' and race.external_id and race.external_id.isdecimal():
        selected[int(race.external_id)] = race.pk
print('REPORT observed', dict(outcomes), 'errors', failed)
index = {int(row['race_no']): row for row in service._fetch_races(None, None)} if selected else {}
for number, key in selected.items():
    if number not in index:
        missed.append(key)
        continue
    time.sleep(0.25)
    try:
        detail = service.crawl_detail(number)
    except Exception as error:
        print('REPORT road fetch failure', key, type(error).__name__)
        missed.append(key)
        continue
    if not detail or not set(detail).difference({'source_url', 'external_id'}):
        missed.append(key)
        continue
    check(key, {**index[number], **detail})
print('REPORT road result', dict(totals), 'unmatched', missed, 'protected_changes', 0)
if selected and (not totals['road_checked'] or not totals['with_official']):
    raise RuntimeError('No live overlap between official and Roadrun listings')

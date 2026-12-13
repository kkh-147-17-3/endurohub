"""Read-only evidence for the four omitted races and the observed Googlebot fetch.

Run inside the deployed API using the December recovery workflow. Print only
field names, status, public event dates and aggregate counts. Do not log IPs,
query strings, reviewer identities or raw content from change proposals.
"""
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
IDS = (422, 429, 721, 742)


def show_history():
    import django
    django.setup()
    from django.contrib.admin.models import LogEntry
    from django.db import connection, transaction
    from races.models import Race, RacePendingChange

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
        for row in Race.objects.filter(pk__in=IDS).order_by('pk'):
            print("RACE", row.pk, row.title, row.sport, row.race_date, row.race_end_date,
                  row.registration_start, row.registration_end, row.start_time,
                  'lock', row.locked_fields, 'review', row.schedule_under_review,
                  'automatic', row.auto_update_enabled, 'source', row.source,
                  'description_length', len(row.description or ''), 'phases', bool(row.registration_phases),
                  'updated', row.updated_at, 'verified', bool(row.verified_at))
        changes = RacePendingChange.objects.filter(race_id__in=IDS).order_by('-pk')
        for change in changes.filter(field_name__in=(
                'title', 'description', 'race_date', 'race_end_date', 'registration_start',
                'registration_end', 'official_url', 'start_time', 'location'))[:70]:
            def summary(value):
                if not value or value in ('0', '.'):
                    return value
                if change.field_name.endswith(('_date', '_end', '_start')):
                    return value[:10]
                return f'length={len(value)}'

            print('HISTORY', change.race_id, change.field_name, change.source, change.status,
                  summary(change.old_value), '->', summary(change.new_value),
                  'created', change.created_at, 'reviewed', change.reviewed_at)
        events = LogEntry.objects.filter(content_type__app_label='races', content_type__model='race',
                                         object_id__in=[str(i) for i in IDS])
        for entry in events.order_by('-action_time')[:12]:
            print('ADMIN_EDIT', entry.object_id, entry.action_flag, entry.action_time)


def summarize(lines):
    counts = Counter()
    start = datetime(2026, 12, 12, 22, 30, tzinfo=KST)
    end = start + timedelta(hours=2)
    for raw in lines:
        if 'Googlebot' not in raw:
            continue
        try:
            record = json.loads(raw)
            at = datetime.fromisoformat(record['time']).astimezone(KST)
            if not start <= at < end or 'Googlebot' not in record['user_agent']:
                continue
            path = record['uri'].split('?', 1)[0]
            if path == '/races/year/2026':
                tag = 'year-2026'
            elif path.startswith('/_app/immutable/'):
                tag = 'static'
            else:
                continue
            counts[at.strftime('%H:%M'), tag, int(record['status'])] += 1
        except (KeyError, TypeError, ValueError):
            continue
    print('CRAWL_KST', sorted(counts.items()))


if __name__ == '__main__':
    if sys.argv[1:] == ['--nginx']:
        summarize(sys.stdin)
    else:
        show_history()

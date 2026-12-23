from datetime import date
from typing import Any
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase

from races.models import Race, RaceTimelineEvent as Event
from races.services.merge_races import merge_races
from races.services.timeline import decide, propose, published


class TimelineTests(TestCase):
    def setUp(self) -> None:
        self.race = Race.objects.create(
            title='한강', slug='river', sport='running', region='서울', location='서울',
            race_date=date(2027, 3, 1), registration_start=date(2027, 1, 1),
            registration_end=date(2027, 2, 1), official_url='http://example.org/',
        )
        self.row: dict[str, Any] = dict(
            race_id=self.race.pk, title='한강', race_date='2027-03-01', source='https://example.org/info',
            kind='open', day='2027-02-10', phase='추가', evidence='추가 접수 2월 10일 오전 10시', at='10:00',
        )

    def test_detail_and_repeat(self) -> None:
        self.assertEqual(propose(self.row), 'new')
        self.assertEqual(propose(self.row), 'duplicate')
        self.assertEqual(published(self.race), [])
        event = Event.objects.get(race=self.race, state='pending')
        decide(event.pk, 'staff', True)
        self.assertEqual(propose(self.row), 'unchanged')
        self.race.refresh_from_db()
        self.assertEqual(self.race.registration_start, date(2027, 1, 1))
        with patch('races.views.track'):
            response = self.client.get('/api/v1/races/river/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['timelineEvents'][0]['at'], '10:00')
        self.assertNotIn('evidence', response.json()['timelineEvents'][0])

    def test_conflicting_updates_never_overwrite_review(self) -> None:
        propose(self.row)
        self.assertEqual(propose(dict(self.row, at='12:30')), 'conflict')
        first, second = Event.objects.filter(state='pending').order_by('pk')
        decide(first.pk, 'staff', True)
        with self.assertRaises(ValidationError):
            decide(second.pk, 'staff', True)
        self.assertEqual(published(self.race)[0]['at'], '10:00')
        decide(second.pk, 'staff', False)

    def test_rejected_and_invalid(self) -> None:
        propose(self.row)
        decide(Event.objects.get(state='pending').pk, 'staff', False)
        self.assertEqual(propose(self.row), 'duplicate')
        for change in [dict(source='https://example.org.other.com/'), dict(day='2028-01-01'),
                       dict(phase='', day='2027-02-02'), dict(kind='start')]:
            with self.assertRaises(ValidationError):
                propose(dict(self.row, **change))
        self.assertEqual(published(self.race), [])

    def test_general_date_sync_and_stale_time(self) -> None:
        propose(dict(self.row, phase='', day='2027-01-02'))
        decide(Event.objects.get(state='pending').pk, 'staff', True)
        self.race.refresh_from_db()
        self.assertEqual(self.race.registration_start, date(2027, 1, 2))
        self.assertEqual(len(published(self.race)), 1)
        self.race.registration_start = date(2027, 1, 3)
        self.assertEqual(published(self.race), [])

    def test_merge_with_backfilled_dates(self) -> None:
        target = Race.objects.create(title='서울', slug='seoul', sport='running', region='서울',
                                     location='서울', race_date=self.race.race_date)
        for race in (self.race, target):
            Event.objects.create(race=race, kind='open', day=date(2027, 1, 1),
                                 reviewer='migration', state='approved', evidence='registration_start')
        merge_races(self.race.pk, target.pk, apply=True)
        self.assertEqual(Event.objects.filter(race=target, state='approved').count(), 1)

    def test_dry_run_and_import(self) -> None:
        from io import StringIO
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from django.core.management import call_command

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'races.json'
            call_command('export_timeline_races', 2027, str(path), stdout=StringIO())
            self.assertEqual(json.loads(path.read_text())[0]['raceDate'], '2027-03-01')
            path.write_text(json.dumps(self.row) + '\n')
            call_command('import_timeline', str(path), stdout=StringIO())
            self.assertFalse(Event.objects.exists())
            call_command('import_timeline', str(path), apply=True, stdout=StringIO())
            self.assertEqual(Event.objects.get().state, 'pending')

    def test_partial_update_keeps_verified_time(self) -> None:
        propose(self.row)
        decide(Event.objects.get(state='pending').pk, 'staff', True)
        propose(dict(self.row, at=None, detail='선착순'))
        decide(Event.objects.get(state='pending').pk, 'staff', True)
        self.assertEqual(published(self.race)[0]['at'], '10:00')
        self.assertEqual(propose(dict(self.row, at=None, detail='선착순')), 'unchanged')

import io
import json
from datetime import date, timedelta
from typing import Any
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from races.management.commands.repair_index_schedules import BAD_DATES, BATCH, matches
from races.models import Race, RacePendingChange


class RepairIndexSchedulesTests(TestCase):
    def setUp(self) -> None:
        for pk, (original, _) in BATCH.items():
            defaults = {'region': '전북', 'location': '강원도 태백시', **original}
            if pk == 91:
                defaults['locked_fields'] = ['registration_start', 'registration_end']
            if pk == 422:
                defaults['locked_fields'] = ['title', 'race_date', 'race_end_date', 'registration_start',
                                             'registration_end', 'official_url', 'description']
            Race.objects.create(pk=pk, **defaults)
        for field, (old, new) in BAD_DATES.items():
            RacePendingChange.objects.create(race_id=422, field_name=field, old_value=old, new_value=new)

    def invoke(self, **options: Any) -> dict[str, Any]:
        output = io.StringIO()
        call_command('repair_index_schedules', stdout=output, **options)
        result: dict[str, Any] = json.loads(output.getvalue().split('INDEX_RESULT ')[1])
        return result

    def test_checked_correction_is_audited_and_repeatable(self) -> None:
        preview = self.invoke()
        self.assertEqual(set(preview['changes']), {'422', '429', '721', '742', '21', '91', '435', '465', '588'})
        self.assertEqual(len(preview['reject_ids']), 2)
        self.assertFalse(RacePendingChange.objects.exclude(status='pending').exists())
        self.assertEqual(Race.objects.get(pk=422).title, '0')
        Race.objects.filter(pk=422).update(view_count=201)
        with self.captureOnCommitCallbacks(execute=True):
            self.invoke(apply=True, expected_preview=preview['fingerprint'])
        race = Race.objects.get(pk=422)
        self.assertEqual((race.race_date, race.race_end_date), (date(2026, 6, 27), date(2026, 6, 28)))
        self.assertEqual((race.view_count, race.registration_end), (201, date(2026, 6, 19)))
        self.assertFalse(RacePendingChange.objects.filter(status='pending').exists())
        self.assertEqual(RacePendingChange.objects.filter(status='rejected').count(), 2)
        self.assertTrue(RacePendingChange.objects.filter(
            race_id=429, field_name='registration_end', old_value='2026-09-09', new_value=None).exists())
        self.assertTrue(Race.objects.get(pk=429).schedule_under_review)
        self.assertEqual(Race.objects.get(pk=721).registration_end, date(2027, 1, 1))
        self.assertEqual(Race.objects.get(pk=742).registration_end, date(2027, 1, 31))
        self.assertTrue(Race.objects.get(pk=721).is_field_locked('registration_end'))
        for pk in (21, 91, 465):
            race = Race.objects.get(pk=pk)
            self.assertIsNone(race.registration_end)
            self.assertEqual(race.registration_start, BATCH[pk][0]['registration_start'])
            self.assertTrue(race.is_field_locked('registration_end'))
        self.assertEqual(Race.objects.get(pk=91).verified_at, BATCH[91][0]['verified_at'])
        self.assertTrue(Race.objects.get(pk=91).is_field_locked('registration_start'))
        self.assertEqual(Race.objects.get(pk=21).computed_status, 'cancelled')
        for pk, start, end in [(435, date(2026, 5, 28), date(2026, 6, 11)), (588, None, date(2026, 12, 6))]:
            race = Race.objects.get(pk=pk)
            self.assertEqual((race.registration_start, race.registration_end), (start, end))
        result = self.client.get(reverse('sitemap')).json()['races']
        self.assertCountEqual([item['slug'] for item in result], [BATCH[n][0]['slug'] for n in (422, 721, 742, 21, 91, 435, 465, 588)])
        self.assertEqual(self.invoke()['changes'], {})
        with self.assertRaises(CommandError):
            self.invoke(apply=True, expected_preview=preview['fingerprint'])

    def test_competing_registration_dates_are_previewed_and_left_for_the_editor(self) -> None:
        proposal = RacePendingChange.objects.create(
            race_id=588, field_name='registration_end', old_value='2024-11-10', new_value='2026-12-01',
        )
        preview = self.invoke()
        self.assertEqual(preview['preserved'], [
            {'id': proposal.pk, 'race': 588, 'field': 'registration_end', 'source': 'crawler', 'date': '2026-12-01'}
        ])
        RacePendingChange.objects.filter(pk=proposal.pk).update(new_value='2026-12-02')
        with self.assertRaises(CommandError):
            self.invoke(apply=True, expected_preview=preview['fingerprint'])
        self.invoke(apply=True, expected_preview=self.invoke()['fingerprint'])
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, 'pending')
        self.assertFalse(proposal.approve())
        self.assertEqual(Race.objects.get(pk=588).registration_end, date(2026, 12, 6))

    def test_missing_preview_stale_preview_or_new_proposal_cannot_apply(self) -> None:
        with self.assertRaises(CommandError):
            self.invoke(apply=True)
        preview = self.invoke()
        Race.objects.filter(pk=721).update(region='수정됨')
        with self.assertRaises(CommandError):
            self.invoke(apply=True, expected_preview=preview['fingerprint'])
        RacePendingChange.objects.create(race_id=721, field_name='registration_end', new_value='2027-01-05')
        with self.assertRaises(CommandError):
            self.invoke()
        self.assertEqual(Race.objects.get(pk=422).title, '0')

    def test_legacy_review_clock_matches_the_public_serializer_without_rewriting_it(self) -> None:
        expected = BATCH[91][0]['verified_at']
        stamp = expected.replace(tzinfo=None)
        row = Race(verified_at=stamp)
        self.assertTrue(matches(row, 'verified_at', expected))
        self.assertEqual(row.verified_at, stamp)
        self.assertFalse(matches(row, 'verified_at', expected + timedelta(seconds=1)))

    def test_newer_verification_blocks_the_specific_deadline_repair(self) -> None:
        Race.objects.filter(pk=91).update(verified_at=BATCH[91][0]['verified_at'] + timedelta(seconds=1))
        with self.assertRaises(CommandError):
            self.invoke()
        self.assertEqual(Race.objects.get(pk=91).registration_end, date(2026, 1, 7))

    def test_unexpected_source_edit_stops_the_whole_batch(self) -> None:
        Race.objects.filter(pk=742).update(locked_fields=['registration_end'])
        with self.assertRaises(CommandError):
            self.invoke()
        self.assertEqual(Race.objects.get(pk=422).title, '0')

    def test_failed_write_rolls_back_history_as_well_as_all_records(self) -> None:
        preview = self.invoke()
        save = Race.save

        def fail_last(race: Race, **kwargs: Any) -> None:
            if race.pk == 742:
                raise CommandError('last row failed')
            save(race, **kwargs)

        with patch.object(Race, 'save', fail_last), self.assertRaises(CommandError):
            self.invoke(apply=True, expected_preview=preview['fingerprint'])
        self.assertEqual(Race.objects.get(pk=422).title, '0')
        self.assertFalse(RacePendingChange.objects.exclude(status='pending').exists())

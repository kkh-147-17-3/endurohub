from datetime import timedelta
from importlib import import_module
from unittest import skipUnless

from django.apps import apps
from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import RaceEmailChange
from accounts.race_changes import set_reviewed_status
from races.models import Race
from races.services.enrichment import identity


@skipUnless(connection.vendor == 'postgresql', 'Requires the legacy PostgreSQL race status check.')
class CancellationMigrationTests(TestCase):
    def apply_migration(self) -> None:
        migration = import_module('races.migrations.0030_allow_cancelled_race_status')
        with connection.schema_editor() as editor:
            migration.allow_cancelled(apps, editor)

    def test_approve_cancellation_after_upgrading_a_legacy_race_table(self) -> None:
        # Existing deployments adopted races with --fake-initial. A fresh
        # Django test database does not have the original status check.
        with connection.cursor() as cursor:
            cursor.execute(
                "ALTER TABLE races ADD CONSTRAINT races_status_check "
                "CHECK (status IN ('upcoming', 'registration_open', 'registration_closed', 'finished'))"
            )
        self.apply_migration()

        race = Race.objects.create(
            slug='mudeungsan-trail', title='광주 무등산트레일', sport='trail_running', region='광주',
            location='증심사', race_date=timezone.localdate() + timedelta(days=20), source='crawl',
            status='registration_open', schedule_under_review=True, official_url='https://race.example/',
        )
        proposal = race.pending_changes.create(
            field_name='status', source='organizer', old_value=race.status, new_value='cancelled',
            organizer_data={'identity': identity(race), 'source': 'official_notice', 'urgent': True,
                            'notice': '광주 무등산트레일<대회취소>', 'url': race.official_url},
        )
        race.organizer_review = {'status': proposal.pk}
        race.save(update_fields=['organizer_review'])

        self.assertTrue(proposal.approve('editor'))
        race.refresh_from_db()
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, 'approved')
        self.assertEqual(race.status, 'cancelled')
        self.assertEqual(race.status_label, '대회 취소')
        self.assertIsNone(race.organizer_review)
        self.assertFalse(proposal.approve('editor'))
        self.assertEqual(RaceEmailChange.objects.get(race=race).changes, [
            {'field_label': '대회 상태', 'old_value': '일정 확인 중', 'new_value': '대회 취소'},
        ])
        with self.assertRaises(IntegrityError), transaction.atomic():
            Race.objects.filter(pk=race.pk).update(status='not_a_status')

    def test_manual_cancellation_preserves_the_installed_check_on_retry(self) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "ALTER TABLE races ADD CONSTRAINT races_status_check "
                "CHECK (status IN ('registration_closed', 'legacy_only')) NOT VALID"
            )
        self.apply_migration()
        self.apply_migration()
        race = Race.objects.create(
            slug='korea-season', title='코리아 시즌 레이스', sport='running', status=None,
            race_date=timezone.localdate() - timedelta(days=2),
        )
        selected = Race.objects.filter(pk=race.pk)
        set_reviewed_status(selected, 'cancelled')
        race.refresh_from_db()
        self.assertEqual(race.computed_status, 'cancelled')
        self.assertEqual(RaceEmailChange.objects.filter(race=race).count(), 1)
        selected.update(status='legacy_only')
        with self.assertRaises(IntegrityError), transaction.atomic():
            selected.update(status='')
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT convalidated FROM pg_constraint "
                "WHERE conrelid = 'races'::regclass AND conname = 'races_status_check'"
            )
            self.assertEqual(cursor.fetchone(), (False,))

    def test_fresh_django_tables_keep_their_existing_schema(self) -> None:
        self.apply_migration()
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM pg_constraint "
                "WHERE conrelid = 'races'::regclass AND conname = 'races_status_check'"
            )
            self.assertIsNone(cursor.fetchone())

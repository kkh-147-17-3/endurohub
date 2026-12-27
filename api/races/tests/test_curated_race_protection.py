from datetime import date
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import RaceEmailChange
from races.admin import RacePendingChangeAdmin
from races.forms import RaceAdminForm
from races.models import Race, RacePendingChange
from races.services import MarathonCrawlerService


@override_settings(ADMIN_SECRET='curation-test')
class CuratedRaceProtectionTests(APITestCase):
    def setUp(self) -> None:
        self.race = Race.objects.create(
            title='2026 무주 베리 로드 트레일 (덕유산)', slug='무주-베리-로드-트레일-덕유산',
            race_date=date(2026, 6, 27), race_end_date=date(2026, 6, 28),
            registration_start=date(2026, 6, 1), registration_end=date(2026, 6, 19),
            description='덕유산 19km 트레일', sport='trail_running', region='전북', location='무주',
            source='crawl', external_id='422', official_url='https://rocknrun.kr/program/?idx=248',
            locked_fields=['title', 'race_date', 'race_end_date', 'registration_start', 'registration_end',
                           'official_url', 'description'],
        )
        self.url = reverse('admin-race-detail', kwargs={'slug': self.race.slug})
        self.client.credentials(HTTP_AUTHORIZATION='Bearer curation-test')

    def test_bulk_approval_cannot_restore_the_malformed_feed_even_if_old_values_match(self) -> None:
        race = self.race
        for field, value in [
            ('title', '0'), ('race_date', '2026-02-27'), ('description', '.'), ('official_url', 'https://example.kr'),
            ('registration_start', '2026-11-01'), ('registration_end', '2026-11-10'),
        ]:
            race.pending_changes.create(field_name=field, old_value=str(getattr(race, field)), new_value=value)
        request = RequestFactory().post('/')
        request.user = AnonymousUser()
        handler = RacePendingChangeAdmin(RacePendingChange, admin.site)
        with patch.object(handler, 'message_user'):
            handler.bulk_approve(request, RacePendingChange.objects.all())
        self.assertEqual(race.pending_changes.filter(status='superseded').count(), 6)
        saved = Race.objects.get(pk=race.pk)
        self.assertEqual((saved.title, saved.race_date, saved.description), (race.title, race.race_date, race.description))
        for field in race.locked_fields or []:
            self.assertEqual(getattr(saved, field), getattr(race, field))
        self.assertEqual(saved.updated_at, race.updated_at)
        self.assertFalse(RaceEmailChange.objects.exists())

    def test_approval_rechecks_locks_added_after_proposal_and_ignores_placeholder_values_without_locks(self) -> None:
        for field, value in [('title', ' 0 '), ('description', ' . '), ('description', ''), ('title', None)]:
            with self.subTest(field=field, value=value):
                Race.objects.filter(pk=self.race.pk).update(locked_fields=[])
                proposal = self.race.pending_changes.create(
                    field_name=field, old_value=getattr(self.race, field), new_value=value,
                )
                self.assertFalse(proposal.approve())
        proposal = self.race.pending_changes.create(
            field_name='registration_end', old_value='2026-06-19', new_value='2026-06-21', source='reg_status',
        )
        Race.objects.filter(pk=self.race.pk).update(locked_fields=['registration_end'])
        self.assertFalse(proposal.approve())
        self.assertFalse(self.race.pending_changes.filter(status='pending').exists())

    def test_bad_feed_cannot_create_an_approval_or_erase_an_unlocked_description(self) -> None:
        service = MarathonCrawlerService()
        Race.objects.filter(pk=self.race.pk).update(locked_fields=[])
        row = {
            'external_id': '422', 'title': self.race.title, 'race_date': self.race.race_date,
            'location': '무주', 'region': '전북', 'description': ' . ',
        }
        service.save_detailed_race(row)
        for title in ['0', ' . ', '…']:
            with self.subTest(title=title):
                result = service.save_detailed_race({**row, 'title': title, 'race_date': date(2026, 2, 27)})
                self.assertEqual(result['reason'], 'missing_identity')
        self.assertFalse(self.race.pending_changes.exists())
        self.race.refresh_from_db()
        self.assertEqual(self.race.description, '덕유산 19km 트레일')
        self.assertEqual(self.race.race_date, date(2026, 6, 27))
        created = service.save_detailed_race({**row, 'external_id': '423', 'title': '0에서 시작하는 대회'})
        self.assertIsNone(created['race'].description)

    def test_editing_placeholder_is_not_imported_as_a_public_race(self) -> None:
        service = MarathonCrawlerService()
        row = {
            'external_id': '41408', 'race_date': date(2026, 3, 22),
            'location': '시흥시 갯골생태공원', 'region': '경기',
        }
        for title in ('수정중', ' 수정 중 ', '수정-중'):
            with self.subTest(title=title):
                result = service.save_detailed_race({**row, 'title': title})
                self.assertEqual(result['status'], 'skipped')
                self.assertEqual(result['reason'], 'missing_identity')
                self.assertFalse(Race.objects.filter(external_id='41408').exists())
        result = service.save_detailed_race({**row, 'title': '시흥시 육상연맹 회장배 갯골마라톤'})
        self.assertEqual(result['status'], 'created')
        self.assertEqual(result['race'].slug, '시흥시-육상연맹-회장배-갯골마라톤')

    def test_reused_source_cannot_requeue_overwrites_of_curated_values(self) -> None:
        service = MarathonCrawlerService()
        for _ in range(2):
            result = service.save_detailed_race({
                'external_id': '422', 'title': self.race.title, 'location': '무주', 'region': '전북',
                'race_date': date(2026, 12, 27), 'official_url': 'https://example.kr',
                'registration_start': date(2026, 11, 1), 'registration_end': date(2026, 11, 10),
            })
            self.assertIn('review', result)
        self.assertFalse(self.race.pending_changes.exists())
        saved = Race.objects.get(pk=self.race.pk)
        self.assertEqual(saved.registration_end, self.race.registration_end)
        self.assertEqual(saved.official_url, self.race.official_url)
        self.assertEqual(saved.race_date, self.race.race_date)

    def test_legacy_enrichment_cannot_unlock_or_write_curated_fields(self) -> None:
        response = self.client.patch(self.url, {'lockedFields': [], 'raceDate': '2026-02-27'}, format='json')
        self.assertEqual(response.status_code, 409)
        response = self.client.patch(self.url, {'lockedFields': [], 'giveaways': ['기념품']}, format='json')
        self.assertEqual(response.status_code, 200)
        saved = Race.objects.get(pk=self.race.pk)
        self.assertEqual(saved.locked_fields, self.race.locked_fields)
        self.assertEqual(saved.race_date, self.race.race_date)
        self.assertEqual(saved.giveaways, ['기념품'])

    def test_editor_can_correct_protected_fields_and_clear_description_without_writing_placeholders(self) -> None:
        for invalid in ({'title': '0'}, {'description': ' . '}):
            response = self.client.patch(
                self.url, {**invalid, 'raceDate': '2026-02-27'}, format='json', HTTP_X_ENDUROHUB_EDITOR='admin',
            )
            self.assertEqual(response.status_code, 422)
        response = self.client.patch(
            self.url, {'title': '무주 트레일', 'description': None}, format='json', HTTP_X_ENDUROHUB_EDITOR='admin',
        )
        self.assertEqual(response.status_code, 200)
        saved = Race.objects.get(pk=self.race.pk)
        self.assertEqual(saved.title, '무주 트레일')
        self.assertIsNone(saved.description)
        self.assertEqual(saved.race_date, self.race.race_date)
        self.assertCountEqual(saved.locked_fields or [], self.race.locked_fields or [])

    def test_editor_checks_partial_periods_against_the_other_stored_boundary(self) -> None:
        for patch_data in ({'registrationEnd': '2026-05-31'}, {'registrationStart': '2026-06-21'},
                           {'raceEndDate': '2026-06-26'}, {'registrationEnd': '2026-06-29'}):
            response = self.client.patch(self.url, patch_data, format='json', HTTP_X_ENDUROHUB_EDITOR='admin')
            self.assertEqual(response.status_code, 422, response.data)
        self.assertEqual(Race.objects.get(pk=self.race.pk).registration_end, date(2026, 6, 19))
        response = self.client.patch(
            self.url, {'registrationStart': '2026-06-28', 'registrationEnd': '2026-06-28'},
            format='json', HTTP_X_ENDUROHUB_EDITOR='admin',
        )
        self.assertEqual(response.status_code, 200, response.data)

    def test_admin_preserves_all_other_locks_when_editing_a_race(self) -> None:
        self.race.locked_fields = ['title', 'description', 'registration_phases']
        form = RaceAdminForm(instance=self.race)
        self.assertIn('checked', str(form['locked_fields']))
        self.assertIn('description', form['locked_fields'].value())
        data = {
            'title': self.race.title, 'slug': self.race.slug, 'sport': 'trail_running', 'source': 'crawl',
            'location': '무주', 'region': '전북', 'race_date': '2026-06-27', 'view_count': '0',
            'locked_fields': ['title', 'description'],
        }
        form = RaceAdminForm(data=data, instance=self.race)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertCountEqual(form.cleaned_data['locked_fields'], ['title', 'description', 'registration_phases'])
        invalid = RaceAdminForm(data={**data, 'title': '0', 'description': '.'}, instance=self.race)
        self.assertFalse(invalid.is_valid())
        self.assertIn('title', invalid.errors)
        self.assertIn('description', invalid.errors)

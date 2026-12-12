from datetime import date, time
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth.models import User
from django.db import transaction
from django.test import RequestFactory, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import RaceEmailChange
from races.admin import RaceAdmin
from races.forms import RaceAdminForm
from races.models import Race, RacePendingChange


@override_settings(ADMIN_SECRET='test-editor')
class ReviewedRaceChangeTests(APITestCase):
    def setUp(self) -> None:
        self.race = Race.objects.create(
            title='한강 달리기', slug='river', sport='running', race_date=date(2099, 4, 1),
            location='여의도', region='서울', start_time=time(9),
        )
        self.url = reverse('admin-race-detail', kwargs={'slug': self.race.slug})
        self.client.credentials(HTTP_AUTHORIZATION='Bearer test-editor')

    def edit(self, **fields: object) -> None:
        response = self.client.patch(self.url, fields, format='json', HTTP_X_ENDUROHUB_EDITOR='admin')
        self.assertEqual(response.status_code, 200, response.data)

    def test_web_editor_groups_real_changes_and_ignores_repeated_edits(self) -> None:
        data = {
            'raceDate': '2099-05-01', 'raceEndDate': '2099-05-02', 'startTime': '08:30',
            'location': '잠실', 'address': '잠실운동장', 'registrationStart': '2099-03-01',
            'registrationEnd': '2099-03-20', 'organizer': '지역 체육회',
        }
        self.edit(**data)
        self.edit(**data)
        entry = RaceEmailChange.objects.get(race=self.race)
        self.assertIsNone(entry.processed_at)
        self.assertEqual(
            {item['field_label']: (item['old_value'], item['new_value']) for item in entry.changes},
            {
                '대회일': ('2099.04.01', '2099.05.01'), '대회 종료일': ('미정', '2099.05.02'),
                '출발 시간': ('09:00', '08:30'), '대회 장소': ('여의도', '잠실'),
                '주소': ('미정', '잠실운동장'), '접수 시작일': ('미정', '2099.03.01'),
                '접수 마감일': ('미정', '2099.03.20'),
            },
        )

    def test_server_changes_without_editor_and_unvalidated_edits_do_not_notify(self) -> None:
        self.race.location = '올림픽공원'
        self.race.save()
        self.race.view_count += 1
        self.race.save(update_fields=['weather_forecast', 'view_count'])
        for payload in ({'location': '잠실'}, {'location': '여의도', 'lockedFields': []}):
            response = self.client.patch(self.url, payload, format='json')
            self.assertEqual(response.status_code, 200)
        response = self.client.patch(
            self.url, {'raceDate': 'invalid'}, format='json', HTTP_X_ENDUROHUB_EDITOR='admin',
        )
        self.assertEqual(response.status_code, 422)
        self.client.credentials()
        response = self.client.patch(
            self.url, {'location': '잠실'}, format='json', HTTP_X_ENDUROHUB_EDITOR='admin',
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(RaceEmailChange.objects.exists())

    def test_only_public_cancellation_transitions_are_logged(self) -> None:
        self.edit(description='우천 시 대회를 취소합니다.', status='registration_open')
        self.assertFalse(RaceEmailChange.objects.exists())
        self.edit(status='cancelled')
        self.edit(title='[취소] 한강 달리기')
        self.edit(status='upcoming')
        self.assertEqual(RaceEmailChange.objects.count(), 1)
        self.edit(title='한강 달리기')
        self.assertEqual(
            list(RaceEmailChange.objects.order_by('pk').values_list('changes', flat=True)),
            [
                [{'field_label': '대회 상태', 'old_value': '접수중', 'new_value': '대회 취소'}],
                [{'field_label': '대회 상태', 'old_value': '대회 취소', 'new_value': '예정'}],
            ],
        )

    def test_approval_compares_current_db_value_and_normalizes_proposed_text(self) -> None:
        change = RacePendingChange.objects.create(
            race=self.race, field_name='race_date', old_value='2099-04-01', new_value='2099-04-08',
        )
        Race.objects.filter(pk=self.race.pk).update(race_date=date(2099, 4, 2))
        self.assertFalse(change.approve())
        self.assertFalse(RaceEmailChange.objects.exists())
        self.race.refresh_from_db()
        self.assertEqual(self.race.race_date, date(2099, 4, 2))
        change = RacePendingChange.objects.create(
            race=self.race, field_name='race_date', old_value='2099-04-02', new_value='2099-04-08',
        )
        self.assertTrue(change.approve())
        self.assertFalse(change.approve())
        unchanged = RacePendingChange.objects.create(
            race=self.race, field_name='start_time', old_value='09:00', new_value='09:00:00',
        )
        self.assertTrue(unchanged.approve())
        self.assertEqual(RaceEmailChange.objects.get().changes, [
            {'field_label': '대회일', 'old_value': '2099.04.02', 'new_value': '2099.04.08'},
        ])

    def test_rejection_and_rollback_do_not_publish(self) -> None:
        proposal = RacePendingChange.objects.create(
            race=self.race, field_name='location', old_value='여의도', new_value='잠실',
        )
        with transaction.atomic():
            self.assertTrue(proposal.approve())
            self.assertTrue(RaceEmailChange.objects.exists())
            transaction.set_rollback(True)
        self.race.refresh_from_db()
        self.assertEqual(self.race.location, '여의도')
        RacePendingChange.objects.get(pk=proposal.pk).reject()
        self.assertFalse(proposal.approve())
        self.assertFalse(RaceEmailChange.objects.exists())

    def test_django_admin_uses_the_saved_form_fields(self) -> None:
        request = RequestFactory().post('/')
        request.user = User(username='editor', is_staff=True, is_superuser=True)
        model_admin = RaceAdmin(Race, admin.site)
        form = RaceAdminForm(data={
            'title': self.race.title, 'slug': self.race.slug, 'sport': 'running',
            'race_date': '2099-04-01', 'location': '잠실', 'region': '서울',
            'start_time': '09:00', 'source': 'manual', 'view_count': '0',
        }, instance=self.race)
        self.assertTrue(form.is_valid(), form.errors)
        with patch('races.admin.messages.info'):
            model_admin.save_model(request, self.race, form, change=True)
        self.assertEqual(RaceEmailChange.objects.get().changes, [
            {'field_label': '대회 장소', 'old_value': '여의도', 'new_value': '잠실'},
        ])

    def test_bulk_admin_status_changes_only_log_actual_cancellation_transitions(self) -> None:
        request = RequestFactory().post('/')
        model_admin = RaceAdmin(Race, admin.site)
        selection = model_admin.get_queryset(request).filter(pk=self.race.pk)
        model_admin.close_registration(request, selection)
        self.assertFalse(RaceEmailChange.objects.exists())
        model_admin.cancel_races(request, selection)
        model_admin.cancel_races(request, selection)
        self.assertEqual(RaceEmailChange.objects.get().changes[0]['new_value'], '대회 취소')
        model_admin.close_registration(request, selection)
        self.assertEqual(RaceEmailChange.objects.count(), 2)
        self.assertEqual(RaceEmailChange.objects.latest('pk').changes[0]['old_value'], '대회 취소')

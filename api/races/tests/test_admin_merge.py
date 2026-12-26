from datetime import date
from typing import Any

from bs4 import BeautifulSoup
from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.urls import reverse

from races.models import Race, RaceAlias, RaceMergeLog, RaceTimelineEvent


class AdminMergeTests(TestCase):
    def setUp(self) -> None:
        self.client.force_login(User.objects.create_superuser(username='operator'))
        self.url = reverse('admin:races_race_changelist')
        self.source, self.target = [
            Race.objects.create(title=slug, slug=slug, race_date=date(2027, 1, 30),
                                location='하늘목장', region='강원', sport='trail_running')
            for slug in ('old-winter', 'winter')
        ]
        self.data: dict[str, Any] = {
            'action': 'merge_duplicates', '_selected_action': [self.source.pk, self.target.pk],
        }
        self.event = RaceTimelineEvent.objects.create(
            race=self.source, kind='open', day=date(2026, 11, 23), evidence='registration_start',
            reviewer='migration', state='approved',
        )

    def preview_token(self) -> str:
        preview = self.client.post(self.url, {**self.data, 'target': self.target.pk})
        self.assertContains(preview, '대회 일정 검토')
        self.assertFalse(RaceMergeLog.objects.exists())
        self.assertTrue(Race.objects.filter(pk=self.source.pk).exists())
        form = BeautifulSoup(preview.content, 'html.parser').select_one('form#merge-races')
        assert form
        token = form.select_one('input[name=confirmation]')
        assert token
        return str(token['value'])

    def test_choice_shows_each_races_registration_source(self) -> None:
        for left, right in [
            (('crawl', '크롤링'), ('manual', '수동 입력')),
            (('official_organizer', '공식 주최사'), ('triathlon', '대한철인3종협회')),
        ]:
            Race.objects.filter(pk=self.source.pk).update(source=left[0])
            Race.objects.filter(pk=self.target.pk).update(source=right[0])
            choice = self.client.post(self.url, self.data)
            form = BeautifulSoup(choice.content, 'html.parser')
            for race, label in [(self.source, left[1]), (self.target, right[1])]:
                with self.subTest(label=label):
                    button = form.select_one(f'#merge-races button[name=target][value="{race.pk}"]')
                    assert button and button.parent
                    self.assertIn(label, button.parent.get_text())

    def test_protected_schedule_is_moved_only_after_preview(self) -> None:
        delete_url = reverse('admin:races_race_delete', args=[self.source.pk])
        self.assertTrue(self.client.get(delete_url).context['perms_lacking'])
        choice = self.client.post(self.url, self.data)
        self.assertContains(choice, '남길 대회 선택')
        response = self.client.post(self.url, {
            **self.data, 'target': self.target.pk, 'confirmation': self.preview_token(),
        })
        self.assertEqual(response.status_code, 302)
        self.event.refresh_from_db()
        self.assertEqual(self.event.race_id, self.target.pk)
        self.assertEqual(self.event.state, 'superseded')
        self.assertEqual(RaceAlias.objects.get(alias=self.source.slug).race_id, self.target.pk)
        self.assertFalse(Race.objects.filter(pk=self.source.pk).exists())
        self.assertEqual(RaceMergeLog.objects.get().snapshot['source']['id'], self.source.pk)

    def test_staff_cannot_replay_confirmation_with_race_delete_permission(self) -> None:
        token = self.preview_token()
        staff = User.objects.create_user(username='staff', is_staff=True)
        staff.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='races', codename__in=['change_race', 'delete_race'],
        ))
        self.client.force_login(staff)
        self.assertNotContains(self.client.get(self.url), 'merge_duplicates')
        self.client.post(self.url, {**self.data, 'target': self.target.pk, 'confirmation': token})
        self.assertEqual(Race.objects.count(), 2)
        self.assertFalse(RaceMergeLog.objects.exists())

    def test_changed_direction_and_stale_preview_leave_records_untouched(self) -> None:
        token = self.preview_token()
        self.client.post(self.url, {**self.data, 'target': self.source.pk, 'confirmation': token})
        self.assertEqual(Race.objects.count(), 2)
        RaceTimelineEvent.objects.create(
            race=self.source, kind='close', day=date(2027, 1, 8), evidence='updated',
        )
        self.client.post(self.url, {**self.data, 'target': self.target.pk, 'confirmation': token})
        self.assertEqual(self.source.timeline_events.count(), 2)
        self.assertFalse(RaceMergeLog.objects.exists())

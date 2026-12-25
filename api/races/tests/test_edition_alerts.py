from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.core import mail
from rest_framework.test import APITestCase

from accounts.models import EmailDelivery, UserProfile
from accounts.notification_dispatch import send_scheduled_notifications
from races.models import Race, RaceEditionAlert, RaceFavorite, RacePendingChange
from races.services.merge_races import merge_races


class EditionAlertTests(APITestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 23, 9, tzinfo=ZoneInfo('Asia/Seoul'))
        clock = patch('django.utils.timezone.now', side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.user = User.objects.create_user(username='runner', email='runner@example.org')
        self.profile = UserProfile.objects.create(user=self.user, email_verified=True, email_updates_opt_in=True)
        self.client.force_authenticate(user=self.user)
        self.race = Race.objects.create(
            title='제23회 한강시민마라톤', slug='river', sport='running', region='서울',
            race_date=self.now.date() - timedelta(days=18),
        )
        self.detail = '/api/v1/races/river/'
        self.url = self.detail + 'edition-alert/'

    def test_requires_consent(self) -> None:
        self.client.force_authenticate(user=None)
        self.assertIn(self.client.put(self.url).status_code, (401, 403))
        self.client.force_authenticate(user=self.user)
        for invalid in [{'email_verified': False}, {'email_updates_opt_in': False}]:
            UserProfile.objects.filter(pk=self.profile.pk).update(**invalid)
            self.assertEqual(self.client.put(self.url).status_code, 403)
            self.assertFalse(self.client.get(self.detail).json()['editionAlertSubscribed'])
            self.profile.save()
        self.user.email = ''
        self.user.save()
        self.assertEqual(self.client.put(self.url).status_code, 403)
        self.assertFalse(self.client.get(self.detail).json()['editionAlertSubscribed'])

    def publish(self) -> Race:
        return Race.objects.create(
            title='제24회 한강시민마라톤', slug='river-next', sport='running', region='서울',
            race_date=self.now.date() + timedelta(days=320),
        )

    def test_only_missing_edition(self) -> None:
        states: list[dict[str, object]] = [
            {'status': 'cancelled'}, {'schedule_under_review': True},
            {'race_date': self.now.date() + timedelta(days=1)},
        ]
        for invalid in states:
            Race.objects.filter(pk=self.race.pk).update(**invalid)
            self.assertEqual(self.client.put(self.url).status_code, 409)
            self.assertFalse(self.client.get(self.detail).json()['editionAlertSubscribed'])
            self.race.save()
        edition = self.publish()
        self.assertEqual(self.client.put(self.url).status_code, 409)
        detail = self.client.get(self.detail).json()
        self.assertFalse(detail['editionAlertSubscribed'])
        self.assertEqual(detail['nextEdition']['id'], edition.pk)

    def test_cancel(self) -> None:
        for _ in range(2):
            self.assertTrue(self.client.put(self.url).json()['subscribed'])
        self.assertEqual(RaceEditionAlert.objects.count(), 1)
        other = User.objects.create_user(username='other')
        self.client.force_authenticate(user=other)
        self.assertFalse(self.client.delete(self.url).json()['subscribed'])
        self.client.force_authenticate(user=self.user)
        self.assertTrue(self.client.get(self.detail).json()['editionAlertSubscribed'])
        self.profile.email_updates_opt_in = False
        self.profile.save()
        for _ in range(2):
            self.assertFalse(self.client.delete(self.url).json()['subscribed'])
        self.assertFalse(RaceEditionAlert.objects.exists())
        self.publish()
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 0)

    def test_one_delivery(self) -> None:
        self.assertTrue(self.client.put(self.url).json()['subscribed'])
        self.client.put(self.url)
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 0)
        edition = self.publish()
        self.now = self.now.replace(minute=15)
        send_scheduled_notifications()
        self.now += timedelta(days=1)
        self.now = self.now.replace(hour=8, minute=59)
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 0)
        self.now += timedelta(minutes=1)
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('다음 회차', mail.outbox[0].subject)
        self.assertIn(edition.title, mail.outbox[0].body)
        self.assertIn('/races/river-next?', mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        self.assertFalse(self.client.get(self.detail).json()['editionAlertSubscribed'])
        send_scheduled_notifications()
        self.now += timedelta(days=1)
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIsNotNone(EmailDelivery.objects.get().sent_at)

    def test_rechecks_at_delivery(self) -> None:
        self.client.put(self.url)
        edition = self.publish()
        states: list[dict[str, object]] = [{'schedule_under_review': True}, {'status': 'cancelled'}]
        for race in (self.race, edition):
            for state in states:
                Race.objects.filter(pk=race.pk).update(**state)
                send_scheduled_notifications()
                self.assertEqual(len(mail.outbox), 0)
                race.save()
        for obj, field, value in [
            (self.profile, 'email_verified', False), (self.profile, 'email_updates_opt_in', False),
            (self.user, 'email', ''), (self.user, 'is_active', False),
        ]:
            original = getattr(obj, field)
            setattr(obj, field, value)
            obj.save()
            send_scheduled_notifications()
            self.assertEqual(len(mail.outbox), 0, field)
            setattr(obj, field, original)
            obj.save()
        self.assertFalse(EmailDelivery.objects.exists())
        self.assertTrue(self.client.get(self.detail).json()['editionAlertSubscribed'])
        with patch('django.core.mail.EmailMultiAlternatives.send', return_value=0):
            send_scheduled_notifications()
        self.assertFalse(EmailDelivery.objects.exists())
        self.assertTrue(self.client.get(self.detail).json()['editionAlertSubscribed'])
        self.now += timedelta(days=1)
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 1)

    def test_pending_dates_block_both_enrollment_and_delivery(self) -> None:
        pending = RacePendingChange.objects.create(race=self.race, field_name='race_date')
        self.assertEqual(self.client.put(self.url).status_code, 409)
        self.assertFalse(self.client.get(self.detail).json()['editionAlertAvailable'])
        pending.delete()
        self.assertTrue(self.client.put(self.url).json()['subscribed'])
        edition = self.publish()
        for race in (self.race, edition):
            pending = RacePendingChange.objects.create(race=race, field_name='registration_start')
            send_scheduled_notifications()
            self.assertEqual(len(mail.outbox), 0)
            self.assertFalse(EmailDelivery.objects.exists())
            pending.delete()
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 1)

    def test_a_bookmark_or_a_similarly_named_race_does_not_subscribe_anyone(self) -> None:
        RaceFavorite.objects.create(user=self.user, race=self.race)
        other = Race.objects.create(
            title='제23회 한강야간마라톤', slug='evening', sport='running', region='서울',
            race_date=self.race.race_date,
        )
        self.assertEqual(self.client.put('/api/v1/races/evening/edition-alert/').status_code, 200)
        self.publish()
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(RaceEditionAlert.objects.get().race_id, other.pk)

    def test_merge_preserves_subscriptions(self) -> None:
        target = Race.objects.create(
            title=self.race.title, slug='canonical', sport='running', region='서울', race_date=self.race.race_date,
        )
        self.client.put(self.url)
        other = User.objects.create_user(username='second')
        RaceEditionAlert.objects.create(user=other, race=self.race, sent_at=self.now)
        RaceEditionAlert.objects.create(user=other, race=target)
        merge_races(self.race.pk, target.pk, apply=True)
        self.assertEqual(RaceEditionAlert.objects.filter(race=target).count(), 2)
        self.assertTrue(self.client.get(self.detail).json()['editionAlertSubscribed'])
        self.assertEqual(RaceEditionAlert.objects.get(user=other).sent_at, self.now)

    def test_spent_request_stays_closed(self) -> None:
        self.assertTrue(self.client.get(self.detail).json().get('editionAlertAvailable', False))
        self.client.put(self.url)
        edition = self.publish()
        send_scheduled_notifications()
        edition.delete()
        self.assertFalse(self.client.get(self.detail).json()['editionAlertAvailable'])
        self.assertEqual(self.client.put(self.url).status_code, 409)
        self.publish()
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 1)

    def test_cancelled_during_batch(self) -> None:
        self.client.put(self.url)
        second = User.objects.create_user(username='other-runner', email='other@example.org')
        UserProfile.objects.create(user=second, email_verified=True, email_updates_opt_in=True)
        RaceEditionAlert.objects.create(user=second, race=self.race)
        edition = self.publish()

        def cancel_after_first(**kwargs: object) -> int:
            Race.objects.filter(pk=edition.pk).update(status='cancelled')
            return 1

        with patch('django.core.mail.EmailMultiAlternatives.send', side_effect=cancel_after_first) as send:
            send_scheduled_notifications()
        self.assertEqual(send.call_count, 1)
        self.assertEqual(RaceEditionAlert.objects.filter(sent_at__isnull=True).count(), 1)

    def test_subscribe(self) -> None:
        response = self.client.put(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['subscribed'])
        self.assertTrue(self.client.get(self.detail).json()['editionAlertSubscribed'])
        self.assertFalse(RaceFavorite.objects.exists())
        self.client.force_authenticate(user=None)
        self.assertFalse(self.client.get(self.detail).json()['editionAlertSubscribed'])

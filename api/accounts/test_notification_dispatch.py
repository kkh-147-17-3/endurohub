from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.core import mail
from django.db import connection, connections
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import EmailDelivery, RaceEmailChange, RaceRecord, UserProfile
from accounts.notification_dispatch import _deliver, send_change_notifications, send_scheduled_notifications
from accounts.race_changes import reviewed_race_edit
from races.models import Race, RaceFavorite, RaceParticipation
from races.services.merge_races import merge_races

KST = ZoneInfo('Asia/Seoul')
CHOICES = (
    'email_registration_open', 'email_registration_closing', 'email_race_changes',
    'email_race_eve', 'email_record_reminder', 'email_season_recap',
)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', TIME_ZONE='Asia/Seoul')
class NotificationDispatchTests(APITestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 30, 9, tzinfo=KST)
        clock = patch('django.utils.timezone.now', side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.today = self.now.date()
        self.user = User.objects.create_user(username='runner', email='runner@example.com')
        self.profile = UserProfile.objects.create(
            user=self.user, email_verified=True, email_updates_opt_in=True,
            **dict.fromkeys(CHOICES, True),
        )
        self.race = Race.objects.create(
            title='겨울 달리기', slug='winter', sport='running', location='서울숲',
            race_date=self.today + timedelta(days=30),
            registration_start=self.today + timedelta(days=1),
            registration_end=self.today + timedelta(days=10),
        )
        self.bookmark = RaceFavorite.objects.create(user=self.user, race=self.race)

    def going(self) -> None:
        RaceParticipation.objects.create(
            user=self.user, race=self.race, status=RaceParticipation.STATUS_GOING,
        )

    def change(self, place: str) -> None:
        with reviewed_race_edit(self.race, ['location']):
            self.race.location = place
            self.race.save(update_fields=['location'])

    def log_result(self, race: Race) -> None:
        RaceRecord.objects.create(
            user=self.user, race=race, duration_seconds=12347, distance='하프',
            sport='running', is_personal_best=True, is_public=False,
        )

    def test_mypage_opt_ins_default_off_and_persist_across_legacy_requests(self) -> None:
        user = User.objects.create_user(username='new')
        UserProfile.objects.create(user=user, email_verified=True, email_updates_opt_in=True)
        self.client.force_authenticate(user=user)
        data = self.client.get('/api/v1/auth/me/').data['user']
        self.assertFalse(any(data[key] for key in CHOICES))
        endpoint = '/api/v1/auth/preferences/'
        response = self.client.post(endpoint, {
            'emailUpdatesOptIn': True, 'emailRaceChanges': True, 'emailRaceEve': True,
        }, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['user']['emailRaceEve'])
        self.assertFalse(response.json()['user']['emailSeasonRecap'])
        self.assertEqual(UserProfile.objects.get(user=user).email_changes_since, self.now)
        response = self.client.post(endpoint, {'email_updates_opt_in': False}, format='json')
        self.assertTrue(response.data['user']['email_race_changes'])
        self.assertFalse(response.data['user']['email_updates_opt_in'])

    def test_opening_eve_and_same_day_have_one_reservation(self) -> None:
        RaceParticipation.objects.create(user=self.user, race=self.race, status='maybe')
        send_scheduled_notifications()
        self.assertIn('내일', mail.outbox[0].subject)
        self.now += timedelta(minutes=15)
        send_scheduled_notifications()
        self.now += timedelta(days=1)
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIsNotNone(EmailDelivery.objects.get().sent_at)

    def test_delivery_failure_releases_claim_and_rechecks_permission(self) -> None:
        with patch('django.core.mail.EmailMultiAlternatives.send', return_value=0):
            send_scheduled_notifications()
        self.assertFalse(EmailDelivery.objects.exists())
        self.now += timedelta(days=1)
        UserProfile.objects.filter(pk=self.profile.pk).update(email_registration_open=False)
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 0)
        self.profile.save()
        send_scheduled_notifications()
        self.assertIn('오늘', mail.outbox[0].subject)

    def test_pending_dates_never_reach_reminders_or_recommendations(self) -> None:
        from accounts.emails import _get_closing_soon_races, _get_recommended_races, send_weekly_digest_email

        self.race.schedule_under_review = True
        self.race.race_date = self.today + timedelta(days=1)
        self.race.registration_end = self.today + timedelta(days=3)
        self.race.save()
        send_scheduled_notifications()
        self.now = self.now.replace(hour=18)
        self.going()
        send_scheduled_notifications()
        self.assertEqual(mail.outbox, [])
        Race.objects.create(
            title='봄 마라톤 (대회 취소 안내)', slug='cancelled', sport='running',
            race_date=self.today + timedelta(days=12), registration_start=self.today,
            registration_end=self.today + timedelta(days=3),
        )
        valid = Race.objects.create(
            title='신년 달리기', description='우천 시 대회를 취소합니다.', slug='new-year', sport='running',
            race_date=self.today + timedelta(days=12), registration_start=self.today,
            registration_end=self.today + timedelta(days=3),
        )
        self.assertEqual(_get_recommended_races(self.profile), [valid])
        self.assertEqual(_get_closing_soon_races(self.profile), [valid])
        self.assertTrue(send_weekly_digest_email(self.profile))
        self.assertIn(valid.title, mail.outbox[0].body)
        self.assertNotIn(self.race.title, mail.outbox[0].body)
        self.assertNotIn('봄 마라톤', mail.outbox[0].body)

    def test_review_during_delivery_stops_further_change_notifications(self) -> None:
        other = User.objects.create_user(username='other', email='other@example.com')
        UserProfile.objects.create(user=other, email_verified=True, email_updates_opt_in=True,
                                   email_race_changes=True)
        RaceFavorite.objects.create(user=other, race=self.race)
        self.change('잠실')

        def reopen_review(**kwargs: object) -> int:
            Race.objects.filter(pk=self.race.pk).update(schedule_under_review=True)
            return 1

        with patch('django.core.mail.EmailMultiAlternatives.send', side_effect=reopen_review) as send:
            send_change_notifications()
            send_change_notifications()
            self.assertEqual(send.call_count, 1)
        self.assertEqual(EmailDelivery.objects.count(), 1)

    def test_legacy_unbookmarked_plan_is_preserved_without_subscribing_to_emails(self) -> None:
        self.bookmark.delete()
        plan = RaceParticipation.objects.create(user=self.user, race=self.race, status='maybe', note='출발 장소')
        self.change('잠실')
        send_scheduled_notifications()
        send_change_notifications()
        self.assertFalse(mail.outbox)
        self.client.force_authenticate(user=self.user)
        endpoint = '/api/v1/me/races/winter/participation/'
        self.client.put(endpoint, {'note': '출발 장소 수정'}, format='json')
        self.assertFalse(RaceFavorite.objects.exists())
        self.now += timedelta(minutes=2)
        self.client.put(endpoint, {'status': 'maybe'}, format='json')
        self.client.put(endpoint, {'status': 'maybe'}, format='json')
        self.assertEqual(RaceFavorite.objects.count(), 1)
        plan.refresh_from_db()
        self.assertEqual(plan.note, '출발 장소 수정')
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 1)
        self.assertFalse(self.client.post('/api/v1/races/winter/favorite/').json()['favorited'])
        self.change('여의도')
        send_change_notifications()
        self.assertEqual(len(mail.outbox), 1)

    def test_old_maybe_does_not_backdate_subscription_to_changes(self) -> None:
        self.bookmark.delete()
        RaceParticipation.objects.create(user=self.user, race=self.race, status='maybe')
        self.change('잠실')
        self.now += timedelta(minutes=1)
        RaceFavorite.objects.create(user=self.user, race=self.race)
        self.change('여의도')
        send_change_notifications()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('잠실 → 여의도', mail.outbox[0].body)
        self.assertNotIn('서울숲', mail.outbox[0].body)

    def test_registration_for_maybe_but_not_going_or_closed(self) -> None:
        self.bookmark.delete()
        self.race.registration_start = self.today - timedelta(days=2)
        self.race.registration_end = self.today + timedelta(days=3)
        self.race.save()
        send_scheduled_notifications()
        self.client.force_authenticate(user=self.user)
        self.client.put('/api/v1/me/races/winter/participation/', {'status': 'maybe'}, format='json')
        plan = RaceParticipation.objects.get(user=self.user, race=self.race)
        for status in ('cancelled', 'registration_closed'):
            Race.objects.filter(pk=self.race.pk).update(status=status)
            send_scheduled_notifications()
        self.assertEqual(mail.outbox, [])
        self.race.save()
        send_scheduled_notifications()
        self.assertIn('3일', mail.outbox[0].subject)
        plan.status = 'confirmed_going'
        plan.save()
        self.race.registration_start = self.today + timedelta(days=1)
        self.race.save()
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 1)

    def test_short_registration_still_notifies_members_who_only_want_the_deadline(self) -> None:
        self.race.registration_start = self.today
        self.race.registration_end = self.today + timedelta(days=3)
        self.race.save()
        user = User.objects.create_user(username='closing', email='closing@example.com')
        UserProfile.objects.create(user=user, email_verified=True, email_updates_opt_in=True,
                                   email_registration_closing=True)
        RaceFavorite.objects.create(user=user, race=self.race)
        send_scheduled_notifications()
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 2)
        messages = {m.to[0]: m.subject for m in mail.outbox}
        self.assertIn('오늘', messages[self.user.email])
        self.assertIn('3일', messages[user.email])

    def test_no_unverified_inactive_unsubscribed_or_missing_address(self) -> None:
        for field in ('email_verified', 'email_updates_opt_in', 'email_registration_open'):
            UserProfile.objects.filter(pk=self.profile.pk).update(**{field: False})
            send_scheduled_notifications()
            self.profile.save()
        for changes in ({'is_active': False}, {'email': ''}):
            User.objects.filter(pk=self.user.pk).update(**changes)
            send_scheduled_notifications()
            self.user.save()
        self.assertFalse(EmailDelivery.objects.exists())
        self.assertEqual(mail.outbox, [])

    def test_eve_requires_going_and_korean_time(self) -> None:
        self.race.registration_start = None
        self.race.race_date = self.today + timedelta(days=1)
        self.race.save()
        self.now = self.now.replace(hour=18)
        send_scheduled_notifications()
        self.going()
        self.now = self.now.replace(hour=17)
        send_scheduled_notifications()
        self.now = self.now.replace(hour=18)
        Race.objects.filter(pk=self.race.pk).update(status='cancelled')
        send_scheduled_notifications()
        self.assertFalse(mail.outbox)
        self.race.save()
        send_scheduled_notifications()
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('내일', mail.outbox[0].subject)

    def test_eve_uses_own_plan_and_current_reviewed_changes(self) -> None:
        self.going()
        RaceParticipation.objects.filter(user=self.user).update(planned_codes=['10K'])
        self.race.race_date = self.today + timedelta(days=1)
        self.race.distances = [{'distance_meter': 10000, 'name': '10km 코스'}]
        self.race.save()
        self.change('잠실')
        self.now = self.now.replace(hour=18)
        send_scheduled_notifications()
        self.assertIn('10km 코스', mail.outbox[0].body)
        self.assertIn('최근 7일간 변경 사항', mail.outbox[0].body)
        self.assertIn('서울숲', mail.outbox[0].body)
        self.assertIn('잠실', mail.outbox[0].body)

    def test_log_reminder_uses_final_day_and_suppresses_logged_races(self) -> None:
        self.going()
        self.race.race_date = self.today - timedelta(days=2)
        self.race.race_end_date = self.today
        self.race.save()
        send_scheduled_notifications()
        self.assertEqual(mail.outbox, [])
        self.now += timedelta(days=1)
        self.log_result(self.race)
        send_scheduled_notifications()
        self.assertEqual(mail.outbox, [])
        RaceRecord.objects.all().delete()
        send_scheduled_notifications()
        self.assertIn('기록', mail.outbox[0].subject)

    def test_yearly_summary_is_scoped_to_canonical_records_and_private(self) -> None:
        self.now = self.now.replace(day=31, hour=18)
        send_scheduled_notifications()
        self.assertFalse(mail.outbox)
        self.race.race_date = self.today - timedelta(days=8)
        self.race.save()
        self.log_result(self.race)
        self.log_result(Race.objects.create(
            title='작년 대회', slug='last', sport='running', race_date=self.today - timedelta(days=366),
        ))
        RaceRecord.objects.create(
            user=self.user, race=self.race, duration_seconds=250, merge_source_race_id=999, sport='running',
        )
        send_scheduled_notifications()
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 1)
        content = mail.outbox[0].body
        self.assertIn('2026', content)
        self.assertEqual(content.count('1건'), 2)
        self.assertNotIn('12347', content)
        self.assertNotIn(self.race.title, content)

    def test_edits_group_revisions_and_drop_reverted_fields(self) -> None:
        self.going()
        self.change('잠실')
        self.change('서울숲')
        send_change_notifications()
        self.assertFalse(mail.outbox)
        self.change('변경 후보')
        self.change('최종 장소')
        send_change_notifications()
        send_change_notifications()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('서울숲', mail.outbox[0].body)
        self.assertIn('최종 장소', mail.outbox[0].body)
        self.assertNotIn('변경 후보', mail.outbox[0].body)
        self.assertFalse(RaceEmailChange.objects.filter(processed_at=None).exists())

    def test_cancellation_sends_change_only(self) -> None:
        with reviewed_race_edit(self.race, ['status']):
            self.race.status = 'cancelled'
            self.race.save(update_fields=['status'])
        send_change_notifications()
        send_scheduled_notifications()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('취소', mail.outbox[0].subject)

    def test_prior_changes_are_not_sent_on_later_opt_in(self) -> None:
        self.change('잠실')
        self.now += timedelta(minutes=1)
        self.profile.email_changes_since = timezone.now()
        self.profile.save()
        send_change_notifications()
        self.assertFalse(mail.outbox)

    def test_in_flight_reservation_does_not_complete_a_batch_on_another_worker(self) -> None:
        self.change('잠실')
        edit = RaceEmailChange.objects.get()
        claim = EmailDelivery.objects.create(profile=self.profile, event_key=f'race_changes:{self.race.pk}:{edit.pk}')
        send_change_notifications()
        edit.refresh_from_db()
        self.assertIsNone(edit.processed_at)
        self.assertFalse(mail.outbox)
        claim.delete()  # First worker reported failure, so the next sweep retries.
        send_change_notifications()
        self.assertEqual(len(mail.outbox), 1)

    def test_a_correction_after_partial_delivery_only_goes_to_prior_recipients(self) -> None:
        self.change('잠실')
        edit = RaceEmailChange.objects.get()
        EmailDelivery.objects.create(
            profile=self.profile, event_key=f'race_changes:{self.race.pk}:{edit.pk}', sent_at=self.now,
        )
        other = User.objects.create_user(username='other', email='other@example.com')
        UserProfile.objects.create(user=other, email_verified=True, email_updates_opt_in=True,
                                   email_race_changes=True)
        RaceFavorite.objects.create(user=other, race=self.race)
        self.now += timedelta(seconds=15)
        self.change('서울숲')
        send_change_notifications()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        self.assertIn('잠실 → 서울숲', mail.outbox[0].body)

    def test_combined_changes_exclude_edits_before_subscription(self) -> None:
        self.change('잠실')
        self.now += timedelta(seconds=15)
        self.profile.email_changes_since = self.now
        self.profile.save()
        self.change('여의도')
        send_change_notifications()
        self.assertIn('잠실 → 여의도', mail.outbox[0].body)
        self.assertNotIn('서울숲', mail.outbox[0].body)

    def test_superseded_location_is_never_sent(self) -> None:
        self.change('잠실')
        Race.objects.filter(pk=self.race.pk).update(location='여의도')
        send_change_notifications()
        self.assertFalse(mail.outbox)

    def test_merge_preserves_but_retires_source_notices(self) -> None:
        self.change('잠실')
        target = Race.objects.create(
            slug='canonical', title='정본', sport=self.race.sport, race_date=self.race.race_date,
        )
        merge_races(self.race.pk, target.pk, apply=True)
        entry = RaceEmailChange.objects.get()
        self.assertEqual(entry.race, target)
        self.assertIsNotNone(entry.processed_at)
        send_change_notifications()
        self.assertFalse(mail.outbox)


@skipUnless(connection.vendor == 'postgresql', 'Requires independent concurrent transactions.')
@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class DeliveryConcurrencyTests(TransactionTestCase):
    def test_only_one_worker_claims_the_same_message(self) -> None:
        user = User.objects.create_user(username='runner', email='runner@example.com')
        profile = UserProfile.objects.create(user=user, email_verified=True, email_updates_opt_in=True,
                                             email_season_recap=True)
        barrier = Barrier(2)

        def send() -> None:
            try:
                barrier.wait(timeout=10)
                _deliver(profile, 'season_recap', 'season_recap:2026', timezone.localdate(), count=1)
            finally:
                connections['default'].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(send) for _ in range(2)]
            for job in jobs:
                job.result(timeout=15)
        self.assertEqual(EmailDelivery.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

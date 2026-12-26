from datetime import datetime, timedelta
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase
from django.utils import timezone

from races import tasks
from races.models import Race


class ScheduleTests(TestCase):
    def setUp(self) -> None:
        self.now = timezone.make_aware(datetime(2037, 9, 1, 10))
        self.send = self.enterContext(patch('celery.current_app.send_task'))
        self.enterContext(patch('django.utils.timezone.now', return_value=self.now))

    def race(self, name: str, days: int, **extra: object) -> Race:
        return Race.objects.create(title=name, race_date=self.now.date() + timedelta(days=days),
                                   slug=name, sport='running', region='서울', location='서울',
                                   official_url='https://rocknrun.kr/', **extra)

    def test_daily_once_until_the_day_before_in_existing_collection_years(self) -> None:
        self.race('today', 0)
        self.race('past', -1)
        self.race('future', 500)
        self.race('cancelled', 2, status='cancelled')
        self.race('tomorrow', 1)
        self.race('next', 200)
        tasks.schedule_verifications()
        tasks.schedule_verifications()
        self.assertEqual([c.kwargs['args'][0]['title'] for c in self.send.call_args_list], ['tomorrow', 'next'])
        self.assertEqual(self.send.call_args.kwargs['queue'], 'crawler')
        self.assertEqual(settings.CELERY_BEAT_SCHEDULE['official-verification-daily']['task'],
                         tasks.schedule_verifications.name)

    def test_exact_five_calendar_months_with_shorter_february(self) -> None:
        now = timezone.make_aware(datetime(2037, 2, 28, 10))
        first = timezone.make_aware(datetime(2036, 9, 30, 10))
        for name, delta in [('inclusive', 0), ('expired', -1), ('newer', 1)]:
            race = self.race(name, -400, schedule_under_review=True)
            Race.objects.filter(pk=race.pk).update(created_at=first + timedelta(seconds=delta))
        with patch('django.utils.timezone.now', return_value=now):
            tasks.schedule_verifications()
        self.assertEqual([c.kwargs['args'][0]['title'] for c in self.send.call_args_list], ['inclusive', 'newer'])
        self.assertTrue(self.send.call_args.kwargs['args'][0]['scheduleUnderReview'])

    def test_manual_year_preview_is_read_only_and_queues_only_with_apply(self) -> None:
        from django.core.management import call_command
        from io import StringIO
        self.race('next-year', 200)
        self.race('this-year', 10)
        out = StringIO()
        call_command('verify_races', 2038, stdout=out)
        self.assertIn('1건', out.getvalue())
        self.send.assert_not_called()
        call_command('verify_races', 2038, apply=True, llm=True, stdout=out)
        self.send.assert_called_once()
        snapshot = self.send.call_args.kwargs['args'][0]
        self.assertEqual(snapshot['title'], 'next-year')
        self.assertTrue(snapshot['llm'])

    def test_retry_only_the_named_days_failed_runs_once_without_replacing_history(self) -> None:
        from races.services.verification_schedule import dispatch
        day = self.now.date()
        failed = self.race('failed', 3)
        original = failed.verifications.create(pages=0, completed=True, scheduled_on=day)
        self.race('success', 3).verifications.create(pages=2, completed=True, scheduled_on=day)
        self.race('waiting', 3).verifications.create(pages=0, completed=False, scheduled_on=day)
        self.race('cancelled', 3, status='cancelled').verifications.create(pages=0, completed=True, scheduled_on=day)
        self.race('expired', -1).verifications.create(pages=0, completed=True, scheduled_on=day)
        self.race('unrelated', 3)
        self.assertEqual(dispatch(retry_on=day, preview=True), 1)
        self.send.assert_not_called()
        self.assertEqual(dispatch(retry_on=day), 1)
        self.assertEqual(dispatch(retry_on=day), 0)
        self.send.assert_called_once()
        snapshot = self.send.call_args.kwargs['args'][0]
        self.assertEqual(snapshot['id'], failed.pk)
        self.assertNotEqual(snapshot['run'], original.pk)
        self.assertIsNone(failed.verifications.get(pk=snapshot['run']).scheduled_on)
        self.assertEqual(failed.verifications.get(scheduled_on=day).pk, original.pk)

    def test_recheck_original_failures_once_after_a_completed_retry(self) -> None:
        from races.services.verification_schedule import dispatch
        day = self.now.date()
        for name in ('recovered', 'failed', 'unfinished', 'no_retry', 'original_success', 'later_daily', 'cancelled'):
            race = self.race(name, 5, status='cancelled' if name == 'cancelled' else 'upcoming')
            race.verifications.create(pages=int(name == 'original_success'), completed=True, scheduled_on=day)
            if name != 'no_retry':
                race.verifications.create(pages=int(name == 'recovered'), completed=name != 'unfinished')
            if name == 'later_daily':
                race.verifications.create(pages=0, completed=True, scheduled_on=day + timedelta(days=1))
        self.assertEqual(dispatch(retry_on=day, recheck_retry=True, preview=True), 2)
        self.send.assert_not_called()
        self.assertEqual(dispatch(retry_on=day, recheck_retry=True), 2)
        self.assertEqual(dispatch(retry_on=day, recheck_retry=True), 0)
        self.assertEqual([c.kwargs['args'][0]['title'] for c in self.send.call_args_list], ['recovered', 'failed'])
        for call in self.send.call_args_list:
            snapshot = call.kwargs['args'][0]
            runs = Race.objects.get(pk=snapshot['id']).verifications.order_by('pk')
            self.assertEqual(list(runs.values_list('scheduled_on', flat=True)), [day, None, None])
            self.assertEqual(runs.latest('pk').pk, snapshot['run'])
            runs.filter(pk=snapshot['run']).update(completed=True)
        self.assertEqual(dispatch(retry_on=day, recheck_retry=True), 0)
        with self.assertRaises(ValueError):
            dispatch(recheck_retry=True)

    def test_failure_is_recorded_then_retried_once_next_day(self) -> None:
        race = self.race('target', 4)
        tasks.schedule_verifications()
        snapshot = self.send.call_args.kwargs['args'][0]
        report = dict(fields=[], events=[], pages=0, issues=[{'message': 'TimeoutError'}])
        tasks.receive_verification(snapshot, report)
        tasks.receive_verification(snapshot, report)
        self.assertEqual(race.verifications.get().issues, report['issues'])
        tasks.schedule_verifications()
        self.send.assert_called_once()
        with patch('django.utils.timezone.now', return_value=self.now + timedelta(days=1)):
            tasks.schedule_verifications()
            tasks.schedule_verifications()
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(race.verifications.count(), 2)

    def test_delay_cannot_cause_two_crawls_on_the_following_day(self) -> None:
        self.race('target', 20)
        tasks.schedule_verifications()
        deadline = datetime.fromisoformat(self.send.call_args.kwargs['args'][0]['deadline'])
        self.assertLess(deadline, (self.now + timedelta(days=1)).replace(hour=0))

    def test_failed_queue_dispatch_is_auditable_and_can_resume(self) -> None:
        race = self.race('organizer', 20)
        self.send.side_effect = ConnectionError('broker')
        with self.assertRaises(ConnectionError):
            tasks.schedule_verifications()
        self.assertTrue(race.verifications.get().issues)
        self.send.side_effect = None
        tasks.schedule_verifications()
        self.assertEqual(self.send.call_count, 2)
